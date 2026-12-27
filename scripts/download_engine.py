#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
download_engine.py — 多连接分片下载引擎

针对单连接跑不满带宽的 CDN：
  * 单文件切块多连接并行拉 Range，os.pwrite 写预分配 .part 对应偏移；
    块数约为线程数 8 倍动态领取，慢连接不拖尾；队列空了还有慢块时，
    空闲 worker 窃取慢块剩余部分并行拉（尾部窃取），先到者胜。
  * 并发爬坡：先开少量连接测速，吞吐还在涨就翻倍加连接，直到用户
    设定的线程数；涨不动了就停在当前并发，不盲目开满拖慢整机。
    线程数本身不设人为上限（8192 / 16384 / 更大都接受）。
  * 全局共享连接池：跨块、跨文件复用连接，省掉反复 TLS 握手。
  * 断点续传位图 .part.json；改线程数/分块大小后旧进度按字节区间
    折算保留，不清零。块内失败从已下字节处续拉，不整块重下。
  * 直链过期（401/403）自动调 refresh_url 换新直链续下；
    服务端不支持 Range 或文件太小时回退单流（同样续传/重试）。
  * 下载中实时监测每条连接吞吐：持续明显慢于其他连接中位数的连接
    主动断开换新连接（已下字节靠块内续拉补齐，不丢进度）；
    总速度从峰值明显掉下来且连接数未到用户设定值时自动补连接。
