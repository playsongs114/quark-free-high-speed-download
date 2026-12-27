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
from download_engine import (  # noqa: E402
    DEFAULT_THREADS, download_file, effective_workers, parse_setting,
    parse_threads, plan_chunks, schedule, split_budget,
)

DATA = os.urandom(24 * 1024 * 1024)
DATA_SHA = hashlib.sha256(DATA).hexdigest()
RATE = 3 * 1024 * 1024          # 每条连接限速 3MiB/s
FAIL_FIRST = {"n": 0}           # 前几次请求故意 500，测重试
DROP_ONCE = {"keys": set()}     # 每块首次断连 75%，测块内续拉
EXPIRE = {"n": 0}               # 前几次请求 403，测直链刷新
RATE_LIMIT = {"n": 0}           # 前几次请求 429，测限流退避
SERVED = {"n": 0}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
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
        # 按每连接 RATE 限速发送
        step = 256 * 1024
        t0 = time.monotonic()
        sent = 0
        limit = len(body)
        if os.environ.get("DROP_ONCE") == "1" and len(body) >= 256 * 1024:
            key = (int(rng[6:].split("-")[0] or 0) if rng.startswith("bytes=") else 0, len(body))
            if key not in DROP_ONCE["keys"]:
                DROP_ONCE["keys"].add(key)
                limit = len(body) * 3 // 4
        try:
            while sent < limit:
                part = body[sent:min(sent + step, limit)]
                self.wfile.write(part)
                sent += len(part)
                SERVED["n"] += len(part)
                delay = sent / RATE - (time.monotonic() - t0)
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


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            print(f"[run] {name}")
            fn()
            print(f"[ ok] {name}")
    print("ALL PASS")

