#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""quark_dl 逻辑自检：链接解析、并行列树/分页、CLI 线程参数（mock 接口）。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import quark_dl as Q  # noqa: E402


def test_parse_pwd():
    assert Q.parse_pwd_id("https://pan.quark.cn/s/abc123#/list/share") == ("abc123", "")
    assert Q.parse_pwd_id("https://pan.quark.cn/s/abc123?pwd=1234") == ("abc123", "1234")
    assert Q.parse_pwd_id("abc123") == ("abc123", "")


def test_cli_threads():
    args = Q.build_parser().parse_args(["https://pan.quark.cn/s/x", "-a", "-t", "8192"])
    assert Q.parse_threads(args.threads) == 8192
    args = Q.build_parser().parse_args(["https://pan.quark.cn/s/x", "-a"])
    assert Q.parse_threads(args.threads) == Q.DEFAULT_THREADS


class FakeShare(Q.QuarkShare):
    """用内存数据模拟目录接口，验证并行 walk 与分页拼接。"""
    TREE = {
        "0": [{"file_name": "dirA", "file_type": 0, "fid": "A",
               "share_fid_token": "ta", "size": 0},
              {"file_name": "root.txt", "file_type": 1, "fid": "R",
               "share_fid_token": "tr", "size": 10}],
        "A": [{"file_name": f"f{i}.bin", "file_type": 1, "fid": f"F{i}",
               "share_fid_token": f"t{i}", "size": i} for i in range(120)],
    }

    def __init__(self):
        self.pwd_id, self.passcode = "x", ""
        self.verbose = False
        self.stoken = "st"
        self.author = self.title = ""
        self._url_cache = {}
        import threading
        self._cache_lock = threading.Lock()
        self.session = None

    def clone(self):
        return self

    def _list_page(self, pdir_fid, fid_token, page):
        items = self.TREE.get(pdir_fid, [])
        size = 50
        batch = items[(page - 1) * size: page * size]
        return {"code": 0, "data": {"list": batch},
                "metadata": {"_size": size, "_count": len(batch),
                             "_total": len(items)}}


def test_walk_parallel_pagination():
    qs = FakeShare()
    entries = qs.tree()
    files = [e for e in entries if not e["is_dir"]]
    assert len(files) == 121, len(files)          # 120 分页文件 + 根文件
    paths = {e["path"] for e in files}
    assert "dirA/f119.bin" in paths and "root.txt" in paths
    # 分页顺序正确
    names = [e["name"] for e in files if e["path"].startswith("dirA/")]
    assert names == [f"f{i}.bin" for i in range(120)]



def test_tree_cache():
    import tempfile
    os.environ["QUARK_DL_CACHE_DIR"] = tempfile.mkdtemp()
    try:
        qs = FakeShare()
        first = qs.tree()
        qs.TREE = {"0": []}              # 接口变了，缓存期内仍命中旧清单
        assert qs.tree() == first
        assert qs.tree(use_cache=False) == []
    finally:
        os.environ.pop("QUARK_DL_CACHE_DIR", None)


class SlowShare(FakeShare):
    """子目录列举故意慢 1.2s，验证边解析边下载的时序。"""

    def __init__(self):
        super().__init__()
        import time as _t
        self._t = _t
        self.download_starts = []       # [(basename, t)]
        self.walk_done_at = None

    def get_stoken(self):
        return self.stoken

    def _list_page(self, pdir_fid, fid_token, page):
        if pdir_fid == "A" and page == 1:
            self._t.sleep(1.2)          # 大分享深层目录解析慢的模拟
        return super()._list_page(pdir_fid, fid_token, page)

    def tree(self, use_cache=True, on_entry=None):
        files = super().tree(use_cache=False, on_entry=on_entry)
        self.walk_done_at = self._t.monotonic()
        return files

    def get_direct_url(self, fid, tok, force=False):
        return "http://127.0.0.1/" + fid

    def download(self, url, dest, expect_size=0, **kw):
        self.download_starts.append(
            (os.path.basename(dest), self._t.monotonic()))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(b"x" * expect_size)
        return True


def test_streaming_download_starts_before_walk_done():
    import tempfile
    for extra, streaming in (([], True), (["--no-stream"], False)):
        qs = SlowShare()
        with tempfile.TemporaryDirectory() as d:
            args = Q.build_parser().parse_args(
                ["https://pan.quark.cn/s/x", "-a", "-o", d, "--no-cache"]
                + extra)
            Q.cmd_download(qs, args)
            assert len(qs.download_starts) == 121, len(qs.download_starts)
            first = min(t for _n, t in qs.download_starts)
            if streaming:
                # 根目录文件在子目录解析完之前就已开下
                assert first < qs.walk_done_at - 0.5, \
                    (first, qs.walk_done_at)
            else:
                assert first >= qs.walk_done_at - 0.05
    # walk 的 on_entry 增量顺序：根层先报，深层后报
    qs = FakeShare()
    seen = []
    qs.walk(on_entry=lambda e: seen.append(e["path"]))
    assert seen.index("root.txt") < seen.index("dirA/f0.bin")
    assert len(seen) == 122


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            fn()
            print(f"[ ok] {name}")
    print("ALL PASS")
