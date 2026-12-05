#!/usr/bin/env python3
"""Tambah teks judul ke gambar cover (9:16) dari user.
Pakai:
  python3 make_cover.py --image cover.jpg --lines "KERETA INI|TIDAK MENYENTUH|REL" \
      --badge "603 KM/JAM  •  KERETA MAGLEV" --out /mnt/user-data/outputs/cover_xxx.jpg
Baris 1 putih besar, baris berikutnya emas. Maks 3 baris. Teks ditaruh di area gelap bagian atas
(tengah gambar), aman untuk crop grid IG 3:4. Pindahkan --y bila area gelap ada di tempat lain.
"""
import argparse, os
from PIL import Image, ImageDraw, ImageFont
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
def font(sz):
    p = os.path.join(HERE, 'fonts', 'Poppins-Bold.ttf')
    return ImageFont.truetype(p if os.path.exists(p) else '/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf', sz)

ap = argparse.ArgumentParser()
ap.add_argument('--image', required=True)
ap.add_argument('--lines', required=True, help='baris dipisah |')
ap.add_argument('--badge', default='')
ap.add_argument('--tag', default='BAPAK GAPTEK')
ap.add_argument('--y', type=int, default=430, help='posisi tengah baris pertama (px, kanvas 1920)')
ap.add_argument('--out', required=True)
a = ap.parse_args()

W, H = 1080, 1920
GOLD = (255, 200, 61)
im = Image.open(a.image).convert('RGB')
s = W / im.width
im = im.resize((W, round(im.height * s)), Image.LANCZOS)
t = max(0, (im.height - H) // 2)
im = im.crop((0, t, W, t + H)).convert('RGBA')
lines = a.lines.split('|')

# gradient gelap di belakang judul
g = np.zeros((H, W, 4), np.uint8)
ys = np.arange(H)
cy = a.y + 130
g[..., 3] = (np.clip(1 - abs(ys - cy) / 460, 0, 1) ** 1.2 * 150)[:, None].astype(np.uint8)
im = Image.alpha_composite(im, Image.fromarray(g, 'RGBA'))
d = ImageDraw.Draw(im)

def fit(text, size, maxw):
    f = font(size)
    while f.getlength(text) > maxw and size > 30:
        size -= 3
        f = font(size)
    return f

def stroke(y, text, f, fill):
    d.text((W / 2 + 6, y + 8), text, font=f, fill=(0, 0, 0, 170), anchor='mm', stroke_width=14, stroke_fill=(0, 0, 0, 170))
    d.text((W / 2, y), text, font=f, fill=fill, anchor='mm', stroke_width=12, stroke_fill=(6, 8, 16, 255))

y = a.y
last_bottom = y
for k, line in enumerate(lines[:3]):
    if k == 0:
        f = fit(line, 190, 940)
        col = (255, 255, 255)
    else:
        mx = 960 if len(line) > 5 else 520
        f = fit(line, 118 if len(line) > 5 else 200, mx)
        col = GOLD
    if k > 0:
        y += int(prev.size * 0.5 + f.size * 0.55)
    stroke(y, line, f, col)
    prev = f
    last_bottom = y + f.size * 0.5

if a.badge:
    bf = font(50)
    bw = int(bf.getlength(a.badge) + 90)
    bx = (W - bw) // 2
    by = int(last_bottom + 50)
    d.rounded_rectangle((bx, by, bx + bw, by + 96), radius=48, fill=(8, 12, 24, 215), outline=GOLD + (255,), width=5)
    d.text((W / 2, by + 48), a.badge, font=bf, fill=(255, 255, 255, 255), anchor='mm')

tf = font(40)
x = W / 2 - (sum(tf.getlength(c) for c in a.tag) + 8 * (len(a.tag) - 1)) / 2
for c in a.tag:
    d.text((x + 2, 1700), c, font=tf, fill=(0, 0, 0, 170), anchor='lm')
    d.text((x, 1698), c, font=tf, fill=GOLD + (255,), anchor='lm')
    x += tf.getlength(c) + 8
os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
im.convert('RGB').save(a.out, quality=95)
print('cover ->', a.out)
