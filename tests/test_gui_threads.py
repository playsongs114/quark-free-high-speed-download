#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GUI 线程控件自检（需显示环境，CI/本地可用 xvfb-run）：
滑杆档位、数字框任意值（含 8192/16384）、持久化。"""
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

    root.destroy()
    print("GUI THREADS PASS")


if __name__ == "__main__":
    main()
