"""Efek bersyarat + pembuka hook yang bervariasi (v3.1).

Isi:
  * plan()        -> memutuskan efek per adegan SECARA OTOMATIS dari tema (kata kunci di naskah), atau manual lewat adegan.fx2
  * apply_scene() -> glow / flare / sweep / partikel / paralaks semu, digambar di atas gambar (di bawah teks)
  * hook_*        -> 9 gaya pembuka hook (getar, dorong, tarik, denyut, buka, kilat, glitch, iris, tenang) + 4 animasi teks hook
  * draw_pills()  -> label pil emas bertanda posisi (gaya v5)
Semua pakai numpy + OpenCV (tanpa model, tanpa internet)."""
import zlib, random
from .base import *
from . import themes as TH

CAT = None  # katalog styles.json, diisi oleh compose.load_catalog()


def set_catalog(cat):
    global CAT
    CAT = cat


# ====================================================================== warna & util cahaya
COL = {'api': (255, 150, 50), 'merah': (255, 70, 60), 'cyan': (70, 220, 240), 'biru': (90, 160, 255),
       'hijau': (90, 230, 160), 'kuning': (255, 215, 90), 'putih': (255, 255, 255), 'magenta': (235, 125, 250)}


def _col(name):
    if name in (None, 'aksen'):
        return ST.accent
    return COL.get(name, COL['putih'])


LW, LH = W // 4, H // 4  # lapisan cahaya lembut dihitung di 1/4 resolusi lalu di-upscale (murah & halus)
_TPL = {}


