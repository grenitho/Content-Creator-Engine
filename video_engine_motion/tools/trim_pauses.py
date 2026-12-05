#!/usr/bin/env python3
"""Pendekkan jeda hening yang panjang di mp3 voice over (suara tidak disentuh) supaya total video < 60 detik.
Pakai: python3 tools/trim_pauses.py /home/claude/inputs  [--gap 0.8] [--trail 0.45]
Asli disimpan di <folder>/orig/. Jeda antar-kalimat > gap dipendekkan jadi gap; hening di ujung file jadi trail.
Jalankan HANYA bila total durasi (lihat `build.py config timing` -> TOTAL) di atas 60 detik, lalu laporkan ke user."""
import sys, os, glob, shutil, subprocess, wave, argparse
import numpy as np
ap = argparse.ArgumentParser(); ap.add_argument('folder'); ap.add_argument('--gap', type=float, default=0.8); ap.add_argument('--trail', type=float, default=0.45)
a = ap.parse_args(); SR = 44100; os.makedirs(a.folder + '/orig', exist_ok=True)
for f in sorted(glob.glob(a.folder + '/v*.mp3')):
    n0 = os.path.basename(f); o = a.folder + '/orig/' + n0
    if not os.path.exists(o): shutil.copy(f, o)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', o, '-ac', '1', '-ar', str(SR), '/tmp/_t.wav'], check=True)
    w = wave.open('/tmp/_t.wav'); x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768; w.close()
    hop = SR // 100; n = len(x) // hop
    db = np.array([20 * np.log10(np.sqrt(np.mean(x[k * hop:(k + 1) * hop] ** 2) + 1e-12)) for k in range(n)]); q = db < -34
    keep = np.ones(n, bool); k = 0
    while k < n:
        if q[k]:
            j = k
            while j < n and q[j]: j += 1
            L = (j - k) * .01; tg = a.trail if j >= n else a.gap
            if k > 0 and L > tg + .05:
                cut = int((L - tg) * 100); s = k + ((j - k) - cut) // 2; keep[s:s + cut] = False
            k = j
        else: k += 1
    y = np.concatenate([x[k * hop:(k + 1) * hop] for k in range(n) if keep[k]])
    with wave.open('/tmp/_t2.wav', 'wb') as ow: ow.setnchannels(1); ow.setsampwidth(2); ow.setframerate(SR); ow.writeframes((y * 32767).astype(np.int16).tobytes())
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', '/tmp/_t2.wav', '-c:a', 'libmp3lame', '-q:a', '2', f], check=True)
    print(n0, round(len(x) / SR, 2), '->', round(len(y) / SR, 2))
