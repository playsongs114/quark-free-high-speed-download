#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
download_engine.py — 多连接分片下载引擎

设计要点（针对单连接跑不满带宽的 CDN）：
  * 单文件多连接：文件切成许多小块放入队列，N 个 worker 各自用独立
    requests Session + HTTPAdapter 连接池并发拉 Range，写到预分配
    .part 文件的对应偏移（os.pwrite，线程安全、无全局写锁）。
  * 动态分块防拖尾：块数约为线程数的数倍，先下完的 worker 继续领
    下一块，慢连接不会拖住整段；单块失败只重试这一块（退避）。
  * 断点续传：.part.json 记录已完成块位图，中断后只补没下完的块；
    旧版单流 .part（无位图）自动按已下字节折算成整块进度。
  * 线程数不设人为上限：任意正整数都接受（8192 / 16384 / 更大），
    有效并发只受文件块数、本机连接/句柄与自适应保护约束。
  * 服务端不支持 Range（返回 200）或文件太小/大小未知时，
    自动回退到单流顺序下载（同样支持续传与重试）。
"""

import json
import os
import queue
import threading
import time

import requests
from requests.adapters import HTTPAdapter

DEFAULT_THREADS = 128
THREAD_PRESETS = (1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192)

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

MIN_CHUNK = 1024 * 1024         # 单块最小 1MiB（太小请求开销反噬）
MAX_CHUNK = 32 * 1024 * 1024    # 单块最大 32MiB（太大拖尾/重试贵）
IO_CHUNK = 1024 * 1024          # 流式读写缓冲 1MiB
MAX_CHUNK_RETRY = 6


def parse_threads(value, default=DEFAULT_THREADS):
    """解析用户填写的线程数：任意正整数，不设人为上限。

    接受 int / 数字字符串（可带千分位逗号与空格）。
    非法或 <=0 时返回 default（default 本身非法则回退 DEFAULT_THREADS）。
    """
    try:
        n = int(str(value).strip().replace(",", "").replace(" ", ""))
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        try:
            n = int(default)
        except (TypeError, ValueError):
            n = 0
    return n if n > 0 else DEFAULT_THREADS


def plan_chunks(size, threads):
    """按文件大小与线程数规划分块，返回 (chunk_size, chunk_count)。

    目标块数约为线程数的 4 倍（动态领取防拖尾），
    同时把块大小夹在 [MIN_CHUNK, MAX_CHUNK] 内。
    """
    size = int(size or 0)
    threads = parse_threads(threads)
    if size <= 0:
        return MIN_CHUNK, 0
    target = max(threads * 4, 1)
    chunk = -(-size // target)                      # ceil
    chunk = max(MIN_CHUNK, min(MAX_CHUNK, chunk))
    count = -(-size // chunk)
    return chunk, count


def effective_workers(threads, chunk_count):
    """有效并发 = min(用户线程数, 块数)，至少 1。"""
    return max(1, min(parse_threads(threads), max(1, int(chunk_count or 1))))


def split_budget(total_threads, file_count):
    """把总连接预算分给并发文件：返回 (同时下载文件数, 每文件线程数)。

    单文件时全部预算给它；多文件时均分，总连接数不超过预算量级。
    """
    total = parse_threads(total_threads)
    files = max(1, int(file_count or 1))
    parallel_files = max(1, min(files, total))
    per_file = max(1, total // parallel_files)
    return parallel_files, per_file


class _RangeUnsupported(Exception):
    pass


class SegmentedDownloader:
    def __init__(self, url, dest, expect_size=0, threads=DEFAULT_THREADS,
                 on_progress=None, should_stop=None, resume=True,
                 max_retry=MAX_CHUNK_RETRY, timeout=(15, 60), log=None):
        self.url = url
        self.dest = dest
        self.part = dest + ".part"
        self.meta = dest + ".part.json"
        self.expect_size = int(expect_size or 0)
        self.threads = parse_threads(threads)
        self.on_progress = on_progress
        self.should_stop = should_stop or (lambda: False)
        self.resume = resume
        self.max_retry = max(1, int(max_retry))
        self.timeout = timeout
        self.log = log or (lambda *a: None)
        self._done_bytes = 0
        self._lock = threading.Lock()
        self._last_cb = 0.0
        self._local = threading.local()

    # ---------------------------------------------------------------- 会话
    def _session(self):
        sess = getattr(self._local, "sess", None)
        if sess is None:
            sess = requests.Session()
            pool = max(4, min(self.threads, 512))
            adapter = HTTPAdapter(pool_connections=pool, pool_maxsize=pool,
                                  max_retries=0)
            sess.mount("http://", adapter)
            sess.mount("https://", adapter)
            sess.headers.update({"User-Agent": _UA, "Accept": "*/*",
                                 "Accept-Encoding": "identity"})
            self._local.sess = sess
        return sess

    def _report(self, force=False):
        if not self.on_progress:
            return
        now = time.monotonic()
        with self._lock:
            if not force and now - self._last_cb < 0.05:
                return
            self._last_cb = now
            done = self._done_bytes
        try:
            self.on_progress(done)
        except Exception:
            pass

    def _add(self, n):
        with self._lock:
            self._done_bytes += n
        self._report()

    # ---------------------------------------------------------------- 入口
    def run(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.dest)) or ".",
                    exist_ok=True)
        if self.expect_size > 0 and os.path.exists(self.dest) \
                and os.path.getsize(self.dest) == self.expect_size:
            self._done_bytes = self.expect_size
            self._report(force=True)
            return True
        if self.threads > 1 and self.expect_size >= MIN_CHUNK * 2:
            try:
                return self._run_segmented()
            except _RangeUnsupported:
                self.log("    [i] 服务端不支持 Range，回退单流下载")
                self._cleanup_part()
        return self._run_single()

    def _cleanup_part(self):
        for p in (self.part, self.meta):
            try:
                os.remove(p)
            except OSError:
                pass
        self._done_bytes = 0

    # ---------------------------------------------------------------- 分片
    def _load_done(self, chunk_size, count):
        """读续传位图；兼容旧版无位图的单流 .part。"""
        done = set()
        if not self.resume:
            return done
        try:
            with open(self.meta, "r", encoding="utf-8") as f:
                m = json.load(f)
            if (m.get("size") == self.expect_size
                    and m.get("chunk_size") == chunk_size
                    and os.path.exists(self.part)
                    and os.path.getsize(self.part) == self.expect_size):
                done = {int(i) for i in m.get("done", [])
                        if 0 <= int(i) < count}
                return done
        except Exception:
            pass
        # 旧版顺序 .part：已下字节之前的整块视为完成
        if os.path.exists(self.part) and not os.path.exists(self.meta):
            have = os.path.getsize(self.part)
            if 0 < have < self.expect_size:
                done = set(range(have // chunk_size))
        return done

    def _save_meta(self, chunk_size, done):
        try:
            tmp = self.meta + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"size": self.expect_size,
                           "chunk_size": chunk_size,
                           "done": sorted(done)}, f)
            os.replace(tmp, self.meta)
        except OSError:
            pass

    def _prepare_part(self, chunk_size, done):
        """预分配 .part 到目标大小；旧顺序残片先搬到正确偏移。"""
        legacy = None
        if done and os.path.exists(self.part) \
                and os.path.getsize(self.part) != self.expect_size:
            with open(self.part, "rb") as f:
                legacy = f.read(len(done) * chunk_size)
        fd = os.open(self.part, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            os.ftruncate(fd, self.expect_size)
            if legacy:
                os.pwrite(fd, legacy, 0)
        finally:
            os.close(fd)

    def _run_segmented(self):
        size = self.expect_size
        chunk_size, count = plan_chunks(size, self.threads)
        done = self._load_done(chunk_size, count)
        self._prepare_part(chunk_size, done)
        self._done_bytes = sum(min(chunk_size, size - i * chunk_size)
                               for i in done)
        self._report(force=True)
        if len(done) >= count:
            return self._finish()

        todo = queue.Queue()
        for i in range(count):
            if i not in done:
                todo.put(i)
        workers = effective_workers(self.threads, todo.qsize())
        fd = os.open(self.part, os.O_RDWR)
        state = {"failed": False, "range_bad": False}
        done_lock = threading.Lock()
        meta_counter = [0]

        def fetch_chunk(idx):
            start = idx * chunk_size
            end = min(size, start + chunk_size) - 1
            want = end - start + 1
            last_err = None
            for attempt in range(1, self.max_retry + 1):
                if self.should_stop():
                    return False
                got_attempt = 0
                try:
                    sess = self._session()
                    with sess.get(self.url, stream=True, timeout=self.timeout,
                                  headers={"Range": f"bytes={start}-{end}"}) as r:
                        if r.status_code == 200:
                            raise _RangeUnsupported()
                        if r.status_code != 206:
                            raise IOError(f"HTTP {r.status_code}")
                        got = 0
                        for buf in r.iter_content(IO_CHUNK):
                            if self.should_stop():
                                return False
                            if not buf:
                                continue
                            if got + len(buf) > want:
                                buf = buf[:want - got]
                            os.pwrite(fd, buf, start + got)
                            got += len(buf)
                            got_attempt += len(buf)
                            self._add(len(buf))
                            if got >= want:
                                break
                        if got != want:
                            raise IOError(f"chunk {idx} short {got}/{want}")
                    return True
                except _RangeUnsupported:
                    raise
                except Exception as e:                     # noqa: BLE001
                    last_err = e
                    # 回滚本轮已计入进度的字节，避免重试重复计数
                    if got_attempt:
                        with self._lock:
                            self._done_bytes -= got_attempt
                    time.sleep(min(0.3 * (2 ** (attempt - 1)), 5.0))
            self.log(f"    [!] 分片 {idx} 多次失败：{str(last_err)[:80]}")
            return False

        def worker():
            while not state["failed"] and not state["range_bad"]:
                if self.should_stop():
                    return
                try:
                    idx = todo.get_nowait()
                except queue.Empty:
                    return
                try:
                    ok = fetch_chunk(idx)
                except _RangeUnsupported:
                    state["range_bad"] = True
                    return
                if ok:
                    with done_lock:
                        done.add(idx)
                        meta_counter[0] += 1
                        if meta_counter[0] % 16 == 0:
                            self._save_meta(chunk_size, done)
                else:
                    if not self.should_stop():
                        state["failed"] = True
                    return

        threads = [threading.Thread(target=worker, daemon=True)
                   for _ in range(workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        os.close(fd)
        self._save_meta(chunk_size, done)

        if state["range_bad"]:
            raise _RangeUnsupported()
        if self.should_stop() or state["failed"] or len(done) < count:
            return False
        return self._finish()

    def _finish(self):
        got = os.path.getsize(self.part) if os.path.exists(self.part) else 0
        if self.expect_size and got != self.expect_size:
            self.log(f"    [!] 大小不符 {got}/{self.expect_size}")
            return False
        os.replace(self.part, self.dest)
        try:
            os.remove(self.meta)
        except OSError:
            pass
        self._done_bytes = got
        self._report(force=True)
        return True

    # ---------------------------------------------------------------- 单流
    def _run_single(self):
        sess = self._session()
        for attempt in range(1, self.max_retry + 1):
            if self.should_stop():
                return False
            start, mode = 0, "wb"
            if self.resume and os.path.exists(self.part) \
                    and not os.path.exists(self.meta):
                have = os.path.getsize(self.part)
                if self.expect_size and have >= self.expect_size:
                    return self._finish()
                start, mode = have, "ab"
            self._done_bytes = start
            headers = {"Range": f"bytes={start}-"} if start else {}
            try:
                with sess.get(self.url, headers=headers, stream=True,
                              timeout=self.timeout) as r:
                    if r.status_code == 416 and start:
                        self._cleanup_part()
                        continue
                    if start and r.status_code == 200:
                        start, mode = 0, "wb"
                        self._done_bytes = 0
                    r.raise_for_status()
                    with open(self.part, mode) as f:
                        for buf in r.iter_content(IO_CHUNK):
                            if self.should_stop():
                                return False
                            if buf:
                                f.write(buf)
                                self._add(len(buf))
                if self.expect_size and \
                        os.path.getsize(self.part) != self.expect_size:
                    raise IOError("size mismatch")
                return self._finish()
            except Exception as e:                         # noqa: BLE001
                self.log(f"    [!] 第 {attempt}/{self.max_retry} 次失败："
                         f"{str(e)[:100]}")
                time.sleep(min(0.5 * attempt, 5.0))
        return False


def download_file(url, dest, expect_size=0, threads=DEFAULT_THREADS,
                  on_progress=None, should_stop=None, resume=True,
                  max_retry=MAX_CHUNK_RETRY, timeout=(15, 60), log=None):
    """便捷入口：多连接分片下载一个文件，返回是否成功。"""
    return SegmentedDownloader(
        url, dest, expect_size=expect_size, threads=threads,
        on_progress=on_progress, should_stop=should_stop, resume=resume,
        max_retry=max_retry, timeout=timeout, log=log).run()
