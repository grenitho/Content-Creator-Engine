"""Visual: kamera, 5 bingkai (full/split/cards/phone/comic), 6 bahasa gerak, transisi."""
from .base import *
from . import fx as X

# ====================================================================== kamera
def cam_view(base, c0, c1, e, zmul, dx, dy, ow, oh, cubic=False):
    cx = c0[0] + (c1[0] - c0[0]) * e; cy = c0[1] + (c1[1] - c0[1]) * e
    z = max(1.0, (c0[2] + (c1[2] - c0[2]) * e) * zmul)
    ww = W / z; hh = ww * oh / ow
    if hh > H: hh = H; ww = hh * ow / oh
    left = min(max(cx * W - ww / 2, 0), W - ww) + dx
    top = min(max(cy * H - hh / 2, 0), H - hh) + dy
    s = ow / ww
    M = np.float32([[s, 0, -left * s], [0, s, -top * s]])
    return cv2.warpAffine(base, M, (ow, oh), flags=cv2.INTER_CUBIC if cubic else cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REFLECT)

def ease(kind, p):
    p = min(1, max(0, p))
    if kind == 'lin': return p
    if kind == 'pan': return smooth((p - 0.68) / 0.30)
    return 0.3 * p + 0.7 * smooth(p)

# preset kamera per bahasa gerak: ((cx,cy,z),(cx,cy,z),ease)
PRESETS = {
    'kenburns': [((0.5, 0.5, 1.0), (0.5, 0.62, 1.30), 'ease'), ((0.30, 0.5, 1.45), (0.70, 0.5, 1.45), 'pan'),
                 ((0.5, 0.45, 1.5), (0.5, 0.5, 1.0), 'ease'), ((0.5, 0.5, 1.2), (0.5, 0.5, 1.2), 'lin'),
                 ((0.7, 0.5, 1.45), (0.30, 0.5, 1.45), 'pan'), ((0.5, 0.60, 1.0), (0.5, 0.4, 1.35), 'ease')],
    'snap': [((0.5, 0.5, 1.0), (0.5, 0.5, 1.10), 'lin'), ((0.45, 0.5, 1.15), (0.55, 0.5, 1.15), 'lin'),
             ((0.5, 0.55, 1.05), (0.5, 0.48, 1.12), 'lin')],
    'whip': [((0.25, 0.5, 1.4), (0.75, 0.5, 1.4), 'ease'), ((0.75, 0.5, 1.4), (0.25, 0.5, 1.4), 'ease')],
    'kinetic': [((0.45, 0.5, 1.05), (0.55, 0.5, 1.2), 'lin'), ((0.55, 0.45, 1.2), (0.45, 0.55, 1.05), 'lin')],
    'stopmotion': [((0.5, 0.5, 1.0), (0.5, 0.58, 1.22), 'lin'), ((0.4, 0.5, 1.2), (0.6, 0.5, 1.2), 'lin'),
                   ((0.5, 0.5, 1.25), (0.5, 0.5, 1.0), 'lin')],
    'cinematic': [((0.5, 0.52, 1.0), (0.5, 0.48, 1.18), 'lin'), ((0.5, 0.5, 1.2), (0.5, 0.5, 1.02), 'lin'),
                  ((0.42, 0.5, 1.1), (0.58, 0.5, 1.1), 'lin')],
}
MOTION = {  # TR = durasi transisi (detik), trans = urutan transisi
    'kenburns': dict(TR=0.30, trans=['glitch', 'zoom', 'flash', 'push', 'zoom', 'glitch', 'push', 'flash', 'zoom']),
    'snap': dict(TR=0.12, trans=['snapcut']),
    'whip': dict(TR=0.28, trans=['whip']),
    'kinetic': dict(TR=0.26, trans=['zoom', 'push']),
    'stopmotion': dict(TR=0.0, trans=['cut']),
    'cinematic': dict(TR=0.60, trans=['dissolve']),
}
STOP_FPS = 10

