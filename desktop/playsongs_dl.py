#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PLAYSONGS · 夸克网盘免费高速下载器（桌面版）
https://github.com/playsongs114/quark-free-high-speed-download

布局（760 x 644）：
  PLAYSONGS 标题（I Am Music 自定义字体）
  圆角输入框 + 右侧按钮（预览 / 下载 / 取消 三态）
  整体进度条 + 当前文件 + 速度 / 剩余时间
  保存路径行 + 更改下载路径
  任务框：勾选框 + 相对路径 + 大小 + 状态 + 行内进度线（滚轮滚动）
  右下角 WeChat + 「点个星星吧!」→ 项目仓库
"""

import os
import re
import sys
import json
import time
import math
import ctypes
import threading

import tkinter as tk
from tkinter import font as tkfont

# 拖拽支持（可选）：装不上/不可用时静默降级，GUI 照常启动，
# 粘贴与剪贴板识别不受影响。打包时 build.bat 会带上它。
# 延迟导入：只在真正开 GUI 时加载，--self-test/--version 不碰它
# （冻结 exe 里拖拽库导入曾挂住启动，延迟导入可隔离）。
DND_FILES = DND_TEXT = TkinterDnD = None


def _load_dnd():
    global DND_FILES, DND_TEXT, TkinterDnD
    if TkinterDnD is not None:
        return
    try:
        from tkinterdnd2 import DND_FILES as _f, DND_TEXT as _t, TkinterDnD as _k
        DND_FILES, DND_TEXT, TkinterDnD = _f, _t, _k
    except Exception:
        DND_FILES = DND_TEXT = TkinterDnD = None

# ---------------------------------------------------------------- 模块搜索路径
# 本仓库里，核心下载器位于 scripts/quark_dl.py；单独发布时可与本文件同目录。
_HERE = os.path.dirname(os.path.abspath(__file__))
for _cand in (os.path.join(_HERE, "..", "scripts"), _HERE):
    _abs = os.path.abspath(_cand)
    if os.path.exists(os.path.join(_abs, "quark_dl.py")):
        if _abs not in sys.path:
            sys.path.insert(0, _abs)
        break

try:
    from download_engine import (
        DEFAULT_THREADS, THREAD_PRESETS, download_file, parse_setting,
        parse_threads, schedule, split_budget,
    )
except Exception:                                    # 单文件发布兜底
    DEFAULT_THREADS = 128
    THREAD_PRESETS = (1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024,
                      2048, 4096, 8192)
    download_file = None

    def parse_threads(value, default=DEFAULT_THREADS):
        try:
            n = int(str(value).strip().replace(",", ""))
        except (TypeError, ValueError):
            n = 0
        return n if n > 0 else default

    def parse_setting(value, default, lo=0, hi=None):
        try:
            n = int(str(value).strip().replace(",", ""))
        except (TypeError, ValueError):
            return default
        return min(hi, max(lo, n)) if hi is not None else max(lo, n)

    def split_budget(total, files):
        total = parse_threads(total)
        parallel = max(1, min(max(1, files), total))
        return parallel, max(1, total // parallel)

    def schedule(total, sizes, parallel_files=0):
        return split_budget(total, len(sizes))


# ---------------------------------------------------------------- 路径与常量

def _base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _res_path(name: str) -> str:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        p = os.path.join(base, name)
        if os.path.exists(p):
            return p
    return os.path.join(_base_dir(), name)


BASE_DIR = _base_dir()


def _downloads_dir() -> str:
    home = os.path.expanduser("~")
    for cand in (os.path.join(home, "Downloads"), home):
        if os.path.isdir(cand):
            return os.path.join(cand, "PLAYSONGS")
    return os.path.join(BASE_DIR, "downloads")


OUT_DIR = _downloads_dir()


def _cfg_path() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PLAYSONGS", "config.json")


def load_cfg() -> dict:
    try:
        with open(_cfg_path(), "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_cfg(d: dict):
    try:
        p = _cfg_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass


FONT_FILE = _res_path("IAmMusic.ttf")
FONT_FAMILY = "I Am Music"

# 配色
C_BG       = "#0A0A0A"
C_FIELD    = "#181818"
C_FIELD_HI = "#232323"
C_TRACK    = "#191919"
C_WHITE    = "#FFFFFF"
C_TEXT     = "#E8E8E8"
C_DIM      = "#6E6E6E"
C_STAR     = "#9E9E9E"
C_WX       = "#8C8C8C"
C_ERR      = "#FF5C5C"
C_OK       = "#5CE08A"
C_PANEL    = "#0E0E0E"
C_EDGE     = "#1D1D1D"

PLACEHOLDER = "粘贴夸克分享链接"
REPO_URL = "https://github.com/playsongs114/quark-free-high-speed-download"

# 下载连接数（总预算）：用户可自己调，任意正整数，不设人为上限。
# 单文件时全部用于多连接分片；多文件时按 split_budget 分给各文件。
WECHAT = "ReLyfe1136"

# ---------------------------------------------------------------- 高 DPI

SCALE = 1.0
if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    try:
        SCALE = ctypes.windll.user32.GetDpiForSystem() / 96.0
    except Exception:
        SCALE = 1.0
    if not (1.0 <= SCALE <= 4.0):
        SCALE = 1.0


def P(v) -> int:
    return int(round(v * SCALE))


# ---------------------------------------------------------------- 字体注册

def register_font(path: str) -> bool:
    if sys.platform != "win32" or not os.path.exists(path):
        return False
    try:
        gdi = ctypes.WinDLL("gdi32")
        gdi.AddFontResourceExW.restype = ctypes.c_int
        return gdi.AddFontResourceExW(ctypes.c_wchar_p(path), 0x10, 0) > 0
    except Exception:
        return False


# ---------------------------------------------------------------- 下载核心

_LINK_RE = re.compile(
    r"(?:https?://)?pan\.quark\.cn/s/([A-Za-z0-9]+)(?:\?[^\s#]*)?", re.I)
_PWD_RE = re.compile(r"(?:提取码|密码|pwd)\s*[:：]?\s*([A-Za-z0-9]{4,8})", re.I)


def extract_quark_link(text):
    """从任意文本里提取第一个夸克分享链接（含提取码），没有返回 None。

    支持纯链接、带中文说明、链接+提取码分开写、多个链接取第一个；
    返回规范化 https://pan.quark.cn/s/<id>[?pwd=<提取码>]。
    """
    if not text:
        return None
    text = str(text)
    m = _LINK_RE.search(text)
    if not m:
        return None
    url = f"https://pan.quark.cn/s/{m.group(1)}"
    pm = re.search(r"[?&]pwd=([A-Za-z0-9]+)", m.group(0)) or _PWD_RE.search(text)
    return url + (f"?pwd={pm.group(1)}" if pm else "")


def safe_name(name: str) -> str:
    for ch in '<>:"/\\|?*':
        name = name.replace(ch, "_")
    name = name.replace("\r", "").replace("\n", "").strip().strip(".")
    return name or "unnamed"


def human_size(n: float) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024.0
    return f"{n:.1f}PB"


def fmt_eta(sec: float) -> str:
    if not sec or sec <= 0 or sec > 86400 * 3 or math.isinf(sec):
        return "--"
    sec = int(sec)
    if sec < 60:
        return f"{sec}秒"
    if sec < 3600:
        return f"{sec // 60}分{sec % 60:02d}秒"
    return f"{sec // 3600}时{(sec % 3600) // 60:02d}分"


def stream_download(url: str, dest: str, expect_size: int,
                    on_progress=None, should_stop=None,
                    max_retry: int = 6, timeout=(15, 60),
                    threads: int = DEFAULT_THREADS, chunk_size: int = 0,
                    refresh_url=None) -> bool:
    """多连接分片下载（download_engine）：动态分块、尾部窃取、并发爬坡、
    断点续传、直链过期自动刷新；不支持 Range 时自动回退单流。"""
    if download_file is None:
        return False
    return download_file(
        url, dest, expect_size=expect_size, threads=threads,
        on_progress=on_progress, should_stop=should_stop,
        max_retry=max_retry, timeout=timeout, chunk_size=chunk_size,
        refresh_url=refresh_url)


# ---------------------------------------------------------------- 目录聚合

def build_tree(entries):
    """把 walk() 的扁平列表建成目录树。

    根层只显示分享根目录下的条目：目录合成一行（带文件数与总大小），
    散落在根目录的文件各占一行。目录行可以点箭头进去，里面的子目录继续可进。
    每个目录节点都带 files —— 它下面全部后代文件，用于整体勾选与下载。
    """
    nodes = {}
    for e in entries:
        path = e["path"]
        nodes[path] = {
            "kind": "dir" if e["is_dir"] else "file",
            "name": e["name"],
            "path": path,
            "size": int(e["size"] or 0),
            "entry": e,
            "children": [],
            "files": [] if e["is_dir"] else [e],
            "count": 0,
            "expanded": False,
        }

    roots = []
    for e in entries:
        node = nodes[e["path"]]
        parent = e["path"].rsplit("/", 1)[0] if "/" in e["path"] else ""
        box = nodes.get(parent)
        if box is not None and box["kind"] == "dir":
            box["children"].append(node)
        else:
            roots.append(node)

    def fold(ns):
        """目录在前、原顺序不乱；从底往上累加文件数与总大小。"""
        ns.sort(key=lambda n: 0 if n["kind"] == "dir" else 1)
        for n in ns:
            if n["kind"] != "dir":
                n["count"] = 1
                continue
            fold(n["children"])
            files = []
            total = 0
            for ch in n["children"]:
                files.extend(ch["files"])
                total += ch["size"]
            n["files"] = files
            n["count"] = len(files)
            n["size"] = total

    fold(roots)
    return roots


def all_nodes(roots):
    """先序遍历整棵树，拿到全部节点（含折叠起来的）。"""
    stack, out = list(reversed(roots)), []
    while stack:
        n = stack.pop()
        out.append(n)
        stack.extend(reversed(n["children"]))
    return out


# ---------------------------------------------------------------- 进度统计

class Tracker:
    """并发安全的进度统计：一个节点（目录或单文件）占一行，多文件写入累加到所属行。"""

    WINDOW = 4.0

    def __init__(self):
        self.total = 0
        self.count = 0
        self.ok = 0
        self.fail = 0
        self.active = 0
        self.progress = {}        # row -> [done, size, name]
        self.running = {}         # row -> name（当前在下的）
        self.row_samples = {}     # row -> [(t, pos)] 每行自己的速度窗口
        self._lock = threading.RLock()
        self._samples = []
        self._last_speed = 0.0

    def reset(self, total_items):
        with self._lock:
            self.total = 0
            self.count = total_items
            self.ok = self.fail = 0
            self.active = 0
            self.progress.clear()
            self.running.clear()
            self.row_samples.clear()
            self._samples.clear()
            self._last_speed = 0.0

    def set_total(self, total_bytes):
        with self._lock:
            self.total = max(int(total_bytes or 0), 1)

    def begin_node(self, row, name, size):
        with self._lock:
            self.progress[row] = [0, int(size or 0), name]
            self.running[row] = name
            self.row_samples[row] = []
            self.active = len(self.running)

    def add_bytes(self, row, n):
        """某行又下到了 n 个字节（可能来自它下面并发的多个文件）。"""
        n = int(n)
        if n <= 0:
            return
        with self._lock:
            rec = self.progress.get(row)
            if rec:
                cap = rec[1] if rec[1] > 0 else rec[0] + n
                rec[0] = min(rec[0] + n, cap)
            pos = self._done_locked()
            now = time.time()
            self._samples.append((now, pos))
            while len(self._samples) > 2 and now - self._samples[0][0] > self.WINDOW:
                self._samples.pop(0)
            if len(self._samples) >= 2:
                t0, b0 = self._samples[0]
                dt = now - t0
                if dt > 0.3:
                    self._last_speed = max((pos - b0) / dt, 0.0)
            # 每行自己的速度
            s = self.row_samples.setdefault(row, [])
            s.append((now, rec[0] if rec else 0))
            while len(s) > 2 and now - s[0][0] > self.WINDOW:
                s.pop(0)

    def finish_node(self, row, success):
        with self._lock:
            self.running.pop(row, None)
            self.active = len(self.running)
            self.row_samples.pop(row, None)
            if success:
                self.ok += 1
            else:
                self.fail += 1

    def row_speed(self, row):
        """这一行最近 4 秒的平均速度。"""
        with self._lock:
            s = self.row_samples.get(row) or []
            if len(s) < 2:
                return 0.0
            t0, b0 = s[0]
            t1, b1 = s[-1]
            dt = t1 - t0
            if dt < 0.3:
                return 0.0
            return max((b1 - b0) / dt, 0.0)

    def _done_locked(self):
        n = 0
        for done, size, _name in self.progress.values():
            n += done if not size else min(done, size)
        return n

    def names(self, limit=2):
        with self._lock:
            vs = list(self.running.values())
        return vs[:limit], len(vs)

    @property
    def done_bytes(self):
        with self._lock:
            return self._done_locked()

    @property
    def frac(self):
        with self._lock:
            if not self.total:
                return 0.0
            return min(self._done_locked() / self.total, 1.0)

    @property
    def speed(self):
        with self._lock:
            return self._last_speed

    @property
    def eta(self):
        with self._lock:
            if self._last_speed <= 1024:
                return 0
            return max(self.total - self._done_locked(), 0) / self._last_speed


# ---------------------------------------------------------------- 主界面

class App:
    W, H = 760, 724

    # 任务框几何。列表跑在独立子画布里，超出边界自动裁掉，滚动才能真按像素平滑
    BOX_TOP, BOX_BOT = 386, 710
    LIST_X, LIST_TOP = 52, 424
    LIST_W, LIST_H = 652, 256        # 8 行 × 32
    ROW_H = 32
    VISIBLE = 8
    SB_X, SB_W = 703, 6              # 右侧滚动条
    SB_MIN = 22                      # 滑块最小高度

    def __init__(self, root: tk.Tk):
        self.root = root
        self.busy = False
        self.stop_flag = False
        self._drag = (0, 0)
        self._cur = ""
        self.last_out = None
        self.tk_prog = Tracker()

        # 状态机：idle(待预览) → ready(已预览可勾选) → busy(下载中)
        self.phase = "idle"
        self.files = []          # 原始文件元数据（fid / tok / path / size）
        self.selected = set()    # 勾选的文件 path（只存文件，目录状态由它推算）
        self.tree = []           # 预览出来的目录树根节点
        self.expanded = set()    # 已展开的目录 path
        self.node_state = {}     # path -> [status, prog]，折叠重排后状态不丢
        self.qs = None           # 已认证的 QuarkShare 实例
        self.last_url = ""
        self.share_title = ""

        cfg = load_cfg()
        self.out_dir = cfg.get("out_dir") or OUT_DIR
        self.threads = parse_threads(cfg.get("threads", DEFAULT_THREADS))
        # 下载设置（UI 可自定义、持久化、下一次下载立即生效；0=自动）
        self.parallel_files = parse_setting(cfg.get("parallel_files", 0), 0, 0)
        self.chunk_mb = parse_setting(cfg.get("chunk_mb", 0), 0, 0, 64)
        self.retry = parse_setting(cfg.get("retry", 6), 6, 1, 50)
        self.notify = bool(cfg.get("notify", True))   # 完成提醒（声音+弹窗）
        # 渐进解析：preview_id 防旧解析覆盖新界面；解析中可先勾选下载
        self._preview_id = 0
        self._parsing = False
        self._downloading = False
        self._pending_entries = None
        self._last_clip = None          # 上次见过的剪贴板内容，防重复刷屏
        self._user_edited = False       # 用户手改过链接框时不自动覆盖
        self.dnd_enabled = False

        self.tasks = []
        self.task_off = 0
        self.task_rows = {}
        # 平滑滚动：spx 是物理像素偏移，动画每帧向 spx_target 收拢
        self.spx = 0.0
        self.spx_target = 0.0
        self._anim = None
        self._sb_drag = None
        self._drawn = (0, -1)          # 当前已画出的行区间 [first, last)
        # 进度刷新节流：回调只记账，UI 统一由 _pump 以 20fps 刷新
        self._dirty = set()
        self._dirty_lock = threading.Lock()
        self._pump_scheduled = False

        root.title("PLAYSONGS")
        root.configure(bg=C_BG)
        root.resizable(False, False)
        root.overrideredirect(True)

        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = P(self.W), P(self.H)
        root.geometry(f"{w}x{h}+{(sw - w) // 2}+{max((sh - h) // 3, 30)}")

        root.update_idletasks()
        self._win_style()

        self.canvas = tk.Canvas(root, width=w, height=h, bg=C_BG,
                                highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)

        self._build()
        self._bind()

    # ---------- 窗口样式 ----------
    def _win_style(self):
        if sys.platform != "win32":
            return
        try:
            u32 = ctypes.windll.user32
            hwnd = u32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            self.hwnd = hwnd
            GWL_EXSTYLE, WS_EX_APPWINDOW = -20, 0x00040000
            st = u32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            u32.SetWindowLongW(hwnd, GWL_EXSTYLE, st | WS_EX_APPWINDOW)

            dwm = ctypes.WinDLL("dwmapi")
            v = ctypes.c_int(2)
            dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(v), ctypes.sizeof(v))
            dark = ctypes.c_int(0x000A0A0A)
            dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(dark), ctypes.sizeof(dark))
            dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(dark), ctypes.sizeof(dark))
        except Exception:
            pass

    # ---------- 圆角矩形 ----------
    @staticmethod
    def _rr_pts(x1, y1, x2, y2, r, steps=10):
        pts = []

        def arc(cx, cy, a0, a1):
            for i in range(steps + 1):
                a = a0 + (a1 - a0) * i / steps
                pts.append(cx + r * math.cos(a))
                pts.append(cy + r * math.sin(a))

        arc(x2 - r, y1 + r, -math.pi / 2, 0.0)
        arc(x2 - r, y2 - r, 0.0, math.pi / 2)
        arc(x1 + r, y2 - r, math.pi / 2, math.pi)
        arc(x1 + r, y1 + r, math.pi, 1.5 * math.pi)
        return pts

    def rrect(self, x1, y1, x2, y2, r, **kw):
        return self._rr_on(self.canvas, x1, y1, x2, y2, r, **kw)

    def _rr_on(self, cv, x1, y1, x2, y2, r, **kw):
        return cv.create_polygon(self._rr_pts(P(x1), P(y1), P(x2), P(y2), P(r)), **kw)

    # ---------- 构建 ----------
    def _build(self):
        c = self.canvas
        self.f_11 = tkfont.Font(family="Microsoft YaHei UI", size=-P(12))
        self.f_10 = tkfont.Font(family="Microsoft YaHei UI", size=-P(11))
        self.f_13 = tkfont.Font(family="Microsoft YaHei UI", size=-P(14))

        # 标题
        c.create_text(P(380), P(80), text="PLAYSONGS", fill=C_WHITE,
                      font=(FONT_FAMILY, -P(44)), anchor="center")

        # 输入框
        self.field = self.rrect(40, 142, 572, 206, 18, fill=C_FIELD, outline="")
        self.entry = tk.Entry(
            c, bd=0, highlightthickness=0, relief="flat",
            bg=C_FIELD, fg=C_DIM, insertbackground=C_WHITE,
            font=("Microsoft YaHei UI", -P(14)))
        c.create_window(P(58), P(174), window=self.entry,
                        width=P(496), height=P(30), anchor="w")
        self.ph_on = True
        self.entry.insert(0, PLACEHOLDER)

        # 下载按钮
        self.btn = self.rrect(588, 142, 720, 206, 18, fill=C_WHITE, outline="")
        self.btn_txt = c.create_text(P(654), P(174), text="预览", fill="#0A0A0A",
                                     font=("Microsoft YaHei UI", -P(14), "bold"))

        # 整体进度条
        self.rrect(40, 228, 720, 232, 2, fill=C_TRACK, outline="")
        self.bar = c.create_rectangle(P(40), P(228), P(40), P(232),
                                      fill=C_WHITE, outline="")

        # 当前文件行
        self.file_id = c.create_text(P(40), P(252), text="", fill=C_TEXT,
                                     font=self.f_11, anchor="w")
        # 统计行
        self.stat_id = c.create_text(P(40), P(272), text="就绪", fill=C_DIM,
                                     font=self.f_10, anchor="w", tags=("stat",))

        # 下载路径行
        c.create_text(P(40), P(292), text="保存到", fill="#454545",
                      font=self.f_10, anchor="w")
        self.path_id = c.create_text(P(88), P(292), text="", fill="#7C7C7C",
                                     font=self.f_10, anchor="w")
        self.chg_id = c.create_text(P(720), P(292), text="更改下载路径", fill="#5C5C5C",
                                    font=self.f_10, anchor="e", tags=("chg",))

        # 线程数行：滑杆选档位 + 数字框填任意值（不设上限），设置持久化
        c.create_text(P(40), P(322), text="下载线程", fill="#454545",
                      font=self.f_10, anchor="w")
        self.thread_scale = tk.Scale(
            c, from_=0, to=len(THREAD_PRESETS) - 1, resolution=1,
            orient="horizontal", showvalue=False, length=P(330),
            bg=C_BG, fg=C_DIM, troughcolor=C_TRACK, activebackground=C_WHITE,
            highlightthickness=0, bd=0, sliderlength=P(18),
            command=self._on_thread_scale)
        c.create_window(P(104), P(322), window=self.thread_scale, anchor="w")
        self.thread_entry = tk.Entry(
            c, bd=0, highlightthickness=0, relief="flat", justify="center",
            bg=C_FIELD, fg=C_TEXT, insertbackground=C_WHITE,
            font=("Microsoft YaHei UI", -P(12)))
        c.create_window(P(462), P(322), window=self.thread_entry,
                        width=P(92), height=P(26), anchor="w")
        c.create_text(P(566), P(322), text="连接 · 可填任意值，上限不限",
                      fill="#454545", font=self.f_10, anchor="w")
        self.thread_entry.bind("<Return>", lambda ev: self._on_thread_entry())
        self.thread_entry.bind("<FocusOut>", lambda ev: self._on_thread_entry())
        self._sync_thread_widgets()

        # 下载设置行：同时文件数 / 分块大小 / 重试次数（0=自动，持久化）
        self.setting_entries = {}
        x = 40
        for key, label, hint in (("parallel_files", "同时文件", "0=自动"),
                                 ("chunk_mb", "分块MB", "0=自动"),
                                 ("retry", "重试", "次")):
            c.create_text(P(x), P(354), text=label, fill="#454545",
                          font=self.f_10, anchor="w")
            entry = tk.Entry(
                c, bd=0, highlightthickness=0, relief="flat", justify="center",
                bg=C_FIELD, fg=C_TEXT, insertbackground=C_WHITE,
                font=("Microsoft YaHei UI", -P(12)))
            c.create_window(P(x + 62), P(354), window=entry,
                            width=P(52), height=P(26), anchor="w")
            entry.insert(0, str(getattr(self, key)))
            entry.bind("<Return>", lambda ev, k=key: self._on_setting_entry(k))
            entry.bind("<FocusOut>", lambda ev, k=key: self._on_setting_entry(k))
            self.setting_entries[key] = entry
            c.create_text(P(x + 120), P(354), text=hint, fill="#3F3F3F",
                          font=self.f_10, anchor="w")
            x += 185
        # 完成提醒开关（声音+弹窗，持久化，默认开）
        self.notify_id = c.create_text(P(720), P(354), text="", fill=C_TEXT,
                                       font=self.f_10, anchor="e",
                                       tags=("notify",))
        self._render_notify()

        # 任务框
        self.rrect(40, self.BOX_TOP, 720, self.BOX_BOT, 20,
                   fill=C_PANEL, outline=C_EDGE, width=max(P(1), 1))
        c.create_text(P(62), P(406), text="文件", fill="#7A7A7A",
                      font=self.f_10, anchor="w")
        self.selall_id = c.create_text(P(614), P(406), text="全选", fill="#5C5C5C",
                                       font=self.f_10, anchor="w", tags=("selall",))
        self.task_count_id = c.create_text(P(698), P(406), text="0/0", fill="#3F3F3F",
                                           font=self.f_10, anchor="e")
        c.create_line(P(58), P(420), P(698), P(420), fill="#161616")

        # 列表子画布：自带裁剪，滚动是整块平移，不是每行重画
        self.list_cv = tk.Canvas(
            c, width=P(self.LIST_W), height=P(self.LIST_H),
            bg=C_PANEL, highlightthickness=0, bd=0, takefocus=0)
        c.create_window(P(self.LIST_X), P(self.LIST_TOP),
                        width=P(self.LIST_W), height=P(self.LIST_H),
                        window=self.list_cv, anchor="nw")

        self.empty_id = c.create_text(
            P(380), P(562), text="粘贴分享链接后点击「预览」", fill="#333333",
            font=self.f_10, anchor="center")

        # 最小化
        self.min_txt = c.create_text(P(688), P(28), text="\u2014", fill="#545454",
                                     font=("Segoe UI", -P(14)), anchor="center",
                                     tags=("min",))
        # 关闭
        self.close_txt = c.create_text(P(726), P(28), text="✕", fill="#545454",
                                       font=("Segoe UI", -P(14)), anchor="center",
                                       tags=("close",))
        # WeChat（星星上方）
        self.wx_id = c.create_text(P(720), P(250), text=f"WeChat:{WECHAT}",
                                   fill=C_WX, font=self.f_10, anchor="e",
                                   tags=("wx",))
        # 点个星星吧
        self.star_id = c.create_text(P(720), P(272), text="点个星星吧!", fill=C_STAR,
                                     font=self.f_10, anchor="e", tags=("star",))

        self._render_path()

    # ---------- 事件 ----------
    def _bind(self):
        c, r, e = self.canvas, self.root, self.entry

        c.bind("<ButtonPress-1>", lambda ev: self._drag_start(ev))
        c.bind("<B1-Motion>", lambda ev: self._drag_move(ev))
        c.bind("<ButtonRelease-1>", lambda ev: self._drag_end(ev))
        c.bind("<MouseWheel>", lambda ev: self._on_wheel(ev))

        lc = self.list_cv
        lc.bind("<ButtonPress-1>", lambda ev: self._list_click(ev))
        lc.bind("<Motion>", lambda ev: self._list_motion(ev))
        lc.bind("<MouseWheel>", lambda ev: self._on_wheel(ev, True))
        lc.bind("<Button-4>", lambda ev: self._on_wheel(ev, True))
        lc.bind("<Button-5>", lambda ev: self._on_wheel(ev, True))

        c.tag_bind("min", "<ButtonPress-1>", lambda ev: self._minimize())
        c.tag_bind("min", "<Enter>", lambda ev: c.itemconfig(self.min_txt, fill=C_WHITE))
        c.tag_bind("min", "<Leave>", lambda ev: c.itemconfig(self.min_txt, fill="#545454"))

        c.tag_bind("close", "<ButtonPress-1>", lambda ev: r.destroy())
        c.tag_bind("close", "<Enter>", lambda ev: c.itemconfig(self.close_txt, fill=C_WHITE))
        c.tag_bind("close", "<Leave>", lambda ev: c.itemconfig(self.close_txt, fill="#545454"))

        c.tag_bind("wx", "<ButtonPress-1>", lambda ev: self._copy_wx())
        c.tag_bind("wx", "<Enter>", lambda ev: (c.itemconfig(self.wx_id, fill=C_WHITE),
                                                c.configure(cursor="hand2")))
        c.tag_bind("wx", "<Leave>", lambda ev: (c.itemconfig(self.wx_id, fill=C_WX),
                                                c.configure(cursor="")))

        c.tag_bind("star", "<ButtonPress-1>", lambda ev: self._open_repo())
        c.tag_bind("star", "<Enter>", lambda ev: (c.itemconfig(self.star_id, fill=C_WHITE),
                                                  c.configure(cursor="hand2")))
        c.tag_bind("star", "<Leave>", lambda ev: (c.itemconfig(self.star_id, fill=C_STAR),
                                                  c.configure(cursor="")))

        for item in (self.btn, self.btn_txt):
            c.tag_bind(item, "<ButtonPress-1>", lambda ev: self._on_btn())
            c.tag_bind(item, "<Enter>", lambda ev: self._btn_hover(True))
            c.tag_bind(item, "<Leave>", lambda ev: self._btn_hover(False))

        c.tag_bind("stat", "<ButtonPress-1>", lambda ev: self._open_out())
        c.tag_bind("stat", "<Enter>", lambda ev: self._out_hover(True))
        c.tag_bind("stat", "<Leave>", lambda ev: self._out_hover(False))

        c.tag_bind("selall", "<ButtonPress-1>", lambda ev: self._toggle_all())
        c.tag_bind("selall", "<Enter>", lambda ev: (c.itemconfig(self.selall_id, fill=C_WHITE),
                                                    c.configure(cursor="hand2")))
        c.tag_bind("selall", "<Leave>", lambda ev: (c.itemconfig(self.selall_id, fill="#5C5C5C"),
                                                    c.configure(cursor="")))

        c.tag_bind("chg", "<ButtonPress-1>", lambda ev: self._pick_dir())
        c.tag_bind("chg", "<Enter>", lambda ev: (c.itemconfig(self.chg_id, fill=C_WHITE),
                                                 c.configure(cursor="hand2")))
        c.tag_bind("chg", "<Leave>", lambda ev: (c.itemconfig(self.chg_id, fill="#5C5C5C"),
                                                 c.configure(cursor="")))

        c.tag_bind("notify", "<ButtonPress-1>", lambda ev: self._toggle_notify())
        c.tag_bind("notify", "<Enter>", lambda ev: (c.configure(cursor="hand2")))
        c.tag_bind("notify", "<Leave>", lambda ev: (c.configure(cursor="")))

        e.bind("<FocusIn>", self._ph_clear)
        e.bind("<FocusOut>", self._ph_restore)
        e.bind("<Return>", lambda ev: self._on_btn())
        e.bind("<KeyRelease>", self._on_entry_key)
        # 粘贴自动识别：任意位置粘贴含夸克链接的文本都填进链接框
        e.bind("<<Paste>>", self._on_paste)
        r.bind_all("<<Paste>>", self._on_paste)
        r.bind("<Control-v>", self._on_paste)
        r.bind("<Control-V>", self._on_paste)
        # 窗口获得焦点时剪贴板里有夸克链接就自动填（不覆盖手改内容）
        r.bind("<FocusIn>", self._on_focus_in)
        r.after(400, self._check_clipboard)
        r.bind("<Escape>", lambda ev: r.destroy())
        c.bind("<Motion>", self._on_motion)
        self._setup_dnd()

    def _on_motion(self, ev):
        """主画布：在滚动条上给手型。"""
        cur = "hand2" if (self.tasks and self._sb_hit(ev.x, ev.y)) else ""
        if cur != self._cur:
            self._cur = cur
            self.canvas.configure(cursor=cur)

    # ---------- 列表交互（子画布内，坐标是物理像素） ----------
    def _list_motion(self, ev):
        i = self._row_at(ev.y)
        cur = ""
        if self.tasks and i is not None:
            t = self.tasks[i]
            if t.get("kind") == "dir" and not self._in_box(ev.x):
                cur = "hand2"
        if cur != self._cur:
            self._cur = cur
            self.list_cv.configure(cursor=cur)

    def _list_click(self, ev):
        if self.phase != "ready" or not self.tasks:
            return
        i = self._row_at(ev.y)
        if i is None:
            return
        t = self.tasks[i]
        if t.get("kind") == "dir" and not self._in_box(ev.x):
            self._expand(i)
        else:
            self._toggle(i)

    def _drag_start(self, ev):
        # 滚动条：滑块拖动 / 空白轨道点一下直接跳到那
        if self.tasks and self._sb_hit(ev.x, ev.y):
            self._sb_drag = True
            self._sb_to(ev.y)
            self._drag = None
            return
        self._drag = (ev.x_root, ev.y_root, self.root.winfo_x(), self.root.winfo_y())

    def _drag_end(self, _ev=None):
        self._sb_drag = None
        self._drag = (0, 0)

    def _row_at(self, py):
        """py = 子画布内的物理像素 y。"""
        if not self.tasks or py < 0:
            return None
        i = int((py + self.spx) // P(self.ROW_H))
        return i if 0 <= i < len(self.tasks) else None

    def _name_x(self, i):
        """行 i 的名称起始横坐标（子画布内，按层级缩进）。"""
        return P(42) + self.tasks[i].get("depth", 0) * P(17)

    def _in_box(self, x):
        """点在勾选框上了吗（子画布坐标，含一圈容错留白）。"""
        return P(-2) <= x <= P(38)

    def _expand(self, i):
        t = self.tasks[i]
        node = t.get("node")
        if node is None or node["kind"] != "dir":
            return
        p = node["path"]
        if p in self.expanded:
            self.expanded.discard(p)
        else:
            self.expanded.add(p)
        self._flatten_rows()

    def _is_on(self, node):
        """文件看自己，目录看后代是否全选。"""
        if node["kind"] == "file":
            return node["path"] in self.selected
        fs = node["files"]
        return bool(fs) and all(f["path"] in self.selected for f in fs)

    def _is_half(self, node):
        """目录部分选中：有选中的后代，但不是全部。"""
        if node["kind"] == "file":
            return False
        fs = node["files"]
        hit = sum(1 for f in fs if f["path"] in self.selected)
        return 0 < hit < len(fs)

    def _toggle(self, i):
        node = self.tasks[i].get("node")
        if node is None:
            return
        if node["kind"] == "file":
            p = node["path"]
            self.selected.discard(p) if p in self.selected else self.selected.add(p)
        else:
            fs = [f["path"] for f in node["files"]]
            if all(p in self.selected for p in fs):
                for p in fs:
                    self.selected.discard(p)
            else:
                self.selected.update(fs)
        self._draw_tasks()
        self._update_count()

    def _toggle_all(self):
        if not self.tasks:
            return
        every = [f["path"] for f in self.files]
        if every and all(p in self.selected for p in every):
            self.selected.clear()
        else:
            self.selected = set(every)
        self._draw_tasks()
        self._update_count()

    def _on_entry_key(self, _=None):
        if not self.ph_on:
            self._user_edited = True
        self._on_typing()

    def _on_typing(self, _=None):
        """链接被改动 → 回到待预览态，清空旧列表，作废进行中的解析。"""
        if self.phase != "ready":
            return
        if self.entry.get().strip() != self.last_url:
            self._preview_id += 1
            self._parsing = False
            self._pending_entries = None
            self.phase = "idle"
            self._set_phase("idle")
            self.files = []
            self.qs = None
            self.tasks = []
            self.tree = []
            self.expanded.clear()
            self.node_state.clear()
            self.selected.clear()
            self.task_off = 0
            self._draw_tasks()
            self._update_count()

    # ---------- 链接填入：粘贴 / 剪贴板 / 拖拽 ----------
    def _fill_link(self, link, hint=None):
        cur = "" if self.ph_on else self.entry.get().strip()
        if cur == link:
            return False
        self.entry.delete(0, "end")
        self.entry.insert(0, link)
        self.entry.configure(fg=C_TEXT)
        self.ph_on = False
        self._user_edited = False
        self._on_typing()               # 换了链接就清掉旧预览
        if hint:
            self.set_stat(hint, C_OK)
        return True

    def _on_paste(self, _ev=None):
        """粘贴含夸克链接的文本 → 自动提取填入；普通文本照常粘贴。"""
        focus = self.root.focus_get()
        if focus in getattr(self, "setting_entries", {}).values() \
                or focus is getattr(self, "thread_entry", None):
            return None                 # 设置框粘贴数字，不拦截
        try:
            clip = self.root.clipboard_get()
        except Exception:
            return None
        link = extract_quark_link(clip)
        if not link:
            return None
        self._fill_link(link, "已识别夸克链接")
        return "break"

    def _on_focus_in(self, ev=None):
        if ev is not None and getattr(ev, "widget", None) is not self.root:
            return                      # 子控件焦点变化不算窗口获焦
        self._check_clipboard()

    def _check_clipboard(self):
        """窗口获焦/启动时：剪贴板有夸克链接且链接框没被手改过就填入。"""
        if self.phase != "idle":
            return
        try:
            clip = self.root.clipboard_get()
        except Exception:
            return
        if clip == self._last_clip:
            return                      # 同一份剪贴板只处理一次，不刷屏
        self._last_clip = clip
        link = extract_quark_link(clip)
        if not link:
            return
        cur = "" if self.ph_on else self.entry.get().strip()
        if cur and self._user_edited:
            return                      # 不覆盖用户正在编辑的内容
        self._fill_link(link, "已从剪贴板填入夸克链接")

    def _setup_dnd(self):
        """拖拽链接/文本进窗口（tkinterdnd2 可选，不可用时静默降级）。"""
        if TkinterDnD is None or not hasattr(self.root, "drop_target_register"):
            return
        try:
            for w in (self.canvas, self.entry):
                w.drop_target_register(DND_TEXT, DND_FILES)
                w.dnd_bind("<<Drop>>", self._on_drop)
            self.dnd_enabled = True
        except Exception:
            self.dnd_enabled = False

    def _on_drop(self, ev):
        data = getattr(ev, "data", "") or ""
        link = extract_quark_link(data)
        if not link:
            # 拖进来的是 .txt/.url 文件：读小文件找链接
            path = data.strip().strip("{}").split("} {")[0].strip("{}")
            if path.lower().endswith((".txt", ".url")):
                try:
                    if os.path.getsize(path) <= 65536:
                        with open(path, encoding="utf-8",
                                  errors="ignore") as f:
                            link = extract_quark_link(f.read())
                except OSError:
                    pass
        if link:
            self._fill_link(link, "已识别拖入的夸克链接")
        return None

    # ---------- 完成提醒 ----------
    def _render_notify(self):
        self.canvas.itemconfig(
            self.notify_id,
            text=f"完成提醒 {'开' if self.notify else '关'}",
            fill=C_TEXT if self.notify else "#5C5C5C")

    def _toggle_notify(self):
        self.notify = not self.notify
        cfg = load_cfg()
        cfg["notify"] = self.notify
        save_cfg(cfg)
        self._render_notify()
        self.set_stat(f"完成提醒已{'开启' if self.notify else '关闭'}", C_DIM)

    def _play_notify(self, success=True):
        """提示音：Windows 系统音，非 Windows 降级 bell，失败静默。"""
        if not self.notify:
            return
        try:
            if sys.platform == "win32":
                import winsound
                winsound.MessageBeep(
                    winsound.MB_ICONASTERISK if success
                    else winsound.MB_ICONHAND)
                return
        except Exception:
            pass
        try:
            self.root.bell()
        except Exception:
            pass

    def _toast(self, title, body, success=True):
        """右下角小弹窗：6 秒自动关、点击关，不阻塞下载/操作。"""
        if not self.notify:
            return None
        try:
            old = getattr(self, "_toast_win", None)
            if old is not None and old.winfo_exists():
                old.destroy()
            win = tk.Toplevel(self.root)
            win.overrideredirect(True)
            win.configure(bg=C_FIELD_HI)
            try:
                win.attributes("-topmost", True)
            except Exception:
                pass
            tk.Label(win, text=title, bg=C_FIELD_HI,
                     fg=C_OK if success else C_ERR,
                     font=self.f_13, anchor="w").pack(
                         fill="x", padx=P(16), pady=(P(12), P(2)))
            tk.Label(win, text=body, bg=C_FIELD_HI, fg=C_TEXT,
                     font=self.f_10, anchor="w", justify="left").pack(
                         fill="x", padx=P(16), pady=(0, P(12)))
            win.update_idletasks()
            w, h = win.winfo_reqwidth(), win.winfo_reqheight()
            x = self.root.winfo_x() + self.root.winfo_width() - w - P(16)
            y = self.root.winfo_y() + self.root.winfo_height() - h - P(16)
            win.geometry(f"+{x}+{y}")
            win.bind("<ButtonPress-1>", lambda _e: win.destroy())
            win.after(6000, lambda: win.winfo_exists() and win.destroy())
            self._toast_win = win
            return win
        except Exception:
            return None

    def _notify_done(self, success, title, body):
        self._play_notify(success)
        self._toast(title, body, success)

    def _drag_move(self, ev):
        if self._sb_drag:
            self._sb_to(ev.y)
            return
        if self._drag:
            x0, y0, wx, wy = self._drag
            self.root.geometry(f"+{wx + ev.x_root - x0}+{wy + ev.y_root - y0}")

    # ---------- 滚动 ----------
    def _max_px(self):
        content = P(len(self.tasks) * self.ROW_H) if self.tasks else 0
        return max(0.0, float(content - P(self.LIST_H)))

    def _sb_hit(self, x, y):
        return (self._max_px() > 0
                and P(self.SB_X - 5) <= x <= P(self.SB_X + self.SB_W + 6)
                and P(self.LIST_TOP) - P(4) <= y <= P(self.LIST_TOP + self.LIST_H))

    def _sb_to(self, y):
        """把鼠标位置换算成滚动位置（拖动滑块 / 点轨道）。"""
        rel = (y - P(self.LIST_TOP)) / float(P(self.LIST_H))
        self._jump(max(0.0, min(1.0, rel)) * self._max_px(), animate=False)

    def _kill_anim(self):
        if self._anim is not None:
            try:
                self.root.after_cancel(self._anim)
            except Exception:
                pass
            self._anim = None

    def _jump(self, px, animate=True):
        self.spx_target = max(0.0, min(float(px), self._max_px()))
        if not animate:
            self.spx = self.spx_target
            self._kill_anim()
            self._apply_view()
            return
        if self._anim is None:
            self._tick()

    def _smooth_to(self, px):
        self._jump(px, True)

    def _tick(self):
        """一帧缓动：越接近目标步长越小，停下前不会跳。"""
        self._anim = None
        d = self.spx_target - self.spx
        if abs(d) <= 0.5:
            self.spx = self.spx_target
            self._apply_view()
            return
        self.spx += d * 0.34
        self._apply_view()
        self._anim = self.root.after(14, self._tick)

    def _apply_view(self):
        content = max(P(len(self.tasks) * self.ROW_H), 1)
        self.task_off = int(self.spx // P(self.ROW_H))
        self.list_cv.yview_moveto(self.spx / content)
        self._draw_scrollbar()
        # 动画途中新行进入视野 → 立即补画，否则滚动时出现空白（显示不全的根因）
        if self.tasks:
            first_need = int(self.spx // P(self.ROW_H))
            last_need = min(first_need + self.VISIBLE + 1, len(self.tasks))
            if not (self._drawn[0] <= first_need and last_need <= self._drawn[1]):
                self._draw_tasks()

    def _ensure_visible(self, i):
        """下载推进到第 i 行，视口软跟随，不做硬跳。"""
        top = P(i * self.ROW_H)
        bot = top + P(self.ROW_H)
        view = P(self.LIST_H)
        tgt = self.spx_target
        if top < tgt:
            tgt = top
        elif bot > tgt + view:
            tgt = bot - view
        if abs(tgt - self.spx_target) > 0.5:
            self._smooth_to(tgt)

    def _draw_scrollbar(self):
        c = self.canvas
        c.delete("sb")
        mx = self._max_px()
        if mx <= 0:
            return
        x1, x2 = self.SB_X, self.SB_X + self.SB_W
        y1, y2 = self.LIST_TOP, self.LIST_TOP + self.LIST_H
        self._rr_on(c, x1, y1 + 2, x2, y2 - 2, self.SB_W / 2,
                    fill="#1B1B1B", outline="", tags=("sb",))
        track = P(self.LIST_H)
        content = P(len(self.tasks) * self.ROW_H)
        bh = max(int(track * float(P(self.LIST_H)) / content), P(self.SB_MIN))
        bh = min(bh, track)
        by = P(y1) + int((track - bh) * (self.spx / mx))
        col = "#7A7A7A" if self._sb_drag else "#4C4C4C"
        self._rr_on(c, x1, by / float(SCALE), x2, (by + bh) / float(SCALE),
                    self.SB_W / 2, fill=col, outline="", tags=("sb",))

    def _on_wheel(self, ev, force=False):
        if not self.tasks:
            return
        if not force:
            if not (self.BOX_TOP <= ev.y / SCALE <= self.BOX_BOT):
                return
        d = getattr(ev, "delta", 0)
        if d:
            notches = d / 120.0
        else:
            notches = 1.0 if getattr(ev, "num", 0) == 4 else -1.0
        self._smooth_to(self.spx_target - notches * P(self.ROW_H) * 1.6)
        return "break"

    # ---------- 窗口控制 / 微信 ----------
    def _minimize(self):
        """原生最小化：直接对 HWND 发 SW_MINIMIZE，无边框状态完全不动"""
        try:
            u32 = ctypes.windll.user32
            hwnd = u32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            u32.ShowWindow(hwnd, 6)          # SW_MINIMIZE
        except Exception:
            try:
                self.root.iconify()
            except Exception:
                pass

    def _copy_wx(self):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(WECHAT)
            self.root.update_idletasks()
        except Exception:
            pass
        self.set_stat(f"微信号 {WECHAT} 已复制", C_OK)

    def _open_repo(self):
        try:
            import webbrowser
            webbrowser.open(REPO_URL)
        except Exception:
            pass

    def _open_out(self):
        if self.busy or not self.last_out:
            return
        try:
            os.startfile(self.last_out)
        except Exception:
            pass

    def _out_hover(self, on):
        if self.busy or not self.last_out:
            return
        self.canvas.itemconfig(self.stat_id, fill=C_WHITE if on else C_OK)
        self.canvas.configure(cursor="hand2" if on else "")

    def _btn_hover(self, on):
        if self.busy:
            return
        self.canvas.itemconfig(self.btn, fill="#E2E2E2" if on else C_WHITE)

    # ---------- 占位符 ----------
    def _ph_clear(self, _=None):
        self.canvas.itemconfig(self.field, fill=C_FIELD_HI)
        self.entry.configure(bg=C_FIELD_HI)
        if self.ph_on:
            self.entry.delete(0, "end")
            self.entry.configure(fg=C_TEXT)
            self.ph_on = False

    def _ph_restore(self, _=None):
        self.canvas.itemconfig(self.field, fill=C_FIELD)
        self.entry.configure(bg=C_FIELD)
        if not self.entry.get().strip():
            self.entry.insert(0, PLACEHOLDER)
            self.entry.configure(fg=C_DIM)
            self.ph_on = True

    # ---------- 文本裁剪 ----------
    @staticmethod
    def _fitf(f, s, max_px):
        s = str(s)
        if f.measure(s) <= max_px:
            return s
        while s and f.measure(s + "…") > max_px:
            s = s[:-1]
        return s + "…"

    @staticmethod
    def _fitf_tail(f, s, max_px):
        """超长时保留尾部（路径更关心末尾目录）。"""
        s = str(s)
        if f.measure(s) <= max_px:
            return s
        while s and f.measure("…" + s) > max_px:
            s = s[1:]
        return "…" + s

    # ---------- 下载路径 ----------
    def _render_path(self):
        self.canvas.itemconfig(
            self.path_id, text=self._fitf_tail(self.f_10, self.out_dir, P(538)))

    # ---------- 线程数（用户自己调） ----------
    def _sync_thread_widgets(self):
        """把 self.threads 同步到滑杆与数字框（滑杆吸附最近档位）。"""
        idx = min(range(len(THREAD_PRESETS)),
                  key=lambda i: abs(THREAD_PRESETS[i] - self.threads))
        try:
            self.thread_scale.set(idx)
            self.thread_entry.delete(0, "end")
            self.thread_entry.insert(0, str(self.threads))
        except Exception:
            pass

    def _set_threads(self, value, save=True):
        self.threads = parse_threads(value, default=self.threads)
        self._sync_thread_widgets()
        if save:
            cfg = load_cfg()
            cfg["threads"] = self.threads
            save_cfg(cfg)
        return self.threads

    def _on_thread_scale(self, value):
        try:
            idx = max(0, min(len(THREAD_PRESETS) - 1, int(float(value))))
        except (TypeError, ValueError):
            return
        if THREAD_PRESETS[idx] != self.threads:
            self._set_threads(THREAD_PRESETS[idx])

    def _on_thread_entry(self):
        self._set_threads(self.thread_entry.get())

    _SETTING_RANGE = {"parallel_files": (0, 0, None),
                      "chunk_mb": (0, 0, 64), "retry": (6, 1, 50)}

    def _set_setting(self, key, value, save=True):
        default, lo, hi = self._SETTING_RANGE[key]
        n = parse_setting(value, getattr(self, key, default), lo, hi)
        setattr(self, key, n)
        entry = getattr(self, "setting_entries", {}).get(key)
        if entry is not None:
            entry.delete(0, "end")
            entry.insert(0, str(n))
        if save:
            cfg = load_cfg()
            cfg[key] = n
            save_cfg(cfg)
        return n

    def _on_setting_entry(self, key):
        self._set_setting(key, self.setting_entries[key].get())

    def _pick_dir(self):
        if self.phase == "busy":
            return
        try:
            from tkinter import filedialog
            d = filedialog.askdirectory(parent=self.root, initialdir=self.out_dir,
                                        title="选择下载目录")
        except Exception:
            d = ""
        if d:
            self.out_dir = os.path.normpath(d)
            self._render_path()
            cfg = load_cfg()
            cfg["out_dir"] = self.out_dir
            save_cfg(cfg)

    def set_stat(self, text, color=C_DIM):
        self.canvas.itemconfig(self.stat_id,
                               text=self._fitf(self.f_10, text, P(520)), fill=color)

    def set_file(self, text, color=C_TEXT):
        self.canvas.itemconfig(self.file_id,
                               text=self._fitf(self.f_11, text, P(500)), fill=color)

    def set_bar(self, frac):
        frac = max(0.0, min(1.0, frac))
        total = P(720) - P(40)
        self.canvas.coords(self.bar, P(40), P(228), P(40) + int(total * frac), P(232))

    def ui(self, fn, *a):
        self.root.after(0, lambda: fn(*a))

    # ---------- 任务框 ----------
    def _draw_tasks(self):
        cv = self.list_cv
        cv.delete("all")
        self.task_rows = {}
        if not self.tasks:
            self.canvas.itemconfig(self.empty_id, state="normal")
            self.canvas.delete("sb")
            self._kill_anim()
            self.spx = self.spx_target = 0.0
            self.task_off = 0
            self._drawn = (0, -1)
            return
        self.canvas.itemconfig(self.empty_id, state="hidden")

        content = P(len(self.tasks) * self.ROW_H)
        cv.configure(scrollregion=(0, 0, P(self.LIST_W), content))

        # 只画视口附近的行，几百行也照样顺；范围取当前与目标的并集，动画途中不留空
        a = min(self.spx, self.spx_target)
        b = max(self.spx, self.spx_target)
        first = max(0, int(a // P(self.ROW_H)) - 1)
        last = min(len(self.tasks), int(b // P(self.ROW_H)) + self.VISIBLE + 2)
        for i in range(first, last):
            t = self.tasks[i]
            top = P(i * self.ROW_H)
            cy = top + P(16)
            node = t.get("node")
            is_dir = t.get("kind") == "dir"
            depth = t.get("depth", 0)

            # 勾选框（目录可半选）
            bx, bs = P(6), P(15)
            half = bs // 2
            on = bool(node) and self._is_on(node)
            half_on = bool(node) and self._is_half(node)
            cv.create_rectangle(
                bx, cy - half, bx + bs, cy + half,
                fill=C_WHITE if on else C_PANEL,
                outline=C_WHITE if (on or half_on) else "#3C3C3C",
                width=max(P(1), 1))
            if on:
                cv.create_line(
                    bx + P(3.5), cy, bx + P(6), cy + P(3.2), bx + bs - P(3), cy - P(3.4),
                    fill="#0A0A0A", width=max(P(2), 1),
                    capstyle="round", joinstyle="round")
            elif half_on:
                cv.create_line(
                    bx + P(3.5), cy, bx + bs - P(3.5), cy,
                    fill="#0A0A0A", width=max(P(2), 1),
                    capstyle="round")

            nx = self._name_x(i)
            # 目录三角：整行都能点，三角只是提示 ▸ 折叠 / ▾ 展开
            if is_dir:
                ax = nx - P(15)
                if node and node.get("expanded"):
                    cv.create_polygon(ax - P(1), cy - P(4), ax + P(12), cy - P(4),
                                      ax + P(5), cy + P(4),
                                      fill="#9A9A9A", outline="")
                else:
                    cv.create_polygon(ax, cy - P(6), ax + P(9), cy,
                                      ax, cy + P(6),
                                      fill="#9A9A9A", outline="")

            st = t["status"]
            name_col = {"run": C_WHITE, "done": "#C9C9C9", "fail": "#B06A6A",
                        "skip": "#8A8A8A", "skipsel": "#4A4A4A",
                        "wait": "#6A6A6A"}.get(st, "#8A8A8A")

            label = (t["name"] + "/") if is_dir else t["name"]
            if is_dir:
                name_col = {"run": C_WHITE, "done": "#C9C9C9"}.get(st, name_col)
            # 名称区最宽到状态列（P(640) 右对齐、最多 150px）之前，深层缩进不再挤成负宽
            name_max = max(min(P(340) - depth * P(17), P(480) - nx), P(80))
            label_fit = self._fitf_tail(self.f_11, label, name_max)
            cv.create_text(nx + P(2), cy, text=label_fit,
                           fill=name_col, font=self.f_11, anchor="w")

            suffix = f"{t['count']} 个文件" if is_dir else human_size(t["size"])
            sx = nx + P(2) + self.f_11.measure(label_fit) + P(9)
            suffix_fit = self._fitf(self.f_10, f"· {suffix}", max(P(480) - sx, P(1)))
            if suffix_fit != "·":
                cv.create_text(sx, cy, text=suffix_fit, fill="#464646",
                               font=self.f_10, anchor="w")

            txt, col = self._status_text(t, i)
            st_id = cv.create_text(P(640), cy, text=self._fitf(self.f_10, txt, P(150)),
                                   fill=col, font=self.f_10, anchor="e")

            line_id = None
            if st == "run":
                x0 = nx + P(2)
                w = int((P(640) - x0) * t["prog"])
                line_id = cv.create_rectangle(
                    x0, top + P(30), x0 + max(w, 1), top + P(31),
                    fill="#3E3E3E", outline="")

            self.task_rows[i] = {"status": st_id, "line": line_id}

        self._drawn = (first, last)
        self._apply_view()

    def _status_text(self, t, row=None):
        st = t["status"]
        if st == "run":
            pct = int(t["prog"] * 100)
            spd = self.tk_prog.row_speed(row) if row is not None else 0.0
            if spd >= 1024:
                return f"{pct}% · {human_size(spd)}/s", C_WHITE
            return f"{pct}%", C_WHITE
        if st == "done":
            return "完成", C_OK
        if st == "fail":
            return "失败", C_ERR
        if st == "skip":
            return "已存在", "#6FA882"
        if st == "skipsel":
            return "未选", "#383838"
        return "待下载", "#4E4E4E"

    def _refresh_task(self, i):
        if i not in self.task_rows:
            return
        t = self.tasks[i]
        row = self.task_rows[i]
        txt, col = self._status_text(t, i)
        self.list_cv.itemconfig(row["status"],
                                text=self._fitf(self.f_10, txt, P(150)), fill=col)

        top = P(i * self.ROW_H)
        x0 = self._name_x(i) + P(2)
        if t["status"] == "run":
            w = int((P(640) - x0) * t["prog"])
            if row["line"] is None:
                row["line"] = self.list_cv.create_rectangle(
                    x0, top + P(30), x0 + max(w, 1), top + P(31),
                    fill="#3E3E3E", outline="")
            else:
                self.list_cv.coords(row["line"], x0, top + P(30),
                                    x0 + max(w, 1), top + P(31))
        elif row["line"] is not None:
            self.list_cv.delete(row["line"])
            row["line"] = None

    def _init_tasks(self, roots):
        self.tree = roots
        self.expanded = set()                          # 全部折叠，只看根层
        self.selected = set()                          # 默认一个都不勾
        self.node_state.clear()
        self._kill_anim()
        self.spx = self.spx_target = 0.0
        self._flatten_rows()

    def _flatten(self):
        """按当前展开状态把树摊成可见行序列。"""
        rows = []

        def walk(ns, depth):
            for n in ns:
                n["depth"] = depth
                n["expanded"] = n["path"] in self.expanded
                rows.append(n)
                if n["kind"] == "dir" and n["expanded"]:
                    walk(n["children"], depth + 1)

        walk(self.tree, 0)
        return rows

    def _flatten_rows(self, keep_row=None):
        nodes = self._flatten()
        self.tasks = []
        for n in nodes:
            st, prog = self.node_state.get(n["path"], ("wait", 0.0))
            self.tasks.append({
                "node": n, "name": n["name"], "path": n["path"],
                "kind": n["kind"], "size": n["size"], "count": n["count"],
                "files": n["files"], "depth": n["depth"],
                "status": st, "prog": prog,
            })
        # 展开 / 收起后视口不要跑到空行上
        self._kill_anim()
        mx = self._max_px()
        self.spx = min(self.spx, mx)
        self.spx_target = min(self.spx_target, mx)
        self._draw_tasks()
        self._update_count()

    def _collapse_all(self):
        """下载开始前全部收起：进度统一汇总到根层节点行。"""
        self.expanded = set()
        self._kill_anim()
        self.spx = self.spx_target = 0.0
        self._flatten_rows()

    def _set_task(self, i, status, prog=None, scroll=True):
        if not (0 <= i < len(self.tasks)):
            return
        t = self.tasks[i]
        t["status"] = status
        if prog is not None:
            t["prog"] = max(0.0, min(1.0, prog))
        self.node_state[t["path"]] = [t["status"], t["prog"]]
        if scroll:
            self._ensure_visible(i)
            if i in self.task_rows:
                self._refresh_task(i)
            else:
                self._draw_tasks()
        elif i in self.task_rows:
            self._refresh_task(i)
        self._update_count()

    def _update_count(self):
        total = len(self.files)
        if not total:
            self.canvas.itemconfig(self.task_count_id, text="0/0")
            return
        self.canvas.itemconfig(self.task_count_id, text=f"{len(self.selected)}/{total}")

    # ---------- 按钮（三态：预览 / 下载 / 取消） ----------
    def _set_phase(self, phase):
        self.phase = phase
        self.busy = (phase == "busy")
        c = self.canvas
        if phase == "busy":
            c.itemconfig(self.btn, fill="#1F1F1F")
            c.itemconfig(self.btn_txt, text="取消", fill="#B8B8B8")
        elif phase == "ready":
            c.itemconfig(self.btn, fill=C_WHITE)
            c.itemconfig(self.btn_txt, text="下载", fill="#0A0A0A")
        else:
            c.itemconfig(self.btn, fill=C_WHITE)
            c.itemconfig(self.btn_txt, text="预览", fill="#0A0A0A")

    def _on_btn(self):
        # 1) 下载中 → 取消
        if self.phase == "busy":
            self.stop_flag = True
            self.set_stat("正在取消…", C_DIM)
            return

        url = "" if self.ph_on else self.entry.get().strip()
        if not url:
            self.set_stat("请输入夸克分享链接", C_ERR)
            return

        # 2) 已预览同一链接 → 下载勾选项
        if self.phase == "ready" and url == self.last_url:
            if not self.selected:
                self.set_stat("请先勾选要下载的文件", C_ERR)
                return
            self.stop_flag = False
            self._downloading = True
            self.last_out = None
            self.tk_prog = Tracker()
            self.set_bar(0)
            self.set_stat("准备下载…", C_DIM)
            self.node_state.clear()        # 上一次的完成状态不带到这一轮
            self._collapse_all()           # 收起成根层，进度按根层节点汇总
            self._set_phase("busy")
            threading.Thread(target=self._download_worker, daemon=True).start()
            return

        # 3) 未预览 / 换了链接 → 先预览
        low = url.lower()
        if "quark" not in low and "/s/" not in low and not url.isalnum():
            self.set_stat("链接格式看起来不对", C_ERR)
            return

        self.stop_flag = False
        self._preview_id += 1
        pid = self._preview_id
        self._pending_entries = None
        self.last_url = url
        self.files = []
        self.qs = None
        self.tasks = []
        self.tree = []
        self.expanded.clear()
        self.node_state.clear()
        self.selected.clear()
        self.task_off = 0
        self._draw_tasks()
        self._update_count()
        self.set_bar(0)
        self.set_file("")
        self.set_stat("正在解析分享链接…", C_DIM)
        self._set_phase("busy")
        threading.Thread(target=self._preview_worker, args=(url, pid),
                         daemon=True).start()

    # ---------- 下载线程 ----------
    def _preview_worker(self, url, pid=None):
        """阶段一：边解析边显示目录树，解析中就能勾选并开始下载。

        解析到哪显示到哪（0.3s 节流刷新，保留已勾选/展开状态）；
        第一批出来按钮就变「下载」。下载开始后解析结果不再覆盖
        下载界面，解析完成的结果暂存，下载结束后再补上。
        """
        if pid is None:
            pid = self._preview_id
        try:
            from quark_dl import QuarkShare

            qs = QuarkShare(url, verbose=False)
            qs.get_stoken()
            title = (qs.title or qs.pwd_id or "share").strip()
            if pid != self._preview_id:
                return
            self.qs = qs
            self.share_title = title
            self._parsing = True
            self.ui(self.set_stat, f"解析中 · {title}", C_DIM)

            entries, last_ui = [], [0.0]

            def on_entry(e):
                if self.stop_flag and pid == self._preview_id \
                        and not self._downloading:
                    raise RuntimeError("cancelled")
                entries.append(e)
                now = time.monotonic()
                if now - last_ui[0] >= 0.3:
                    last_ui[0] = now
                    self.ui(self._apply_partial, list(entries), pid)

            entries = qs.tree(use_cache=False, on_entry=on_entry)
            self._parsing = False
            if pid != self._preview_id:
                return
            if not build_tree(entries):
                if not self._downloading:
                    self.ui(self.set_stat, "分享内没有可下载的文件", C_ERR)
                    self.ui(self._set_phase, "idle")
                return
            if self._downloading:
                self._pending_entries = entries   # 下载完再补上完整树
                return
            self.ui(self._apply_partial, entries, pid, True)
        except RuntimeError as ex:
            self._parsing = False
            if str(ex) == "cancelled" and pid == self._preview_id \
                    and not self._downloading:
                self.ui(self.set_stat, "已取消解析", C_DIM)
                self.ui(self._set_phase, "idle")
                return
            if pid == self._preview_id and not self._downloading:
                self.ui(self.set_stat, f"解析失败：{str(ex)[:44]}", C_ERR)
                self.ui(self._set_phase, "idle")
        except Exception as ex:
            self._parsing = False
            if pid == self._preview_id and not self._downloading:
                self.ui(self.set_stat, f"解析失败：{str(ex)[:44]}", C_ERR)
                self.ui(self._set_phase, "idle")

    def _apply_partial(self, entries, pid, final=False):
        """把已解析到的部分刷到界面（保留勾选/展开/节点状态）。"""
        if pid != self._preview_id or self._downloading:
            return
        roots = build_tree(entries)
        if not roots:
            return
        files = [e for e in entries if not e["is_dir"]]
        total = sum(int(e["size"] or 0) for e in files)
        self.files = files
        if self.phase == "busy":
            self._init_tasks(roots)               # 第一批：默认不勾
        else:
            self.tree = roots                     # 后续：保留勾选/展开
            self._flatten_rows()
        if final:
            self.set_stat(
                f"{len(roots)} 项 · {len(files)} 个文件 · "
                f"共 {human_size(total)} · 点箭头可进子目录", C_OK)
        else:
            self.set_stat(
                f"解析中…已发现 {len(files)} 个文件 · {human_size(total)}"
                f" · 可先勾选下载", C_DIM)
        self._set_phase("ready")

    def _apply_pending(self):
        """下载期间解析完成的完整树，下载结束后补上。"""
        entries, self._pending_entries = self._pending_entries, None
        if entries and self.phase == "ready":
            self._apply_partial(entries, self._preview_id, True)

    def _download_worker(self):
        """阶段二：把勾选的每个节点（目录 / 单文件）展开成文件，全部并发下载。"""
        dl_t0 = time.monotonic()
        t = self.tk_prog
        qs = self.qs
        sel = set(self.selected)
        title = getattr(self, "share_title", "") or "share"
        out_dir = self.out_dir
        out_root = os.path.join(out_dir, safe_name(title))

        try:
            if qs is None:
                self.ui(self.set_stat, "链接状态已失效，请重新预览", C_ERR)
                self.ui(self._set_phase, "idle")
                return

            # 选中是按文件记的，这里归到它所属的可见行（下载前已折叠成根层）
            file_by_path = {e["path"]: e for e in self.files}
            row_of = {}
            for i, tt in enumerate(self.tasks):
                for e in tt["files"]:
                    row_of.setdefault(e["path"], i)

            buckets = {}
            for p in sel:
                r = row_of.get(p)
                e = file_by_path.get(p)
                if r is not None and e is not None:
                    buckets.setdefault(r, []).append(e)

            picked = []
            for row in sorted(buckets):
                tt = self.tasks[row]
                fs = buckets[row]
                label = (tt["name"] + "/") if tt.get("kind") == "dir" else tt["name"]
                picked.append((row, label, fs, sum(int(e["size"] or 0) for e in fs)))
            if not picked:
                self.ui(self.set_stat, "请先勾选要下载的项目", C_ERR)
                self.ui(self._set_phase, "ready")
                return

            total_size = sum(p[3] for p in picked)
            t.reset(len(picked))
            t.set_total(total_size)      # 必须在 reset 之后：reset 会清零总量

            # 没有选中文件的行直接标灰，不参与统计
            for i in range(len(self.tasks)):
                if i not in buckets:
                    self.ui(self._set_task, i, "skipsel", 0.0, False)

            os.makedirs(out_root, exist_ok=True)
            done_map = {}
            map_lock = threading.Lock()
            # 总连接预算：单文件全给它分片，多文件均分（线程数用户可调）
            all_sizes = [int(e["size"] or 0)
                         for _r, _l, fs, _s in picked for e in fs]
            parallel_files, per_file_threads = schedule(
                self.threads, all_sizes, self.parallel_files)

            # 每个节点还剩几个文件没跑完
            left = {row: len(fs) for row, _lb, fs, _sz in picked}
            nfail = {row: 0 for row, _lb, _fs, _sz in picked}

            # 节点注册：一个目录 / 一个文件 占一行
            for row, label, _fs, sz in picked:
                t.begin_node(row, label, sz)
                self.ui(self._set_task, row, "run", 0.0, False)
            self.ui(self._render)

            def node_file_done(row, success):
                """某个文件结束，收拢到它所属节点；节点下全部结束才定状态。"""
                with map_lock:
                    left[row] -= 1
                    if not success:
                        nfail[row] += 1
                    last = left[row] <= 0
                    fails = nfail[row]
                if last:
                    t.finish_node(row, fails == 0)
                    self.ui(self._set_task, row,
                            "done" if fails == 0 else "fail",
                            1.0 if fails == 0 else 0.0, False)
                    self.ui(self._render)

            def one(row, e):
                """单个文件的完整处理链：跳过判定 → 副本复用 → 取直链 → 下载。"""
                if self.stop_flag:
                    node_file_done(row, False)
                    return
                name = e["name"]
                size = int(e["size"] or 0)
                dest = os.path.join(out_root, *[safe_name(p) for p in e["path"].split("/")])

                # 1) 已存在且大小一致
                try:
                    if os.path.exists(dest) and os.path.getsize(dest) == size:
                        t.add_bytes(row, size)
                        with map_lock:
                            done_map[e["fid"]] = dest
                        node_file_done(row, True)
                        return
                except OSError:
                    pass

                # 2) 同名同大小副本复用
                with map_lock:
                    snapshot = list(done_map.values())
                dup = None
                for p in snapshot:
                    try:
                        if (os.path.basename(p) == os.path.basename(dest)
                                and os.path.getsize(p) == size):
                            dup = p
                            break
                    except OSError:
                        continue
                if dup:
                    try:
                        import shutil
                        os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
                        shutil.copyfile(dup, dest)
                        t.add_bytes(row, size)
                        with map_lock:
                            done_map[e["fid"]] = dest
                        node_file_done(row, True)
                        return
                    except Exception:
                        pass

                # 3) 取直链：每线程独立会话并行获取，不再串行排队
                if self.stop_flag:
                    node_file_done(row, False)
                    return
                direct = qs.clone().get_direct_url(e["fid"], e["tok"])
                if not direct:
                    node_file_done(row, False)
                    return

                # 4) 流式下载（续传 / 校验 / 重试）—— 增量累加到所属节点
                last = [0]

                def cb(got, _row=row, _last=last):
                    d = got - _last[0]
                    if d > 0:
                        _last[0] = got
                        self.ui(self._on_prog, _row, d)

                ok = stream_download(
                    direct, dest, size,
                    on_progress=cb,
                    should_stop=lambda: self.stop_flag,
                    threads=per_file_threads,
                    chunk_size=self.chunk_mb * 1024 * 1024,
                    max_retry=self.retry,
                    refresh_url=lambda e=e: qs.clone().get_direct_url(
                        e["fid"], e["tok"], force=True))

                if ok:
                    with map_lock:
                        done_map[e["fid"]] = dest
                    if size >= 2 * 1024 ** 3 and len(all_sizes) > 1:
                        self.ui(self._play_notify, True)   # 大文件完成轻提示
                node_file_done(row, ok)

            # 并发调度：同时下载文件数由连接预算决定（见 split_budget）
            jobs = [(row, e) for row, _lb, fs, _sz in picked for e in fs]
            jobs.sort(key=lambda je: -int(je[1]["size"] or 0))  # 大文件先下
            workers = max(1, min(parallel_files, len(jobs)))
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futs = [pool.submit(one, row, e) for row, e in jobs]
                for f in futs:
                    try:
                        f.result()
                    except Exception:
                        pass

            dt = time.monotonic() - dl_t0
            if self.stop_flag:
                self.ui(self.set_stat, f"已取消 · 完成 {t.ok} / 中断 {t.fail}", C_ERR)
                self.ui(self.set_file, "已停止")
            elif t.fail == 0:
                self.ui(self._finish_ok, t.ok, t.done_bytes, out_root, dt)
            else:
                self.ui(self._finish_partial, t.ok, t.fail, out_root,
                        t.done_bytes, dt)

        except Exception as ex:
            self.ui(self.set_file, "")
            self.ui(self.set_stat, f"出错：{str(ex)[:48]}", C_ERR)
            self.ui(self._set_phase, "idle")
            return
        finally:
            self._downloading = False
            if self.phase == "busy":
                self.ui(self._set_phase, "ready")
            self.ui(self._apply_pending)

    # ---------- 刷新 ----------
    def _render(self):
        t = self.tk_prog
        frac = t.frac
        self.set_bar(frac)
        pct = int(frac * 100)

        names, running = t.names(2)
        if running:
            finished = t.ok + t.fail
            head = f"{finished}/{t.count}  {names[0]}" if names else f"{finished}/{t.count}"
            if running > 1:
                head += f"  +{running - 1} 个同时下载"
            self.set_file(head)

        extra = f"  ·  线程 {self.threads}" + \
            (f"  ·  并发 {running} 文件" if running > 1 else "")
        self.set_stat(
            f"{pct}%  ·  {human_size(t.done_bytes)}/{human_size(t.total)}  ·  "
            f"{human_size(t.speed)}/s  ·  剩 {fmt_eta(t.eta)}{extra}", C_TEXT)

    def _on_prog(self, row, delta):
        """下载线程进度回调：只记账不画 UI，刷新统一交给 _pump（20fps）。"""
        t = self.tk_prog
        t.add_bytes(row, delta)
        rec = t.progress.get(row)
        if rec and row < len(self.tasks):
            size = rec[1] or 1
            self.tasks[row]["prog"] = min(rec[0] / size, 1.0)
        with self._dirty_lock:
            self._dirty.add(row)
        if not self._pump_scheduled:
            self._pump_scheduled = True
            self.root.after(50, self._pump)

    def _pump(self):
        """统一 UI 刷新：16 路并发的高频回调在这里收敛成每秒 20 帧。"""
        self._pump_scheduled = False
        if self.phase != "busy":
            return
        self._render()
        with self._dirty_lock:
            rows = list(self._dirty)
            self._dirty.clear()
        for i in rows:
            if i in self.task_rows:
                self._refresh_task(i)

    def _finish_ok(self, ok, size, out_root, dt=0):
        self.last_out = out_root
        self.set_bar(1.0)
        self.set_file("")
        avg = human_size(size / dt) + "/s" if dt > 0 else "--"
        self.set_stat(f"完成 {ok} 项 · {human_size(size)} · "
                      f"平均 {avg} · 点此打开目录", C_OK)
        self._notify_done(
            True, "下载完成",
            f"{ok} 项 · {human_size(size)} · 用时 {fmt_eta(dt)} · 平均 {avg}")

    def _finish_partial(self, ok, fail, out_root, size=0, dt=0):
        self.last_out = out_root
        self.set_file("")
        avg = human_size(size / dt) + "/s" if dt > 0 else "--"
        self.set_stat(f"结束 · 完成 {ok} / 未完成 {fail} · 点此打开", C_ERR)
        self._notify_done(
            False, "下载结束（有未完成）",
            f"完成 {ok} / 未完成 {fail} · {human_size(size)} · "
            f"用时 {fmt_eta(dt)} · 平均 {avg}")


# ---------------------------------------------------------------- 入口

def self_test() -> int:
    """无界面自检：引擎/设置逻辑 + 关键文件齐全，CI 真机冒烟用。"""
    assert parse_threads("16384") == 16384
    assert parse_setting("abc", 6, 1, 50) == 6
    assert parse_setting("999", 0, 0, 64) == 64
    assert schedule(128, [10 ** 9]) == (1, 128)
    assert extract_quark_link(
        "链接 https://pan.quark.cn/s/abc123 提取码：x9k2") == \
        "https://pan.quark.cn/s/abc123?pwd=x9k2"
    assert extract_quark_link("没有链接") is None
    assert os.path.exists(FONT_FILE), FONT_FILE
    print("SELF-TEST PASS")
    return 0


def main():
    if "--version" in sys.argv:
        print("PLAYSONGS quark-free-high-speed-download")
        return
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    register_font(FONT_FILE)
    _load_dnd()

    root = None
    if TkinterDnD is not None:
        try:
            root = TkinterDnD.Tk()
        except Exception:
            root = None
    if root is None:
        root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.0)
    except Exception:
        pass

    app = App(root)

    if "--selftest" in sys.argv:
        root.after(1200, root.destroy)

    if "--demo" in sys.argv:
        def _demo():
            app.entry.delete(0, "end")
            app.entry.insert(0, "https://pan.quark.cn/s/b4f2c37ba597")
            app.entry.configure(fg=C_TEXT)
            app.ph_on = False
            app._set_phase("ready")

            def de(path, size, is_dir=False):
                return {"path": path, "name": path.rsplit("/", 1)[-1],
                        "size": size, "is_dir": is_dir,
                        "fid": "f_" + path, "tok": "t_" + path}

            ent = [
                de("2026 旅行记录", 0, True),
                de("2026 旅行记录/视频成片 4K", 0, True),
                de("2026 旅行记录/视频成片 4K/01 清晨出发.mp4", 620_000_000),
                de("2026 旅行记录/视频成片 4K/02 沿海公路.mp4", 780_000_000),
                de("2026 旅行记录/照片原图", 0, True),
                de("2026 旅行记录/照片原图/DSC_0141.jpg", 3_100_000),
                de("2026 旅行记录/照片原图/DSC_0142.jpg", 3_600_000),
                de("2026 旅行记录/照片原图/DSC_0155.jpg", 2_900_000),
                de("2026 旅行记录/夏日海边 延时摄影.mp4", 803_000_000),
                de("2026 旅行记录/行程与预算.pdf", 4_300_000),
                de("2026 旅行记录/文件清单.txt", 12_000),
                de("修图预设包", 0, True),
            ]
            ent += [de(f"修图预设包/preset_{i:02d}.xmp", 1_000_000) for i in range(1, 25)]
            ent.append(de("拍摄说明.pdf", 52_000_000))

            app.files = [e for e in ent if not e["is_dir"]]
            app._init_tasks(build_tree(ent))
            app.expanded = {"2026 旅行记录"}
            app._flatten_rows()

            # 勾上「2026 旅行记录」整棵树，另外两项不勾
            top = app.tree[0]
            app.selected = {f["path"] for f in top["files"]}

            want = {
                "2026 旅行记录": ("done", 1.0),
                "2026 旅行记录/视频成片 4K": ("run", 0.48),
                "2026 旅行记录/照片原图": ("run", 0.31),
                "2026 旅行记录/夏日海边 延时摄影.mp4": ("run", 0.72),
                "2026 旅行记录/行程与预算.pdf": ("run", 0.15),
                "2026 旅行记录/文件清单.txt": ("run", 0.88),
                "修图预设包": ("skipsel", 0.0),
                "拍摄说明.pdf": ("skipsel", 0.0),
            }
            for p, (st, pr) in want.items():
                app.node_state[p] = [st, pr]
            app._flatten_rows()

            # 给运行中的行灌一段速度样本，演示时能看到每行自己的速度
            spd = {
                "2026 旅行记录/视频成片 4K": 4_200_000,
                "2026 旅行记录/照片原图": 2_800_000,
                "2026 旅行记录/夏日海边 延时摄影.mp4": 3_100_000,
                "2026 旅行记录/行程与预算.pdf": 900_000,
                "2026 旅行记录/文件清单.txt": 300_000,
            }
            now = time.time()
            for i, tt in enumerate(app.tasks):
                v = spd.get(tt["path"])
                if v:
                    app.tk_prog.row_samples[i] = [(now - 3.0, 0.0), (now, v * 3.0)]
            app._draw_tasks()

            app.out_dir = r"D:\Downloads\夸克分享"
            app._render_path()
            app.set_bar(0.452)
            app.set_file("1/6  2026 旅行记录/  +5 个同时下载")
            app.set_stat("45%  ·  1.6GB/3.5GB  ·  11.4MB/s  ·  剩 2分51秒  ·  并发 6", C_TEXT)
        root.after(250, _demo)

    if "--shot" in sys.argv:
        def _snap():
            try:
                from PIL import ImageGrab
                root.lift()
                root.attributes("-topmost", True)
                root.update()
                time.sleep(0.25)
                root.update()
                x, y = root.winfo_rootx(), root.winfo_rooty()
                w, h = root.winfo_width(), root.winfo_height()
                ImageGrab.grab(bbox=(x - 20, y - 20, x + w + 20, y + h + 20)).save(
                    os.path.join(_base_dir(), "shot.png"))
            except Exception as ex:
                print("snap fail:", ex)
            root.destroy()
        root.after(950, _snap)

    root.mainloop()


if __name__ == "__main__":
    main()