def _ell(rx, ry):
    k = (max(2, int(rx) // 2), max(2, int(ry) // 2))
    if k not in _TPL:
        a, b = k
        y, x = np.mgrid[-b:b + 1, -a:a + 1].astype(np.float32)
        d2 = (x / a) ** 2 + (y / b) ** 2
        _TPL[k] = (np.exp(-4.0 * d2) * np.clip(1.0 - d2, 0, 1)).astype(np.float32)
    return _TPL[k]


def _blob(L, cx, cy, rx, ry, rgb, amp):
    """Tambahkan bercak cahaya elips (koordinat & radius dalam piksel frame penuh) ke lapisan L (BGR float)."""
    cx, cy, rx, ry = cx / 4.0, cy / 4.0, max(2.0, rx / 4.0), max(2.0, ry / 4.0)
    t = _ell(rx, ry); h, w = t.shape
    x0, y0 = int(cx - w // 2), int(cy - h // 2)
    xs, ys = max(0, x0), max(0, y0); xe, ye = min(LW, x0 + w), min(LH, y0 + h)
    if xs >= xe or ys >= ye or amp <= 0:
        return
    sub = t[ys - y0:ye - y0, xs - x0:xe - x0, None]
    L[ys:ye, xs:xe] += sub * (np.array(rgb[::-1], np.float32) * amp)


def _screen(fr, L):
    """Campur cahaya mode 'screen' (tidak pernah memutihkan berlebihan)."""
    Lu = cv2.resize(np.clip(L, 0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_LINEAR)
    prod = cv2.multiply(cv2.bitwise_not(fr), cv2.bitwise_not(Lu), scale=1 / 255.0)
    return cv2.bitwise_not(prod)


_CACHE = {}


def _cached(key, fn):
    if key not in _CACHE:
        _CACHE[key] = fn()
    return _CACHE[key]


def _edge_mask():
    yy, xx = np.mgrid[0:LH, 0:LW].astype(np.float32)
    rr = np.sqrt(((xx - LW / 2) / (LW / 2)) ** 2 + ((yy - LH / 2) / (LH / 2)) ** 2)
    return (np.clip((rr - 0.55) / 0.55, 0, 1) ** 1.6)[..., None].astype(np.float32)


def _uv():
    yy, xx = np.mgrid[0:LH, 0:LW].astype(np.float32)
    a = math.radians(24)
    return (xx * math.cos(a) + yy * math.sin(a)).astype(np.float32), LW * math.cos(a) + LH * math.sin(a)


def _soft_mask():
    yy, xx = np.mgrid[0:LH, 0:LW].astype(np.float32)
    rr = np.sqrt(((xx - LW * 0.5) / (LW * 0.36)) ** 2 + ((yy - LH * 0.47) / (LH * 0.28)) ** 2)
    m = 1.0 - np.clip((rr - 0.55) / 0.75, 0, 1)
    m = m * m * (3 - 2 * m)
    return cv2.resize(m, (W, H), interpolation=cv2.INTER_LINEAR).astype(np.float32)


# ====================================================================== efek cahaya
def _glow(L, t, tl, sp, k):
    rgb = _col(sp.get('warna', 'api')); amp = float(sp.get('kuat', 1.0)) * k * (0.86 + 0.14 * math.sin(t * 5.3))
    mode = sp.get('mode') or ('titik' if 'x' in sp else 'bawah')
    if mode == 'titik':
        cx, cy = float(sp.get('x', 0.5)) * W, float(sp.get('y', 0.8)) * H; r = float(sp.get('r', 0.34)) * W; lj = float(sp.get('lonjong', 1.0))
        _blob(L, cx, cy, r, r * lj, rgb, 0.90 * amp)
        _blob(L, cx, cy, r * 0.42, r * 0.42 * lj, tuple(min(255, c + 70) for c in rgb), 0.55 * amp)
    elif mode == 'bawah':
        _blob(L, W / 2, H * 0.88, W * 1.0, H * 0.30, rgb, 0.85 * amp)
    elif mode == 'atas':
        _blob(L, W / 2, H * 0.10, W * 1.0, H * 0.24, rgb, 0.65 * amp)
    elif mode == 'tepi':
        pulse = 0.5 + 0.5 * math.sin(t * 4.2)
        L += _cached('edge', _edge_mask) * (np.array(rgb[::-1], np.float32) * amp * (0.30 + 0.50 * pulse))


def _flare(L, t, tl, sp, k):
    rgb = _col(sp.get('warna', 'biru')); amp = float(sp.get('kuat', 1.0)) * k
    cx = float(sp.get('x', 0.80 + 0.04 * math.sin(t * 0.5))) * W; cy = float(sp.get('y', 0.14 + 0.02 * math.cos(t * 0.4))) * H
    _blob(L, cx, cy, 170, 170, (255, 245, 225), 0.85 * amp)
    _blob(L, cx, cy, W * 0.80, 14, rgb, 0.80 * amp)
    _blob(L, cx, cy, 380, 380, rgb, 0.30 * amp)
    for j, (u, r, a) in enumerate(((0.35, 64, 0.30), (0.70, 112, 0.20), (1.15, 48, 0.28), (1.60, 150, 0.14))):
        _blob(L, cx + (W / 2 - cx) * u, cy + (H / 2 - cy) * u, r, r, rgb if j % 2 == 0 else (255, 205, 150), a * amp)


def _sweep(L, t, tl, sp, k):
    start = float(sp.get('mulai', 0.45)); q = (tl - start) / 1.1
    if not (0.0 <= q <= 1.0):
        return
    u, span = _cached('uv', _uv)
    pos = -0.15 * span + 1.30 * span * smooth(q)
    band = np.exp(-(((u - pos) / (0.085 * span)) ** 2))[..., None]
    amp = 0.80 * float(sp.get('kuat', 1.0)) * k * math.sin(math.pi * q) ** 0.8
    L += band * (np.array(_col(sp.get('warna', 'putih'))[::-1], np.float32) * amp)


# ====================================================================== partikel (digambar di resolusi penuh)
def _scale(c, a):
    return tuple(int(max(0, min(255, v * a))) for v in c)


def _particles(fr, t, tl, sp, i, k):
    kind = sp['jenis']; k = k * float(sp.get('kuat', 1.0))
    rs = np.random.default_rng(1000 + i * 17 + zlib.crc32(kind.encode()) % 1000)
    lay = np.zeros_like(fr); LA = cv2.LINE_AA
    if kind == 'bintang':
        n = 70; x = rs.uniform(0, W, n); y = rs.uniform(0, H * 0.72, n); r = rs.uniform(1.2, 3.4, n)
        f = rs.uniform(0.8, 2.6, n); ph = rs.uniform(0, 6.28, n)
        for a_, b_, r_, f_, p_ in zip(x, y, r, f, ph):
            tw = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * f_ + p_))
            cv2.circle(lay, (int(a_), int(b_)), int(round(r_)), _scale((255, 238, 220), tw * k), -1, LA)
    elif kind == 'debu':
        n = 48; x0 = rs.uniform(0, W, n); y0 = rs.uniform(0, H, n); vy = rs.uniform(12, 42, n); ph = rs.uniform(0, 6.28, n); r = rs.uniform(2, 5.2, n)
        for a_, b_, v_, p_, r_ in zip(x0, y0, vy, ph, r):
            x = (a_ + 28 * math.sin(t * 0.45 + p_)) % W; y = (b_ - v_ * t) % H
            cv2.circle(lay, (int(x), int(y)), int(round(r_)), _scale((215, 232, 255), (0.30 + 0.25 * math.sin(t + p_)) * k), -1, LA)
        lay = cv2.GaussianBlur(lay, (0, 0), 1.6)
    elif kind == 'percikan':
        n = 64; ox = float(sp.get('x', 0.5)) * W; oy = float(sp.get('y', 0.80)) * H
        life = rs.uniform(1.0, 2.0, n); off = rs.uniform(0, 3, n); vx = rs.normal(0, 150, n); vy = rs.uniform(300, 800, n); th = rs.integers(3, 6, n)
        for l_, o_, vx_, vy_, th_ in zip(life, off, vx, vy, th):
            ph = ((t + o_) / l_) % 1.0; s = ph * l_
            p1 = (ox + vx_ * s, oy - vy_ * s + 420 * s * s); s0 = max(0.0, s - 0.10); p0 = (ox + vx_ * s0, oy - vy_ * s0 + 420 * s0 * s0)
            cv2.line(lay, (int(p0[0]), int(p0[1])), (int(p1[0]), int(p1[1])), _scale((70, 175, 255), (1 - ph) * 1.5 * k), int(th_), LA)
    elif kind == 'hujan':
        n = 110; x0 = rs.uniform(0, W, n); y0 = rs.uniform(0, H, n); vy = rs.uniform(1500, 2300, n); ln = rs.uniform(40, 90, n)
        for a_, b_, v_, l_ in zip(x0, y0, vy, ln):
            x = (a_ - 90 * t) % W; y = (b_ + v_ * t) % H
            cv2.line(lay, (int(x), int(y)), (int(x + 0.06 * l_), int(y - l_)), _scale((255, 225, 190), 0.45 * k), 2, LA)
    elif kind == 'gelembung':
        n = 24; x0 = rs.uniform(0, W, n); y0 = rs.uniform(0, H, n); vy = rs.uniform(70, 210, n); r = rs.uniform(10, 34, n)
        f = rs.uniform(0.5, 1.6, n); ph = rs.uniform(0, 6.28, n)
        for a_, b_, v_, r_, f_, p_ in zip(x0, y0, vy, r, f, ph):
            x = a_ + 20 * math.sin(t * f_ + p_); y = H - ((b_ + v_ * t) % (H * 1.1)) + 40
            cv2.circle(lay, (int(x), int(y)), int(r_), _scale((255, 240, 220), 0.55 * k), 2, LA)
            cv2.circle(lay, (int(x - r_ * 0.35), int(y - r_ * 0.35)), max(1, int(r_ * 0.16)), _scale((255, 255, 255), 0.8 * k), -1, LA)
    elif kind == 'bit':
        n = 42; x0 = rs.uniform(0, W, n); y0 = rs.uniform(0, H, n); vy = rs.uniform(60, 210, n); sz = rs.integers(6, 15, n); ph = rs.uniform(0, 6.28, n)
        c = ST.accent[::-1]
        for a_, b_, v_, s_, p_ in zip(x0, y0, vy, sz, ph):
            y = (b_ - v_ * t) % H; al = (0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 3 + p_))) * k
            cv2.rectangle(lay, (int(a_), int(y)), (int(a_ + s_), int(y + s_)), _scale(c, al), -1)
            cv2.line(lay, (int(a_ + s_ / 2), int(y + s_)), (int(a_ + s_ / 2), int(y + s_ + 40 + s_ * 4)), _scale(c, al * 0.35), 2, LA)
    return cv2.add(fr, lay)


