#!/usr/bin/env python3
"""Hapus tulisan putih kecil di gambar AI (mis. papan nama yang tidak cocok dengan narasi).
  python3 inpaint_text.py in.jpg out.png --poly 455,305,725,330,725,362,455,335 [--thr 175]
--poly = 4 titik (x,y) area tulisan pada koordinat gambar asli. Lihat hasilnya dulu (zoom crop) sebelum dipakai;
bila masih bekas buram, hindari area itu lewat gerak kamera (cam) atau minta user generate ulang gambar.
"""
import argparse, cv2, numpy as np
ap = argparse.ArgumentParser()
ap.add_argument('src'); ap.add_argument('dst')
ap.add_argument('--poly', required=True)
ap.add_argument('--thr', type=int, default=175)
a = ap.parse_args()
im = cv2.imread(a.src)
v = [int(x) for x in a.poly.split(',')]
pts = np.array(v, np.int32).reshape(-1, 2)
roi = np.zeros(im.shape[:2], np.uint8)
cv2.fillPoly(roi, [pts], 255)
hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
mask = (((hsv[..., 2] > a.thr) & (hsv[..., 1] < 70)) & (roi > 0)).astype(np.uint8) * 255
mask = cv2.dilate(mask, np.ones((5, 5), np.uint8), iterations=2)
cv2.imwrite(a.dst, cv2.inpaint(im, mask, 6, cv2.INPAINT_TELEA))
print('ok ->', a.dst)
