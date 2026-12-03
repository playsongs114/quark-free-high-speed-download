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
import sys
import json
import time
import math
import ctypes
import threading

import tkinter as tk
from tkinter import font as tkfont

# ---------------------------------------------------------------- 模块搜索路径
# 本仓库里，核心下载器位于 scripts/quark_dl.py；单独发布时可与本文件同目录。
_HERE = os.path.dirname(os.path.abspath(__file__))
for _cand in (os.path.join(_HERE, "..", "scripts"), _HERE):
    _abs = os.path.abspath(_cand)
    if os.path.exists(os.path.join(_abs, "quark_dl.py")):
        if _abs not in sys.path:
            sys.path.insert(0, _abs)
        break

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

def _make_session():
    import requests
    s = requests.Session()
    s.headers.update({
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
        "Accept": "*/*",
    })
    return s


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
                    max_retry: int = 4, timeout=(20, 60)) -> bool:
    """流式下载：断点续传 + 大小校验 + 自动重试 + 进度回调（节流）。"""
    os.makedirs(os.path.dirname(os.path.abspath(dest)) or ".", exist_ok=True)
    part = dest + ".part"
    sess = _make_session()

    for attempt in range(1, max_retry + 1):
        if should_stop and should_stop():
            return False
        start, mode = 0, "wb"
        if os.path.exists(part):
            have = os.path.getsize(part)
            if expect_size and have >= expect_size:
                try:
                    os.replace(part, dest)
                    return True
                except OSError:
                    pass
            start, mode = have, "ab"

        headers = {"Range": f"bytes={start}-"} if start > 0 else {}
        try:
            r = sess.get(url, headers=headers, stream=True, timeout=timeout)
            if r.status_code == 416:              # 服务端不认续传头
                r.close()
                start, mode = 0, "wb"
                r = sess.get(url, stream=True, timeout=timeout)
            if r.status_code not in (200, 206):
                r.close()
                raise IOError(f"HTTP {r.status_code}")

            done = start
            last_cb = 0.0
            with open(part, mode) as f:
                for chunk in r.iter_content(256 * 1024):
                    if should_stop and should_stop():
                        r.close()
                        return False
                    if not chunk:
                        continue
                    f.write(chunk)
                    done += len(chunk)
                    if on_progress:
                        now = time.time()
                        if now - last_cb >= 0.08:      # 每秒最多约 12 次
                            last_cb = now
                            on_progress(done)
            r.close()

            got = os.path.getsize(part)
            if expect_size and got != expect_size:      # 大小不符 → 清理重下
                try:
                    os.remove(part)
                except OSError:
                    pass
                continue
            if on_progress:
                on_progress(got)                        # 收尾必回调
            os.replace(part, dest)
            return True
        except Exception:
            time.sleep(0.8 * attempt)

    return False


# ---------------------------------------------------------------- 进度统计

class Tracker:
    WINDOW = 4.0

    def __init__(self):
        self.total = 0
        self.base = 0
        self.cur_done = 0
        self.cur_size = 0
        self.index = 0
        self.row = 0
        self.count = 0
        self.ok = 0
        self.fail = 0
        self.filename = ""
        self._samples = []
        self._last_speed = 0.0

    def reset(self, total_files):
        self.total = self.base = self.cur_done = self.cur_size = 0
        self.index = 0
        self.count = total_files
        self.ok = self.fail = 0
        self.filename = ""
        self._samples.clear()
        self._last_speed = 0.0

    def set_total(self, total_bytes):
        self.total = max(int(total_bytes or 0), 1)

    def begin_file(self, index, name, size, row=None):
        self.index = index
        self.row = (index - 1) if row is None else row
        self.filename = name
        self.cur_size = int(size or 0)
        self.cur_done = 0

    def update_current(self, done):
        self.cur_done = int(done)
        now = time.time()
        pos = self.base + self.cur_done
        self._samples.append((now, pos))
        while len(self._samples) > 2 and now - self._samples[0][0] > self.WINDOW:
            self._samples.pop(0)
        if len(self._samples) >= 2:
            t0, b0 = self._samples[0]
            dt = now - t0
            if dt > 0.3:
                self._last_speed = max((pos - b0) / dt, 0.0)

    def finish_file(self, size, success):
        self.base += int(size or 0)
        self.cur_done = 0
        if success:
            self.ok += 1
        else:
            self.fail += 1
        self._samples.clear()
        self._last_speed = 0.0

    @property
    def done_bytes(self):
        return self.base + self.cur_done

    @property
    def frac(self):
        return min(self.done_bytes / self.total, 1.0) if self.total else 0.0

    @property
    def speed(self):
        return self._last_speed

    @property
    def eta(self):
        return max(self.total - self.done_bytes, 0) / self._last_speed if self._last_speed > 1024 else 0


