#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""download_engine 本地实测：限速 Range 服务器模拟单连接跑不满的 CDN。

直接运行：python tests/test_download_engine.py
也兼容 pytest。
"""
import hashlib
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import download_engine as E  # noqa: E402
from download_engine import (  # noqa: E402
    DEFAULT_THREADS, SegmentedDownloader, download_file, effective_workers,
    parse_setting, parse_threads, pick_slow_conns, plan_chunks,
    refill_spawn, schedule, split_budget,
)

DATA = os.urandom(24 * 1024 * 1024)
DATA_SHA = hashlib.sha256(DATA).hexdigest()
RATE = 3 * 1024 * 1024          # 每条连接限速 3MiB/s
FAIL_FIRST = {"n": 0}           # 前几次请求故意 500，测重试
DROP_ONCE = {"keys": set()}     # 每块首次断连 75%，测块内续拉
EXPIRE = {"n": 0}               # 前几次请求 403，测直链刷新
RATE_LIMIT = {"n": 0}           # 前几次请求 429，测限流退避
SERVED = {"n": 0}
SLOW_CONN = {"on": False, "n": 0}   # 1/4 TCP 连接限速到 1/20，测慢连接自动换
_SLOW_LOCK = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        if not hasattr(self, "_rate"):
            # 每条 TCP 连接首次请求时定速：慢连接模式下 1/4 连接只有 1/20
            if SLOW_CONN["on"]:
                with _SLOW_LOCK:
                    SLOW_CONN["n"] += 1
                    cid = SLOW_CONN["n"]
                self._rate = RATE // 20 if cid % 4 == 0 else RATE
            else:
                self._rate = RATE
        if RATE_LIMIT["n"] > 0:
            RATE_LIMIT["n"] -= 1
            body = b"slow down"
            self.send_response(429)
            self.send_header("Retry-After", "0")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if EXPIRE["n"] > 0:
            EXPIRE["n"] -= 1
            body = b"expired"
            self.send_response(403)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if FAIL_FIRST["n"] > 0:
            FAIL_FIRST["n"] -= 1
            body = b"boom"
            self.send_response(500)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes=") and os.environ.get("NO_RANGE") != "1":
            spec = rng[6:].split(",")[0]
            a, _, b = spec.partition("-")
            start = int(a or 0)
            end = int(b) if b else len(DATA) - 1
            end = min(end, len(DATA) - 1)
            if start > end:
                self.send_response(416)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = DATA[start:end + 1]
            self.send_response(206)
            self.send_header("Content-Range",
                             f"bytes {start}-{end}/{len(DATA)}")
        else:
            body = DATA
            self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        # 按每连接 RATE 限速发送（步长细一点，模拟真实 CDN 平滑限速）
        step = 64 * 1024
        t0 = time.monotonic()
        sent = 0
        limit = len(body)
        if os.environ.get("DROP_ONCE") == "1" and len(body) >= 256 * 1024:
            key = (int(rng[6:].split("-")[0] or 0) if rng.startswith("bytes=") else 0, len(body))
            if key not in DROP_ONCE["keys"]:
                DROP_ONCE["keys"].add(key)
                limit = len(body) * 3 // 4
        try:
            rate = self._rate if SLOW_CONN["on"] else RATE
            while sent < limit:
                part = body[sent:min(sent + step, limit)]
                self.wfile.write(part)
                sent += len(part)
                SERVED["n"] += len(part)
                delay = sent / rate - (time.monotonic() - t0)
                if delay > 0:
                    time.sleep(delay)
            if limit < len(body):
                import socket as _s
                self.connection.shutdown(_s.SHUT_RDWR)
                self.connection.close()
        except (BrokenPipeError, ConnectionResetError):
            pass


def serve():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.handle_error = lambda *a: None      # 断连模拟的 reset 不刷屏
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/file.bin"


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def test_parse_threads():
    assert parse_threads(8192) == 8192
    assert parse_threads("16384") == 16384
    assert parse_threads("1,024") == 1024
    assert parse_threads(100000) == 100000       # 不设人为上限
    assert parse_threads(0) == DEFAULT_THREADS
    assert parse_threads(-5) == DEFAULT_THREADS
    assert parse_threads("abc") == DEFAULT_THREADS
    assert parse_threads(None) == DEFAULT_THREADS
    assert parse_threads("", default=32) == 32


def test_plan_and_budget():
    chunk, count = plan_chunks(1024 ** 3, 128)
    assert 1024 * 1024 <= chunk <= 32 * 1024 * 1024
    assert count * chunk >= 1024 ** 3
    assert effective_workers(8192, 10) == 10
    assert effective_workers(8, 100) == 8
    assert split_budget(128, 1) == (1, 128)
    assert split_budget(128, 8) == (8, 16)
    assert split_budget(4, 100) == (4, 1)
    assert split_budget(128, 128) == (16, 8)     # 同时文件封顶，尾部更短
    assert schedule(128, [10 ** 9]) == (1, 128)
    assert schedule(128, [100] * 200) == (128, 1)   # 全小文件多开吃延迟
    assert schedule(128, [10 ** 9] * 8, parallel_files=4) == (4, 32)
    assert parse_setting("abc", 6, 1, 50) == 6
    assert parse_setting("999", 0, 0, 64) == 64
    assert parse_setting("-3", 0, 0) == 0


def test_segmented_speed_and_integrity():
    srv, url = serve()
    try:
        with tempfile.TemporaryDirectory() as d:
            dest1 = os.path.join(d, "one.bin")
            t0 = time.monotonic()
            assert download_file(url, dest1, len(DATA), threads=1)
            t_one = time.monotonic() - t0
            assert sha(dest1) == DATA_SHA

            dest2 = os.path.join(d, "many.bin")
            t0 = time.monotonic()
            assert download_file(url, dest2, len(DATA), threads=32)
            t_many = time.monotonic() - t0
            assert sha(dest2) == DATA_SHA
            print(f"  单连接 {t_one:.2f}s ({len(DATA)/t_one/1048576:.1f}MiB/s) | "
                  f"32连接 {t_many:.2f}s ({len(DATA)/t_many/1048576:.1f}MiB/s) | "
                  f"提速 {t_one/t_many:.1f}x")
            assert t_many < t_one / 4, "多连接应显著快于单连接"
    finally:
        srv.shutdown()


def test_retry_and_resume():
    srv, url = serve()
    try:
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "retry.bin")
            FAIL_FIRST["n"] = 3
            assert download_file(url, dest, len(DATA), threads=8)
            assert sha(dest) == DATA_SHA

            # 中断后续传：先停在半路，再续完
            dest2 = os.path.join(d, "resume.bin")
            stop_at = [time.monotonic() + 0.6]
            ok = download_file(url, dest2, len(DATA), threads=4,
                               should_stop=lambda: time.monotonic() > stop_at[0])
            assert not ok
            assert os.path.exists(dest2 + ".part")
            assert download_file(url, dest2, len(DATA), threads=16)
            assert sha(dest2) == DATA_SHA
            assert not os.path.exists(dest2 + ".part.json")
    finally:
        srv.shutdown()


def test_no_range_fallback():
    srv, url = serve()
    os.environ["NO_RANGE"] = "1"
    try:
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "fallback.bin")
            assert download_file(url, dest, len(DATA), threads=16)
            assert sha(dest) == DATA_SHA
    finally:
        os.environ.pop("NO_RANGE", None)
        srv.shutdown()



def test_rate_limit_backoff():
    """服务器 429 限流：退避重试成功，不把限流打成下载失败。"""
    srv, url = serve()
    RATE_LIMIT["n"] = 6
    try:
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "rl.bin")
            assert download_file(url, dest, len(DATA), threads=8)
            assert sha(dest) == DATA_SHA
    finally:
        RATE_LIMIT["n"] = 0
        srv.shutdown()


def test_drop_resume_no_waste():
    """每块首次断连 75%：块内续拉，服务端总发送量≈文件大小（不整块重下）。"""
    srv, url = serve()
    os.environ["DROP_ONCE"] = "1"
    DROP_ONCE["keys"] = set()
    SERVED["n"] = 0
    try:
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "drop.bin")
            assert download_file(url, dest, len(DATA), threads=8)
            assert sha(dest) == DATA_SHA
            print(f"  断连续拉 served={SERVED['n']/1048576:.1f}MiB / 文件24MiB")
            assert SERVED["n"] < len(DATA) * 1.15
    finally:
        os.environ.pop("DROP_ONCE", None)
        srv.shutdown()


def test_url_refresh_on_expire():
    """直链过期 403：自动刷新直链续下，不整文件失败。"""
    srv, url = serve()
    EXPIRE["n"] = 5
    calls = {"n": 0}
    def refresh():
        calls["n"] += 1
        return url + "?fresh=1"
    try:
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "exp.bin")
            assert download_file(url, dest, len(DATA), threads=8,
                                 refresh_url=refresh)
            assert sha(dest) == DATA_SHA
            assert calls["n"] >= 1
    finally:
        EXPIRE["n"] = 0
        srv.shutdown()


def test_resume_after_thread_change():
    """改线程数续传不清零：第二轮只补没下完的部分。"""
    srv, url = serve()
    try:
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "chg.bin")
            stop_at = time.monotonic() + 0.8
            assert not download_file(url, dest, len(DATA), threads=4,
                                     should_stop=lambda: time.monotonic() > stop_at)
            SERVED["n"] = 0
            assert download_file(url, dest, len(DATA), threads=64)
            assert sha(dest) == DATA_SHA
            print(f"  改线程续传 served={SERVED['n']/1048576:.1f}MiB / 文件24MiB")
            assert SERVED["n"] < len(DATA) * 0.9, "旧进度应保留"
    finally:
        srv.shutdown()


def test_slow_kick_and_refill_logic():
    """判慢/补连接纯逻辑：持续慢才踢、连接太少不踢、尾部不补。"""
    def rec(rate, remaining=2 * 1024 * 1024):
        return {"rate": rate, "slow_since": 0.0, "kick": False,
                "remaining": remaining}
    recs = [rec(100) for _ in range(6)] + [rec(5)]
    assert pick_slow_conns(recs, now=10.0, window=3.0) == []   # 刚判慢不踢
    assert pick_slow_conns(recs, now=12.9, window=3.0) == []   # 未满窗口
    kicked = pick_slow_conns(recs, now=13.1, window=3.0)
    assert kicked == [recs[-1]] and recs[-1]["kick"]
    # 恢复正常清零 slow_since
    recs = [rec(100) for _ in range(6)] + [rec(5)]
    pick_slow_conns(recs, now=10.0, window=3.0)
    recs[-1]["rate"] = 90
    assert pick_slow_conns(recs, now=20.0, window=3.0) == []
    assert recs[-1]["slow_since"] == 0.0
    # 连接太少 / 块尾剩余太少：不踢
    few = [rec(100), rec(5)]
    assert pick_slow_conns(few, now=100.0, window=0.0) == []
    tail = [rec(100) for _ in range(6)] + [rec(5, remaining=1000)]
    pick_slow_conns(tail, now=10.0, window=1.0)
    assert pick_slow_conns(tail, now=20.0, window=1.0) == []

    size = 100 * 1024 * 1024
    assert refill_spawn(50, 100, 64, 128, size // 2, size) == 32
    assert refill_spawn(90, 100, 64, 128, size // 2, size) == 0    # 没掉速
    assert refill_spawn(50, 100, 128, 128, size // 2, size) == 0   # 已到上限
    assert refill_spawn(50, 100, 64, 128, 1024, size) == 0         # 尾部不补
    assert refill_spawn(50, 100, 64, 128, size // 2, size,
                        throttled=True) == 0                        # 限流期不补
    assert refill_spawn(50, 100, 120, 128, size // 2, size) == 8   # 不超上限


def _reset_session():
    if E._session is not None:
        E._session.close()
        E._session = None


def test_slow_conn_auto_kick():
    """1/4 连接限速 1/20：开自动换应明显快于不开，且文件完整。"""
    global RATE
    old_rate = RATE
    RATE = 2 * 1024 * 1024
    times, kicks = {}, 0
    try:
        for kick in (False, True):
            SLOW_CONN.update(on=True, n=0)
            _reset_session()            # 清连接池，慢/快连接重新分配
            srv, url = serve()
            try:
                with tempfile.TemporaryDirectory() as d:
                    dest = os.path.join(d, "slow.bin")
                    dl = SegmentedDownloader(url, dest, len(DATA), threads=8,
                                             slow_kick=kick, slow_window=1.0)
                    t0 = time.monotonic()
                    assert dl.run()
                    times[kick] = time.monotonic() - t0
                    assert sha(dest) == DATA_SHA
                    kicks = dl.stats["kicks"]
            finally:
                srv.shutdown()
        print(f"  慢连接自动换：关 {times[False]:.2f}s / 开 {times[True]:.2f}s"
              f"（踢掉 {kicks} 条慢连接）")
        assert kicks >= 1, "应踢掉至少一条慢连接"
        assert times[True] < times[False] * 0.8, "换连接后应明显更快"
    finally:
        RATE = old_rate
        SLOW_CONN.update(on=False, n=0)
        _reset_session()


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            print(f"[run] {name}")
            fn()
            print(f"[ ok] {name}")
    print("ALL PASS")

