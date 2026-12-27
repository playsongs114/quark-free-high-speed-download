#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
quark_dl.py — 夸克网盘免登录直链下载器

核心能力：不登录、无 Cookie、无会员，直接从夸克网盘公开分享链接下载任意大小文件。

原理（三步）：
  1. POST /share/sharepage/token     用 pwd_id 换取游客 stoken（免登录）
  2. GET  /share/sharepage/detail    用 stoken 递归列出分享树（含每项的 share_fid_token）
  3. GET  /share/sharepage/rich_text/preview  用 fid + fid_token 换取 CDN 下载直链

关键点：夸克 PC 端 /file/download 接口只允许游客下载单张图片；
        但 H5 预览接口 rich_text/preview 对游客签发公开 CDN 直链，可下载任意大小文件。

用法：
  python quark_dl.py "https://pan.quark.cn/s/xxxxxx"                 # 列出文件树
  python quark_dl.py "https://pan.quark.cn/s/xxxxxx" -a              # 下载全部
  python quark_dl.py "https://pan.quark.cn/s/xxxxxx" -a -o ./out     # 指定输出目录
  python quark_dl.py "https://pan.quark.cn/s/xxxxxx" -f "关键词"     # 按关键词下载
  python quark_dl.py "https://pan.quark.cn/s/xxxxxx" -f "SK" -dry    # 试运行，只列匹配项

