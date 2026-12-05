"""Dasar mesin v3: konstanta, font, easing, sprite teks, overlay, state global (ST)."""
import os, re, math, json, subprocess, sys, wave
from functools import lru_cache
from types import SimpleNamespace
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS, SR = 1080, 1920, 30, 44100
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def _font(name):
    p = os.path.join(HERE, 'fonts', name)
    return p if os.path.exists(p) else '/usr/share/fonts/truetype/google-fonts/' + name
FB, FM, FL = _font('Poppins-Bold.ttf'), _font('Poppins-Medium.ttf'), _font('Poppins-Light.ttf')

GOLD = (255, 200, 61)      # emas brand #FFC83D (tag, end card)
GOLD_L = (255, 226, 145)
WHITE = (255, 255, 255)
RED = (255, 59, 48)
GREEN = (52, 211, 153)
ACCENTS = {'kuning': (255, 214, 0), 'merah': (255, 59, 48), 'cyan': (34, 211, 238),
           'hijau': (52, 211, 153), 'magenta': (232, 121, 249)}

# state global yang diisi oleh compose.load_config / set_style
ST = SimpleNamespace(cfg={}, style={}, accent=ACCENTS['kuning'], brand={}, hook=None, S=[], INFO=[],
                     E0=0.0, TOTAL=0.0, bases=[], frames=[], TR=0.3, trans=['flash'],
                     work='/home/claude/work/', out='/mnt/user-data/outputs/',
                     input_dirs=['/mnt/user-data/uploads', '/home/claude/inputs'], step_total=3,
                     fxplan=[], fxinfo=[], topic_theme=None)

@lru_cache(maxsize=64)
def F(path, size):
    return ImageFont.truetype(path, int(size))

# ---------- easing ----------
def smooth(x):
    x = min(1.0, max(0.0, x)); return x * x * (3 - 2 * x)
def out_cubic(q):
    q = min(1.0, max(0.0, q)); return 1 - (1 - q) ** 3
def out_back(q):
    c1 = 1.70158; c3 = c1 + 1; q = min(1.0, max(0.0, q))
    return 1 + c3 * (q - 1) ** 3 + c1 * (q - 1) ** 2
def lerp(a, b, u): return a + (b - a) * u
def clean(w): return re.sub(r'[^\w]', '', w.lower())

# ---------- overlay (sprite RGBA urutan RGB -> frame BGR) ----------
def overlay(frame, rgba, cx, cy, scale=1.0, alpha=1.0):
    if alpha <= 0.003 or scale <= 0.01: return
    h, w = rgba.shape[:2]
    if abs(scale - 1.0) > 0.005:
        rgba = cv2.resize(rgba, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_LINEAR)
        h, w = rgba.shape[:2]
    FH, FW = frame.shape[:2]
    x0 = int(round(cx - w / 2)); y0 = int(round(cy - h / 2))
    xs, ys = max(0, x0), max(0, y0); xe, ye = min(FW, x0 + w), min(FH, y0 + h)
    if xs >= xe or ys >= ye: return
    sub = rgba[ys - y0:ye - y0, xs - x0:xe - x0]
    a = (sub[..., 3:4].astype(np.float32) / 255.0) * alpha
    reg = frame[ys:ye, xs:xe].astype(np.float32)
    frame[ys:ye, xs:xe] = (reg * (1 - a) + sub[..., 2::-1].astype(np.float32) * a).astype(np.uint8)

def rot_sprite(rgba, deg, scale=1.0):
    h, w = rgba.shape[:2]
    a = math.radians(deg); c, s = abs(math.cos(a)), abs(math.sin(a))
    nw = int((w * c + h * s) * scale) + 2; nh = int((w * s + h * c) * scale) + 2
    M = cv2.getRotationMatrix2D((w / 2, h / 2), deg, scale)
    M[0, 2] += nw / 2 - w / 2; M[1, 2] += nh / 2 - h / 2
    return cv2.warpAffine(rgba, M, (nw, nh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))

def overlay_rot(frame, rgba, cx, cy, deg, scale=1.0, alpha=1.0):
    overlay(frame, rot_sprite(rgba, deg, scale), cx, cy, 1.0, alpha)

# ---------- sprite helpers ----------
SS = 2
def canvas(w, h):
    im = Image.new('RGBA', (int(w * SS), int(h * SS)), (0, 0, 0, 0)); return im, ImageDraw.Draw(im)
def done(im):
    return np.array(im.resize((im.width // SS, im.height // SS), Image.LANCZOS))

@lru_cache(maxsize=900)
def txt(text, size, fill=WHITE, stroke=8, f=FB, shadow=True):
    ft = F(f, size); asc, desc = ft.getmetrics(); pad = stroke + 10
    w = int(ft.getlength(text)) + 2 * pad + 6; h = asc + desc + 2 * pad
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    if shadow and stroke:
        d.text((pad + 4, pad + 6), text, font=ft, fill=(0, 0, 0, 150), stroke_width=stroke + 1, stroke_fill=(0, 0, 0, 150))
    d.text((pad, pad), text, font=ft, fill=tuple(fill) + (255,), stroke_width=stroke, stroke_fill=(10, 10, 10, 255))
    return np.array(im)

@lru_cache(maxsize=200)
def stroke_lines(lines, width=1040):
    """lines: tuple of (teks, ukuran, warna) -> sprite teks bertumpuk dengan stroke (gaya hook/CTA)."""
    fonts = []
    for t, sz, col in lines:
        f = F(FB, sz); k = sz
        while f.getlength(t) > width - 40 and k > 30:
            k -= 3; f = F(FB, k)
        fonts.append((t, f, col))
    hs = [int(f.size * 1.2) for _, f, _ in fonts]
    img = Image.new('RGBA', (width, sum(hs) + 30), (0, 0, 0, 0)); d = ImageDraw.Draw(img); y = 14
    for (t, f, col), h in zip(fonts, hs):
        d.text((width / 2 + 5, y + h / 2 + 6), t, font=f, fill=(0, 0, 0, 160), anchor='mm', stroke_width=10, stroke_fill=(0, 0, 0, 160))
        d.text((width / 2, y + h / 2), t, font=f, fill=tuple(col) + (255,), anchor='mm', stroke_width=9, stroke_fill=(8, 8, 8, 255))
        y += h
    return np.array(img)

def find_file(name):
    if os.path.isabs(name) and os.path.exists(name): return name
    for root in ST.input_dirs:
        for dp, _, fs in os.walk(root):
            if name in fs: return os.path.join(dp, name)
    raise FileNotFoundError(f'file tidak ditemukan: {name} (dicari di {ST.input_dirs})')
