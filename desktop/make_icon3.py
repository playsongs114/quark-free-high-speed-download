# -*- coding: utf-8 -*-
"""PlaySongs 方形图标：Play 左贴边 / Songs 右贴边垂直压叠，纯黑 + 全透明"""
import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, "Champignon.otf")

SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]

FS = 900            # 基准字号
W_RATIO = 0.68      # 画布宽 = (Play宽 + Songs宽) * 该值 —— 越小两词压得越紧
DY_RATIO = 0.69     # Songs 顶部落在 Play 高度该比例处
PAD = 0.045


def stroke_for(size):
    """尺寸越小描边越重，保证缩小后笔画不断"""
    if size >= 200:
        return 0.0060
    if size >= 120:
        return 0.0072
    if size >= 90:
        return 0.0087
    if size >= 60:
        return 0.0112
    if size >= 45:
        return 0.0168
    if size >= 36:
        return 0.0196
    if size >= 28:
        return 0.0232
    if size >= 22:
        return 0.0268
    return 0.0310


def ink(word, font):
    tmp = Image.new("RGBA", (FS * 6, FS * 3), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    d.text((FS, FS // 2), word, font=font, fill=(0, 0, 0, 255))
    return tmp.crop(tmp.split()[3].getbbox())


def thicken(base, px):
    """alpha 形态学膨胀：均匀加粗且不改变字形"""
    if px <= 0:
        return base
    a = base.split()[3]
    for _ in range(px):
        a = a.filter(ImageFilter.MaxFilter(3))
    out = Image.new("RGBA", base.size, (0, 0, 0, 255))
    out.putalpha(a)
    return out


def compose():
    font = ImageFont.truetype(FONT, FS)
    p = ink("Play", font)
    s = ink("Songs", font)

    pw, ph = p.size
    sw, sh = s.size

    W = int((pw + sw) * W_RATIO)
    dy = int(ph * DY_RATIO)
    H = dy + sh

    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas.paste(p, (0, 0), p)
    canvas.paste(s, (W - sw, dy), s)
    return canvas.crop(canvas.split()[3].getbbox())


def render(size_px, master):
    hi = size_px * 8
    canvas = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))

    gw, gh = master.size
    max_side = hi * (1 - 2 * PAD)
    sc = min(max_side / gw, max_side / gh)
    nw, nh = max(1, int(round(gw * sc))), max(1, int(round(gh * sc)))
    g = master.resize((nw, nh), Image.LANCZOS)

    sw = max(1, int(round(nw * stroke_for(size_px) / 2)))
    pad = sw + 4
    base = Image.new("RGBA", (nw + pad * 2, nh + pad * 2), (0, 0, 0, 0))
    base.paste(g, (pad, pad), g)
    base = thicken(base, sw)

    bb = base.split()[3].getbbox()
    if bb:
        base = base.crop(bb)

    bw, bh = base.size
    sc2 = min(max_side / bw, max_side / bh)
    fw, fh = max(1, int(round(bw * sc2))), max(1, int(round(bh * sc2)))
    base = base.resize((fw, fh), Image.LANCZOS)

    canvas.paste(base, ((hi - fw) // 2, (hi - fh) // 2), base)
    return canvas.resize((size_px, size_px), Image.LANCZOS)


master = compose()
print("母图墨迹", master.size, "宽高比", round(master.size[0] / master.size[1], 3))

big = render(256, master)
big.save(os.path.join(HERE, "icon_master.png"))

frames = [render(s, master) for s in SIZES]
frames[-1].save(os.path.join(HERE, "app.ico"), format="ICO",
                sizes=[(s, s) for s in SIZES])

BG = [("白底", (255, 255, 255)), ("浅灰", (230, 230, 230)),
      ("深灰", (30, 30, 30)), ("蓝底", (0, 120, 215))]
CELL = 300
board = Image.new("RGB", (CELL * len(BG), CELL + 36), (245, 245, 245))
bd = ImageDraw.Draw(board)
for i, (name, col) in enumerate(BG):
    bd.rectangle([i * CELL, 0, (i + 1) * CELL - 1, CELL], fill=col)
    ic = big.resize((CELL - 40, CELL - 40), Image.LANCZOS)
    board.paste(ic, (i * CELL + 20, 20), ic)
    bd.text((i * CELL + 14, CELL + 8), name, fill=(40, 40, 40))
board.save(os.path.join(HERE, "icon_compare3.png"))

strip = Image.new("RGB", (860, 190), (250, 250, 250))
sd = ImageDraw.Draw(strip)
x = 16
for s in SIZES[:-1]:
    ic = render(s, master)
    strip.paste(ic, (x, 24), ic)
    sd.text((x, 152), str(s), fill=(60, 60, 60))
    x += max(s, 26) + 26
strip.save(os.path.join(HERE, "icon_sizes3.png"))

print("角落alpha", big.getpixel((0, 0))[3])