def scene_view(i, t, zmul=1.0):
    s = ST.S[i]; inf = ST.INFO[i]; m = ST.style['motion']
    p = (t - inf['start']) / (inf['end'] - inf['start']); tl = max(0.0, t - inf['start'])
    pr = PRESETS[m][i % len(PRESETS[m])]
    c0, c1 = (tuple(s['cam'][0]), tuple(s['cam'][1])) if s.get('cam') else (pr[0], pr[1])
    ez = s.get('ease') or pr[2]
    if m == 'whip' and not s.get('cam') and i % 2 == 1: c0, c1 = pr[0], pr[1]
    e = ease(ez, p); zx = zmul; dx = dy = 0.0
    k = 0.35 if m == 'cinematic' else 1.0
    hf = X.hook_kind(i)  # gaya pembuka hook (v3.1): getar | dorong | tarik | denyut | buka | kilat | glitch | iris | tenang
    if hf == 'getar' or s.get('fx') == 'hook':
        amp = (26 * math.exp(-tl * 3.2) + 3.5) * k
        dx = amp * math.sin(tl * 61) * 0.8 + amp * 0.4 * math.sin(tl * 37); dy = amp * math.cos(tl * 53) * 0.8
        zx *= 1 + 0.10 * math.exp(-tl * 8) * k
    elif s.get('fx') == 'vib':
        kk = 1 - smooth((p - 0.66) / 0.3); dx = 8 * kk * math.sin(tl * 90); dy = 6 * kk * math.cos(tl * 77)
    elif hf:
        zm, hx, hy = X.hook_zoom(hf, tl); zx *= zm; dx += hx; dy += hy
    if m == 'snap':
        tp = [x for x in inf.get('pulses', []) if x <= tl]
        if tp: zx *= 1 + 0.10 * math.exp(-(tl - tp[-1]) * 7)
    return c0, c1, e, zx, dx, dy

# ====================================================================== cache
_C = {}
def cached(key, fn):
    if key not in _C: _C[key] = fn()
    return _C[key]
def clear_cache(): _C.clear()

yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
def _mask3():
    rr = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    vig = 1.0 - 0.38 * np.clip(rr - 0.45, 0, 1) ** 1.4
    ys = np.arange(H, dtype=np.float32)
    grad = (1.0 - 0.62 * np.clip((ys - 950) / 520, 0, 1))[:, None]
    top = (1.0 - 0.35 * np.clip((260 - ys) / 260, 0, 1))[:, None]
    m = np.clip(vig * grad * top * 255, 0, 255).astype(np.uint8)
    return cv2.merge([m, m, m])
def grade_full(fr):
    fr = cv2.multiply(fr, cached('mask3', _mask3), scale=1 / 255.0)
    return cv2.convertScaleAbs(fr, alpha=1.05, beta=-2)

def darken(fr, k):  # k 0..1 pengali
    return cv2.convertScaleAbs(fr, alpha=k, beta=0)

# ====================================================================== bingkai
def fr_full(i, t, vp):
    c0, c1, e, zx, dx, dy = vp
    return grade_full(cam_view(ST.bases[i], c0, c1, e, zx, dx, dy, W, H, cubic=True))

SPLIT_Y = 1000
def fr_split(i, t, vp):
    c0, c1, e, zx, dx, dy = vp; acc = ST.accent
    top = cam_view(ST.bases[i], c0, c1, e, zx, dx, dy, W, SPLIT_Y)
    b0 = (c1[0], c1[1], max(1.7, c1[2] * 1.5)); b1 = (c0[0], c0[1], max(1.7, c0[2] * 1.5))
    bot = cam_view(ST.bases[i], b0, b1, e, 1.0, -dx, -dy, W, H - SPLIT_Y - 12)
    ys = np.arange(bot.shape[0], dtype=np.float32)[:, None, None]
    bot = (bot.astype(np.float32) * (0.62 - 0.12 * np.clip(ys / bot.shape[0], 0, 1))).astype(np.uint8)
    out = np.empty((H, W, 3), np.uint8)
    out[:SPLIT_Y] = top; out[SPLIT_Y:SPLIT_Y + 12] = acc[::-1]; out[SPLIT_Y + 12:] = bot
    g = np.linspace(1.0, 0.72, SPLIT_Y, dtype=np.float32)[:, None, None]
    out[:SPLIT_Y] = (out[:SPLIT_Y] * g).astype(np.uint8)
    return out