# ---------------------------------------------------------------- 主界面

class App:
    W, H = 760, 644

    # 任务框几何
    BOX_TOP, BOX_BOT = 306, 630
    LIST_TOP = 344
    ROW_H = 32
    VISIBLE = 8

    def __init__(self, root: tk.Tk):
        self.root = root
        self.busy = False
        self.stop_flag = False
        self._drag = (0, 0)
        self.last_out = None
        self.tk_prog = Tracker()

        # 状态机：idle(待预览) → ready(已预览可勾选) → busy(下载中)
        self.phase = "idle"
        self.files = []          # 原始文件元数据（fid / tok / path / size）
        self.selected = set()    # 勾选的行号
        self.qs = None           # 已认证的 QuarkShare 实例
        self.last_url = ""
        self.share_title = ""

        cfg = load_cfg()
        self.out_dir = cfg.get("out_dir") or OUT_DIR

        self.tasks = []
        self.task_off = 0
        self.task_rows = {}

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
        return self.canvas.create_polygon(
            self._rr_pts(P(x1), P(y1), P(x2), P(y2), P(r)), **kw)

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

        # 任务框
        self.rrect(40, self.BOX_TOP, 720, self.BOX_BOT, 20,
                   fill=C_PANEL, outline=C_EDGE, width=max(P(1), 1))
        c.create_text(P(62), P(326), text="文件", fill="#7A7A7A",
                      font=self.f_10, anchor="w")
        self.selall_id = c.create_text(P(614), P(326), text="全选", fill="#5C5C5C",
                                       font=self.f_10, anchor="w", tags=("selall",))
        self.task_count_id = c.create_text(P(698), P(326), text="0/0", fill="#3F3F3F",
                                           font=self.f_10, anchor="e")
        c.create_line(P(58), P(340), P(702), P(340), fill="#161616")

        self.empty_id = c.create_text(
            P(380), P(482), text="粘贴分享链接后点击「预览」", fill="#333333",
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
        c.bind("<MouseWheel>", lambda ev: self._on_wheel(ev))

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

        e.bind("<FocusIn>", self._ph_clear)
        e.bind("<FocusOut>", self._ph_restore)
        e.bind("<Return>", lambda ev: self._on_btn())
        e.bind("<KeyRelease>", self._on_typing)
        r.bind("<Escape>", lambda ev: r.destroy())

    def _drag_start(self, ev):
        # 点在任务行上 → 切换勾选，不拖窗口
        y = ev.y / SCALE
        if self.tasks and self.phase == "ready" and self.BOX_TOP <= y <= self.BOX_BOT:
            idx = self._row_at(y)
            if idx is not None:
                self._toggle(idx)
                self._drag = None
                return
        self._drag = (ev.x_root, ev.y_root, self.root.winfo_x(), self.root.winfo_y())

    def _row_at(self, y):
        if y < self.LIST_TOP:
            return None
        i = int((y - self.LIST_TOP) // self.ROW_H) + self.task_off
        return i if 0 <= i < len(self.tasks) else None

    def _toggle(self, i):
        if i in self.selected:
            self.selected.discard(i)
        else:
            self.selected.add(i)
        self._draw_tasks()
        self._update_count()

    def _toggle_all(self):
        if not self.tasks:
            return
        if len(self.selected) == len(self.tasks):
            self.selected.clear()
        else:
            self.selected = set(range(len(self.tasks)))
        self._draw_tasks()
        self._update_count()

    def _on_typing(self, _=None):
        """链接被改动 → 回到待预览态，清空旧列表。"""
        if self.phase != "ready":
            return
        if self.entry.get().strip() != self.last_url:
            self.phase = "idle"
            self._set_phase("idle")
            self.files = []
            self.qs = None
            self.tasks = []
            self.selected.clear()
            self.task_off = 0
            self._draw_tasks()
            self._update_count()

    def _drag_move(self, ev):
        if self._drag:
            x0, y0, wx, wy = self._drag
            self.root.geometry(f"+{wx + ev.x_root - x0}+{wy + ev.y_root - y0}")

    def _on_wheel(self, ev):
        if not self.tasks:
            return
        y = ev.y / SCALE
        if not (self.BOX_TOP <= y <= self.BOX_BOT):
            return
        step = -1 if ev.delta > 0 else 1
        mx = max(0, len(self.tasks) - self.VISIBLE)
        self.task_off = max(0, min(self.task_off + step, mx))
        self._draw_tasks()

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
        c = self.canvas
        c.delete("tk")
        self.task_rows = {}
        if not self.tasks:
            c.itemconfig(self.empty_id, state="normal")
            return
        c.itemconfig(self.empty_id, state="hidden")

        end = min(len(self.tasks), self.task_off + self.VISIBLE)
        for i in range(self.task_off, end):
            t = self.tasks[i]
            top = P(self.LIST_TOP) + (i - self.task_off) * P(self.ROW_H)
            cy = top + P(16)

            # 勾选框
            bx, bs = P(58), P(15)
            half = bs // 2
            on = i in self.selected
            c.create_rectangle(
                bx, cy - half, bx + bs, cy + half,
                fill=C_WHITE if on else C_PANEL,
                outline=C_WHITE if on else "#3C3C3C",
                width=max(P(1), 1), tags=("tk",))
            if on:
                c.create_line(
                    bx + P(3.5), cy, bx + P(6), cy + P(3.2), bx + bs - P(3), cy - P(3.4),
                    fill="#0A0A0A", width=max(P(2), 1),
                    capstyle="round", joinstyle="round", tags=("tk",))

            st = t["status"]
            name_col = {"run": C_WHITE, "done": "#C9C9C9", "fail": "#B06A6A",
                        "skip": "#8A8A8A", "skipsel": "#4A4A4A",
                        "wait": "#6A6A6A"}.get(st, "#8A8A8A")
            c.create_text(P(94), cy, text=self._fitf_tail(self.f_11, t["name"], P(430)),
                          fill=name_col, font=self.f_11, anchor="w", tags=("tk",))

            c.create_text(P(646), cy, text=human_size(t["size"]), fill="#464646",
                          font=self.f_10, anchor="e", tags=("tk",))

            txt, col = self._status_text(t)
            st_id = c.create_text(P(700), cy, text=txt, fill=col,
                                  font=self.f_10, anchor="e", tags=("tk",))

            line_id = None
            if st == "run":
                w = int((P(700) - P(94)) * t["prog"])
                line_id = c.create_rectangle(
                    P(94), top + P(30), P(94) + max(w, 1), top + P(31),
                    fill="#3E3E3E", outline="", tags=("tk",))

            self.task_rows[i] = {"status": st_id, "line": line_id}

    @staticmethod
    def _status_text(t):
        st = t["status"]
        if st == "run":
            return f"{int(t['prog'] * 100)}%", C_WHITE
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
        txt, col = self._status_text(t)
        self.canvas.itemconfig(row["status"], text=txt, fill=col)

        top = P(self.LIST_TOP) + (i - self.task_off) * P(self.ROW_H)
        if t["status"] == "run":
            w = int((P(700) - P(94)) * t["prog"])
            if row["line"] is None:
                row["line"] = self.canvas.create_rectangle(
                    P(94), top + P(30), P(94) + max(w, 1), top + P(31),
                    fill="#3E3E3E", outline="", tags=("tk",))
            else:
                self.canvas.coords(row["line"], P(94), top + P(30),
                                   P(94) + max(w, 1), top + P(31))
        elif row["line"] is not None:
            self.canvas.delete(row["line"])
            row["line"] = None

    def _init_tasks(self, files):
        self.tasks = [{"name": e.get("path") or e["name"], "size": int(e["size"] or 0),
                       "status": "wait", "prog": 0.0} for e in files]
        self.task_off = 0
        self.selected = set(range(len(self.tasks)))    # 默认全选
        self._draw_tasks()
        self._update_count()

    def _set_task(self, i, status, prog=None, scroll=True):
        if not (0 <= i < len(self.tasks)):
            return
        t = self.tasks[i]
        t["status"] = status
        if prog is not None:
            t["prog"] = max(0.0, min(1.0, prog))
        if scroll and i < self.task_off:
            self.task_off = i
            self._draw_tasks()
        elif scroll and i >= self.task_off + self.VISIBLE:
            self.task_off = i - self.VISIBLE + 1
            self._draw_tasks()
        elif i in self.task_rows:
            self._refresh_task(i)
        self._update_count()

    def _update_count(self):
        n = len(self.tasks)
        if not n:
            self.canvas.itemconfig(self.task_count_id, text="0/0")
            return
        self.canvas.itemconfig(self.task_count_id, text=f"{len(self.selected)}/{n}")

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
            self.last_out = None
            self.tk_prog = Tracker()
            self.set_bar(0)
            self.set_stat("准备下载…", C_DIM)
            self._set_phase("busy")
            threading.Thread(target=self._download_worker, daemon=True).start()
            return

        # 3) 未预览 / 换了链接 → 先预览
        low = url.lower()
        if "quark" not in low and "/s/" not in low and not url.isalnum():
            self.set_stat("链接格式看起来不对", C_ERR)
            return

        self.stop_flag = False
        self.last_url = url
        self.files = []
        self.qs = None
        self.tasks = []
        self.selected.clear()
        self.task_off = 0
        self._draw_tasks()
        self._update_count()
        self.set_bar(0)
        self.set_file("")
        self.set_stat("正在解析分享链接…", C_DIM)
        self._set_phase("busy")
        threading.Thread(target=self._preview_worker, args=(url,), daemon=True).start()

    # ---------- 下载线程 ----------
    def _preview_worker(self, url):
        """阶段一：只解析分享并列出文件，不下任何东西。"""
        try:
            from quark_dl import QuarkShare

            qs = QuarkShare(url, verbose=False)
            qs.get_stoken()
            title = (qs.title or qs.pwd_id or "share").strip()
            self.ui(self.set_stat, f"列出目录 · {title}", C_DIM)

            files = [e for e in qs.tree() if not e["is_dir"]]
            if not files:
                self.ui(self.set_stat, "分享内没有可下载的文件", C_ERR)
                self.ui(self._set_phase, "idle")
                return

            total = sum(int(e["size"] or 0) for e in files)
            self.qs = qs
            self.share_title = title
            self.files = files
            self.ui(self._init_tasks, files)          # 默认全选
            self.ui(self.set_stat,
                    f"{len(files)} 个文件 · 共 {human_size(total)} · 勾选后点下载", C_OK)
            self.ui(self._set_phase, "ready")
        except Exception as ex:
            self.ui(self.set_stat, f"解析失败：{str(ex)[:44]}", C_ERR)
            self.ui(self._set_phase, "idle")

    def _download_worker(self):
        """阶段二：只下载勾选的条目。"""
        t = self.tk_prog
        qs = self.qs
        files = self.files
        sel = set(self.selected)
        title = getattr(self, "share_title", "") or "share"
        out_dir = self.out_dir
        out_root = os.path.join(out_dir, safe_name(title))

        try:
            if qs is None:
                self.ui(self.set_stat, "链接状态已失效，请重新预览", C_ERR)
                self.ui(self._set_phase, "idle")
                return

            picked = [(i, e) for i, e in enumerate(files) if i in sel]
            if not picked:
                self.ui(self.set_stat, "请先勾选要下载的文件", C_ERR)
                self.ui(self._set_phase, "ready")
                return

            total_size = sum(int(e["size"] or 0) for _i, e in picked)
            t.set_total(total_size)
            t.reset(len(picked))
            n = len(picked)

            # 未勾选的直接标灰，不参与统计
            for i in range(len(files)):
                if i not in sel:
                    self.ui(self._set_task, i, "skipsel", 0.0, False)

            os.makedirs(out_root, exist_ok=True)
            done_map = {}

            for k, (row, e) in enumerate(picked, 1):
                if self.stop_flag:
                    break

                name = e["name"]
                size = int(e["size"] or 0)
                dest = os.path.join(out_root, *[safe_name(p) for p in e["path"].split("/")])

                t.begin_file(k, name, size, row=row)
                self.ui(self._set_task, row, "run", 0.0)

                # 1) 已存在且大小一致
                if os.path.exists(dest) and os.path.getsize(dest) == size:
                    t.finish_file(size, True)
                    done_map[e["fid"]] = dest
                    self.ui(self._set_task, row, "skip", 1.0)
                    self.ui(self._render)
                    continue

                # 2) 同名同大小副本复用
                dup = None
                for p in done_map.values():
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
                        t.finish_file(size, True)
                        done_map[e["fid"]] = dest
                        self.ui(self._set_task, row, "skip", 1.0)
                        self.ui(self._render)
                        continue
                    except Exception:
                        pass

                # 3) 取直链（rich_text 主通道，video 兜底）
                self.ui(self.set_file, f"{k}/{n}  {name}")
                self.ui(self.set_stat, "获取直链…", C_DIM)
                direct = qs.get_direct_url(e["fid"], e["tok"])
                if not direct:
                    t.finish_file(size, False)
                    self.ui(self._set_task, row, "fail", 0.0)
                    self.ui(self._render)
                    continue

                # 4) 流式下载（续传 / 校验 / 重试）
                ok = stream_download(
                    direct, dest, size,
                    on_progress=lambda got: self.ui(self._on_prog, got),
                    should_stop=lambda: self.stop_flag)

                t.finish_file(size, ok)
                if ok:
                    done_map[e["fid"]] = dest
                    self.ui(self._set_task, row, "done", 1.0)
                else:
                    self.ui(self._set_task, row, "fail", 0.0)
                self.ui(self._render)

            if self.stop_flag:
                self.ui(self.set_stat, f"已取消 · 成功 {t.ok} / 失败 {t.fail}", C_ERR)
                self.ui(self.set_file, "已停止")
            elif t.fail == 0:
                self.ui(self._finish_ok, t.ok, t.base, out_root)
            else:
                self.ui(self._finish_partial, t.ok, t.fail, out_root)

        except Exception as ex:
            self.ui(self.set_file, "")
            self.ui(self.set_stat, f"出错：{str(ex)[:48]}", C_ERR)
            self.ui(self._set_phase, "idle")
            return
        finally:
            if self.phase == "busy":
                self.ui(self._set_phase, "ready")

    # ---------- 刷新 ----------
    def _render(self):
        t = self.tk_prog
        self.set_bar(t.frac)
        pct = int(t.frac * 100)
        if t.filename:
            self.set_file(f"{t.index}/{t.count}  {t.filename}")
        self.set_stat(
            f"{pct}%  ·  {human_size(t.done_bytes)}/{human_size(t.total)}  ·  "
            f"{human_size(t.speed)}/s  ·  剩 {fmt_eta(t.eta)}", C_TEXT)

    def _on_prog(self, got):
        t = self.tk_prog
        t.update_current(got)
        cpct = (t.cur_done / t.cur_size) if t.cur_size else 0.0
        i = t.row
        if i in self.task_rows:
            self.tasks[i]["prog"] = cpct
            self._refresh_task(i)
        pct = int(t.frac * 100)
        self.set_bar(t.frac)
        self.set_stat(
            f"{pct}%  ·  {human_size(t.done_bytes)}/{human_size(t.total)}  ·  "
            f"{human_size(t.speed)}/s  ·  剩 {fmt_eta(t.eta)}", C_TEXT)
        self.set_file(f"{t.index}/{t.count}  {t.filename}  {int(cpct * 100)}%")

    def _finish_ok(self, ok, size, out_root):
        self.last_out = out_root
        self.set_bar(1.0)
        self.set_file("")
        self.set_stat(f"完成 {ok} 个 · {human_size(size)} · 点此打开目录", C_OK)

    def _finish_partial(self, ok, fail, out_root):
        self.last_out = out_root
        self.set_file("")
        self.set_stat(f"结束 · 成功 {ok} / 失败 {fail} · 点此打开", C_ERR)


# ---------------------------------------------------------------- 入口

def main():
    register_font(FONT_FILE)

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
            app._set_phase("busy")
            demo = [
                ("夏日旅行 4K 原片.mp4", 842_000_000, "done", 1.0),
                ("海边日落 延时摄影.mp4", 795_000_000, "done", 1.0),
                ("第三天 城市漫步.mp4", 820_000_000, "run", 0.48),
                ("照片原图 120 张.zip", 1_204_000_000, "wait", 0.0),
                ("行程与预算.pdf", 4_500_000, "wait", 0.0),
                ("背景音乐 无损音轨.flac", 38_200_000, "fail", 0.0),
                ("文件清单.txt", 12_000, "skip", 1.0),
                ("无人机航拍 全景.mp4", 706_000_000, "wait", 0.0),
                ("花絮合集.mp4", 688_000_000, "skipsel", 0.0),
                ("幕后记录.mp4", 745_000_000, "skipsel", 0.0),
                ("修图预设包.zip", 92_000_000, "skipsel", 0.0),
                ("拍摄说明.pdf", 52_000_000, "skipsel", 0.0),
            ]
            app.tasks = [{"name": n, "size": s, "status": st, "prog": pr}
                         for n, s, st, pr in demo]
            app.selected = set(range(8))
            app.out_dir = r"D:\Downloads\夸克分享"
            app._render_path()
            app._draw_tasks()
            app._update_count()
            app.set_bar(0.452)
            app.set_file("3/8  第三天 城市漫步.mp4  48%")
            app.set_stat("45%  ·  1.6GB/3.5GB  ·  11.4MB/s  ·  剩 2分51秒", C_TEXT)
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
