"""Export the SC firmware's fonts and bitmaps as PNG contact sheets.

    python extract_assets.py <out_dir>

Fonts: table at 001d0a00, 20 bytes per font:
    u16 width, u16 height, u16 (unknown), u16 strips, u32 glyph data, u32 width table or 0, u32 (unknown)
    1 bit per pixel; a glyph is <strips> vertical strips of <height> bytes, MSB on the left, first glyph = 0x20.
    Proportional fonts use the width table instead: per character {u8 width, u8, u16 byte offset}.
Bitmaps: tables of {s16 width, s16 height, u32 data}, 8 bits per pixel.
"""
from __future__ import annotations

import os
import struct
import sys

from PIL import Image, ImageDraw

import fwimage

IMG = fwimage.IMAGES["sc_app"]
RAW = IMG.raw()
FONT_TABLE, FONT_COUNT = 0x001D0A00, 17
# (table address, entries, name); found by scanning for consistent {w,h,ptr} rows
BITMAPS = [
    (0x001D0880, 48, "anim_48"), (0x0020241C, 6, "splash"), (0x00223A68, 4, "screens"), (0x0022B530, 15, "widgets_104x23"),
    (0x0022F5A8, 8, "icons_64x32"), (0x00233630, 1, "screen_233630"), (0x00235EA4, 5, "labels_a"), (0x00235ED4, 39, "labels_b"),
    (0x00236014, 5, "labels_c"), (0x002383D4, 1, "label_2383d4"),
]


def rd(a, n):
    return RAW[a - fwimage.FLASH_BASE:a - fwimage.FLASH_BASE + n]


def u16(a):
    return struct.unpack("<H", rd(a, 2))[0]


def u32(a):
    return struct.unpack("<I", rd(a, 4))[0]


def fonts():
    for i in range(FONT_COUNT):
        a = FONT_TABLE + 20 * i
        yield i, u16(a), u16(a + 2), u16(a + 4), u16(a + 6), u32(a + 8), u32(a + 12)


def glyph(w, h, strips, data):
    im = Image.new("1", (strips * 8, h))
    px = im.load()
    for s in range(strips):
        for y in range(h):
            b = data[s * h + y] if s * h + y < len(data) else 0
            for x in range(8):
                if b >> (7 - x) & 1:
                    px[s * 8 + x, y] = 1
    return im.crop((0, 0, max(w, 1), h))


def font_sheets(out):
    info = []
    table = list(fonts())
    starts = sorted({f[5] for f in table} | {f[6] for f in table if f[6]} | {0x001EA41C})
    for i, w, h, x4, strips, data, prop in table:
        nxt = next((s for s in starts if s > data), data + 0x4000)
        if prop:
            n = min(224, (nxt - prop) // 4 if nxt > prop else 224)
            glyphs = []
            for c in range(n):
                gw, off = rd(prop + 4 * c, 1)[0], u16(prop + 4 * c + 2)
                st = (gw >> 3) + 1
                glyphs.append(glyph(gw, h, st, rd(data + off, st * h)))
        else:
            if not strips or not h:
                info.append((i, w, h, x4, strips, data, prop, 0))
                continue
            n = min(224, (nxt - data) // (strips * h))
            glyphs = [glyph(w, h, strips, rd(data + k * strips * h, strips * h)) for k in range(n)]
        cw = max(g.width for g in glyphs) + 3
        ch = h + 3
        cols = 32
        sheet = Image.new("L", (cols * cw + 3, ((len(glyphs) + cols - 1) // cols) * ch + 3), 60)
        for k, g in enumerate(glyphs):
            sheet.paste(g.convert("L"), (3 + (k % cols) * cw, 3 + (k // cols) * ch))
        sheet = sheet.resize((sheet.width * 2, sheet.height * 2), 0)
        sheet.save(os.path.join(out, f"font_{i:02d}_{w}x{h}.png"))
        info.append((i, w, h, x4, strips, data, prop, len(glyphs)))
    return info


def bitmap_sheets(out):
    info = []
    for tab, n, name in BITMAPS:
        ims = []
        for k in range(n):
            w, h, p = struct.unpack("<hhI", rd(tab + 8 * k, 8))
            d = rd(p, w * h)
            vals = sorted(set(d))
            lut = {v: 0 if v == 0 else (255 if v == 1 else 150) for v in vals}
            ims.append((w, h, p, vals, Image.frombytes("L", (w, h), bytes(lut[v] for v in d))))
        cw, ch = max(i[0] for i in ims) + 4, max(i[1] for i in ims) + 14
        cols = max(1, min(len(ims), 1100 // cw))
        sheet = Image.new("L", (cols * cw + 4, ((len(ims) + cols - 1) // cols) * ch + 4), 70)
        dr = ImageDraw.Draw(sheet)
        for k, (w, h, p, vals, im) in enumerate(ims):
            x, y = 4 + (k % cols) * cw, 4 + (k // cols) * ch
            sheet.paste(im, (x, y))
            dr.text((x, y + h), str(k), fill=230)
        sheet.save(os.path.join(out, f"bitmap_{name}.png"))
        info.append((tab, name, n, sorted({(i[0], i[1]) for i in ims}), sorted({v for i in ims for v in i[3]})))
    return info


if __name__ == "__main__":
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    print("fonts: index width height u4 strips data widths glyphs")
    for r in font_sheets(out):
        print("  ", r[0], r[1], r[2], r[3], r[4], f"{r[5]:08x} {r[6]:08x}", r[7])
    print("bitmaps: table name count sizes pixel-values")
    for r in bitmap_sheets(out):
        print("  ", f"{r[0]:08x}", r[1], r[2], r[3][:8], r[4][:8])
