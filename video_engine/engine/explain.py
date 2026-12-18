"""Animasi penjelas prosedural (v3.2). Dipakai lewat field adegan  "anim": "kompor|gelombang|molekul|banding|merambat".
Panel kartu gelap di tengah frame (di bawah chip/subtitle), digambar dengan cv2 + teks PIL. Tanpa aset eksternal.
Adegan beranim sebaiknya diberi "frame": "full" supaya panel tidak bertabrakan dengan mockup HP/kartu."""
from .base import *

PX, PY, PW, PH = 60, 385, 960, 660
NAVY, CYAN, ORANGE, RED, BLUE, GREY = (14, 20, 40), (34, 211, 238), (255, 140, 40), (255, 70, 60), (70, 140, 255), (150, 160, 175)
YELLOW = (255, 214, 0)
ANIMS = ('kompor', 'gelombang', 'molekul', 'banding', 'merambat', 'baki', 'bibit', 'cakar', 'pelampung', 'baris', 'turbin', 'poros', 'kompresor', 'dingin', 'katup', 'tapak', 'salur', 'apung', 'aus', 'sinyal', 'senyap', 'pantul', 'kilau', 'gabung', 'lentur', 'regang', 'harian', 'karpet', 'digit')

def bgr(c): return (int(c[2]), int(c[1]), int(c[0]))
def mix(a, b, u): u = min(1.0, max(0.0, u)); return tuple(a[k] + (b[k] - a[k]) * u for k in range(3))
def heat(u): return mix(BLUE, YELLOW, u * 2) if u < 0.5 else mix(YELLOW, ORANGE, (u - 0.5) * 2)

@lru_cache(maxsize=1)
def _bg():
    g = np.linspace(0, 1, PH, dtype=np.float32)[:, None, None]
    top, bot = np.array(bgr(NAVY), np.float32), np.array(bgr((26, 34, 64)), np.float32)
    return (top * (1 - g) + bot * g).repeat(PW, axis=1).astype(np.uint8)

@lru_cache(maxsize=1)
def _mask():
    m = Image.new('L', (PW * 2, PH * 2), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, PW * 2 - 1, PH * 2 - 1), radius=70, fill=255)
    m = np.array(m.resize((PW, PH), Image.LANCZOS), np.float32) / 255.0
    e = Image.new('L', (PW * 2, PH * 2), 0); ImageDraw.Draw(e).rounded_rectangle((0, 0, PW * 2 - 1, PH * 2 - 1), radius=70, outline=255, width=8)
    return m, np.array(e.resize((PW, PH), Image.LANCZOS), np.float32) / 255.0

@lru_cache(maxsize=300)
def spr(text, size, col=WHITE):
    f = F(FB, size); w = int(f.getlength(text)) + 30; h = int(size * 1.6)
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.text((w / 2, h / 2), text, font=f, fill=tuple(col) + (255,), anchor='mm', stroke_width=4, stroke_fill=(6, 8, 16, 255))
    return np.array(im)

def label(P, text, x, y, size=34, col=WHITE, a=1.0): overlay(P, spr(text, size, tuple(int(c) for c in col)), x, y, 1.0, a)
def ln(P, p, q, col, th=3): cv2.line(P, (int(p[0]), int(p[1])), (int(q[0]), int(q[1])), bgr(col), th, cv2.LINE_AA)
def disc(P, x, y, r, col, th=-1): cv2.circle(P, (int(x), int(y)), int(r), bgr(col), th, cv2.LINE_AA)
def poly(P, pts, col): cv2.fillPoly(P, [np.array(pts, np.int32)], bgr(col), cv2.LINE_AA)
def ease(x): return smooth(x)