# ====================================================================== paralaks semu
def _parallax(fr, t, tl, sp, k):
    """Tepi gambar bergeser pelan berlawanan dengan pusat -> kesan kedalaman (butuh subjek di tengah)."""
    amp = float(sp.get('kuat', 1.0)) * k
    s = 1.0 + 0.05 * amp; dx = 18 * amp * math.sin(t * 0.8); dy = 11 * amp * math.cos(t * 0.6)
    M = np.float32([[s, 0, (1 - s) * W / 2 + dx], [0, s, (1 - s) * H / 2 + dy]])
    bg = cv2.warpAffine(fr, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    m = _cached('pmask', _soft_mask)
    return cv2.blendLinear(fr, bg, m, 1.0 - m)


PARTICLES = {'bintang', 'debu', 'percikan', 'hujan', 'gelembung', 'bit'}


def apply_scene(fr, i, t):
    plan = ST.fxplan[i] if i < len(ST.fxplan) else []
    if not plan:
        return fr
    inf = ST.INFO[i]; tl = max(0.0, t - inf['start']); dur = inf['end'] - inf['start']
    k = smooth(tl / 0.35) * smooth((dur - tl) / 0.35)
    if k <= 0.01:
        return fr
    L = None
    for sp in plan:
        kind = sp['jenis']
        if kind == 'parallax':
            if ST.frames[i] == 'full':
                fr = _parallax(fr, t, tl, sp, k)
        elif kind in PARTICLES:
            fr = _particles(fr, t, tl, sp, i, k)
        elif kind in ('glow', 'flare', 'sweep'):
            if L is None:
                L = np.zeros((LH, LW, 3), np.float32)
            {'glow': _glow, 'flare': _flare, 'sweep': _sweep}[kind](L, t, tl, sp, k)
    return _screen(fr, L) if L is not None else fr


# ====================================================================== perencana efek (bersyarat)
def _scene_text(sc):
    parts = [sc.get('text', '')] + [c[1] for c in sc.get('chips', []) if len(c) > 1] + [str(p[1]) for p in sc.get('pills', []) if len(p) > 1]
    return ' '.join(str(x) for x in parts)


def topic_text():
    cfg = ST.cfg; h = ST.hook or {}
    return ' '.join([str(cfg.get('topic', '')), str(h.get('line1', '')), str(h.get('line2', '')), str(cfg.get('output', '')).replace('_', ' ')])


def _manual(spec):
    out = []
    for key, val in spec.items():
        if key.startswith('_') or val in (False, None):
            continue
        sp = dict(val) if isinstance(val, dict) else {}
        sp['jenis'] = key; out.append(sp)
    return out


def plan():
    """Isi ST.fxplan (list efek per adegan) + ST.fxinfo (ringkasan untuk 'timing'). Efek HANYA bila temanya cocok."""
    cfg = ST.cfg; lvl = cfg.get('fx_level', 'normal'); n = len(ST.S)
    ST.fxplan = [[] for _ in range(n)]; ST.fxinfo = [dict(tema=None, hits=0, mode='-') for _ in range(n)]
    if lvl not in CAT['fx_levels']:
        raise ValueError(f"fx_level '{lvl}' tidak valid. Pilihan: {list(CAT['fx_levels'])}")
    themes = CAT['fx_themes']; ttheme, _ = TH.best(topic_text(), themes)
    ST.topic_theme = ttheme
    kscale = {'hemat': 0.75, 'normal': 1.0, 'kaya': 1.2}.get(lvl, 1.0); maxfx = 3 if lvl == 'kaya' else 2
    auto = []
    for i, sc in enumerate(ST.S):
        m = sc.get('fx2')
        if m == 'off' or lvl == 'off' and not isinstance(m, dict):
            ST.fxinfo[i]['mode'] = 'mati'; continue
        if isinstance(m, dict):
            ST.fxplan[i] = _manual(m); ST.fxinfo[i].update(mode='manual', tema='(manual)'); continue
        th, sc_ = TH.best(_scene_text(sc), themes, prefer=ttheme)
        if th and i < n - 1:  # adegan penutup (CTA) tidak diberi efek otomatis
            auto.append((sc_[th], -i, i, th))
    keep = int(math.ceil(CAT['fx_levels'][lvl] * n)); auto.sort(reverse=True)
    chosen = {x[2]: x for x in auto[:keep]}; prev = None
    for i in range(n):
        if i not in chosen:
            prev = None; continue
        hits_, _, _, th = chosen[i]; specs = [dict(s) for s in themes[th]['efek']]
        if prev == th:  # tema sama berturut-turut: putar urutan & kurangi satu efek agar tidak monoton
            specs = specs[1:] + specs[:1]
        specs = specs[:maxfx - 1 if prev == th else maxfx]
        for s in specs:
            s['kuat'] = float(s.get('kuat', 1.0)) * kscale
        ST.fxplan[i] = specs; ST.fxinfo[i].update(tema=th, hits=hits_, mode='otomatis'); prev = th


def sfx_events():
    """Bunyi halus untuk sweep (whoosh pelan)."""
    ev = []
    for i, specs in enumerate(ST.fxplan):
        for sp in specs:
            if sp['jenis'] == 'sweep':
                ev.append((ST.INFO[i]['start'] + float(sp.get('mulai', 0.45)), 'whoosh', 0.55))
    return ev


# ====================================================================== pembuka hook
def pick_auto(axis):
    """Bila style.hook_fx / hook_text = 'auto', undi deterministik dari judul (konsisten saat render ulang, beda antar video)."""
    seed = zlib.crc32((str(ST.cfg.get('output', '')) + str(ST.hook)).encode()); rnd = random.Random(seed + (7 if axis == 'hook_text' else 0))
    opts = list(CAT['axes'][axis])
    if axis == 'hook_text':
        return rnd.choice(opts)
    th = getattr(ST, 'topic_theme', None) or TH.best(topic_text(), CAT['fx_themes'])[0]
    w = [0.5 if o == 'tenang' else (3.0 if th and th in CAT['hook_fx_info'][o]['cocok'] else 1.0) for o in opts]
    return rnd.choices(opts, weights=w)[0]


def hook_kind(i):
    """Jenis pembuka yang memengaruhi kamera (zoom). None bila bukan adegan hook."""
    if i != 0 or not ST.hook:
        return None
    return ST.style.get('hook_fx')


def hook_zoom(kind, tl):
    """(pengali zoom, dx, dy) tambahan untuk adegan hook."""
    if kind == 'dorong':
        return 1.0 + 0.24 * out_cubic(tl / 1.5), 0.0, 0.0
    if kind == 'tarik':
        return 1.0 + 0.45 * (1 - out_cubic(tl / 1.3)), 0.0, 0.0
    if kind == 'denyut':
        z = 0.0
        for t0 in (0.12, 0.55):
            if tl > t0:
                z += 0.075 * math.exp(-(tl - t0) * 9.0)
        return 1.0 + z, 0.0, 0.0
    if kind == 'kilat':
        return 1.0 + 0.12 * math.exp(-tl * 7.0), 0.0, 0.0
    return 1.0, 0.0, 0.0


def _fast_blur(fr, sigma):
    small = cv2.resize(fr, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), max(0.1, sigma / 4.0))
    return cv2.resize(small, (W, H), interpolation=cv2.INTER_LINEAR)


