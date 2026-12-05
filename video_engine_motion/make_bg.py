#!/usr/bin/env python3
"""Latar belakang buatan kode (tanpa gambar AI) untuk MODE FULL CODE.
Pakai : python3 make_bg.py --themes api,api,air,api,api,air,api,emas,emas --out /home/claude/inputs2
Hasil : bg1.jpg .. bgN.jpg (1080x1920), satu per adegan, urutan sesuai --themes (bila pendek, diulang berputar).
Tema  : api (oranye) | air (biru) | emas (kuning) | hijau | merah | netral. Tiap indeks memakai seed berbeda, jadi posisi cahayanya berbeda."""
import argparse, os, numpy as np
from PIL import Image
TINT = {'api': (255, 150, 50), 'air': (70, 150, 255), 'emas': (255, 205, 80), 'hijau': (90, 210, 130), 'merah': (240, 90, 80), 'netral': (150, 160, 190)}
ap = argparse.ArgumentParser()
ap.add_argument('--themes', default='emas'); ap.add_argument('--n', type=int, default=0)
ap.add_argument('--out', default='/home/claude/inputs2'); ap.add_argument('--size', default='1080x1920')
a = ap.parse_args()
W, H = map(int, a.size.lower().split('x'))
th = [t.strip() for t in a.themes.split(',') if t.strip()]
n = a.n or len(th)
os.makedirs(a.out, exist_ok=True)
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
for i in range(1, n + 1):
    t = TINT.get(th[(i - 1) % len(th)], TINT['netral']); rng = np.random.default_rng(i * 7)
    g = yy / H; base = np.zeros((H, W, 3), np.float32)
    base[..., 0] = 12 + 16 * g; base[..., 1] = 18 + 18 * g; base[..., 2] = 40 + 34 * g
    for cx, cy, r, al in [(rng.uniform(.1, .9) * W, rng.uniform(.15, .5) * H, rng.uniform(600, 900), .42), (rng.uniform(.1, .9) * W, rng.uniform(.6, 1) * H, rng.uniform(500, 800), .34)]:
        d = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * (r / 2.2) ** 2)))
        for c in range(3): base[..., c] += al * d * t[c]
    vig = 1 - 0.4 * (((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / 2
    px = np.clip(base * vig[..., None], 0, 255).astype(np.uint8)
    for _ in range(110):
        x, y = int(rng.integers(0, W)), int(rng.integers(0, H)); rr = int(rng.integers(1, 3))
        px[max(0, y - rr):y + rr, max(0, x - rr):x + rr] = np.clip(px[max(0, y - rr):y + rr, max(0, x - rr):x + rr].astype(int) + int(rng.integers(50, 120)), 0, 255)
    Image.fromarray(px).save(os.path.join(a.out, f'bg{i}.jpg'), quality=95)
    print('bg%d.jpg  tema=%s' % (i, th[(i - 1) % len(th)]))