"""

import base64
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

MIN_CHUNK = 512 * 1024          # 单块最小 512KiB（太小请求开销反噬）
MAX_CHUNK = 8 * 1024 * 1024     # 单块最大 8MiB（太大拖尾/重试贵，实测优于32MiB）
IO_CHUNK = 128 * 1024          # 流式缓冲：断连时已读字节不丢（实测优于1MiB）
MAX_CHUNK_RETRY = 6


def parse_threads(value, default=DEFAULT_THREADS):
    """解析线程数：任意正整数，不设人为上限；非法时回退 default。"""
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


def parse_setting(value, default, lo=0, hi=None):
    """解析数值设置（同时文件数/分块MB/重试等）：非法回退 default，夹在 [lo,hi]。"""
    try:
        n = int(str(value).strip().replace(",", "").replace(" ", ""))
    except (TypeError, ValueError):
        return default
    n = max(lo, n)
    return min(hi, n) if hi is not None else n


def plan_chunks(size, threads, chunk_size=0):
    """规划分块，返回 (chunk_size, chunk_count)。

    chunk_size>0 时用用户指定值（夹在 64KiB~64MiB）；否则自动：
    目标块数约为线程数 8 倍，块大小夹在 [MIN_CHUNK, MAX_CHUNK]。
    """
    size = int(size or 0)
    if size <= 0:
        return MIN_CHUNK, 0
    if chunk_size:
        chunk = max(64 * 1024, min(64 * 1024 * 1024, int(chunk_size)))
    else:
        target = max(parse_threads(threads) * 8, 1)
        chunk = max(MIN_CHUNK, min(MAX_CHUNK, -(-size // target)))
    return chunk, -(-size // chunk)


def effective_workers(threads, chunk_count):
    """有效并发 = min(用户线程数, 块数)，至少 1。"""
    return max(1, min(parse_threads(threads), max(1, int(chunk_count or 1))))


def split_budget(total_threads, file_count):
    """总连接预算分给并发文件：(同时文件数, 每文件线程数)。

    同时文件数封顶 32：总连接数不变时，少开文件、多给每文件连接，
    尾部更短、直链过期风险更低；小文件场景用 schedule()。
    """
    total = parse_threads(total_threads)
    files = max(1, int(file_count or 1))
    parallel = min(files, max(1, min(32, total // 8)) if total >= 8 else total)
    return parallel, max(1, total // parallel)


def schedule(total_threads, sizes, parallel_files=0):
    """按文件大小调度：(同时文件数, 每文件线程数)。

    用户指定 parallel_files>0 时照办；全是小文件（<2MiB，单流下载）
    时多开文件吃延迟；有大文件时少开文件、每文件多连接。
    """
    total = parse_threads(total_threads)
    sizes = [int(s or 0) for s in sizes] or [0]
    files = len(sizes)
    if parallel_files:
        workers = max(1, min(files, int(parallel_files)))
    elif max(sizes) < 2 * 1024 * 1024:
        workers = max(1, min(files, total, 128))
    else:
        workers = split_budget(total, files)[0]
    return workers, max(1, total // workers)


def pick_slow_conns(records, now, ratio=0.25, window=3.0, min_conns=4):
    """挑出该换掉的慢连接，返回要踢的 record 列表（纯逻辑，可单测）。

    records: [{rate, slow_since, remaining, kick}, ...]，rate 为近期吞吐
    （None=样本不足）。连接数太少时中位数没意义，不踢；速率持续低于
    中位数*ratio 满 window 秒才踢（slow_since 记录首次判慢时刻，
    恢复正常即清零），避免瞬时抖动误杀；块尾剩余太少的不踢，
    等它自己收尾/被窃取更划算。
    """
    rated = [r for r in records if r.get("rate") is not None
             and not r.get("kick")]
    if len(rated) < min_conns:
        for r in rated:
            r["slow_since"] = 0.0
        return []
    rates = sorted(r["rate"] for r in rated)
    median = rates[len(rates) // 2] if len(rates) % 2 \
        else (rates[len(rates) // 2 - 1] + rates[len(rates) // 2]) / 2
    if median <= 0:
        return []
    kick = []
    for r in rated:
        slow = r["rate"] < median * ratio and r.get("remaining", 0) > 256 * 1024
        if not slow:
            r["slow_since"] = 0.0
        elif not r.get("slow_since"):
            r["slow_since"] = now
        elif now - r["slow_since"] >= window:
            r["kick"] = True
            kick.append(r)
    return kick


def refill_spawn(speed, peak, spawned, workers, remaining, size,
                 throttled=False):
    """掉速补连接决策（纯逻辑，可单测）：返回应新开的连接数，0=不补。

    当前速度掉到峰值 65% 以下、连接数还没到用户设定值、剩余量还
    足够多（尾部不补，窃取已覆盖）、且不在服务器限流退避期时，
    一次补 spawned 的一半（至少 8 条），不超 workers。
    """
    if throttled or spawned >= workers or peak <= 0:
        return 0
    if speed >= peak * 0.65:
        return 0
    if remaining < max(4 * 1024 * 1024, size * 0.05):
        return 0
    return min(workers - spawned, max(8, spawned // 2))


# ---------------------------------------------------------------- 共享会话
_session = None
_session_lock = threading.Lock()


def shared_session():
    """全局共享 Session + 连接池：跨块/跨文件复用连接（省 TLS 握手）。

    只读 headers、不写 cookie，多线程共用；urllib3 连接池本身线程安全。
    pool_maxsize 封顶保留 512 条空闲连接，超出并发的连接用完即关。
    """
    global _session
    if _session is None:
        with _session_lock:
            if _session is None:
                s = requests.Session()
                adapter = HTTPAdapter(pool_connections=32, pool_maxsize=512,
                                      max_retries=0)
                s.mount("http://", adapter)
                s.mount("https://", adapter)
                s.headers.update({"User-Agent": _UA, "Accept": "*/*",
                                  "Accept-Encoding": "identity"})
                _session = s
    return _session


class _RangeUnsupported(Exception):
    pass


class _SlowKick(Exception):
    """监测线程判定这条连接持续太慢，主动断开换新连接续拉。"""


def _pwrite_all(fd, buf, offset):
    """os.pwrite 可能只写一部分，循环写完。"""
    view = memoryview(buf)
    while view:
        n = os.pwrite(fd, view, offset)
        view = view[n:]
        offset += n


class SegmentedDownloader:
    def __init__(self, url, dest, expect_size=0, threads=DEFAULT_THREADS,
                 on_progress=None, should_stop=None, resume=True,
                 max_retry=MAX_CHUNK_RETRY, timeout=(15, 60), log=None,
                 chunk_size=0, refresh_url=None, slow_kick=True,
                 slow_ratio=0.25, slow_window=3.0):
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
        self.chunk_size = int(chunk_size or 0)
        self.refresh_url = refresh_url
        # 慢连接自动换：持续低于中位数 slow_ratio 满 slow_window 秒就换
        self.slow_kick = bool(slow_kick)
        self.slow_ratio = float(slow_ratio)
        self.slow_window = float(slow_window)
        # 运行统计（踢慢连接/掉速补连接/实际开的连接数），供日志与测试
        self.stats = {"kicks": 0, "refills": 0, "spawned": 0,
                      "peak_speed": 0.0}
        self._done_bytes = 0
        self._lock = threading.Lock()
        self._last_cb = 0.0
        self._url_lock = threading.Lock()

    # ---------------------------------------------------------------- 工具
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

    def _refresh(self, used_url):
        """直链过期时换新直链；多 worker 同时过期只刷新一次。"""
        if not self.refresh_url:
            return False
        with self._url_lock:
            if self.url != used_url:
                return True                     # 别人已刷新
            try:
                new = self.refresh_url()
            except Exception:
                new = None
            if new and new != used_url:
                self.url = new
                return True
        return False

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

    # ---------------------------------------------------------------- 续传
    def _done_intervals(self):
        """旧进度折算成字节区间 [(start,end))，与分块大小无关。"""
        if not self.resume or not os.path.exists(self.part):
            return []
        try:
            with open(self.meta, "r", encoding="utf-8") as f:
                m = json.load(f)
            if m.get("size") == self.expect_size \
                    and os.path.getsize(self.part) == self.expect_size:
                old = int(m.get("chunk_size") or 0)
                if old > 0:
                    idx = m.get("done") or []
                    if not idx and m.get("done_b64"):
                        bits = base64.b64decode(m["done_b64"])
                        idx = [i for i in range(len(bits) * 8)
                               if bits[i // 8] >> (i % 8) & 1]
                    return [(i * old, min(self.expect_size, (i + 1) * old))
                            for i in (int(x) for x in idx)]
        except Exception:
            pass
        # 旧版顺序 .part（无位图）：已下字节是连续前缀
        if not os.path.exists(self.meta):
            have = os.path.getsize(self.part)
            if 0 < have < self.expect_size:
                return [(0, have)]
        return []

    def _load_done(self, chunk_size, count):
        """新分块中被旧区间完全覆盖的块视为已完成（改线程数不清零）。"""
        intervals = self._done_intervals()
        if not intervals:
            return set(), intervals
        merged = []
        for a, b in sorted(intervals):
            if merged and a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        done = set()
        j = 0
        for i in range(count):
            a, b = i * chunk_size, min(self.expect_size, (i + 1) * chunk_size)
            while j < len(merged) and merged[j][1] < b:
                j += 1
            if j < len(merged) and merged[j][0] <= a and merged[j][1] >= b:
                done.add(i)
        return done, intervals

    def _save_meta(self, chunk_size, done):
        try:
            bits = bytearray((max(done) + 8) // 8 if done else 0)
            for i in done:
                bits[i // 8] |= 1 << (i % 8)
            tmp = self.meta + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"size": self.expect_size, "chunk_size": chunk_size,
                           "done_b64": base64.b64encode(bytes(bits)).decode()}, f)
            os.replace(tmp, self.meta)
        except OSError:
            pass

    def _prepare_part(self, intervals):
        """预分配 .part 到目标大小；旧顺序残片保留在原偏移。"""
        legacy = None
        if intervals and os.path.exists(self.part) \
                and os.path.getsize(self.part) != self.expect_size:
            have = os.path.getsize(self.part)
            with open(self.part, "rb") as f:
                legacy = f.read(have)
        fd = os.open(self.part, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            if os.path.getsize(self.part) != self.expect_size:
                os.ftruncate(fd, self.expect_size)
            if hasattr(os, "posix_fallocate"):
                try:
                    os.posix_fallocate(fd, 0, self.expect_size)
                except OSError:
                    pass                        # 文件系统不支持就稀疏写
            if legacy:
                _pwrite_all(fd, legacy, 0)
        finally:
            os.close(fd)

    # ---------------------------------------------------------------- 分片
    def _run_segmented(self):
        size = self.expect_size
        chunk_size, count = plan_chunks(size, self.threads, self.chunk_size)
        done, intervals = self._load_done(chunk_size, count)
        self._prepare_part(intervals)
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
        state = {"failed": False, "range_bad": False, "throttle_until": 0.0}
        done_lock = threading.Lock()
        active = {}          # idx -> {high: 已计进度字节, t0, steals, last_steal}
        conns = {}           # 连接监测表：worker id -> 吞吐记录（跨块累计）
        counted = {i: min(chunk_size, size - i * chunk_size) for i in done}
        meta_last = [0.0]

        def mark_done(idx):
            with done_lock:
                if idx in done:
                    return
                done.add(idx)
                now = time.monotonic()
                if now - meta_last[0] >= 1.0:   # 位图按时间节流落盘
                    meta_last[0] = now
                    self._save_meta(chunk_size, done)

        def fetch(idx, got, rec):
            """从块内 got 字节处拉到块尾；失败重试只续拉剩余部分。

            rec 是本 worker 的连接监测记录（跨块累计字节，监测线程
            据此算近期吞吐判慢；判慢后置 kick，这里断开换新连接）。
            """
            start = idx * chunk_size
            want = min(chunk_size, size - start)
            attempt = refreshes = 0
            last_err = None
            while got < want:
                if self.should_stop() or state["failed"]:
                    return False
                with done_lock:
                    if idx in done:
                        return True             # 窃取者已拉完
                wait = state["throttle_until"] - time.monotonic()
                if wait > 0:
                    time.sleep(min(wait, 5.0))   # 服务器限流中，全局降速
                url = self.url
                t0, got0 = time.monotonic(), got
                rec["remaining"] = want - got
                try:
                    with shared_session().get(
                            url, stream=True, timeout=self.timeout,
                            headers={"Range": f"bytes={start + got}-{start + want - 1}"}) as r:
                        if r.status_code == 200 and got == 0:
                            raise _RangeUnsupported()
                        if r.status_code in (401, 403) and refreshes < 3 \
                                and self._refresh(url):
                            refreshes += 1
                            continue
                        if r.status_code in (429, 503):
                            # 限流不是失败：按 Retry-After 退避并全局节流
                            try:
                                ra = float(r.headers.get("Retry-After", 0))
                            except ValueError:
                                ra = 0
                            wait = min(ra, 60.0) if ra else min(2.0 ** (attempt + 1), 20.0)
                            wait = max(wait, 0.5)
                            state["throttle_until"] = max(
                                state["throttle_until"], time.monotonic() + wait)
                            raise IOError(f"HTTP {r.status_code} 限流退避{wait:.0f}s")
                        if r.status_code != 206:
                            raise IOError(f"HTTP {r.status_code}")
                        cr = r.headers.get("Content-Range", "")
                        if cr.startswith("bytes ") and \
                                int(cr[6:].split("-", 1)[0]) != start + got:
                            raise IOError(f"Content-Range 不符 {cr}")
                        for buf in r.iter_content(IO_CHUNK):
                            if self.should_stop() or state["failed"]:
                                return False
                            if rec["kick"]:
                                raise _SlowKick()
                            if not buf:
                                continue
                            buf = buf[:want - got]
                            _pwrite_all(fd, buf, start + got)
                            got += len(buf)
                            with done_lock:     # 进度按块高水位计，窃取不重复
                                high = max(counted.get(idx, 0), got)
                                delta = high - counted.get(idx, 0)
                                counted[idx] = high
                                if idx in active:
                                    active[idx]["high"] = high
                                rec["bytes"] += len(buf)
                                rec["remaining"] = want - got
                            if delta:
                                self._add(delta)
                            if got >= want:
                                break
                            elapsed = time.monotonic() - t0
                            if elapsed > 8 and want - got > 256 * 1024 and \
                                    (got - got0) / elapsed < 16 * 1024:
                                raise IOError("连接太慢，换连接续拉")
                        if got < want:
                            raise IOError(f"chunk {idx} short {got}/{want}")
                except _RangeUnsupported:
                    raise
                except _SlowKick:
                    # 主动换连接：已下字节保留，立刻用新连接续拉剩余；
                    # 不算失败重试（只记 0.25 防极端情况下无限换）
                    with done_lock:
                        self.stats["kicks"] += 1
                        kicks = self.stats["kicks"]
                        # 清判慢状态并重置速率窗口，给新连接重新测速的机会
                        rec.update(kick=False, slow_since=0.0, rate=None,
                                   snap_t=time.monotonic(),
                                   snap_bytes=rec["bytes"])
                    self.log(f"    [i] 慢连接已换新连接续拉（累计 {kicks} 次）")
                    attempt += 0.25
                    if attempt >= self.max_retry + 5:
                        break
                    time.sleep(0.05)
                except Exception as e:          # noqa: BLE001
                    last_err = e
                    if "限流" in str(e):
                        attempt += 0.5          # 限流退避多给几轮机会
                    else:
                        attempt += 1
                    if attempt >= self.max_retry + 5:
                        break
                    # 有进展就快速重试（只续拉剩余），无进展才退避
                    time.sleep(0.1 if got > got0
                               else min(0.2 * 2 ** (attempt - 1), 3.0))
            if got >= want:
                mark_done(idx)
                return True
            if not self.should_stop() and not state["failed"]:
                self.log(f"    [!] 分片 {idx} 多次失败：{str(last_err)[:80]}")
            return False

        def worker(wid):
            rec = {"bytes": 0, "rate": None, "slow_since": 0.0,
                   "kick": False, "remaining": 0,
                   "snap_t": time.monotonic(), "snap_bytes": 0}
            with done_lock:
                conns[wid] = rec
            try:
                _worker_loop(rec)
            finally:
                with done_lock:
                    conns.pop(wid, None)

        def _worker_loop(rec):
            while not state["failed"] and not state["range_bad"]:
                if self.should_stop():
                    return
                try:
                    idx = todo.get_nowait()
                except queue.Empty:
                    idx = None
                if idx is not None:
                    with done_lock:
                        active[idx] = {"high": counted.get(idx, 0),
                                       "t0": time.monotonic(),
                                       "steals": 0, "last_steal": 0.0}
                    try:
                        ok = fetch(idx, counted.get(idx, 0), rec)
                    except _RangeUnsupported:
                        state["range_bad"] = True
                        return
                    finally:
                        rec["remaining"] = 0
                        with done_lock:
                            active.pop(idx, None)
                    if not ok and not self.should_stop():
                        state["failed"] = True
                        return
                    continue
                # 队列空：窃取慢块剩余部分，或等在飞的块收尾
                steal = None
                now = time.monotonic()
                with done_lock:
                    for i, a in active.items():
                        want = min(chunk_size, size - i * chunk_size)
                        if want - a["high"] > 1024 * 1024 \
                                and now - a["t0"] > 1.5 \
                                and a["steals"] < 2 \
                                and now - a["last_steal"] > 1.5:
                            a["steals"] += 1
                            a["last_steal"] = now
                            steal = (i, a["high"])
                            break
                    flying = bool(active)
                if steal:
                    try:
                        fetch(steal[0], steal[1], rec)
                    except _RangeUnsupported:
                        state["range_bad"] = True
                        return
                    finally:
                        rec["remaining"] = 0
                elif flying:
                    time.sleep(0.05)
                else:
                    return

        # 并发爬坡：先开 32 条测速，吞吐还在涨就翻倍，直到用户线程数
        threads = []
        spawned = 0

        def spawn(n):
            nonlocal spawned
            for _ in range(n):
                t = threading.Thread(target=worker, args=(spawned,),
                                     daemon=True)
                spawned += 1
                t.start()
                threads.append(t)
            self.stats["spawned"] = spawned

        spawn(min(workers, 32))
        # 监测循环（0.25s 一拍，不忙轮询）：启动期负责并发爬坡，
        # 全程负责判慢连接，爬坡停下后负责掉速补连接
        prev_done, prev_t, prev_speed, plateau = self._done_bytes, time.monotonic(), 0.0, False
        peak_speed, drop_windows, last_refill = 0.0, 0, 0.0
        while any(t.is_alive() for t in threads):
            time.sleep(0.25)
            if state["failed"] or state["range_bad"] or self.should_stop():
                continue
            now = time.monotonic()
            if self.slow_kick:
                with done_lock:
                    records = list(conns.values())
                    for r in records:           # 近期吞吐：0.4s 窗口差分
                        dt = now - r["snap_t"]
                        if dt >= 0.4:
                            r["rate"] = (r["bytes"] - r["snap_bytes"]) / dt
                            r["snap_t"], r["snap_bytes"] = now, r["bytes"]
                    pick_slow_conns(records, now, self.slow_ratio,
                                    self.slow_window)
            if now - prev_t < 0.5:
                continue
            speed = (self._done_bytes - prev_done) / (now - prev_t)
            prev_done, prev_t = self._done_bytes, now
            peak_speed = max(peak_speed, speed)
            self.stats["peak_speed"] = peak_speed
            if not plateau and spawned < workers:
                # 并发爬坡：吞吐还在涨就翻倍，涨不动停在当前并发
                if prev_speed and speed < prev_speed * 1.05 and spawned >= 64:
                    plateau = True
                    self.log(f"    [i] 并发 {spawned} 已跑满，不再加连接")
                else:
                    spawn(min(workers, spawned * 2) - spawned)
                prev_speed = max(prev_speed, speed)
            elif plateau and spawned < workers:
                # 掉速补连接：连续两个窗口低于峰值 65% 才补，补完冷却 2s
                n = refill_spawn(speed, peak_speed, spawned, workers,
                                 size - self._done_bytes, size,
                                 throttled=now < state["throttle_until"])
                drop_windows = drop_windows + 1 if n else 0
                if n and drop_windows >= 2 and now - last_refill >= 2.0:
                    spawn(n)
                    last_refill, drop_windows = now, 0
                    self.stats["refills"] += 1
                    self.log(f"    [i] 速度掉到 {speed / 1048576:.1f}MiB/s，"
                             f"补连接至 {spawned}")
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
        sess = shared_session()
        refreshes = 0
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
            url = self.url
            try:
                with sess.get(url, headers=headers, stream=True,
                              timeout=self.timeout) as r:
                    if r.status_code in (401, 403) and refreshes < 3 \
                            and self._refresh(url):
                        refreshes += 1
                        continue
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
            except Exception as e:              # noqa: BLE001
                self.log(f"    [!] 第 {attempt}/{self.max_retry} 次失败："
                         f"{str(e)[:100]}")
                time.sleep(min(0.5 * attempt, 5.0))
        return False


def download_file(url, dest, expect_size=0, threads=DEFAULT_THREADS,
                  on_progress=None, should_stop=None, resume=True,
                  max_retry=MAX_CHUNK_RETRY, timeout=(15, 60), log=None,
                  chunk_size=0, refresh_url=None, slow_kick=True):
    """便捷入口：多连接分片下载一个文件，返回是否成功。

    chunk_size 字节，0=自动；refresh_url 为直链过期时换新直链的回调；
    slow_kick=False 关闭慢连接自动换（掉速补连接不受影响）。
    """
    return SegmentedDownloader(
        url, dest, expect_size=expect_size, threads=threads,
        on_progress=on_progress, should_stop=should_stop, resume=resume,
        max_retry=max_retry, timeout=timeout, log=log,
        chunk_size=chunk_size, refresh_url=refresh_url,
        slow_kick=slow_kick).run()
