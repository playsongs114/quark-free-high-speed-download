#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GUI 自检（需显示环境，CI/本地可用 xvfb-run）：
线程控件（滑杆/数字框任意值/持久化）、链接提取、完成提醒开关、
剪贴板/粘贴自动识别、渐进解析保留勾选、拖拽可选降级。"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "desktop"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
os.environ["APPDATA"] = tempfile.mkdtemp()

import tkinter as tk  # noqa: E402
import playsongs_dl as M  # noqa: E402


def main():
    root = tk.Tk()
    app = M.App(root)
    root.update_idletasks()

    # 数字框填任意大值
    app.thread_entry.delete(0, "end")
    app.thread_entry.insert(0, "16384")
    app._on_thread_entry()
    assert app.threads == 16384, app.threads
    assert M.load_cfg().get("threads") == 16384, "应持久化"

    # 滑杆档位（含 8192）
    idx = M.THREAD_PRESETS.index(8192)
    app._on_thread_scale(idx)
    assert app.threads == 8192
    assert app.thread_entry.get() == "8192"

    # 非法输入不崩、保持原值
    app.thread_entry.delete(0, "end")
    app.thread_entry.insert(0, "abc")
    app._on_thread_entry()
    assert app.threads == 8192

    # 预算分配：单文件全给，多文件均分
    assert M.split_budget(8192, 1) == (1, 8192)
    assert M.split_budget(128, 8) == (8, 16)

    # 下载设置：同时文件 / 分块MB / 重试，UI 可调 + 持久化 + 非法输入
    for key, val in (("parallel_files", "4"), ("chunk_mb", "4"), ("retry", "10")):
        app.setting_entries[key].delete(0, "end")
        app.setting_entries[key].insert(0, val)
        app._on_setting_entry(key)
        assert getattr(app, key) == int(val), key
        assert M.load_cfg().get(key) == int(val), key
    app.setting_entries["chunk_mb"].delete(0, "end")
    app.setting_entries["chunk_mb"].insert(0, "999")
    app._on_setting_entry("chunk_mb")
    assert app.chunk_mb == 64                    # 夹到上限
    app.setting_entries["retry"].delete(0, "end")
    app.setting_entries["retry"].insert(0, "abc")
    app._on_setting_entry("retry")
    assert app.retry == 10                       # 非法保持原值
    app._set_setting("parallel_files", "0")      # 0=自动
    assert app.parallel_files == 0

    # ---- 链接提取纯函数 ----
    ex = M.extract_quark_link
    assert ex("https://pan.quark.cn/s/abc123") == \
        "https://pan.quark.cn/s/abc123"
    assert ex("分享给你 https://pan.quark.cn/s/abc123#/list/share 快下") == \
        "https://pan.quark.cn/s/abc123"
    assert ex("链接：https://pan.quark.cn/s/abc123 提取码：x9k2") == \
        "https://pan.quark.cn/s/abc123?pwd=x9k2"
    assert ex("https://pan.quark.cn/s/abc123?pwd=1234") == \
        "https://pan.quark.cn/s/abc123?pwd=1234"
    assert ex("pan.quark.cn/s/abc123 密码 ab12") == \
        "https://pan.quark.cn/s/abc123?pwd=ab12"
    assert ex("https://pan.quark.cn/s/first1 和 "
              "https://pan.quark.cn/s/second2") == \
        "https://pan.quark.cn/s/first1"          # 多个取第一个
    assert ex("没有链接的文本") is None
    assert ex("") is None and ex(None) is None

    # ---- 完成提醒开关：默认开、可关、持久化；弹窗/声音不崩 ----
    assert app.notify is True
    app._toggle_notify()
    assert app.notify is False and M.load_cfg().get("notify") is False
    assert app._toast("t", "b") is None          # 关时不弹窗
    app._play_notify(True)                       # 关时静默不崩
    app._toggle_notify()
    assert app.notify is True and M.load_cfg().get("notify") is True
    win = app._toast("下载完成", "1 项 · 1.0GB")
    assert win is not None and win.winfo_exists()
    win.destroy()
    app._play_notify(True)
    app._play_notify(False)

    # ---- 剪贴板自动填入：空框填、手改不覆盖、同内容不重复 ----
    app._set_phase("idle")
    app.entry.delete(0, "end")
    app.ph_on = True
    app._user_edited = False
    app._last_clip = None
    root.clipboard_clear()
    root.clipboard_append("好东西 https://pan.quark.cn/s/clip99 提取码：zz11")
    root.update()
    app._check_clipboard()
    assert app.entry.get() == "https://pan.quark.cn/s/clip99?pwd=zz11", \
        app.entry.get()
    app._user_edited = True                      # 模拟用户手改
    root.clipboard_clear()
    root.clipboard_append("https://pan.quark.cn/s/other88")
    root.update()
    app._check_clipboard()
    assert "clip99" in app.entry.get(), "手改内容不应被覆盖"

    # ---- 粘贴识别：含链接文本提取填入，普通文本不拦截 ----
    app._user_edited = False
    root.clipboard_clear()
    root.clipboard_append("看这个 https://pan.quark.cn/s/paste77 谢谢")
    root.update()
    assert app._on_paste() == "break"
    assert app.entry.get() == "https://pan.quark.cn/s/paste77"
    root.clipboard_clear()
    root.clipboard_append("普通文本没有链接")
    root.update()
    assert app._on_paste() is None

    # ---- 拖拽：装了 tkinterdnd2 才启用，没装静默降级不崩 ----
    assert isinstance(app.dnd_enabled, bool)
    if M.TkinterDnD is None:
        assert app.dnd_enabled is False
    class _Ev:
        data = "拖入 https://pan.quark.cn/s/drop55 提取码：d123"
    app._on_drop(_Ev())
    assert app.entry.get() == "https://pan.quark.cn/s/drop55?pwd=d123"

    # ---- 渐进解析：分批刷入保留勾选，解析中可勾选 ----
    def de(path, size, is_dir=False):
        return {"path": path, "name": path.rsplit("/", 1)[-1],
                "size": size, "is_dir": is_dir,
                "fid": "f_" + path, "tok": "t_" + path}
    app._preview_id += 1
    pid = app._preview_id
    app._set_phase("busy")
    batch1 = [de("目录A", 0, True), de("根文件.txt", 100)]
    app._apply_partial(batch1, pid)
    assert app.phase == "ready", "第一批出来就能勾选下载"
    assert len(app.files) == 1
    app.selected = {"根文件.txt"}                # 解析中先勾上
    batch2 = batch1 + [de("目录A/a.bin", 200), de("目录A/b.bin", 300)]
    app._apply_partial(batch2, pid)
    assert len(app.files) == 3
    assert app.selected == {"根文件.txt"}, "后续批次不应清掉勾选"
    app._apply_partial(batch2, pid, final=True)
    assert app.phase == "ready"
    # 过期解析结果不覆盖
    app._apply_partial([de("别的.txt", 1)], pid + 99)
    assert len(app.files) == 3

    root.destroy()
    print("GUI THREADS PASS")


if __name__ == "__main__":
    main()