# ---- cards (polaroid)
CW, CH, IW, IH, CPAD = 860, 1180, 800, 1020, 70
def _card_base(acc, label):
    im = Image.new('RGBA', (CW + 2 * CPAD, CH + 2 * CPAD), (0, 0, 0, 0))
    sh = Image.new('RGBA', im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(sh)
    d.rounded_rectangle((CPAD, CPAD + 22, CPAD + CW, CPAD + CH + 22), radius=30, fill=(0, 0, 0, 160))
    im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(24)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((CPAD, CPAD, CPAD + CW, CPAD + CH), radius=28, fill=(250, 247, 240, 255))
    tape = Image.new('RGBA', (250, 62), tuple(acc) + (225,)); im.alpha_composite(tape, (CPAD + CW // 2 - 125, CPAD - 28))
    d.text((CPAD + CW / 2, CPAD + 30 + IH + 62), label, font=F(FM, 34), fill=(70, 66, 60, 255), anchor='mm')
    return np.array(im)
def _bg_blur(i):
    small = cv2.resize(ST.bases[i], (135, 240), interpolation=cv2.INTER_AREA)
    b = cv2.GaussianBlur(small, (0, 0), 7); b = cv2.resize(b, (W, H), interpolation=cv2.INTER_LINEAR)
    tint = np.zeros_like(b); tint[:] = ST.accent[::-1]
    return cv2.addWeighted(darken(b, 0.42), 0.88, tint, 0.12, 0)
def fr_cards(i, t, vp):
    c0, c1, e, zx, dx, dy = vp; acc = ST.accent; tl = max(0.0, t - ST.INFO[i]['start'])
    bg = cached(('cbg', i, acc), lambda: _bg_blur(i)).copy()
    base = cached(('card', acc, i), lambda: _card_base(acc, f'BAPAK GAPTEK   \u2022   {i + 1:02d}'))
    card = base.copy()
    view = cam_view(ST.bases[i], c0, c1, e, zx, dx * 0.5, dy * 0.5, IW, IH)
    card[CPAD + 30:CPAD + 30 + IH, CPAD + 30:CPAD + 30 + IW, :3] = view[..., ::-1]
    sgn = 1 if i % 2 == 0 else -1
    u = out_back(min(1.0, tl / 0.45)) if tl < 0.45 else 1.0
    ang = -3.2 * sgn + (1 - u) * 14 * sgn
    ox = (1 - u) * 900 * sgn; bob = 6 * math.sin(t * 1.3)
    overlay_rot(bg, card, W / 2 + ox, 832 + bob, ang)
    return bg

# ---- phone
PW, PH, PM = 780, 1440, 22
SW, SH = PW - 2 * PM, PH - 2 * PM
def _phone_base():
    pad = 60; im = Image.new('RGBA', (PW + 2 * pad, PH + 2 * pad), (0, 0, 0, 0))
    sh = Image.new('RGBA', im.size, (0, 0, 0, 0)); ImageDraw.Draw(sh).rounded_rectangle((pad, pad + 24, pad + PW, pad + PH + 24), radius=100, fill=(0, 0, 0, 170))
    im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(28))); d = ImageDraw.Draw(im)
    for (x, y0, y1) in ((pad - 6, 330, 470), (pad - 6, 520, 700), (pad + PW + 1, 480, 700)):
        d.rounded_rectangle((x, pad + y0, x + 6, pad + y1), radius=3, fill=(60, 64, 74, 255))
    d.rounded_rectangle((pad, pad, pad + PW, pad + PH), radius=100, fill=(22, 24, 30, 255), outline=(84, 88, 100, 255), width=5)
    return np.array(im)
def _screen_mask():
    m = Image.new('L', (SW, SH), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, SW - 1, SH - 1), radius=78, fill=255)
    return np.array(m) > 127
