"""目录树 / 展开 / 勾选 / 行分配 自检"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

import playsongs_dl as M
import tkinter as tk

PASS = FAIL = 0
def ck(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1; print(f"  OK  {name} {extra}")
    else:
        FAIL += 1; print(f"  NG  {name} {extra}")

def E(path, size, is_dir=False):
    return {"path": path, "name": path.rsplit("/", 1)[-1], "size": size,
            "is_dir": is_dir, "fid": "f_" + path, "tok": "t_" + path}

entries = [
    E("2026 旅行记录", 0, True),
    E("2026 旅行记录/视频成片 4K", 0, True),
    E("2026 旅行记录/视频成片 4K/01.mp4", 1000),
    E("2026 旅行记录/视频成片 4K/02.mp4", 2000),
    E("2026 旅行记录/照片原图", 0, True),
    E("2026 旅行记录/照片原图/a.jpg", 300),
    E("2026 旅行记录/照片原图/b.jpg", 400),
    E("2026 旅行记录/照片原图/c.jpg", 500),
    E("2026 旅行记录/行程.pdf", 42),
    E("单独文件.txt", 7),
]

print("[1] build_tree")
roots = M.build_tree(entries)
ck("根层 2 项", len(roots) == 2, f"-> {[r['name'] for r in roots]}")
ck("目录在前", roots[0]["kind"] == "dir" and roots[1]["kind"] == "file")
top = roots[0]
ck("顶层目录文件数 6", top["count"] == 6, f"-> {top['count']}")
ck("顶层目录总大小 4242", top["size"] == 4242, f"-> {top['size']}")
ck("子目录 2 个", len([c for c in top["children"] if c["kind"] == "dir"]) == 2)
sub = [c for c in top["children"] if c["name"] == "视频成片 4K"][0]
ck("子目录文件数 2 / 3000", sub["count"] == 2 and sub["size"] == 3000)
ck("叶子 files 只有自己", len([c for c in top["children"] if c["kind"] == "file"][0]["files"]) == 1)

print("[2] 展开 / 折叠")
root = tk.Tk(); root.withdraw()
app = M.App(root)
app.files = [e for e in entries if not e["is_dir"]]
app._init_tasks(roots)
ck("默认只显示根层", len(app.tasks) == 2, f"-> {len(app.tasks)}")
ck("默认一个都没勾", len(app.selected) == 0, f"-> {app.selected}")
ck("计数 0/7", app.canvas.itemcget(app.task_count_id, "text") == "0/7",
   f"-> {app.canvas.itemcget(app.task_count_id, 'text')}")

app._expand(0)                       # 展开顶层目录
ck("展开后 5 行", len(app.tasks) == 5, f"-> {len(app.tasks)}")
ck("首行右侧仍是目录", app.tasks[0]["kind"] == "dir")
ck("子行 depth=1", all(t["depth"] == 1 for t in app.tasks[1:3]),
   f"-> {[t['depth'] for t in app.tasks]}")

# 找子目录行并展开
idx = next(i for i, t in enumerate(app.tasks) if t["name"] == "视频成片 4K")
app._expand(idx)
ck("再展开 +3 行", len(app.tasks) == 7, f"-> {len(app.tasks)}")
ck("孙行 depth=2", max(t["depth"] for t in app.tasks) == 2)

print("[3] 勾选语义")
i_video = next(i for i, t in enumerate(app.tasks) if t["name"] == "视频成片 4K")
app._toggle(i_video)                 # 勾整个子目录
ck("勾目录 = 选中其 2 个文件", len(app.selected) == 2, f"-> {len(app.selected)}")
ck("目录显示全选", app._is_on(app.tasks[i_video]["node"]))
app._toggle(i_video)                 # 取消
ck("再点取消", len(app.selected) == 0, f"-> {len(app.selected)}")

i_leaf = next(i for i, t in enumerate(app.tasks) if t["name"] == "01.mp4")
app._toggle(i_leaf)
ck("单勾一个文件", len(app.selected) == 1, f"-> {app.selected}")
ck("父目录半选", app._is_half(app.tasks[i_video]["node"]))
ck("顶层目录半选", app._is_half(app.tasks[0]["node"]))
ck("计数 1/7", app.canvas.itemcget(app.task_count_id, "text") == "1/7")

print("[4] 全选")
app._toggle_all()
ck("全选 7 个", len(app.selected) == 7, f"-> {len(app.selected)}")
ck("顶层目录全选", app._is_on(app.tasks[0]["node"]))
app._toggle_all()
ck("再点全不选", len(app.selected) == 0)

print("[5] 下载折叠后行分配")
app._toggle_all()
app.node_state.clear()
app._collapse_all()
ck("下载前折叠成根层", len(app.tasks) == 2, f"-> {len(app.tasks)}")

file_by_path = {e["path"]: e for e in app.files}
row_of = {}
for i, tt in enumerate(app.tasks):
    for e in tt["files"]:
        row_of.setdefault(e["path"], i)
buckets = {}
for p in list(app.selected):
    r = row_of.get(p); e = file_by_path.get(p)
    if r is not None and e is not None:
        buckets.setdefault(r, []).append(e)
ck("选中文件全部落到根层行", sum(len(v) for v in buckets.values()) == 7,
   f"-> {[len(v) for v in buckets.values()]}")
ck("根层 2 行分别 6 与 1 个文件", sorted(map(len, buckets.values())) == [1, 6], f"-> {sorted(map(len, buckets.values()))}")

print(f"\nPASS {PASS} / FAIL {FAIL}")
root.destroy()
sys.exit(1 if FAIL else 0)
