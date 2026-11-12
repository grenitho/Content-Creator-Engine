#!/usr/bin/env python3
"""Buat aset DEMO (gambar prosedural + suara sintetis) + config demo, supaya mesin & semua gaya bisa diuji tanpa aset asli.
pakai: python3 tools/make_demo_assets.py /home/claude/demo   -> menulis /home/claude/demo/config.json"""
import sys, os, json, math, subprocess, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

out = sys.argv[1] if len(sys.argv) > 1 else '/home/claude/demo'
os.makedirs(out, exist_ok=True)
W, H = 1080, 1920
PAL = [((24, 40, 90), (240, 150, 70), (250, 220, 150)), ((20, 70, 80), (240, 110, 90), (250, 235, 200)),
       ((60, 30, 90), (250, 170, 60), (255, 230, 170)), ((15, 55, 45), (230, 190, 70), (240, 245, 220)),
       ((70, 25, 35), (90, 190, 220), (250, 215, 190)), ((20, 25, 45), (120, 210, 200), (245, 245, 235))]

def gen_image(k):
    rs = np.random.default_rng(100 + k); top, mid, sun = PAL[k % len(PAL)]
    g = np.linspace(0, 1, H)[:, None, None]
    base = (np.array(top) * (1 - g) + np.array(mid) * g).astype(np.float32) * np.ones((H, W, 3), np.float32)
    im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)); d = ImageDraw.Draw(im, 'RGBA')
    cx, cy = rs.integers(250, 830), rs.integers(450, 800)
    for r, a in ((330, 40), (240, 70), (160, 255)): d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=sun + (a,))
    for layer in range(4):
        y0 = 1000 + layer * 170; col = tuple(int(c * (0.35 + 0.15 * layer)) for c in mid) + (255,); x = -60; pts = [(-60, H), (-60, y0)]
        while x < W + 120:
            x += rs.integers(70, 190); pts.append((x, y0 - int(rs.integers(40, 260 - layer * 40))))
        pts += [(W + 120, H)]; d.polygon(pts, fill=col)
    bx = int(rs.integers(200, 380)); by = 1130
    d.rounded_rectangle((bx, by, bx + 520, by + 230), radius=60, fill=(235, 238, 245, 255), outline=(30, 35, 55, 255), width=10)
    for wi in range(4): d.rounded_rectangle((bx + 40 + wi * 112, by + 40, bx + 130 + wi * 112, by + 120), radius=18, fill=(70, 140, 200, 255))
    d.ellipse((bx + 50, by + 205, bx + 130, by + 285), fill=(30, 35, 55, 255)); d.ellipse((bx + 390, by + 205, bx + 470, by + 285), fill=(30, 35, 55, 255))
    for _ in range(26):
        x0, y0 = int(rs.integers(0, W)), int(rs.integers(0, 900)); r = int(rs.integers(3, 9)); d.ellipse((x0, y0, x0 + r, y0 + r), fill=(255, 255, 255, 170))
    im = im.filter(ImageFilter.GaussianBlur(1.2)); arr = np.array(im).astype(np.float32) + rs.normal(0, 4, (H, W, 3))
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(f'{out}/img{k + 1}.jpg', quality=92)

def gen_voice(k, text):
    SR = 44100; rs = np.random.default_rng(k); sig = []; f0 = 125
    def syl(dur):
        n = int(dur * SR); t = np.arange(n) / SR; f = f0 * (1 + 0.06 * np.sin(2 * math.pi * 5 * t) + rs.uniform(-0.1, 0.1))
        ph = 2 * math.pi * np.cumsum(f) / SR; s = sum(np.sin(ph * h) / h ** 0.8 for h in range(1, 14))
        return s * np.sin(math.pi * t / dur) ** 0.6 * 0.18
    def sil(d): return np.zeros(int(d * SR))
    sig.append(sil(0.12))
    for sent in text.replace('?', '.').replace('!', '.').split('.'):
        sent = sent.strip()
        if not sent: continue
        for w in sent.split():
            for _ in range(max(1, round(len(w.strip(',')) / 3))): sig += [syl(0.115), sil(0.035)]
            sig.append(sil(0.17 if w.endswith(',') else 0.06))
        sig.append(sil(0.48))
    a = np.concatenate(sig); a = np.clip(a / np.abs(a).max() * 0.8, -1, 1)
    with wave.open(f'{out}/_v{k}.wav', 'wb') as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(SR); wf.writeframes((a * 32000).astype(np.int16).tobytes())
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', f'{out}/_v{k}.wav', '-q:a', '4', f'{out}/voice{k + 1}.mp3'], check=True); os.remove(f'{out}/_v{k}.wav')

SCENES = [
    dict(text='Kereta ini melaju enam ratus tiga kilometer per jam. Tanpa menyentuh rel.', hook=True),
    dict(text='Banyak orang kira kereta ini pakai mesin jet. Padahal bukan.', label='MITOS', chips=[['jet', 'MESIN JET?', 'tebakan yang keliru']]),
    dict(text='Faktanya, kereta ini melayang pakai magnet. Gesekannya hampir nol.', label='FAKTA', chips=[['magnet', 'MAGNET', 'melayang 10 milimeter']]),
    dict(text='Pertama, magnet di rel mengangkat badan kereta. Lalu magnet lain mendorongnya maju.', step=2, chips=[['mendorongnya', 'DIDORONG MAGNET', 'tanpa roda']]),
    dict(text='Jadi kereta ini tidak bergesekan. Makanya bisa secepat itu.', who='bapak', time='08.15', big={'value': '603', 'unit': 'KM/JAM'}),
    dict(text='Menarik, kan? Simpan dan bagikan ke temanmu.', chips=[['Simpan', 'FOLLOW', '@Bapak_Gaptek', 'cta']]),
]
cfg = dict(output='demo.mp4', work_dir=out + '/work', out_dir=out + '/out', input_dirs=[out],
           hook=dict(line1='KERETA INI', line2='TANPA REL', counter=dict(value=603, unit='KM/JAM', start_word='kilometer', end_word='enam')),
           style=dict(pack='sirene'), scenes=[])
for k, sc in enumerate(SCENES):
    gen_image(k); gen_voice(k, sc['text'])
    d = dict(img=f'img{k + 1}.jpg', v=f'voice{k + 1}.mp3', text=sc['text'])
    for key in ('label', 'chips', 'step', 'who', 'time', 'big'):
        if key in sc: d[key] = sc[key]
    cfg['scenes'].append(d)
cfg['hook']['counter'] = dict(value=603, unit='KM/JAM', start_word='enam', end_word='tiga')
json.dump(cfg, open(f'{out}/config.json', 'w'), indent=1, ensure_ascii=False)
print('demo siap ->', f'{out}/config.json')