def _screen_ui():
    top, d = canvas(SW, 110); bot, d2 = canvas(SW, 60)
    d.text((70 * SS, 52 * SS), '9:41', font=F(FB, 30 * SS), fill=(255, 255, 255, 255), anchor='lm')
    d.rounded_rectangle((SW / 2 * SS - 105 * SS, 18 * SS, SW / 2 * SS + 105 * SS, 74 * SS), radius=28 * SS, fill=(0, 0, 0, 255))
    for k in range(4): d.rounded_rectangle(((SW - 190 + k * 13) * SS, (60 - 8 - k * 6) * SS, (SW - 190 + k * 13 + 8) * SS, 60 * SS), radius=2 * SS, fill=(255, 255, 255, 255))
    d.rounded_rectangle(((SW - 110) * SS, 40 * SS, (SW - 66) * SS, 64 * SS), radius=7 * SS, outline=(255, 255, 255, 255), width=3 * SS)
    d.rounded_rectangle(((SW - 106) * SS, 44 * SS, (SW - 80) * SS, 60 * SS), radius=4 * SS, fill=(255, 255, 255, 255))
    d2.rounded_rectangle((SW / 2 * SS - 110 * SS, 26 * SS, SW / 2 * SS + 110 * SS, 36 * SS), radius=5 * SS, fill=(255, 255, 255, 230))
    return done(top), done(bot)
def _phone_bg(acc):
    g = np.zeros((H, W, 3), np.float32); g[:] = (30, 22, 20)
    for (cx, cy, r, k) in ((180, 300, 700, 0.55), (950, 1650, 800, 0.45)):
        d = np.clip(1 - np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / r, 0, 1) ** 2
        g += d[..., None] * np.array(acc[::-1], np.float32) * k * 0.55
    return np.clip(g, 0, 255).astype(np.uint8)
def fr_phone(i, t, vp):
    c0, c1, e, zx, dx, dy = vp; acc = ST.accent
    bg = cached(('pbg', acc), lambda: _phone_bg(acc)).copy()
    base = cached('pbase', _phone_base).copy(); mask = cached('pmask', _screen_mask)
    ui_t, ui_b = cached('pui', _screen_ui)
    view = cam_view(ST.bases[i], c0, c1, e, zx, dx * 0.6, dy * 0.6, SW, SH)
    view = cv2.convertScaleAbs(view, alpha=1.0, beta=0)
    overlay(view, ui_t, SW / 2, 55); overlay(view, ui_b, SW / 2, SH - 34)
    reg = base[60 + PM:60 + PM + SH, 60 + PM:60 + PM + SW]
    reg[mask, :3] = view[..., ::-1][mask]; reg[mask, 3] = 255
    tl = max(0.0, t - ST.INFO[i]['start']); u = out_back(min(1.0, tl / 0.4))
    overlay_rot(bg, base, W / 2, 905 + 7 * math.sin(t * 1.1) + (1 - u) * 90, 1.3 * math.sin(t * 0.7), 0.94 + 0.06 * u)
    return bg

