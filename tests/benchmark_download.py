#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下载速度基准：本地限速 Range 服务器（每连接 3MiB/s），
模拟单连接跑不满宽带的 CDN，对比不同连接数的吞吐与完整性。

运行：python tests/benchmark_download.py [文件MiB]
"""
import hashlib
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import test_download_engine as t  # noqa: E402
from download_engine import download_file  # noqa: E402


def main():
    srv, url = t.serve()
    size = len(t.DATA)
    print(f"文件 {size/1048576:.0f}MiB，每连接限速 {t.RATE/1048576:.0f}MiB/s")
    print(f"{'连接数':>8} {'耗时s':>8} {'速度MiB/s':>10} {'相对单连接':>10}  校验")
    base = None
    try:
        for threads in (1, 4, 16, 32, 128):
            with tempfile.TemporaryDirectory() as d:
                dest = os.path.join(d, "bench.bin")
                t0 = time.monotonic()
                ok = download_file(url, dest, size, threads=threads)
                dt = time.monotonic() - t0
                good = ok and t.sha(dest) == t.DATA_SHA
                speed = size / dt / 1048576
                if base is None:
                    base = speed
                print(f"{threads:>8} {dt:>8.2f} {speed:>10.1f} "
                      f"{speed/base:>9.1f}x  {'OK' if good else 'FAIL'}")
    finally:
        srv.shutdown()


if __name__ == "__main__":
    main()
