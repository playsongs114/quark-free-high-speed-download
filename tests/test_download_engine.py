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
    DEFAULT_THREADS, download_file, effective_workers, parse_threads,
    plan_chunks, split_budget,
)

DATA = os.urandom(24 * 1024 * 1024)
DATA_SHA = hashlib.sha256(DATA).hexdigest()
RATE = 3 * 1024 * 1024          # 每条连接限速 3MiB/s
FAIL_FIRST = {"n": 0}           # 前几次请求故意 500，测重试


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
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
        try:
            while sent < len(body):
                part = body[sent:sent + step]
                self.wfile.write(part)
                sent += len(part)
                delay = sent / RATE - (time.monotonic() - t0)
                if delay > 0:
                    time.sleep(delay)
        except (BrokenPipeError, ConnectionResetError):
            pass


def serve():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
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


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            print(f"[run] {name}")
            fn()
            print(f"[ ok] {name}")
    print("ALL PASS")