# ---- comic
def _halftone(acc):
    bg = np.zeros((H, W, 3), np.uint8); bg[:] = (34, 26, 28)
    sp = 40
    for gy in range(0, H + sp, sp):
        for gx in range(0, W + sp, sp):
            r = 2 + 13 * (gy / H) ** 1.2 * (0.55 + 0.45 * math.sin(gx / 160.0))
            cv2.circle(bg, (gx + (sp // 2 if (gy // sp) % 2 else 0), gy), int(r), tuple(int(c * 0.55) for c in acc[::-1]), -1, cv2.LINE_AA)
    return bg
def _comic_poly(flip):
    pts = [(70, 250), (1015, 205), (1015, 1580), (70, 1625)]
    if flip: pts = [(W - x, y) for (x, y) in pts][::-1]
    return np.array(pts, np.int32)
def _comic_layers(acc, flip):
    poly = _comic_poly(flip); bg = cached(('halftone', acc), lambda: _halftone(acc)).copy()
    sh = poly + np.array([18, 20], np.int32); cv2.fillPoly(bg, [sh], (10, 10, 12), cv2.LINE_AA)
    mask = np.zeros((H, W), np.uint8); cv2.fillPoly(mask, [poly], 255)
    border = np.zeros((H, W, 3), np.uint8); bm = np.zeros((H, W), np.uint8)
    cv2.polylines(border, [poly], True, (255, 255, 255), 24, cv2.LINE_AA); cv2.polylines(bm, [poly], True, 255, 24, cv2.LINE_AA)
    cv2.polylines(border, [poly], True, (8, 8, 8), 9, cv2.LINE_AA)
    return bg, mask, border, bm
_BURST = ['WOW!', 'HAH?', 'NAH!', 'OOH!', 'WAH!', 'NAH, LOH!']
def _burst(word, acc):
    im, d = canvas(520, 360); cx, cy = 260 * SS, 180 * SS; pts = []
    for k in range(24):
        r = (170 if k % 2 == 0 else 112) * SS * (1.0 + 0.0); a = math.pi * 2 * k / 24
        pts.append((cx + r * 1.45 * math.cos(a), cy + r * math.sin(a)))
    d.polygon(pts, fill=tuple(acc) + (255,), outline=(8, 8, 8, 255), width=8 * SS)
    d.text((cx, cy), word, font=F(FB, 74 * SS if len(word) < 6 else 54 * SS), fill=(15, 15, 15, 255), anchor='mm')
    return done(im)
def fr_comic(i, t, vp):
    c0, c1, e, zx, dx, dy = vp; acc = ST.accent; flip = (i % 2 == 1)
    bg, mask, border, bm = cached(('comic', acc, flip), lambda: _comic_layers(acc, flip))
    out = bg.copy(); view = cam_view(ST.bases[i], c0, c1, e, zx, dx, dy, W, H)
    sat = cv2.cvtColor(view, cv2.COLOR_BGR2HSV); sat[..., 1] = np.clip(sat[..., 1].astype(np.int16) * 1.18, 0, 255).astype(np.uint8)
    view = cv2.cvtColor(sat, cv2.COLOR_HSV2BGR)
    cv2.copyTo(view, mask, out); cv2.copyTo(border, bm, out)
    tl = max(0.0, t - ST.INFO[i]['start'])
    if tl < 1.0:
        u = out_back(min(1.0, tl / 0.25)); fade = 1 - smooth((tl - 0.7) / 0.3)
        bs = cached(('burst', i % len(_BURST), acc), lambda: _burst(_BURST[i % len(_BURST)], acc))
        overlay_rot(out, bs, 830 if not flip else 250, 330, -10 if not flip else 10, 0.3 + 0.7 * u, fade)
    return out

FRAMES = {'full': fr_full, 'split': fr_split, 'cards': fr_cards, 'phone': fr_phone, 'comic': fr_comic}
# posisi elemen overlay per bingkai (hook_y, sub_y, badge_y, big_y); chip_y = sub_y - 230
LAYOUT = {
    'full': dict(hook_y=330, sub_y=1360, badge_y=285, big_y=700),
    'split': dict(hook_y=330, sub_y=1430, badge_y=285, big_y=620),
    'cards': dict(hook_y=330, sub_y=1520, badge_y=285, big_y=640),
    'phone': dict(hook_y=330, sub_y=1400, badge_y=285, big_y=700),
    'comic': dict(hook_y=330, sub_y=1400, badge_y=285, big_y=700),
}

# ====================================================================== post-proses per gerak
_GRAIN = []
def _grain_pool():
    rs = np.random.default_rng(5)
    for _ in range(6):
        n = rs.normal(0, 1, (H // 3, W // 3)).astype(np.float32)
        n = cv2.resize(n, (W, H), interpolation=cv2.INTER_NEAREST)
        pos = np.clip(n * 2.5, 0, 255).astype(np.uint8); neg = np.clip(-n * 2.5, 0, 255).astype(np.uint8)
        _GRAIN.append((cv2.merge([pos] * 3), cv2.merge([neg] * 3)))
def grain(fr, k):
    if not _GRAIN: _grain_pool()
    pos, neg = _GRAIN[k % len(_GRAIN)]
    return cv2.subtract(cv2.add(fr, pos), neg)

def post_motion(fr, i, t):
    m = ST.style['motion']
    if m == 'kinetic': return darken(fr, 0.66)
    if m == 'stopmotion':
        k = int(t * STOP_FPS); rs = np.random.default_rng(k * 7 + i)
        M = cv2.getRotationMatrix2D((W / 2, H / 2), rs.uniform(-0.7, 0.7), 1.014)
        M[0, 2] += rs.uniform(-6, 6); M[1, 2] += rs.uniform(-6, 6)
        fr = cv2.warpAffine(fr, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        return grain(darken(fr, rs.uniform(0.95, 1.02)), k)
    if m == 'cinematic':
        fr = cv2.convertScaleAbs(fr, alpha=1.06, beta=-6)
        fr = cv2.add(fr, (-5, 0, 7, 0))
        fr = grain(fr, int(t * FPS))
        fr[:140] = 0; fr[H - 200:] = 0
        return fr
    return fr

# ====================================================================== transisi
def smooth_(x): return smooth(x)
def transition(kind, A, B, q, rng, idx=0):
    if kind == 'flash':
        out = cv2.addWeighted(A, 1 - q, B, q, 0); w = math.sin(math.pi * q) ** 1.5
        return cv2.addWeighted(out, 1 - 0.85 * w, np.full_like(out, 255), 0.85 * w, 0)
    if kind == 'push':
        sh = int(smooth(q) * H); out = np.empty_like(A); out[:H - sh] = A[sh:]; out[H - sh:] = B[:sh]
        k = int(70 * math.sin(math.pi * q)) | 1
        return cv2.blur(out, (1, k)) if k > 1 else out
    if kind == 'glitch':
        base = A if q < 0.5 else B; inten = math.sin(math.pi * q); out = base.copy(); sh = int(38 * inten)
        out[:, :, 2] = np.roll(out[:, :, 2], sh, axis=1); out[:, :, 0] = np.roll(out[:, :, 0], -sh, axis=1)
        for _ in range(int(3 + 9 * inten)):
            y = int(rng.integers(0, H - 120)); h = int(rng.integers(16, 150)); d = int(rng.integers(-160, 160) * inten)
            out[y:y + h] = np.roll(out[y:y + h], d, axis=1)
        return out
    if kind == 'zoom':
        w = smooth((q - 0.55) / 0.45); return cv2.addWeighted(A, 1 - w, B, w, 0)
    if kind == 'whip':
        flip = idx % 2 == 1
        a, b = (A[:, ::-1], B[:, ::-1]) if flip else (A, B)
        sh = int(smooth(q) * W); out = np.empty_like(a); out[:, :W - sh] = a[:, sh:]; out[:, W - sh:] = b[:, :sh]
        k = int(110 * math.sin(math.pi * q)) | 1
        if k > 1: out = cv2.blur(out, (k, 1))
        return out[:, ::-1].copy() if flip else out
    if kind == 'snapcut':
        base = (A if q < 0.5 else B).copy(); w = 0.65 * math.sin(math.pi * q)
        return cv2.addWeighted(base, 1 - w, np.full_like(base, 255), w, 0)
    if kind == 'dissolve':
        w = smooth(q); return cv2.addWeighted(A, 1 - w, B, w, 0)
    return B if q > 0.5 else A

def transition_zoom(kind, q):
    """pengali zoom untuk (adegan A, adegan B) selama transisi."""
    if kind == 'zoom': return 1 + 0.55 * q * q, 1.35 - 0.35 * smooth(q)
    if kind == 'dissolve': return 1 + 0.04 * q, 1.04 - 0.04 * q
    return 1.0, 1.0
