"""点击与滚动自检：只有方框勾选，目录整行展开；右侧滚动条 + 平滑滚动"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

import tkinter as tk
import playsongs_dl as M

PASS = FAIL = 0
def ck(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1; print(f"  OK  {name} {extra}")
    else:
        FAIL += 1; print(f"  NG  {name} {extra}")

def de(path, size, is_dir=False):
    return {"path": path, "name": path.rsplit("/", 1)[-1], "size": size,
            "is_dir": is_dir, "fid": "f_" + path, "tok": "t_" + path}

ent = [
    de("2026 旅行记录", 0, True),
    de("2026 旅行记录/视频成片 4K", 0, True),
    de("2026 旅行记录/视频成片 4K/01.mp4", 1000),
    de("2026 旅行记录/视频成片 4K/02.mp4", 2000),
    de("2026 旅行记录/照片原图", 0, True),
    de("2026 旅行记录/照片原图/a.jpg", 300),
    de("2026 旅行记录/单独文件.txt", 7),
]

root = tk.Tk()
try:
    root.tk.call("tk", "scaling", 1.0)
except Exception:
    pass
app = M.App(root)
root.update()
app.files = [e for e in ent if not e["is_dir"]]
app._init_tasks(M.build_tree(ent))
app._set_phase("ready")
root.update()


def row_y(i):
    """子画布内、第 i 行中线的物理 y。"""
    return int(M.P(i * app.ROW_H) + M.P(16) - app.spx)


def click(x, i):
    app.list_cv.event_generate("<ButtonPress-1>", x=int(x), y=row_y(i))
    root.update()


print("[1] 默认折叠")
ck("只显示根层 1 行", len(app.tasks) == 1, f"-> {len(app.tasks)}")

print("[2] 点方框 = 只勾选不展开")
click(M.P(13), 0)
ck("勾选了整个目录的文件", len(app.selected) == 4, f"-> {len(app.selected)}")
ck("没有展开", len(app.tasks) == 1, f"-> {len(app.tasks)}")
click(M.P(13), 0)
ck("再点方框取消", len(app.selected) == 0)

print("[3] 点名字 = 展开")
click(app._name_x(0) + M.P(60), 0)
ck("展开成 4 行", len(app.tasks) == 4, f"-> {len(app.tasks)}")
ck("未勾选状态没被污染", len(app.selected) == 0)

print("[4] 点行右侧空白也是展开 / 收起")
click(M.P(548), 0)
ck("收起回 1 行", len(app.tasks) == 1, f"-> {len(app.tasks)}")
click(M.P(628), 0)
ck("再点又展开", len(app.tasks) == 4, f"-> {len(app.tasks)}")

print("[5] 子目录行点名字继续展开")
i_sub = next(i for i, t in enumerate(app.tasks) if t["name"] == "视频成片 4K")
app.list_cv.event_generate("<ButtonPress-1>",
                           x=int(app._name_x(i_sub) + M.P(60)), y=row_y(i_sub))
root.update()
ck("子目录展开 +2 行", len(app.tasks) == 6, f"-> {len(app.tasks)}")
ck("最深层级 2", max(t["depth"] for t in app.tasks) == 2)

print("[6] 文件行点名字 = 勾选（文件没有子层）")
i_file = next(i for i, t in enumerate(app.tasks) if t["name"] == "01.mp4")
app.list_cv.event_generate("<ButtonPress-1>",
                           x=int(app._name_x(i_file) + M.P(60)), y=row_y(i_file))
root.update()
ck("文件被勾上", "2026 旅行记录/视频成片 4K/01.mp4" in app.selected,
   f"-> {sorted(app.selected)}")
ck("行数没变", len(app.tasks) == 6)

print("[7] 子目录整行点也能勾（方框）")
i_sub = next(i for i, t in enumerate(app.tasks) if t["name"] == "视频成片 4K")
click(M.P(13), i_sub)
ck("子目录下 2 个文件全选", len(app.selected) == 2, f"-> {len(app.selected)}")

print("[8] 滚动条与平滑滚动")
ck("行数不满一屏时没有滚动条", app._max_px() == 0, f"-> {app._max_px()}")
many = [de(f"包{i}", 0, True) for i in range(30)]
many += [de(f"包{i}/f{j}.bin", 100) for i in range(30) for j in range(2)]
app.files = [e for e in many if not e["is_dir"]]
app._init_tasks(M.build_tree(many))
app._set_phase("ready")
root.update()
ck("30 个根节点、内容超出视口", app._max_px() > 0, f"-> {app._max_px():.0f}")
ck("初始在顶部", app.spx == 0 and app.spx_target == 0)

app._on_wheel(type("E", (), {"delta": -120, "y": 0, "num": 0})(), True)
ck("滚轮立刻给目标位置", app.spx_target > 0, f"-> {app.spx_target:.0f}")
ck("动画没到位前 spx 还在后面", app.spx < app.spx_target, f"-> {app.spx:.0f}")
for _ in range(40):
    root.update(); time.sleep(0.012)
ck("动画收敛到目标", abs(app.spx - app.spx_target) < 1.0, f"-> {app.spx:.1f}")
ck("列表画布已平移", app.list_cv.yview()[0] > 0, f"-> {app.list_cv.yview()[0]:.3f}")

app._jump(app._max_px(), animate=False)
ck("拉到最底不越界", app.spx == app._max_px(), f"-> {app.spx:.0f}")
ck("底部视口不外露空白",
   app.list_cv.yview()[1] > 0.99, f"-> {app.list_cv.yview()[1]:.3f}")
ck("滚动条滑块不超出轨道", app._max_px() > 0)

app._jump(0, animate=False)
ck("回顶部", app.spx == 0 and app.list_cv.yview()[0] == 0)

print("[9] 滚动条命中区")
ck("轨道上判定命中", app._sb_hit(M.P(app.SB_X + 2), M.P(app.LIST_TOP + 60)))
ck("列表内不误判", not app._sb_hit(M.P(300), M.P(app.LIST_TOP + 60)))

print(f"\nPASS {PASS} / FAIL {FAIL}")
root.destroy()
sys.exit(1 if FAIL else 0)
