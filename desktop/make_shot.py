"""生成 README 用界面图：固定位置抓图 → 裁窗口 → 四角圆角透明 → screenshots/main.png"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

import tkinter as tk
from PIL import Image, ImageDraw, ImageGrab
import playsongs_dl as M

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots", "main.png")
X, Y = 140, 120
RADIUS = 18

M.register_font(M.FONT_FILE)
root = tk.Tk()
try:
    root.tk.call("tk", "scaling", 1.0)
except Exception:
    pass
app = M.App(root)

w, h = M.P(app.W), M.P(app.H)
root.geometry(f"{w}x{h}+{X}+{Y}")
root.update()
time.sleep(0.2)

# 复用 demo 数据构造
def de(path, size, is_dir=False):
    return {"path": path, "name": path.rsplit("/", 1)[-1], "size": size,
            "is_dir": is_dir, "fid": "f_" + path, "tok": "t_" + path}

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
ent.append(de("工程文件.zip", 88_000_000))

app.entry.delete(0, "end")
app.entry.insert(0, "https://pan.quark.cn/s/b4f2c37ba597")
app.entry.configure(fg=M.C_TEXT)
app.ph_on = False
app._set_phase("ready")

app.files = [e for e in ent if not e["is_dir"]]
app._init_tasks(M.build_tree(ent))
app.expanded = {"2026 旅行记录"}
app._flatten_rows()
app.selected = {f["path"] for f in app.tree[0]["files"]}

for p, st in {
    "2026 旅行记录": ("done", 1.0),
    "2026 旅行记录/视频成片 4K": ("run", 0.48),
    "2026 旅行记录/照片原图": ("run", 0.31),
    "2026 旅行记录/夏日海边 延时摄影.mp4": ("run", 0.72),
    "2026 旅行记录/行程与预算.pdf": ("run", 0.15),
    "2026 旅行记录/文件清单.txt": ("run", 0.88),
    "修图预设包": ("skipsel", 0.0),
    "拍摄说明.pdf": ("skipsel", 0.0),
}.items():
    app.node_state[p] = list(st)
app._flatten_rows()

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
app.set_stat("45%  ·  1.6GB/3.5GB  ·  11.4MB/s  ·  剩 2分51秒  ·  并发 6", M.C_TEXT)

root.geometry(f"{w}x{h}+{X}+{Y}")
root.lift()
root.attributes("-topmost", True)
root.update()
time.sleep(0.6)
root.update()

img = ImageGrab.grab(bbox=(X, Y, X + w, Y + h), all_screens=True).convert("RGB")
root.destroy()

print("grabbed", img.size, "expect", (w, h))
img = img.resize((w, h), Image.LANCZOS)

# 四角圆角透明
mask = Image.new("L", (w * 4, h * 4), 0)
ImageDraw.Draw(mask).rounded_rectangle(
    [0, 0, w * 4 - 1, h * 4 - 1], radius=RADIUS * 4, fill=255)
mask = mask.resize((w, h), Image.LANCZOS)
out = img.convert("RGBA")
out.putalpha(mask)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
out.save(OUT)
print("saved", OUT, out.size, os.path.getsize(OUT), "bytes")