def hook_post(fr, tl):
    kind = ST.style.get('hook_fx')
    if kind in (None, 'auto', 'getar', 'dorong', 'tarik', 'denyut') or tl > 1.6:
        return fr
    if kind == 'tenang':
        return (fr.astype(np.float32) * smooth(tl / 0.45)).astype(np.uint8) if tl < 0.45 else fr
    if kind == 'buka':
        blur = max(0.0, 1.0 - tl / 0.9)
        if blur > 0.02:
            fr = _fast_blur(fr, 30 * blur)
        return (fr.astype(np.float32) * smooth(tl / 0.5)).astype(np.uint8) if tl < 0.5 else fr
    if kind == 'kilat':
        w = 0.92 * math.exp(-tl * 9.0)
        return cv2.addWeighted(fr, 1 - w, np.full_like(fr, 255), w, 0) if w > 0.02 else fr
    if kind == 'glitch':
        inten = math.exp(-tl * 5.0)
        if inten < 0.04:
            return fr
        rng = np.random.default_rng(int(tl * 30)); out = fr.copy(); sh = int(36 * inten)
        out[:, :, 2] = np.roll(out[:, :, 2], sh, axis=1); out[:, :, 0] = np.roll(out[:, :, 0], -sh, axis=1)
        for _ in range(int(2 + 9 * inten)):
            y = int(rng.integers(0, H - 120)); h = int(rng.integers(16, 150)); d = int(rng.integers(-170, 170) * inten)
            out[y:y + h] = np.roll(out[y:y + h], d, axis=1)
        return out
    if kind == 'iris':
        q = out_cubic(tl / 0.95); r = q * math.hypot(W, H) / 2 + 2
        m = np.zeros((H, W), np.uint8); cv2.circle(m, (W // 2, int(H * 0.46)), int(r), 255, -1, cv2.LINE_AA)
        m = cv2.GaussianBlur(m, (0, 0), 6)
        out = (fr.astype(np.float32) * (m[..., None].astype(np.float32) / 255.0)).astype(np.uint8)
        if q < 0.98:
            cv2.circle(out, (W // 2, int(H * 0.46)), int(r), ST.accent[::-1], 7, cv2.LINE_AA)
        return out
    return fr


def hook_text_pose(tl):
    """(skala, alpha, dx, dy) animasi teks hook sesuai style.hook_text."""
    kind = ST.style.get('hook_text', 'slam')
    if kind == 'naik':
        u = out_cubic(tl / 0.5); return 1.0, min(1, tl / 0.18), 0.0, (1 - u) * 150
    if kind == 'kiri':
        u = out_cubic(tl / 0.5); return 1.0, min(1, tl / 0.12), -(1 - u) * W * 0.95, 0.0
    if kind == 'zoomin':
        u = out_back(min(1, tl / 0.45)); return 0.55 + 0.45 * u, min(1, tl / 0.12), 0.0, 0.0
    q = min(1, tl / 0.22)  # slam (asli v3)
    return (1.6 - 0.6 * out_back(q) if q < 1 else 1.0), min(1, tl / 0.08), 0.0, 0.0


def hook_sfx():
    """Bunyi pembuka sesuai gaya (bukan selalu 'boom')."""
    return {'getar': ('boom', 1.0), 'denyut': ('thud', 1.0), 'kilat': ('boom', 0.8), 'dorong': ('whoosh', 1.0), 'tarik': ('whoosh', 1.0),
            'buka': ('whoosh', 0.8), 'glitch': ('glitch', 1.0), 'iris': ('whoosh', 1.0), 'tenang': ('blip', 0.8)}.get(ST.style.get('hook_fx'), ('boom', 1.0))


# ====================================================================== label pil (gaya v5)
@lru_cache(maxsize=120)
def pill_img(text, size=32):
    lines = str(text).split('\n'); ft = F(FB, size)
    tw = max(ft.getlength(s) for s in lines); lh = int(size * 1.22)
    w = int(tw + 58); h = int(lh * len(lines) + 26); pad = 10
    im, d = canvas(w + 2 * pad, h + 2 * pad)
    d.rounded_rectangle((pad * SS, pad * SS, (pad + w) * SS, (pad + h) * SS), radius=int(min(h / 2, 40) * SS), fill=(8, 12, 24, 228), outline=GOLD + (255,), width=3 * SS)
    for k, s in enumerate(lines):
        d.text(((pad + w / 2) * SS, (pad + 13 + lh * (k + 0.5)) * SS), s, font=F(FB, size * SS), fill=WHITE + (255,), anchor='mm')
    return done(im)


def draw_pills(fr, t, i):
    for (t_in, text, x, y, t_out) in ST.INFO[i].get('pills', []):
        if not (t_in - 0.02 <= t < t_out):
            continue
        age = t - t_in; sc = max(0.05, out_back(min(1, age / 0.30)))
        al = min(1, max(0, age / 0.1)) * min(1, max(0, (t_out - t) / 0.2))
        overlay(fr, pill_img(text), x * W, y * H + 5 * math.sin(t * 2.2), sc, al)