依赖：pip install requests
"""

import argparse
import itertools
import json
import os
import queue
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote, urlparse

try:
    import requests
    from requests.adapters import HTTPAdapter
except ImportError:
    sys.exit("缺少依赖：请执行 pip install requests")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from download_engine import (  # noqa: E402
    DEFAULT_THREADS, download_file, parse_setting, parse_threads, schedule,
)

# ---------------------------------------------------------------- 常量配置

TOKEN_URL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token"
DETAIL_URL = "https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail"

# rich_text 预览（签发公开 CDN 直链，游客可用，主通道）
RICH_PREVIEW_URL = "https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview"

# video 预览回退通道（多组 base/fr/site 组合，逐个尝试）
VIDEO_ATTEMPTS = [
    ("https://drive.quark.cn/1/clouddrive", "h5", "https://vt.quark.cn"),
    ("https://drive.quark.cn/1/clouddrive", "pc", "https://pan.quark.cn"),
    ("https://drive-h.quark.cn/1/clouddrive", "h5", "https://pan.quark.cn"),
]

GUEST_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

CHUNK = 1024 * 1024          # 1 MiB 流式块（单流回退时使用）
MAX_RETRY = 4                # 单文件最大重试次数
TIMEOUT = (20, 60)           # (连接, 读取) 超时

# Windows 非法文件名字符
_ILLEGAL = '<>:"/\\|?*'


# ---------------------------------------------------------------- 工具函数

def safe_name(name: str) -> str:
    """清理可用于文件系统的文件名。"""
    name = name.replace("\r", "").replace("\n", "")
    for ch in _ILLEGAL:
        name = name.replace(ch, "_")
    name = name.strip().strip(".")
    return name or "unnamed"


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f}{unit}" if unit != "B" else f"{n}{unit}"
        n /= 1024.0
    return f"{n:.1f}PB"


def parse_pwd_id(url_or_id: str) -> Tuple[str, str]:
    """
    从分享链接或纯 ID 中提取 (pwd_id, passcode)。
    支持：https://pan.quark.cn/s/b4f2c37ba597#/list/share
          https://pan.quark.cn/s/b4f2c37ba597?pwd=1234
          纯 ID
    """
    s = url_or_id.strip()
    # 提取码：?pwd=xxxx 或 URL 中的 pwd 参数
    passcode = ""
    if "pwd=" in s:
        passcode = s.split("pwd=", 1)[1].split("&", 1)[0].split("#", 1)[0]
    # 取 /s/ 之后的 ID
    if "/s/" in s:
        pwd_id = s.split("/s/", 1)[1]
    else:
        pwd_id = s
    pwd_id = pwd_id.split("?")[0].split("#")[0].strip("/")
    if not pwd_id:
        raise ValueError(f"无法从输入中解析出分享 ID：{url_or_id}")
    return pwd_id, passcode


# ---------------------------------------------------------------- 核心会话

class QuarkShare:
    def __init__(self, url_or_id: str, verbose: bool = True):
        self.pwd_id, self.passcode = parse_pwd_id(url_or_id)
        self.verbose = verbose
        self.session = requests.Session()
        _adapter = HTTPAdapter(pool_connections=32, pool_maxsize=128,
                               max_retries=0)
        self.session.mount("http://", _adapter)
        self.session.mount("https://", _adapter)
        self.session.headers.update({
            "User-Agent": GUEST_UA,
            "Referer": "https://pan.quark.cn/",
            "Accept": "application/json, text/plain, */*",
        })
        self.stoken: Optional[str] = None
        self.author: str = ""
        self.title: str = ""
        self._url_cache: Dict[str, str] = {}
        self._cache_lock = threading.Lock()

    def log(self, *args):
        if self.verbose:
            print(*args, flush=True)

    def clone(self) -> "QuarkShare":
        """浅拷贝共享 stoken/会话/直链缓存，供多线程并行调接口。

        会话只读 headers、无 cookie，多线程共用同一连接池，
        省掉每个目录/文件重新 TLS 握手。
        """
        other = QuarkShare.__new__(QuarkShare)
        other.__dict__.update(self.__dict__)
        return other

    # ---- 步骤 1：换取游客 stoken ----
    def get_stoken(self) -> str:
        payload = {"pwd_id": self.pwd_id, "passcode": self.passcode}
        r = self.session.post(TOKEN_URL, json=payload, timeout=TIMEOUT)
        d = r.json()
        if d.get("code") != 0 or not (d.get("data") or {}).get("stoken"):
            msg = d.get("message") or d.get("msg") or "unknown"
            raise RuntimeError(f"获取 stoken 失败（code={d.get('code')}）：{msg}")
        data = d["data"]
        self.stoken = data["stoken"]
        self.title = data.get("title", "") or ""
        author = data.get("author") or {}
        self.author = author.get("nick_name", "") or ""
        self.log(f"[i] 分享标题：{self.title or '(无)'}  分享者：{self.author or '(匿名)'}")
        return self.stoken

    def _ensure_stoken(self):
        if not self.stoken:
            self.get_stoken()

    # ---- 步骤 2：递归列举分享树 ----
    def _list_page(self, pdir_fid, fid_token, page):
        params = {
            "pr": "ucpro", "fr": "pc",
            "pwd_id": self.pwd_id, "stoken": self.stoken,
            "pdir_fid": pdir_fid, "force": 0,
            "_fetch_banner": 0, "_fetch_share": 0, "_fetch_total": 1,
            "_sort": "file_type:asc,file_name:asc",
            "share_fid_token": fid_token,
            "_page": page, "_size": 50,
        }
        r = self.session.get(DETAIL_URL, params=params, timeout=TIMEOUT)
        d = r.json()
        if d.get("code") != 0:
            raise RuntimeError(f"列目录失败（code={d.get('code')}）：{d.get('message')}")
        return d

    def list_dir(self, pdir_fid: str, fid_token: str) -> List[dict]:
        self._ensure_stoken()
        first = self._list_page(pdir_fid, fid_token, 1)
        items = list((first.get("data") or {}).get("list") or [])
        meta = first.get("metadata") or {}
        size = meta.get("_size", 50) or 50
        total = meta.get("_total", len(items)) or len(items)
        pages = -(-int(total) // int(size))
        if pages > 1:
            # 剩余分页并行拉取（每线程独立会话），按页序拼回
            def fetch(page):
                return (self.clone()._list_page(pdir_fid, fid_token, page)
                        .get("data") or {}).get("list") or []
            with ThreadPoolExecutor(max_workers=min(16, pages - 1)) as pool:
                for batch in pool.map(fetch, range(2, pages + 1)):
                    items.extend(batch)
        return items

    def walk(self, root_fid: str = "0", root_token: str = "", base: str = "",
             on_entry=None) -> List[dict]:
        """
        并行递归遍历（同层目录并发列举），返回扁平文件列表。
        每项：{path, name, fid, tok, size, is_dir}，同层保持接口返回顺序。

        on_entry(entry)：每发现一项就立刻回调（边解析边下载/渐进显示用），
        同层哪个目录先列完就先报哪个；返回值顺序仍确定不变。
        回调在本线程串行执行，不用加锁。
        """
        self._ensure_stoken()
        out: List[dict] = []
        seen = set()
        # frontier: [(fid, tok, prefix)]，逐层展开
        frontier = [(root_fid, root_token, base)]
        while frontier:
            todo = []
            for fid, tok, prefix in frontier:
                key = (fid, prefix)
                if key not in seen:
                    seen.add(key)
                    todo.append((fid, tok, prefix))
            if not todo:
                break
            per_listing: List[Optional[List[dict]]] = [None] * len(todo)

            def handle(i, batch):
                prefix = todo[i][2]
                ents = []
                for f in batch:
                    name = f.get("file_name", "")
                    is_dir = f.get("file_type") == 0
                    path = f"{prefix}/{name}" if prefix else name
                    ents.append({"path": path, "name": name,
                                 "fid": f.get("fid", ""),
                                 "tok": f.get("share_fid_token", "") or "",
                                 "size": 0 if is_dir else (f.get("size", 0) or 0),
                                 "is_dir": is_dir})
                per_listing[i] = ents
                if on_entry:
                    for e in ents:
                        on_entry(e)

            if len(todo) == 1:
                handle(0, self.list_dir(todo[0][0], todo[0][1]))
            else:
                def fetch(item):
                    return self.clone().list_dir(item[0], item[1])
                with ThreadPoolExecutor(max_workers=min(64, len(todo))) as pool:
                    futs = {pool.submit(fetch, item): i
                            for i, item in enumerate(todo)}
                    for fut in as_completed(futs):
                        handle(futs[fut], fut.result())
            frontier = []
            for ents in per_listing:
                for e in ents or []:
                    out.append(e)
                    if e["is_dir"]:
                        frontier.append((e["fid"], e["tok"], e["path"]))
        return out

    def tree(self, use_cache: bool = True, on_entry=None) -> List[dict]:
        """遍历整个分享；大分享全树解析要几十秒，10 分钟内复用磁盘缓存。

        缓存只存文件清单（path/fid/token/size），stoken 仍每次新换；
        直链过期有自动刷新兜底。桌面端预览传 use_cache=False 强制刷新。
        on_entry 同 walk：边解析边回调（缓存命中时一次性全部回调）。
        """
        cache = self._tree_cache_path() if use_cache else None
        if cache:
            try:
                with open(cache, "r", encoding="utf-8") as f:
                    m = json.load(f)
                if time.time() - m.get("ts", 0) < 600 and m.get("files"):
                    self.log(f"[i] 目录缓存命中（{len(m['files'])} 项），跳过全树解析")
                    if on_entry:
                        for e in m["files"]:
                            on_entry(e)
                    return m["files"]
            except Exception:
                pass
        files = self.walk("0", "", on_entry=on_entry)
        if cache:
            try:
                os.makedirs(os.path.dirname(cache), exist_ok=True)
                with open(cache, "w", encoding="utf-8") as f:
                    json.dump({"ts": time.time(), "files": files}, f)
            except OSError:
                pass
        return files

    def _tree_cache_path(self) -> str:
        base = os.environ.get("QUARK_DL_CACHE_DIR") or os.path.join(
            os.path.expanduser("~"), ".cache", "playsongs")
        return os.path.join(base, f"tree-{self.pwd_id}.json")

    # ---- 步骤 3：换取 CDN 下载直链 ----
    def _rich_preview(self, fid: str, fid_token: str) -> Optional[str]:
        headers = {
            "User-Agent": GUEST_UA,
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://vt.quark.cn/",
            "Origin": "https://vt.quark.cn",
            "x-clouddrive-st": "null",
        }
        params = {
            "fid": fid, "fid_token": fid_token,
            "fr": "h5", "pr": "ucpro",
            "pwd_id": self.pwd_id, "stoken": self.stoken,
        }
        try:
            r = self.session.get(RICH_PREVIEW_URL, params=params,
                                 headers=headers, timeout=TIMEOUT)
            if "text/html" in r.headers.get("Content-Type", "").lower():
                return None
            d = r.json()
            if d.get("code") != 0:
                return None
            return (d.get("data") or {}).get("download_url") or None
        except Exception:
            return None

    def _video_preview(self, fid: str, fid_token: str) -> Optional[str]:
        for base, fr, site in VIDEO_ATTEMPTS:
            headers = {
                "User-Agent": GUEST_UA,
                "Accept": "application/json, text/plain, */*",
                "Referer": site + "/",
                "Origin": site,
                "x-clouddrive-st": "null",
            }
            params = {
                "fid": fid, "fid_token": fid_token,
                "fr": fr, "pr": "ucpro",
                "pwd_id": self.pwd_id, "stoken": self.stoken,
                "resolution": "low,normal,high,super,2k,4k",
                "supports": "fmp4,m3u8,dolby_vision",
            }
            try:
                r = self.session.get(base + "/share/sharepage/video/preview",
                                     params=params, headers=headers, timeout=TIMEOUT)
                if "text/html" in r.headers.get("Content-Type", "").lower():
                    continue
                d = r.json()
                if d.get("code") != 0:
                    continue
                data = d.get("data") or {}
                # 从预览数据里找出第一个公开 CDN 的文件地址
                for v in _iter_video_urls(data):
                    if "drive.quark.cn" in v or "dl-c-" in v:
                        return v
            except Exception:
                continue
        return None

    def get_direct_url(self, fid: str, fid_token: str, force: bool = False) -> Optional[str]:
        self._ensure_stoken()
        if not force:
            with self._cache_lock:
                hit = self._url_cache.get(fid)
            if hit:
                return hit
        url = self._rich_preview(fid, fid_token) or \
            self._video_preview(fid, fid_token)
        if url:
            with self._cache_lock:
                self._url_cache[fid] = url
        return url

    # ---- 下载 ----
    def download(self, url: str, dest: str, expect_size: int = 0,
                 resume: bool = True, threads: int = DEFAULT_THREADS,
                 on_progress=None, should_stop=None, fid: str = "",
                 tok: str = "", chunk_size: int = 0,
                 max_retry: int = MAX_RETRY + 2,
                 slow_kick: bool = True) -> bool:
        """多连接分片下载：动态分块、尾部窃取、断点续传、大小校验；
        直链过期自动换新续下；不支持 Range 时自动回退单流；
        慢连接自动换、掉速自动补连接（slow_kick=False 可关前者）。
        threads 任意正整数，不设人为上限；chunk_size 0=自动分块。"""
        refresh = (lambda: self.clone().get_direct_url(fid, tok, force=True)) if fid else None
        return download_file(
            url, dest, expect_size=expect_size, threads=threads,
            on_progress=on_progress, should_stop=should_stop,
            resume=resume, max_retry=max_retry, timeout=TIMEOUT,
            log=self.log, chunk_size=chunk_size, refresh_url=refresh,
            slow_kick=slow_kick)


def _iter_video_urls(data: dict):
    """递归遍历视频预览 JSON，产出所有可能的 URL 字符串。"""
    if isinstance(data, dict):
        for v in data.values():
            yield from _iter_video_urls(v)
    elif isinstance(data, list):
        for v in data:
            yield from _iter_video_urls(v)
    elif isinstance(data, str):
        if data.startswith("http"):
            yield data


# ---------------------------------------------------------------- 流程编排

def cmd_list(qs: QuarkShare):
    qs.get_stoken()
    files = qs.tree()
    print(f"\n文件树（{len(files)} 项）：")
    total = 0
    for e in files:
        mark = "📁" if e["is_dir"] else "📄"
        size = human_size(e["size"]) if not e["is_dir"] else ""
        total += e["size"]
        print(f"  {mark} {size:>10}  {e['path']}")
        if not e["is_dir"]:
            print(f"       fid={e['fid']}  tok={e['tok']}")
    print(f"\n合计 {human_size(total)}")


def cmd_download(qs: QuarkShare, args):
    """下载流程：默认边解析边下载（--no-stream 回退先解析完再下）。

    流式取舍：文件一发现就进优先队列（大文件优先）开下，大分享省掉
    整段解析等待；总连接预算按当前同时下载文件数动态均分，首批文件
    先等 0.4s 收集再定初始并发（小分享/缓存命中时与旧调度完全一致），
    后续文件多时自动加下载线程（封顶见 run_stream），已在下的文件
    连接数不变，总连接可能短时略超预算，引擎爬坡会停在跑满的并发。
    """
    qs.get_stoken()
    threads = parse_threads(getattr(args, "threads", DEFAULT_THREADS))
    parallel_arg = parse_setting(getattr(args, "parallel_files", 0), 0, 0)
    chunk_mb = parse_setting(getattr(args, "chunk_mb", 0), 0, 0, 64)
    retry = parse_setting(getattr(args, "retry", MAX_RETRY + 2), MAX_RETRY + 2, 1, 50)
    slow_kick = not getattr(args, "no_slow_kick", False)
    out_root = os.path.abspath(args.output)
    done_map: Dict[str, str] = {}
    map_lock = threading.Lock()
    counter = {"ok": 0, "fail": 0, "bytes": 0}
    total = {"bytes": 0, "files": 0}      # 流式时随发现增长
    t0 = time.monotonic()
    last_print = [0.0]

    kws = [k.strip().lower() for k in (args.filter or "").split(",") if k.strip()]

    def match(e):
        if e["is_dir"]:
            return False
        if kws and not any(k in e["path"].lower() for k in kws):
            return False
        if args.fid and e["fid"] not in args.fid:
            return False
        return True

    def progress():
        now = time.monotonic()
        if now - last_print[0] >= 0.5:
            last_print[0] = now
            got = counter["bytes"]
            spd = got / max(now - t0, 0.001)
            pct = got * 100 // total["bytes"] if total["bytes"] else 100
            print(f"\r    {pct}% {human_size(got)}/{human_size(total['bytes'])}"
                  f" {human_size(spd)}/s   ", end="", flush=True)

    def one(e, per_file_threads):
        rel = e["path"]
        dest = os.path.join(out_root, *[safe_name(x) for x in rel.split("/")])
        if os.path.exists(dest) and os.path.getsize(dest) == e["size"]:
            with map_lock:
                done_map[e["fid"]] = dest
                counter["bytes"] += e["size"]
            return True
        with map_lock:
            snapshot = dict(done_map)
        dup = _find_dup(snapshot, e, dest)
        if dup:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copyfile(dup, dest)
            with map_lock:
                done_map[e["fid"]] = dest
                counter["bytes"] += e["size"]
            return True
        # 每线程独立会话并行取直链（不再串行排队）
        url = qs.clone().get_direct_url(e["fid"], e["tok"])
        if not url:
            print(f"\n    [FAIL] 无法获取直链 {rel}")
            return False
        last = [0]

        def cb(got):
            d = got - last[0]
            if d > 0:
                last[0] = got
                with map_lock:
                    counter["bytes"] += d
                progress()

        ok = qs.download(url, dest, e["size"], resume=not args.no_resume,
                         threads=per_file_threads, on_progress=cb,
                         fid=e["fid"], tok=e["tok"],
                         chunk_size=chunk_mb * 1024 * 1024,
                         max_retry=retry, slow_kick=slow_kick)
        if ok:
            with map_lock:
                done_map[e["fid"]] = dest
            print(f"\n    [OK] {rel} ({human_size(e['size'])})")
        else:
            print(f"\n    [FAIL] 下载未完成 {rel}")
        return ok

    def summary():
        dt = time.monotonic() - t0
        print(f"\n结果：成功 {counter['ok']}，失败 {counter['fail']}，"
              f"用时 {dt:.1f}s，平均 {human_size(total['bytes'] / max(dt, 0.001))}/s，"
              f"输出目录 {out_root}")

    def run_batch(files):
        """旧行为：解析完整棵树后按大小调度（--no-stream / -dry / 直达）。"""
        total["bytes"] = sum(e["size"] for e in files)
        total["files"] = len(files)
        print(f"\n选中 {len(files)} 个文件，共 {human_size(total['bytes'])}")
        for e in files:
            print(f"  - {e['path']}  ({human_size(e['size'])})")
        if args.dry:
            print("\n[dry-run] 未实际下载。")
            return
        files.sort(key=lambda e: -e["size"])      # 大文件先下，尾部不拖
        parallel_files, per_file = schedule(
            threads, [e["size"] for e in files], parallel_arg)
        print(f"连接预算 {threads}：同时下载 {parallel_files} 个文件，"
              f"每文件 {per_file} 连接")
        with ThreadPoolExecutor(max_workers=parallel_files) as pool:
            for ok in pool.map(lambda e: one(e, per_file), files):
                counter["ok" if ok else "fail"] += 1
        summary()

    def run_stream():
        """边解析边下载：生产者解析目录树，消费者从优先队列取文件开下。"""
        pq: "queue.PriorityQueue" = queue.PriorityQueue()
        seq = itertools.count()
        discovered: List[dict] = []
        disc_lock = threading.Lock()
        producer_done = threading.Event()
        producer_err: List[Exception] = []

        def on_entry(e):
            if not match(e):
                return
            with disc_lock:
                discovered.append(e)
                total["bytes"] += e["size"]
                total["files"] += 1
            pq.put((-e["size"], next(seq), e))    # 大文件优先

        def produce():
            try:
                if args.base:
                    qs.walk(args.root_fid, args.root_token,
                            args.base.rstrip("/"), on_entry=on_entry)
                else:
                    qs.tree(use_cache=not args.no_cache, on_entry=on_entry)
            except Exception as ex:               # noqa: BLE001
                producer_err.append(ex)
            finally:
                producer_done.set()

        print("\n边解析边下载：文件一发现就开下（--no-stream 可关）")
        producer = threading.Thread(target=produce, daemon=True)
        producer.start()
        # 首批收集窗：等第一个文件后最多再等 0.4s/128 个文件，
        # 据此定初始并发；解析已完成时与旧调度完全一致
        while not producer_done.is_set() and total["files"] == 0:
            time.sleep(0.02)
        grace_end = time.monotonic() + 0.4
        while not producer_done.is_set() and total["files"] < 128 \
                and time.monotonic() < grace_end:
            time.sleep(0.02)
        with disc_lock:
            sizes_seen = [e["size"] for e in discovered]
        parallel_files, _ = schedule(threads, sizes_seen or [0], parallel_arg)
        # 后续加线程封顶：用户指定照办；全小文件多开吃延迟；否则封顶 32
        if parallel_arg:
            cap = parallel_arg
        elif sizes_seen and max(sizes_seen) < 2 * 1024 * 1024:
            cap = min(128, threads)
        else:
            cap = 32
        cap = max(cap, parallel_files)
        print(f"连接预算 {threads}：先同时下载 {parallel_files} 个文件"
              f"（已发现 {total['files']} 个，解析继续中）"
              if not producer_done.is_set() else
              f"连接预算 {threads}：同时下载 {parallel_files} 个文件，"
              f"共 {total['files']} 个文件 {human_size(total['bytes'])}")

        workers: List[threading.Thread] = []
        workers_lock = threading.Lock()
        active = [0]

        def consumer():
            while True:
                try:
                    _neg, _seq, e = pq.get(timeout=0.2)
                except queue.Empty:
                    if producer_done.is_set() and pq.empty():
                        return
                    continue
                with workers_lock:
                    active[0] += 1
                    wnow = len(workers)
                # 总连接预算按当前同时下载文件数均分（动态预算）
                per_file = max(1, threads // max(1, wnow))
                try:
                    ok = one(e, per_file)
                except Exception:                 # noqa: BLE001
                    ok = False
                with workers_lock:
                    active[0] -= 1
                with map_lock:
                    counter["ok" if ok else "fail"] += 1

        def spawn_consumers(n):
            with workers_lock:
                for _ in range(n):
                    t = threading.Thread(target=consumer, daemon=True)
                    t.start()
                    workers.append(t)

        spawn_consumers(parallel_files)
        while not producer_done.is_set() or not pq.empty() or active[0]:
            if pq.qsize() > len(workers) and len(workers) < cap:
                spawn_consumers(min(cap - len(workers),
                                    max(1, len(workers))))
            time.sleep(0.1)
        producer.join()
        for t in workers:
            t.join()
        if producer_err:
            if total["files"] == 0:
                raise producer_err[0]
            print(f"\n    [FAIL] 目录解析中途出错：{producer_err[0]}")
            counter["fail"] += 1
        summary()

    if args.fid and args.fid_token:
        # 已知 fid+token 直达，跳过全树解析（大分享省几十秒）
        run_batch([{"path": args.name or args.fid[0],
                    "name": args.name or args.fid[0],
                    "fid": args.fid[0], "tok": args.fid_token,
                    "size": args.size, "is_dir": False}])
    elif args.dry or getattr(args, "no_stream", False):
        if args.base:
            entries = qs.walk(args.root_fid, args.root_token,
                              args.base.rstrip("/"))
        else:
            entries = qs.tree(use_cache=not args.no_cache)
        run_batch([e for e in entries if match(e)])
    else:
        run_stream()


def _find_dup(done_map: Dict[str, str], entry: dict, dest: str) -> Optional[str]:
    """在已下载文件中找同名同大小的副本。"""
    for path in done_map.values():
        if (os.path.basename(path) == os.path.basename(dest)
                and os.path.getsize(path) == entry["size"]):
            return path
    return None


# ---------------------------------------------------------------- CLI

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="夸克网盘免登录直链下载器（无需 Cookie / 会员）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n"
               "  python quark_dl.py 'https://pan.quark.cn/s/xxxxxx' -a\n"
               "  python quark_dl.py 'https://pan.quark.cn/s/xxxxxx' -f 'SK' -o ./out\n")
    p.add_argument("url", help="分享链接或纯分享 ID")
    p.add_argument("-a", "--all", action="store_true", help="下载全部文件")
    p.add_argument("-l", "--list", action="store_true", help="仅列出文件树")
    p.add_argument("-f", "--filter", help="按文件名关键词下载，多个用逗号分隔")
    p.add_argument("--fid", action="append", default=[], help="按文件 fid 下载，可重复")
    p.add_argument("--fid-token", default="", help="与 --fid 配合直达下载，跳过全树解析")
    p.add_argument("--size", type=int, default=0, help="直达下载时文件大小（字节）")
    p.add_argument("--name", default="", help="直达下载时保存文件名")
    p.add_argument("--no-cache", action="store_true", help="不用目录树缓存，强制重新解析")
    p.add_argument("--no-stream", action="store_true",
                   help="关闭边解析边下载，先解析完整棵树再下")
    p.add_argument("--no-slow-kick", action="store_true",
                   help="关闭慢连接自动换（掉速补连接不受影响）")
    p.add_argument("-o", "--output", default="./downloads", help="输出目录（默认 ./downloads）")
    p.add_argument("--root-fid", default="0", help="起始目录 fid（默认 0 根目录）")
    p.add_argument("--root-token", default="", help="起始目录 share_fid_token")
    p.add_argument("--base", default="", help="输出路径前缀（相对输出目录）")
    p.add_argument("-dry", "--dry", action="store_true", help="试运行，不实际下载")
    p.add_argument("--no-resume", action="store_true", help="禁用断点续传")
    p.add_argument("-t", "--threads", default=str(DEFAULT_THREADS),
                   help="下载连接数（总预算），任意正整数不设上限，"
                        f"默认 {DEFAULT_THREADS}；如 -t 2048 / -t 8192")
    p.add_argument("--parallel-files", default="0",
                   help="同时下载文件数，0=自动（默认）")
    p.add_argument("--chunk-mb", default="0",
                   help="分块大小 MiB，0=自动（默认），如 --chunk-mb 4")
    p.add_argument("--retry", default=str(MAX_RETRY + 2),
                   help=f"单块重试次数，默认 {MAX_RETRY + 2}")
    p.add_argument("-q", "--quiet", action="store_true", help="静默模式")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    qs = QuarkShare(args.url, verbose=not args.quiet)
    try:
        if args.list or not (args.all or args.filter or args.fid):
            cmd_list(qs)
        else:
            cmd_download(qs, args)
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