# ---------------------------------------------------------------- komponen
def bowl(P, cx, cy, w, h, wall_heat, food_heat, wall=26):
    cv2.ellipse(P, (cx, cy), (w // 2, h), 0, 0, 180, bgr(mix((120, 135, 160), heat(wall_heat), 0.35 + 0.65 * min(1, wall_heat * 1.6))), -1, cv2.LINE_AA)
    cv2.ellipse(P, (cx, cy), (w // 2 - wall, h - wall), 0, 0, 180, bgr(heat(food_heat) if food_heat > 0.02 else (95, 115, 150)), -1, cv2.LINE_AA)
    ln(P, (cx - w // 2 - 8, cy), (cx + w // 2 + 8, cy), mix((120, 135, 160), heat(wall_heat), 0.5 + 0.5 * wall_heat), 12)

def bars(P, tw, tf, x0=760):
    for k, (nm, u) in enumerate((('WADAH', tw), ('MAKANAN', tf))):
        x = x0 + k * 130; y0, y1 = 140, 510
        cv2.rectangle(P, (x - 22, y0), (x + 22, y1), bgr((40, 50, 80)), -1, cv2.LINE_AA)
        top = int(y1 - (y1 - y0) * min(1, max(0.03, u)))
        cv2.rectangle(P, (x - 22, top), (x + 22, y1), bgr(heat(u)), -1, cv2.LINE_AA)
        cv2.rectangle(P, (x - 22, y0), (x + 22, y1), bgr(GREY), 2, cv2.LINE_AA)
        label(P, nm, x, y1 + 40, 24, WHITE); label(P, 'SUHU', x, y0 - 26, 22, GREY)

def molecule(P, cx, cy, phi, hv, s=1.0):
    oc = mix((235, 70, 70), (255, 170, 50), hv)
    if hv > 0.15: disc(P, cx, cy, 38 * s + 5 * math.sin(cx + hv * 9), mix(NAVY, ORANGE, hv * 0.8), 3)
    hs = []
    for sg in (1, -1):
        a = math.radians(phi + 52 * sg); hs.append((cx + 46 * s * math.cos(a), cy + 46 * s * math.sin(a)))
    for h in hs: ln(P, (cx, cy), h, (235, 235, 245), 3)
    disc(P, cx, cy, 22 * s, oc)
    for h in hs: disc(P, h[0], h[1], 12 * s, (245, 245, 250))

def field_arrow(P, x, y, e):
    """panah medan listrik: e dalam [-1,1] (atas/bawah)."""
    L = 90 * e; ln(P, (x, y + L), (x, y - L), CYAN, 8)
    d = 1 if e > 0 else -1
    if abs(e) > 0.12: poly(P, [(x, y - L), (x - 20, y - L + d * 26), (x + 20, y - L + d * 26)], CYAN)

def sine(P, x0, x1, y, amp, wl, ph, col, th=5, fade=None):
    xs = np.arange(x0, x1, 4.0); ys = y + amp * np.sin(2 * np.pi * (xs - ph) / wl)
    if fade is None:
        cv2.polylines(P, [np.stack([xs, ys], 1).astype(np.int32)], False, bgr(col), th, cv2.LINE_AA)
    else:
        for k in range(len(xs) - 1):
            a = fade(xs[k]); c = mix(NAVY, col, a)
            if a > 0.03: cv2.line(P, (int(xs[k]), int(ys[k])), (int(xs[k + 1]), int(ys[k + 1])), bgr(c), max(1, int(th * (0.4 + 0.6 * a))), cv2.LINE_AA)

def steam(P, cx, y, t, n=3, a=0.6):
    for k in range(n):
        x0 = cx + (k - (n - 1) / 2) * 60; pts = []
        for j in range(24):
            yy = y - j * 7; pts.append((x0 + 12 * math.sin(j * 0.45 - t * 3 + k * 1.7) * (0.4 + j / 24), yy))
        cv2.polylines(P, [np.array(pts, np.int32)], False, bgr(mix(NAVY, (235, 240, 250), a * (0.5 + 0.5 * math.sin(t * 2 + k)))), 4, cv2.LINE_AA)

# ---------------------------------------------------------------- adegan
def a_kompor(P, tl, dur):
    wh = ease(tl / 2.2) * 0.95; fh = ease((tl - 1.6) / 3.2) * 0.75
    label(P, 'CARA LAMA', 190, 60, 40, YELLOW)
    cv2.rectangle(P, (110, 560), (570, 596), bgr((70, 78, 98)), -1)
    for k in range(5):
        fx = 170 + k * 55; fl = 40 + 14 * math.sin(tl * 9 + k * 1.9)
        poly(P, [(fx - 18, 560), (fx, 560 - fl * 2.1), (fx + 18, 560)], ORANGE); poly(P, [(fx - 9, 560), (fx, 560 - fl * 1.3), (fx + 9, 560)], YELLOW)
    for k in range(6):
        u = (tl * 0.9 + k / 6) % 1.0; ax = 160 + k * 52
        if u < 0.9: poly(P, [(ax, 470 - u * 80), (ax - 13, 490 - u * 80), (ax + 13, 490 - u * 80)], mix(ORANGE, RED, 0.3))
    bowl(P, 340, 320, 420, 170, wh, fh)
    label(P, 'WADAH', 110, 215, 28, WHITE); ln(P, (150, 235), (190, 300), WHITE, 2)
    label(P, 'panas masuk dari luar', 340, 625, 28, GREY, ease(tl / 1.0))
    bars(P, wh, fh)

def a_gelombang(P, tl, dur):
    cv2.rectangle(P, (30, 150), (700, 570), bgr((60, 70, 100)), 4, cv2.LINE_AA)
    cv2.rectangle(P, (30, 270), (86, 400), bgr((200, 205, 215)), -1); label(P, 'MAGNETRON', 88, 130, 24, GREY)
    ph = tl * 330; fh = ease((tl - 0.9) / 3.5) * 0.9; wh = ease((tl - 3) / 6) * 0.07
    bowl(P, 400, 440, 330, 120, wh, fh, wall=22)
    cv2.rectangle(P, (190, 558), (610, 568), bgr((200, 205, 215)), -1)
    for k, y in enumerate((300, 345, 390)):
        def fade(x, k=k):
            a = min(1.0, (x - 86) / 60) * (0.75 + 0.25 * math.sin(tl * 3 + k))
            return a * (0.65 if x > 560 else 1.0)
        sine(P, 90, 690, y, 18, 70, ph + k * 25, CYAN, 5, fade)
    label(P, 'gelombang mikro  2,45 GHz', 370, 200, 30, CYAN)
    if fh > 0.2: steam(P, 400, 440 - 0, tl, 3, 0.45 * min(1, fh))
    label(P, 'wadah tetap dingin', 370, 618, 28, mix(BLUE, WHITE, 0.4), ease((tl - 1.5) / 0.8))
    bars(P, wh, fh)

def _grid(rows, cols, x0, y0, dx, dy): return [(x0 + c * dx + (dx / 2 if r % 2 else 0), y0 + r * dy) for r in range(rows) for c in range(cols)]

def a_molekul(P, tl, dur):
    om = 2 * math.pi * 1.4; e = math.sin(om * tl)
    label(P, 'ZOOM: DI DALAM MAKANAN', 330, 55, 34, YELLOW)
    sine(P, 40, 640, 140, 30, 150, tl * 200, CYAN, 4)
    disc(P, 640, 140 + 30 * math.sin(2 * math.pi * (640 - tl * 200) / 150), 10, WHITE)
    pts = _grid(3, 4, 150, 280, 150, 120)
    hv = ease(tl / 5.0) * 0.8
    for k, (x, y) in enumerate(pts):
        lag = 0.25 * math.sin(k * 2.3); phi = -90 * math.tanh(2.6 * math.sin(om * tl - lag)) + 0
        jit = hv * 4; molecule(P, x + jit * math.sin(tl * 23 + k), y + jit * math.cos(tl * 19 + k * 2), phi, hv, 1.15)
    ex, ey = 820, 330; ln(P, (ex - 80, ey - 130), (ex - 80, ey + 130), (60, 70, 100), 2)
    field_arrow(P, ex, ey, math.tanh(2.6 * e))
    label(P, 'medan listrik', ex, ey + 150, 26, CYAN); label(P, 'bolak-balik', ex, ey + 184, 26, CYAN)
    label(P, 'molekul air ikut berputar', 330, 610, 32, WHITE, ease(tl / 0.8))

def a_banding(P, tl, dur):
    om = 2 * math.pi * 1.4; hv = ease(tl / 3.0) * 0.95
    ln(P, (PW / 2, 100), (PW / 2, 580), GREY, 2)
    label(P, 'MAKANAN', 245, 55, 34, mix(ORANGE, WHITE, 0.2)); label(P, 'WADAH KACA', 735, 55, 34, mix(BLUE, WHITE, 0.3))
    for k, (x, y) in enumerate(_grid(3, 3, 110, 230, 130, 130)):
        phi = -90 * math.tanh(2.6 * math.sin(om * tl - 0.25 * math.sin(k * 2.3))); jit = hv * 5
        molecule(P, x + jit * math.sin(tl * 23 + k), y + jit * math.cos(tl * 19 + k * 2), phi, hv, 0.95)
    steam(P, 245, 120, tl, 3, 0.4 * hv)
    gp = _grid(4, 4, 600, 190, 95, 100)
    for k, p in enumerate(gp):
        for q in gp[k + 1:]:
            if math.hypot(p[0] - q[0], p[1] - q[1]) < 112: ln(P, p, q, (90, 110, 160), 3)
    for k, p in enumerate(gp): disc(P, p[0] + math.sin(tl * 5 + k), p[1] + math.cos(tl * 4 + k), 13, mix(BLUE, WHITE, 0.2))
    label(P, 'berputar, bergesekan, panas', 245, 600, 26, mix(ORANGE, WHITE, 0.3), ease((tl - 1.0) / 0.8))
    label(P, 'terkunci, tidak berputar', 735, 600, 26, mix(BLUE, WHITE, 0.5), ease((tl - 1.0) / 0.8))

def a_merambat(P, tl, dur):
    fh = 0.9; wh = 0.06 + ease((tl - 0.6) / 5.0) * 0.42
    bowl(P, 340, 380, 460, 200, wh, fh, wall=30)
    steam(P, 340, 370, tl, 4, 0.55)
    for k in range(8):
        u = (tl * 0.7 + k / 8) % 1.0; ang = math.radians(18 + k * 20.5); rr = 0.45 + 0.55 * u
        x, y = 340 + math.cos(ang) * 230 * rr, 380 + math.sin(ang) * 200 * rr
        disc(P, x, y, 7, mix(YELLOW, ORANGE, u))
    label(P, 'panas dari makanan', 340, 190, 32, mix(ORANGE, WHITE, 0.3), ease(tl / 0.8))
    label(P, 'merambat ke wadah', 340, 230, 32, WHITE, ease((tl - 0.8) / 0.8))
    bars(P, wh, fh)

def a_baki(P, tl, dur):
    """Baki bibit bergeser kiri-kanan, cakar mengambil bibit di titik berbeda lalu menancapkannya ke lumpur (v3.3)."""
    GREEN, DG, STEEL, MUD = (70, 185, 80), (30, 110, 50), (190, 198, 210), (92, 66, 44)
    ox = lambda t: 150 * math.sin(2 * math.pi * t / 4.5)
    cx0 = 480; c = cx0 + ox(tl); y0, y1 = 120, 240
    label(P, 'BAKI BERGESER KE SAMPING', PW / 2, 50, 32, YELLOW, ease(tl / 0.5))
    # lumpur
    cv2.rectangle(P, (0, 480), (PW, PH), bgr(MUD), -1)
    for k in range(14):
        cv2.line(P, (k * 75 + 20, 500 + (k % 3) * 22), (k * 75 + 80, 500 + (k % 3) * 22), bgr(mix(MUD, (150, 110, 70), 0.6)), 3, cv2.LINE_AA)
    # baki + bibit
    cv2.rectangle(P, (int(c - 310), y0), (int(c + 310), y1), bgr(GREEN), -1)
    for k in range(0, 620, 14):
        x = int(c - 305 + k); cv2.line(P, (x, y0), (x + int(4 * math.sin(k)), y0 - 26 - (k * 7) % 11), bgr(mix(GREEN, WHITE, 0.2)), 3, cv2.LINE_AA)
    cv2.rectangle(P, (int(c - 310), y1), (int(c + 310), y1 + 14), bgr(GREY), -1)
    # bekas ambilan (ikut bergeser bersama baki)
    k = 0
    while 0.2 + 0.8 * k <= tl:
        tp = 0.2 + 0.8 * k; xn = c + (cx0 - (cx0 + ox(tp)))
        if c - 300 < xn < c + 300: cv2.rectangle(P, (int(xn - 15), y1 - 20), (int(xn + 15), y1), bgr(DG), -1)
        k += 1
    # panah arah gerak baki
    d = math.cos(2 * math.pi * tl / 4.5); sg = 1 if d >= 0 else -1; al = ease(tl / 0.6) * min(1.0, abs(d) * 2.5)
    if al > 0.05:
        for xa in (140, 820):
            col = mix(NAVY, YELLOW, al); ln(P, (xa - 50 * sg, 60), (xa + 50 * sg, 60), col, 8)
            poly(P, [(xa + 62 * sg, 60), (xa + 28 * sg, 40), (xa + 28 * sg, 80)], col)
    # cakar: u = fase siklus
    u = ((tl - 0.2) / 0.8) % 1.0 if tl >= 0.2 else 0.0
    if u < 0.5: yy = y1 + 12 + 238 * ease(u / 0.5)
    else: yy = y1 + 12 + 238 * (1 - ease((u - 0.5) / 0.5)) if u > 0.6 else y1 + 250
    carry = 0.05 < u < 0.52 and tl >= 0.2
    ln(P, (cx0, yy - 150), (cx0, yy), STEEL, 12)
    for off in (-10, 10): ln(P, (cx0 + off, yy), (cx0 + off, yy + 26), STEEL, 6)
    disc(P, cx0, yy - 150, 14, mix(STEEL, WHITE, 0.3))
    if carry:
        for q in (-9, 0, 9): ln(P, (cx0 + q, yy + 18), (cx0 + q * 1.6, yy - 20), GREEN, 4)
    # bibit tertanam bergeser ke kiri (mesin maju)
    k = 0
    while 0.2 + 0.8 * k + 0.4 <= tl:
        tpl = 0.2 + 0.8 * k + 0.4; x = cx0 - 95 * (tl - tpl) - 6
        if x > 30:
            for q in (-8, 0, 8): ln(P, (x + q * 0.5, 484), (x + q * 1.4, 442), GREEN, 4)
        k += 1
    label(P, 'CAKAR', cx0 + 100, 330, 28, WHITE, ease((tl - 0.4) / 0.6)); ln(P, (cx0 + 40, 340), (cx0 + 14, yy - 60 if yy > 300 else 330), WHITE, 2)
    label(P, 'ambil di titik berbeda', PW / 2, 585, 28, mix(YELLOW, WHITE, 0.3), ease((tl - 1.4) / 0.7))

GREEN, DGREEN, STEELC, MUDC = (70, 185, 80), (30, 110, 50), (190, 198, 210), (92, 66, 44)
TAN = (214, 178, 120)

def _mud(P, y0=480):
    cv2.rectangle(P, (0, y0), (PW, PH), bgr(MUDC), -1)

def _seedling(P, x, ybase, h=40, th=4, col=GREEN):
    for q in (-8, 0, 8): ln(P, (x + q * 0.4, ybase), (x + q * 1.5, ybase - h + abs(q)), col, th)

def a_bibit(P, tl, dur):
    """Bibit tumbuh di baki dari hari 0 sampai 14; akar saling mengait seperti tikar (v3.3)."""
    g = ease(tl / 3.2); day = int(round(14 * g))
    label(P, 'BIBIT DI BAKI SEMAI', PW / 2, 48, 32, YELLOW, ease(tl / 0.4))
    label(P, f'HARI {day}', 150, 110, 40, mix(WHITE, YELLOW, g))
    cv2.rectangle(P, (60, 470), (900, 570), bgr(MUDC), -1)
    cv2.rectangle(P, (60, 470), (900, 570), bgr(GREY), 4)
    n = 22
    for k in range(n):
        x = 90 + k * (780 / (n - 1)); hgt = 18 + 215 * g * (0.82 + 0.18 * math.sin(k * 1.7))
        for q in (-9, 0, 9):
            ln(P, (x + q * 0.3, 470), (x + q * (0.6 + 1.6 * g) + 5 * math.sin(k + q), 470 - hgt + abs(q) * 1.5), mix(GREEN, WHITE, 0.12), 4)
        rl = 25 + 85 * g
        for q in (-6, 0, 6):
            ln(P, (x + q * 0.4, 470), (x + q * 2.2 * g + 7 * math.sin(k * 2.1 + q), 470 + rl), TAN, 2)
    wv = ease((tl - 2.4) / 1.4)
    if wv > 0.02:
        for r in range(3):
            xs = np.arange(90, 870, 5.0); ys = 515 + r * 17 + 6 * np.sin(xs / 17 + r * 1.9)
            n_show = int(len(xs) * wv)
            if n_show > 1: cv2.polylines(P, [np.stack([xs[:n_show], ys[:n_show]], 1).astype(np.int32)], False, bgr(mix(MUDC, TAN, 0.9)), 3, cv2.LINE_AA)
    label(P, 'DAUN', 800, 250, 26, WHITE, ease((tl - 1.0) / 0.5)); label(P, 'AKAR', 800, 600, 26, TAN, ease((tl - 1.0) / 0.5))
    label(P, 'akar saling mengait seperti tikar', PW / 2, 612, 28, mix(YELLOW, WHITE, 0.3), ease((tl - 3.0) / 0.6))

def _claw(P, tip, ang, gap, col=STEELC, ln_len=120):
    """cakar dua gigi: tip=(x,y) ujung, ang=derajat arah batang (90 = tegak ke atas dari ujung)."""
    a = math.radians(ang); dx, dy = math.cos(a), -math.sin(a)
    top = (tip[0] + dx * ln_len, tip[1] + dy * ln_len)
    ln(P, tip, top, col, 12); disc(P, top[0], top[1], 14, mix(col, WHITE, 0.3))
    nx, ny = -dy, dx
    for sg in (-1, 1):
        ln(P, (tip[0] + nx * gap * sg + dx * 26, tip[1] + ny * gap * sg + dy * 26), (tip[0] + nx * gap * sg * 0.35, tip[1] + ny * gap * sg * 0.35), col, 6)

def a_cakar(P, tl, dur):
    """Satu siklus lambat: 1 JEPIT, 2 TANCAP, 3 LEPAS; lalu berulang cepat (v3.3)."""
    T1 = 4.4; C = 1.1
    u = tl / T1 if tl < T1 else ((tl - T1) / C) % 1.0
    ph = 'a' if tl < T1 else 'b'
    P0, P1 = (260, 235), (560, 482)
    # tray + lumpur
    cv2.rectangle(P, (60, 120), (470, 205), bgr(GREEN), -1); cv2.rectangle(P, (60, 205), (470, 222), bgr(GREY), -1)
    for k in range(0, 410, 13): ln(P, (66 + k, 120), (66 + k + 3, 96 - (k * 5) % 9), mix(GREEN, WHITE, 0.2), 3)
    _mud(P)
    # posisi ujung cakar
    if u < 0.25: tip = P0; gap = 26 - 20 * ease(u / 0.2)
    elif u < 0.62:
        v = ease((u - 0.25) / 0.37); tip = (P0[0] + (P1[0] - P0[0]) * v, P0[1] + (P1[1] - P0[1]) * v); gap = 6
    elif u < 0.78: tip = P1; gap = 6 + 20 * ease((u - 0.62) / 0.16)
    else:
        v = ease((u - 0.78) / 0.22); tip = (P1[0] + (P0[0] - P1[0]) * v, P1[1] + (P0[1] - P1[1]) * v - 0); gap = 26
    ang = 90 - 20 * (tip[0] - P0[0]) / (P1[0] - P0[0])
    # bibit tertanam (bergeser ke kiri tiap siklus)
    tps = [T1 * 0.7] + [T1 + (j + 0.7) * C for j in range(40)]
    for tp in tps:
        if tl >= tp:
            x = P1[0] - 64 * (tl - tp) / C if ph == 'b' or tp > T1 else P1[0] - 0
            if tp == tps[0] and tl > T1: x = P1[0] - 64 * (tl - tp) / C
            if x > 25: _seedling(P, x, 486, 44)
    carry = 0.08 < u < 0.64 and tl >= 0
    # batang pendorong kuning saat lepas
    push = 0.62 < u < 0.78
    _claw(P, tip, ang, gap)
    if carry: _seedling(P, tip[0], tip[1] + 16, 44, 4)
    if push:
        a = math.radians(ang); dx, dy = math.cos(a), -math.sin(a)
        ln(P, (tip[0] + dx * 45, tip[1] + dy * 45), (tip[0] + dx * 8, tip[1] + dy * 8), YELLOW, 6)
    # label tahap
    names = ['1 JEPIT', '2 TANCAP', '3 LEPAS']
    cur = 0 if (u < 0.25) else (1 if u < 0.62 else 2)
    if ph == 'b': cur = 0 if u < 0.25 else (1 if u < 0.62 else 2)
    for k, nm in enumerate(names):
        x = 190 + k * 290; on = (k == cur)
        cv2.rectangle(P, (x - 110, 20), (x + 110, 74), bgr(mix(NAVY, YELLOW, 0.95) if on else (40, 50, 80)), -1, cv2.LINE_AA)
        label(P, nm, x, 47, 28, NAVY if on else GREY)
    if ph == 'b': label(P, 'BERULANG PULUHAN KALI / MENIT', PW / 2, 600, 28, mix(ORANGE, WHITE, 0.3), ease((tl - T1) / 0.5))
    else: label(P, 'cakar besi kecil + batang pendorong', PW / 2, 600, 26, mix(YELLOW, WHITE, 0.3), ease((tl - 0.6) / 0.6))

def a_pelampung(P, tl, dur):
    """Pelampung meluncur di atas lumpur bergelombang, meninggalkan permukaan rata; bibit tertanam sama dalam (v3.3)."""
    sp = 95; fx0 = 360; yb = 470
    def prof(x):
        if x >= fx0 + 110: return yb + 17 * math.sin((x + sp * tl) / 38) + 9 * math.sin((x + sp * tl) / 15)
        if x <= fx0 - 20: return yb
        w = (x - (fx0 - 20)) / 130.0; return yb + w * (17 * math.sin((x + sp * tl) / 38) + 9 * math.sin((x + sp * tl) / 15)) * 0.2
    pts = [(x, prof(x)) for x in range(0, PW + 1, 6)]
    poly(P, pts + [(PW, PH), (0, PH)], MUDC)
    ln(P, (0, yb), (PW, yb), mix(BLUE, WHITE, 0.2), 1)
    # badan mesin + pelampung
    cv2.rectangle(P, (fx0 - 20, 270), (fx0 + 360, 400), bgr((70, 90, 70)), -1); cv2.rectangle(P, (fx0 - 20, 270), (fx0 + 360, 400), bgr(GREY), 3)
    cv2.rectangle(P, (fx0 - 80, yb - 36), (fx0 + 140, yb - 4), bgr((190, 200, 60)), -1, cv2.LINE_AA)
    poly(P, [(fx0 + 140, yb - 36), (fx0 + 190, yb - 4), (fx0 + 140, yb - 4)], (190, 200, 60))
    ln(P, (fx0 + 20, 400), (fx0 + 20, yb - 36), GREY, 6)
    label(P, 'PELAMPUNG', fx0 - 80, 190, 30, YELLOW, ease((tl - 0.3) / 0.5)); ln(P, (fx0 - 40, 215), (fx0 - 20, yb - 40), YELLOW, 2)
    label(P, 'lumpur bergelombang', 790, 395, 26, WHITE, ease(tl / 0.5)); label(P, 'lumpur rata', 150, 395, 26, WHITE, ease((tl - 1.0) / 0.5))
    # bibit tertanam di zona rata, ikut bergeser ke kiri
    for k in range(12):
        tp = 2.6 + 0.8 * k
        if tl >= tp:
            x = 300 - sp * (tl - tp)
            if x > 25: _seedling(P, x, yb + 5, 44)
    dl = ease((tl - 3.2) / 0.6)
    if dl > 0.02:
        ln(P, (20, yb + 5), (PW - 20, yb + 5), mix(NAVY, YELLOW, dl), 3)
        label(P, 'KEDALAMAN SAMA', 150, 545, 30, mix(NAVY, YELLOW, dl) if dl < 1 else YELLOW, dl)

def _person(P, x, y, s=1.0, col=(235, 235, 245)):
    disc(P, x, y - 22 * s, 8 * s, col); ln(P, (x, y - 12 * s), (x, y + 14 * s), col, 4); ln(P, (x, y - 4 * s), (x - 10 * s, y + 8 * s), col, 3); ln(P, (x, y - 4 * s), (x + 10 * s, y + 8 * s), col, 3)
    ln(P, (x, y + 14 * s), (x - 8 * s, y + 32 * s), col, 3); ln(P, (x, y + 14 * s), (x + 8 * s, y + 32 * s), col, 3)

def a_baris(P, tl, dur):
    """A: tampak atas, mesin menanam beberapa baris sekaligus dengan jarak rapi. B: banding manual vs mesin (perkiraan) (v3.3)."""
    TA = 3.9
    def part_a(Q, tl):
        cv2.rectangle(Q, (40, 20), (PW - 40, PH - 20), bgr((50, 80, 60)), -1)
        label(Q, 'TAMPAK ATAS', PW / 2, 50, 30, YELLOW, ease(tl / 0.4))
        rows = [PW / 2 + dx for dx in (-225, -75, 75, 225)]; my = 220; spc = 52
        off = (tl * 70) % spc
        for rx in rows:
            for j in range(0, 12):
                y = my + 90 + j * spc + off
                if y < PH - 40: disc(Q, rx, y, 8, mix(GREEN, WHITE, 0.15))
        cv2.rectangle(Q, (int(PW / 2 - 300), my - 60), (int(PW / 2 + 300), my + 40), bgr((70, 150, 80)), -1, cv2.LINE_AA)
        cv2.rectangle(Q, (int(PW / 2 - 300), my - 60), (int(PW / 2 + 300), my + 40), bgr(GREY), 3, cv2.LINE_AA)
        for rx in rows: disc(Q, rx, my + 52, 11, STEELC)
        label(Q, 'BEBERAPA BARIS SEKALIGUS', PW / 2, 105, 30, WHITE, ease((tl - 0.2) / 0.5))
        j = ease((tl - 2.0) / 0.5)
        if j > 0.02:
            ln(Q, (rows[1], 480), (rows[2], 480), mix(NAVY, YELLOW, j), 4)
            poly(Q, [(rows[1], 480), (rows[1] + 18, 470), (rows[1] + 18, 490)], mix(NAVY, YELLOW, j)); poly(Q, [(rows[2], 480), (rows[2] - 18, 470), (rows[2] - 18, 490)], mix(NAVY, YELLOW, j))
            label(Q, 'JARAK RAPI', PW / 2, 520, 30, YELLOW, j)
    def part_b(Q, tl):
        label(Q, 'PERKIRAAN PER HEKTARE', PW / 2, 50, 30, GREY, ease(tl / 0.4))
        label(Q, 'MANUAL', 150, 180, 34, WHITE, ease(tl / 0.4))
        g1 = ease((tl - 0.2) / 1.6)
        cv2.rectangle(Q, (60, 230), (int(60 + 840 * g1), 285), bgr(RED), -1, cv2.LINE_AA)
        for k in range(14):
            if k / 14 < g1: _person(Q, 90 + k * 58, 340, 0.8, (235, 235, 245))
        label(Q, 'belasan orang, seharian', 450, 420, 28, mix(RED, WHITE, 0.4), ease((tl - 1.2) / 0.5))
        label(Q, 'MESIN', 130, 470, 34, WHITE, ease((tl - 1.6) / 0.4))
        g2 = ease((tl - 1.9) / 1.0)
        cv2.rectangle(Q, (60, 515), (int(60 + 270 * g2), 570), bgr((60, 200, 110)), -1, cv2.LINE_AA)
        label(Q, 'beberapa jam', 440, 543, 28, mix((60, 200, 110), WHITE, 0.4), ease((tl - 2.6) / 0.5))
    part_a(P, tl)
    w = ease((tl - TA) / 0.4)
    if w > 0.01:
        Q = _bg().copy(); part_b(Q, max(0.0, tl - TA))
        P[:] = (P.astype(np.float32) * (1 - w) + Q.astype(np.float32) * w).astype(np.uint8)

_DRAW = dict(kompor=a_kompor, gelombang=a_gelombang, molekul=a_molekul, banding=a_banding, merambat=a_merambat, baki=a_baki, bibit=a_bibit, cakar=a_cakar, pelampung=a_pelampung, baris=a_baris)

# ---------------------------------------------------------------- integrasi penegasan visual gambar
_IMAGE_EMPHASIS_MODES = ('flow', 'wave_filter', 'compare_bar', 'gauge_particles', 'dual_state', 'steps_meter')

@lru_cache(maxsize=120)
def _callout_badge(title: str, note: str, acc_tuple):
    title = (title or "").strip().upper()
    note = (note or "").strip()
    ft = F(FB, 30)
    fn = F(FM, 23)
    tw = int(ft.getlength(title)) if title else 0
    nw = int(fn.getlength(note)) if note else 0
    bw = max(240, min(860, max(tw, nw) + 64))
    bh = 94 if (title and note) else 62
    pad = 12
    im = Image.new('RGBA', (bw + 2 * pad, bh + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle(
        (pad, pad, pad + bw, pad + bh),
        radius=22,
        fill=(10, 14, 24, 178),
        outline=tuple(acc_tuple) + (235,),
        width=3,
    )
    d.rounded_rectangle(
        (pad + 16, pad + 16, pad + 23, pad + bh - 16),
        radius=4,
        fill=tuple(acc_tuple) + (255,),
    )
    if title and note:
        d.text((pad + 38, pad + 30), title, font=ft, fill=tuple(acc_tuple) + (255,), anchor='lm')
        d.text((pad + 38, pad + 66), note, font=fn, fill=(242, 245, 252, 255), anchor='lm')
    else:
        txt = title or note
        d.text((pad + 38, pad + bh // 2), txt, font=ft, fill=(255, 255, 255, 255), anchor='lm')
    return np.array(im)

def _draw_image_emphasis(fr, kind: str, sc: dict, tl: float, dur: float):
    """Tegaskan bagian gambar secara transparan sesuai penjelasan scene (tanpa menutupi foto)."""
    k = ease(tl / 0.35) * ease((dur - tl) / 0.30)
    if k <= 0.01:
        return fr
    acc = tuple(int(c) for c in ST.accent)
    acc_bgr = bgr(acc)
    spec = sc.get('anim_spec') or {}
    if not isinstance(spec, dict):
        spec = {}
    title = str(spec.get('title') or '').strip()
    note = str(spec.get('note') or '').strip()

    fx, fy = W // 2, 720
    rx, ry = 330, 235

    yy, xx = np.mgrid[0:H:4, 0:W:4].astype(np.float32)
    d2 = ((xx - fx / 4.0) / (rx / 4.0 * 1.25)) ** 2 + ((yy - fy / 4.0) / (ry / 4.0 * 1.25)) ** 2
    spot = np.exp(-1.6 * d2) * (0.14 * k)
    spot_u = cv2.resize(spot, (W, H), interpolation=cv2.INTER_LINEAR)[..., None]
    fr_f = fr.astype(np.float32)
    fr_f = np.clip(fr_f * (1.0 + spot_u) + np.array(acc_bgr, np.float32) * (spot_u * 0.18), 0, 255)
    out = fr_f.astype(np.uint8)

    ov = np.zeros_like(out)
    pulse = 0.5 + 0.5 * math.sin(tl * 4.5)
    grow = ease(min(1.0, tl / 0.45))
    bx0 = int(fx - rx * (0.88 + 0.12 * grow))
    bx1 = int(fx + rx * (0.88 + 0.12 * grow))
    by0 = int(fy - ry * (0.88 + 0.12 * grow))
    by1 = int(fy + ry * (0.88 + 0.12 * grow))
    clen = 46

    for (cx_, cy_, sx, sy) in (
        (bx0, by0, 1, 1),
        (bx1, by0, -1, 1),
        (bx0, by1, 1, -1),
        (bx1, by1, -1, -1),
    ):
        cv2.line(ov, (cx_, cy_), (cx_ + sx * clen, cy_), acc_bgr, 4, cv2.LINE_AA)
        cv2.line(ov, (cx_, cy_), (cx_, cy_ + sy * clen), acc_bgr, 4, cv2.LINE_AA)

    if kind == 'wave_filter':
        scan_u = 0.5 - 0.5 * math.cos(tl * 2.6)
        sy_pos = int(by0 + 24 + (by1 - by0 - 48) * scan_u)
        cv2.line(ov, (bx0 + 18, sy_pos), (bx1 - 18, sy_pos), acc_bgr, 3, cv2.LINE_AA)
        cv2.line(ov, (bx0 + 36, sy_pos), (bx1 - 36, sy_pos), (255, 255, 255), 1, cv2.LINE_AA)

    elif kind == 'flow':
        span = (bx1 - bx0 - 120)
        for j in range(3):
            prog = ((tl * 0.75 + j * 0.33) % 1.0)
            ax = int(bx0 + 60 + prog * span)
            fade_a = math.sin(math.pi * prog)
            col_a = tuple(int(c * fade_a) for c in acc_bgr)
            cv2.line(ov, (ax - 22, fy - 18), (ax + 12, fy), col_a, 4, cv2.LINE_AA)
            cv2.line(ov, (ax - 22, fy + 18), (ax + 12, fy), col_a, 4, cv2.LINE_AA)

    elif kind == 'gauge_particles':
        for j in range(2):
            prog = ((tl * 0.65 + j * 0.5) % 1.0)
            rad = int(32 + prog * 165)
            fade_r = (1.0 - prog) * 0.85
            col_r = tuple(int(c * fade_r) for c in acc_bgr)
            cv2.circle(ov, (fx, fy), rad, col_r, 3, cv2.LINE_AA)
        cv2.circle(ov, (fx, fy), int(10 + 4 * pulse), acc_bgr, -1, cv2.LINE_AA)

    else:
        rad = int(76 + 8 * pulse)
        cv2.circle(ov, (fx, fy), rad, acc_bgr, 3, cv2.LINE_AA)
        cv2.circle(ov, (fx, fy), 9, (255, 255, 255), -1, cv2.LINE_AA)

    if title or note:
        badge_y = 335
        anchor_y = by0 + 18
        cv2.circle(ov, (fx, anchor_y), 7, acc_bgr, -1, cv2.LINE_AA)
        cv2.circle(ov, (fx, anchor_y), 13, acc_bgr, 2, cv2.LINE_AA)
        cv2.line(ov, (fx, badge_y + 42), (fx, anchor_y - 12), acc_bgr, 2, cv2.LINE_AA)

    out = cv2.addWeighted(out, 1.0, ov, 0.88 * k, 0)

    if title or note:
        spr_b = _callout_badge(title, note, acc)
        overlay(out, spr_b, W / 2, 335, 0.94 + 0.06 * grow, k)

    return out

def draw(fr, i, t):
    sc = ST.S[i]; kind = sc.get('anim')
    if not kind: return fr
    ST._cur_scene_idx = i
    inf = ST.INFO[i]; at = float(sc.get('anim_at', 0)); tl = t - inf['start'] - at; dur = inf['end'] - inf['start'] - at
    if tl < 0: return fr
    if kind in _IMAGE_EMPHASIS_MODES:
        return _draw_image_emphasis(fr, kind, sc, max(0.0, tl), dur)
    if kind not in _DRAW: raise ValueError(f"anim '{kind}' tidak ada. Pilihan: {list(_DRAW)}")
    k = ease(tl / 0.35) * ease((dur - tl) / 0.3)
    if k <= 0.01: return fr
    P = _bg().copy(); _DRAW[kind](P, max(0.0, tl), dur)
    m, e = _mask(); reg = fr[PY:PY + PH, PX:PX + PW].astype(np.float32)
    a = (m * 0.94 * k)[..., None]
    out = reg * (1 - a) + P.astype(np.float32) * a
    eb = (e * k)[..., None]; out = out * (1 - eb) + np.array(bgr(ST.accent), np.float32) * eb
    fr[PY:PY + PH, PX:PX + PW] = out.astype(np.uint8)
    return fr

def is_active(i, t):
    """True bila animasi penjelas / diagram mini / callout badge sedang tampil di adegan i."""
    sc = ST.S[i]; kind = sc.get('anim')
    if not kind: return False
    valid = set(_DRAW) | set(globals().get('_IMAGE_EMPHASIS_MODES', ()))
    if kind not in valid: return False
    inf = ST.INFO[i]; at = float(sc.get('anim_at', 0))
    tl = t - inf['start'] - at; dur = inf['end'] - inf['start'] - at
    return 0.0 <= tl <= dur

def sfx_events():
    """Bunyi halus saat penegasan visual gambar atau animasi penjelas muncul."""
    ev = []
    for i, sc in enumerate(ST.S):
        k = sc.get('anim')
        if not k:
            continue
        t0 = ST.INFO[i]['start'] + float(sc.get('anim_at', 0))
        if k in _IMAGE_EMPHASIS_MODES:
            ev.append((t0, 'blip', 0.35))
        elif k in _DRAW:
            ev.append((t0 + 0.2, 'blip', 0.45))
    return ev
