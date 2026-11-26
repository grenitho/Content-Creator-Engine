"""Overlay: subtitle (5 gaya), chip, badge format cerita, hook, big number, tag, end card."""
from .base import *
from .visual import LAYOUT

DARK = (18, 18, 22)

# ====================================================================== subtitle
def _fit(words, base, maxw, f=FB, minsz=44):
    size = base
    while True:
        ft = F(f, size); sp = ft.getlength(' ')
        tw = sum(ft.getlength(w) for w in words) + sp * (len(words) - 1)
        if tw <= maxw or size <= minsz: return size, ft, sp, tw
        size -= 4

@lru_cache(maxsize=1200)
def sub_karaoke(words, act, acc):
    size, f, sp, tw = _fit(words, 80, W - 110)
    img = Image.new('RGBA', (W, int(size * 1.9)), (0, 0, 0, 0)); d = ImageDraw.Draw(img); x = (W - tw) / 2; cy = img.size[1] / 2
    for k, w in enumerate(words):
        col = acc if k == act else WHITE
        d.text((x + 4, cy + 6), w, font=f, fill=(0, 0, 0, 150), anchor='lm', stroke_width=9, stroke_fill=(0, 0, 0, 150))
        d.text((x, cy), w, font=f, fill=tuple(col) + (255,), anchor='lm', stroke_width=8, stroke_fill=(10, 10, 10, 255))
        x += f.getlength(w) + sp
    return np.array(img)

@lru_cache(maxsize=1200)
def sub_box(words, act, acc):
    size, f, sp, tw = _fit(words, 78, W - 130)
    im, d = canvas(W, size * 1.9); x = (W - tw) / 2; cy = size * 0.95
    for k, w in enumerate(words):
        wl = f.getlength(w)
        if k == act:
            d.rounded_rectangle(((x - 16) * SS, (cy - size * 0.66) * SS, (x + wl + 16) * SS, (cy + size * 0.66) * SS), radius=int(size * 0.28 * SS), fill=tuple(acc) + (255,))
            d.text((x * SS, cy * SS), w, font=F(FB, size * SS), fill=DARK + (255,), anchor='lm')
        else:
            d.text((x * SS + 4, cy * SS + 5), w, font=F(FB, size * SS), fill=(0, 0, 0, 150), anchor='lm', stroke_width=9, stroke_fill=(0, 0, 0, 150))
            d.text((x * SS, cy * SS), w, font=F(FB, size * SS), fill=WHITE + (255,), anchor='lm', stroke_width=8, stroke_fill=(10, 10, 10, 255))
        x += wl + sp
    return done(im)

@lru_cache(maxsize=1500)
def sub_type(words, nchars, blink, acc):
    full = ' '.join(words); size, f, sp, tw = _fit(words, 64, W - 200, FM, 40)
    h = int(size * 2.0); im, d = canvas(W, h); x0 = (W - tw) / 2; cy = h / 2
    d.rounded_rectangle(((x0 - 44) * SS, (cy - size * 0.95) * SS, (x0 + tw + 44) * SS, (cy + size * 0.95) * SS), radius=26 * SS, fill=(8, 10, 16, 215))
    d.rounded_rectangle(((x0 - 44) * SS, (cy - size * 0.95) * SS, (x0 - 34) * SS, (cy + size * 0.95) * SS), radius=5 * SS, fill=tuple(acc) + (255,))
    shown = full[:nchars]; ft = F(FM, size * SS)
    d.text((x0 * SS, cy * SS), shown, font=ft, fill=WHITE + (255,), anchor='lm')
    if blink:
        cx = x0 * SS + ft.getlength(shown)
        d.rectangle((cx + 6 * SS, (cy - size * 0.5) * SS, cx + 6 * SS + 9 * SS, (cy + size * 0.5) * SS), fill=tuple(acc) + (255,))
    return done(im)

@lru_cache(maxsize=800)
def sub_giant(word, col):
    size = 210; f = F(FB, size)
    while f.getlength(word) > 880 and size > 80: size -= 6; f = F(FB, size)
    return txt(word, size, col, 14, FB, True)

@lru_cache(maxsize=1200)
def sub_chat(words, act, acc, side):
    size = 58; maxw = 800; ws = list(words)
    while True:
        f = F(FB, size); sp = f.getlength(' ')
        tw = sum(f.getlength(w) for w in ws) + sp * (len(ws) - 1)
        if tw <= maxw or size <= 40: break
        size -= 3
    lines = [list(range(len(ws)))]
    if tw > maxw:
        half = 0; acc_w = 0
        for k, w in enumerate(ws):
            acc_w += f.getlength(w) + sp
            if acc_w >= tw / 2: half = k + 1; break
        lines = [list(range(half)), list(range(half, len(ws)))]
    lw = [sum(f.getlength(ws[k]) for k in ln) + sp * (len(ln) - 1) for ln in lines]
    bw = int(max(lw) + 90); bh = int(len(lines) * size * 1.35 + 56)
    im, d = canvas(bw + 40, bh + 50)
    bg = (246, 247, 250) if side != 'right' else tuple(acc); tx = DARK; hl = tuple(acc) if side != 'right' else DARK
    d.rounded_rectangle((20 * SS, 10 * SS, (20 + bw) * SS, (10 + bh) * SS), radius=44 * SS, fill=bg + (255,))
    tail = [(20 + 70, 10 + bh - 4), (20 + 30, 10 + bh + 34), (20 + 120, 10 + bh - 4)] if side != 'right' else [(20 + bw - 70, 10 + bh - 4), (20 + bw - 30, 10 + bh + 34), (20 + bw - 120, 10 + bh - 4)]
    d.polygon([(a * SS, b * SS) for a, b in tail], fill=bg + (255,))
    y = 10 + 28 + size * 0.675
    for ln, wd in zip(lines, lw):
        x = 20 + (bw - wd) / 2
        for k in ln:
            wl = f.getlength(ws[k])
            if k == act:
                d.rounded_rectangle(((x - 10) * SS, (y - size * 0.62) * SS, (x + wl + 10) * SS, (y + size * 0.62) * SS), radius=16 * SS, fill=hl + (255,))
                d.text((x * SS, y * SS), ws[k], font=F(FB, size * SS), fill=(tuple(acc) if side == 'right' else DARK) + (255,), anchor='lm')
            else:
                d.text((x * SS, y * SS), ws[k], font=F(FB, size * SS), fill=tx + (255,), anchor='lm')
            x += wl + sp
        y += size * 1.35
    return done(im)

def enter_anim(motion, dt):
    """(skala, alpha, offset_x) untuk kemunculan subtitle, tergantung bahasa gerak."""
    if motion == 'snap': return 1.22 - 0.22 * smooth(dt / 0.08), 1.0, 0
    if motion == 'whip': return 1.0, min(1, dt / 0.06), (1 - out_cubic(dt / 0.14)) * 140
    if motion == 'kinetic':
        q = min(1, dt / 0.16); return (1.9 - 0.9 * out_back(q)) if q < 1 else 1.0, min(1, dt / 0.05), 0
    if motion == 'cinematic': return 1.0, min(1, dt / 0.35), 0
    if motion == 'stopmotion': return 1.0, 1.0, 0
    return 0.9 + 0.1 * min(1, dt / 0.10), 1.0, 0

def draw_subs(fr, tl, i, lay):
    inf = ST.INFO[i]; st = ST.style['subtitle']; mot = ST.style['motion']; acc = ST.accent; y = lay['sub_y']
    if st == 'giant':
        words = inf['words']; cur = None
        for k, (w, a0, a1) in enumerate(words):
            nxt = words[k + 1][1] if k + 1 < len(words) else a1 + 0.3
            if a0 - 0.02 <= tl < max(nxt, a1 + 0.05): cur = (k, w, a0)
        if cur:
            k, w, a0 = cur; wd = re.sub(r'[,.?!:;]+$', '', w).upper()
            col = acc if (len(clean(w)) >= 6 or k % 3 == 0) else WHITE
            q = min(1, (tl - a0) / 0.12); sc = (1.35 - 0.35 * out_back(q)) if q < 1 else 1.0
            overlay(fr, sub_giant(wd, col), W / 2, y - 20, sc, 1.0)
        return
    for ch in inf['chunks']:
        c0 = ch[0][1] - 0.03; c1 = ch[-1][2] + 0.12
        if not (c0 <= tl < c1): continue
        act = 0
        for k, (w, a0, a1) in enumerate(ch):
            if tl >= a0 - 0.02: act = k
        words = tuple(w for w, _, _ in ch); sc, al, ox = enter_anim(mot, tl - c0)
        if st == 'karaoke': spr = sub_karaoke(words, act, acc); cx = W / 2
        elif st == 'box': spr = sub_box(words, act, acc); cx = W / 2
        elif st == 'typewriter':
            n = 0; pos = 0
            for k, (w, a0, a1) in enumerate(ch):
                if tl >= a1: n = pos + len(w)
                elif tl >= a0: n = pos + int(len(w) * (tl - a0) / max(0.05, a1 - a0) + 0.5)
                pos += len(w) + 1
            n = max(1, n); spr = sub_type(words, n, int(tl * 2.4) % 2 == 0, acc); cx = W / 2
        else:  # chat
            side = inf.get('side', 'left'); spr = sub_chat(words, act, acc, side)
            cx = 70 + spr.shape[1] / 2 if side == 'left' else W - 70 - spr.shape[1] / 2
            if side == 'center': cx = W / 2
        overlay(fr, spr, cx + ox, y, sc, al)
        return

# ====================================================================== chip
@lru_cache(maxsize=200)
def chip_img(title, sub, acc, maxw=980):
    ft = F(FB, 72); fs = F(FM, 40); k = 72
    while ft.getlength(title) > maxw - 120 and k > 36: k -= 4; ft = F(FB, k)
    j = 40
    while sub and fs.getlength(sub) > maxw - 120 and j > 24: j -= 2; fs = F(FM, j)
    tw = max(ft.getlength(title), fs.getlength(sub) if sub else 0); w = int(tw + 120)
    h = int(ft.size * 1.3 + (fs.size * 1.55 if sub else 0) + 38); pad = 14
    im, d = canvas(w + 2 * pad, h + 2 * pad)
    d.rounded_rectangle((pad * SS, pad * SS, (pad + w) * SS, (pad + h) * SS), radius=34 * SS, fill=(8, 12, 24, 215), outline=tuple(acc) + (255,), width=5 * SS)
    d.rounded_rectangle(((pad + 24) * SS, (pad + 28) * SS, (pad + 32) * SS, (pad + h - 28) * SS), radius=4 * SS, fill=tuple(acc) + (255,))
    ty = pad + 20 + ft.size * 0.62
    d.text(((pad + w / 2 + 14) * SS, ty * SS), title, font=F(FB, ft.size * SS), fill=WHITE + (255,), anchor='mm')
    if sub: d.text(((pad + w / 2 + 14) * SS, (ty + ft.size * 0.62 + fs.size * 0.78) * SS), sub, font=F(FM, fs.size * SS), fill=(255, 235, 170, 255), anchor='mm')
    return done(im)

def draw_chips(fr, t, i, lay):
    inf = ST.INFO[i]; acc = ST.accent; mot = ST.style['motion']; cy = lay['sub_y'] - 230
    for (t_in, title, sub, t_out, cta) in inf['chips']:
        if not (t_in - 0.02 <= t < t_out): continue
        age = t - t_in; q = min(1, max(0, age / 0.34)); sc = max(0.05, out_back(q))
        al = min(1, max(0, age / 0.1)) * min(1, max(0, (t_out - t) / 0.22))
        if cta: overlay(fr, stroke_lines(((title, 130, WHITE), (sub, 76, acc))), W / 2, lay['sub_y'] - 470, sc, al)
        elif mot == 'kinetic': overlay(fr, stroke_lines(((title, 96, WHITE), (sub, 56, acc)) if sub else ((title, 104, acc),)), W / 2, cy - 20, max(sc, 0.2) * (1.0 + 0.5 * (1 - q)), al)
        else: overlay(fr, chip_img(title, sub, acc), W / 2, cy, sc, al)

# ====================================================================== badge format cerita
def _pill(label, bg, fg, size=36, icon=None, h=84):
    f = F(FB, size); iw = 62 if icon else 0; w = int(f.getlength(label) + 70 + iw)
    im, d = canvas(w + 20, h + 24)
    d.rounded_rectangle((10 * SS + 4, 12 * SS + 6, (10 + w) * SS + 4, (12 + h) * SS + 6), radius=(h // 2) * SS, fill=(0, 0, 0, 120))
    d.rounded_rectangle((10 * SS, 10 * SS, (10 + w) * SS, (10 + h) * SS), radius=(h // 2) * SS, fill=tuple(bg) + (255,))
    x = 10 + 34
    if icon: _icon(d, icon, x + 22, 10 + h / 2, fg); x += iw
    d.text((x * SS, (10 + h / 2) * SS), label, font=F(FB, size * SS), fill=tuple(fg) + (255,), anchor='lm')
    return done(im)

def _icon(d, kind, cx, cy, col):
    c = tuple(col) + (255,); s = SS
    if kind == 'clock':
        d.ellipse(((cx - 20) * s, (cy - 20) * s, (cx + 20) * s, (cy + 20) * s), outline=c, width=5 * s)
        d.line((cx * s, cy * s, cx * s, (cy - 13) * s), fill=c, width=5 * s); d.line((cx * s, cy * s, (cx + 11) * s, (cy + 5) * s), fill=c, width=5 * s)
    elif kind == 'q':
        d.text((cx * s, cy * s), '?', font=F(FB, 46 * s), fill=c, anchor='mm')
    elif kind == 'a':
        d.text((cx * s, cy * s), '!', font=F(FB, 46 * s), fill=c, anchor='mm')

@lru_cache(maxsize=100)
def b_pill(label, tone, acc, icon=None):
    bg = {'merah': RED, 'hijau': GREEN, 'acc': tuple(acc), 'gelap': (30, 32, 40)}[tone]
    fg = WHITE if tone in ('merah', 'gelap') else DARK
    return _pill(label, bg, fg, 36, icon)

@lru_cache(maxsize=40)
def b_step(n, total, acc):
    f = F(FB, 36); label = f'LANGKAH {n}'; w = int(f.getlength(label) + 70 + total * 34 + 20); h = 84
    im, d = canvas(w + 20, h + 24)
    d.rounded_rectangle((10 * SS + 4, 12 * SS + 6, (10 + w) * SS + 4, (12 + h) * SS + 6), radius=42 * SS, fill=(0, 0, 0, 120))
    d.rounded_rectangle((10 * SS, 10 * SS, (10 + w) * SS, (10 + h) * SS), radius=42 * SS, fill=tuple(acc) + (255,))
    d.text(((10 + 34) * SS, (10 + h / 2) * SS), label, font=F(FB, 36 * SS), fill=DARK + (255,), anchor='lm')
    x = 10 + 34 + f.getlength(label) + 26
    for k in range(total):
        r = 11; fill = DARK + (255,) if k < n else DARK + (70,)
        d.ellipse(((x + k * 34 - r) * SS, (10 + h / 2 - r) * SS, (x + k * 34 + r) * SS, (10 + h / 2 + r) * SS), fill=fill)
    return done(im)

@lru_cache(maxsize=40)
def b_num(n, acc):
    s = f'#{n}'; return txt(s, 280, tuple(acc), 14, FB, True)

@lru_cache(maxsize=40)
def b_stamp(label, tone):
    col = RED if tone == 'merah' else GREEN; f = F(FB, 150); w = int(f.getlength(label) + 120); h = 250
    im, d = canvas(w + 60, h + 60)
    d.rounded_rectangle((30 * SS, 30 * SS, (30 + w) * SS, (30 + h) * SS), radius=34 * SS, fill=(12, 12, 16, 230), outline=tuple(col) + (255,), width=14 * SS)
    d.rounded_rectangle((52 * SS, 52 * SS, (8 + w) * SS, (8 + h) * SS), radius=22 * SS, outline=tuple(col) + (150,), width=4 * SS)
    d.text(((30 + w / 2) * SS, (30 + h / 2 + 4) * SS), label, font=F(FB, 150 * SS), fill=tuple(col) + (255,), anchor='mm')
    return done(im)

def _ring(secs, frac, acc):
    im, d = canvas(130, 130)
    d.ellipse((10 * SS, 10 * SS, 120 * SS, 120 * SS), fill=(12, 12, 16, 220), outline=(255, 255, 255, 60), width=8 * SS)
    d.arc((10 * SS, 10 * SS, 120 * SS, 120 * SS), -90, -90 + 360 * frac, fill=tuple(acc) + (255,), width=10 * SS)
    d.text((65 * SS, 68 * SS), str(secs), font=F(FB, 62 * SS), fill=WHITE + (255,), anchor='mm')
    return done(im)

STAMP_RED = {'MITOS', 'SALAH', 'HOAKS', 'HOAX', 'BAHAYA', 'JANGAN'}
STAMP_GREEN = {'FAKTA', 'BENAR', 'JAWABAN', 'AMAN', 'TIPS'}

def draw_badge(fr, t, i, lay):
    s = ST.S[i]; inf = ST.INFO[i]; tl = max(0.0, t - inf['start']); acc = ST.accent; y = lay['badge_y']
    def slide(spr, delay=0.08, x=60):
        u = out_cubic((tl - delay) / 0.32)
        if u > 0: overlay(fr, spr, x + spr.shape[1] / 2 - (1 - u) * 520, y, 1.0, min(1, u * 2))
    label = str(s.get('label', '')).upper()
    if label in STAMP_RED | STAMP_GREEN:
        tone = 'merah' if label in STAMP_RED else 'hijau'; spr = b_stamp(label, tone)
        if tl < 0.18: sc, al = 2.4 - 1.4 * out_cubic(tl / 0.18), min(1, tl / 0.06)
        else: sc, al = 1.0, 1.0
        mv = smooth((tl - 1.2) / 0.4)
        cx = lerp(W / 2, 60 + spr.shape[1] * 0.28, mv); cyy = lerp(640, y + 20, mv); k = lerp(1.0, 0.56, mv)
        sh = 6 * math.exp(-tl * 14) * math.sin(tl * 80)
        overlay_rot(fr, spr, cx + sh, cyy, lerp(-8, 0, mv), sc * k, al)
    elif label.startswith('TEBAK'):
        slide(b_pill(label, 'acc', acc, 'q'))
        rem = max(0.0, inf['end'] - ST.TR - t); tot = max(1.0, inf['end'] - ST.TR - inf['start'])
        overlay(fr, _ring(int(math.ceil(rem)), rem / tot, acc), W - 130, y, 1.0, min(1, tl / 0.3))
    elif label in ('SEBELUM', 'SESUDAH'):
        slide(b_pill(label, 'merah' if label == 'SEBELUM' else 'hijau', acc))
        if tl < 0.7:
            x = int(smooth(tl / 0.7) * W); fr[:, max(0, x - 5):x + 5] = ST.accent[::-1]
    elif label:
        slide(b_pill(label, 'acc', acc))
    if 'step' in s: slide(b_step(int(s['step']), ST.step_total, acc))
    if 'time' in s: slide(b_pill(str(s['time']), 'gelap', acc, 'clock'))
    if 'who' in s:
        w = str(s['who']).lower(); slide(b_pill('ANAK BERTANYA' if w == 'anak' else 'BAPAK MENJAWAB', 'gelap' if w == 'anak' else 'acc', acc, 'q' if w == 'anak' else 'a'))
    if 'num' in s:
        u = out_back(min(1, tl / 0.35)); spr = b_num(int(s['num']), acc)
        overlay(fr, spr, 60 + spr.shape[1] / 2 + 10, y + 70, 0.7 + 0.3 * u if tl < 0.35 else 1.0, min(1, tl / 0.1))

@lru_cache(maxsize=40)
def big_img(value, unit, acc):
    f = F(FB, 210); im = Image.new('RGBA', (900, 330), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.text((454, 128), str(value), font=f, fill=(0, 0, 0, 170), anchor='mm', stroke_width=14, stroke_fill=(0, 0, 0, 170))
    d.text((450, 122), str(value), font=f, fill=WHITE + (255,), anchor='mm', stroke_width=11, stroke_fill=(8, 8, 8, 255))
    d.text((452, 268), unit, font=F(FB, 62), fill=(0, 0, 0, 170), anchor='mm', stroke_width=9, stroke_fill=(0, 0, 0, 170))
    d.text((450, 264), unit, font=F(FB, 62), fill=tuple(acc) + (255,), anchor='mm', stroke_width=8, stroke_fill=(8, 8, 8, 255))
    return np.array(im)

def draw_big(fr, t, i, lay):
    s = ST.S[i]; inf = ST.INFO[i]
    if not s.get('big'): return
    b = s['big']; tl = t - inf['start'] - 0.15
    if tl < 0: return
    u = out_back(min(1, tl / 0.35)); fade = min(1, (inf['end'] - t) / 0.3)
    overlay(fr, big_img(str(b['value']), str(b.get('unit', '')), ST.accent), W / 2, lay['big_y'], 0.8 + 0.2 * u, min(1, tl / 0.12) * fade)

# ====================================================================== hook, tag, progress
def hook_times(inf):
    c = ST.hook.get('counter') if ST.hook else None
    if not c: return None
    sw = clean(str(c.get('start_word', ''))); ew = clean(str(c.get('end_word', c['value'])))
    t0 = next((inf['start'] + w[1] for w in inf['words'] if clean(w[0]) == sw), inf['start'] + 2.8)
    t1 = next((inf['start'] + w[2] for w in inf['words'] if clean(w[0]) == ew), inf['start'] + 4.8)
    return t0, t1

def draw_hook(fr, t, lay):
    inf = ST.INFO[0]; tl = t - inf['start']; H_ = ST.hook; acc = ST.accent
    img = stroke_lines(((H_['line1'], 124, WHITE), (H_['line2'], 86, tuple(acc))))
    q = min(1, tl / 0.22); sc = 1.6 - 0.6 * out_back(q) if q < 1 else 1.0; fade = min(1, (inf['end'] - t) / 0.3)
    overlay(fr, img, W / 2, lay['hook_y'], sc, min(1, tl / 0.08) * fade)
    ht = hook_times(inf)
    if ht and t >= ht[0]:
        c = H_['counter']; q = min(1, (t - ht[0]) / max(0.5, ht[1] - ht[0])); v = int(c['value'] * (1 - (1 - q) ** 3))
        pa = min(1, (t - ht[0]) / 0.15); pq = out_back(min(1, (t - ht[0]) / 0.3))
        overlay(fr, big_img(str(v), c.get('unit', ''), acc), W / 2, lay['big_y'], 0.9 + 0.1 * pq, pa * min(1, (inf['end'] - t) / 0.3))

def brand_gold():
    """Warna utama brand (default emas Bapak Gaptek; bisa diganti lewat brand.color)."""
    c = ST.brand.get('color'); return tuple(c) if c else GOLD

def brand_gold_l():
    c = ST.brand.get('color')
    return tuple(int(v + (255 - v) * 0.45) for v in c) if c else GOLD_L

@lru_cache(maxsize=8)
def tag_img(txt_, col=GOLD):
    f = F(FB, 34); im = Image.new('RGBA', (560, 60), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    x = 280 - (sum(f.getlength(c) for c in txt_) + 6 * (len(txt_) - 1)) / 2
    for c in txt_:
        d.text((x + 2, 32), c, font=f, fill=(0, 0, 0, 160), anchor='lm'); d.text((x, 30), c, font=f, fill=tuple(col) + (255,), anchor='lm'); x += f.getlength(c) + 6
    return np.array(im)

def draw_tag_progress(fr, t):
    if ST.brand.get('tag'): overlay(fr, tag_img(ST.brand['tag'], brand_gold()), W / 2, 168, 1.0, 0.9)
    fr[0:9, :int(W * min(1, t / ST.E0))] = ST.accent[::-1]

# ====================================================================== end card (hitam-emas, jangkar identitas)
@lru_cache(maxsize=200)
def track_spr(text, size, track, fill, f=FM, maxw=960):
    ft = F(f, size); advs = [ft.getlength(c) for c in text]; tot = sum(advs) + track * (len(text) - 1)
    if tot > maxw:
        k = maxw / tot; size = size * k; track = track * k; ft = F(f, size); advs = [ft.getlength(c) for c in text]; tot = sum(advs) + track * (len(text) - 1)
    asc, desc = ft.getmetrics(); im = Image.new('RGBA', (int(tot) + 50, asc + desc + 50), (0, 0, 0, 0)); d = ImageDraw.Draw(im); x = 25
    for c, a in zip(text, advs): d.text((x, 25), c, font=ft, fill=tuple(fill) + (255,), anchor='la'); x += a + track
    return np.array(im)

@lru_cache(maxsize=60)
def line_spr(w, col=GOLD, h=4):
    im = Image.new('RGBA', (w + 20, h + 8), (0, 0, 0, 0)); ImageDraw.Draw(im).rectangle((10, 4, 10 + w, 4 + h - 1), fill=tuple(col) + (255,)); return np.array(im)

@lru_cache(maxsize=8)
def follow_btn(glow, col=GOLD, col_l=GOLD_L):
    w, h = 380, 96; im, d = canvas(w + 60, h + 60)
    for k, al in enumerate((26, 16, 8)):
        r = 10 + k * 8
        d.rounded_rectangle(((30 - r / 2) * SS, (30 - r / 2) * SS, (w + 30 + r / 2) * SS, (h + 30 + r / 2) * SS), radius=int((h / 2 + r / 2) * SS), outline=tuple(col) + (int(al * glow),), width=4 * SS)
    d.rounded_rectangle((30 * SS, 30 * SS, (w + 30) * SS, (h + 30) * SS), radius=(h // 2) * SS, fill=(10, 10, 12, 255), outline=tuple(col) + (255,), width=4 * SS)
    ft = F(FM, 36 * SS); tr = 7 * SS; txt_ = 'FOLLOW'; advs = [ft.getlength(c) for c in txt_]; x = (w + 60) * SS / 2 - (sum(advs) + tr * 5) / 2
    for c, a in zip(txt_, advs): d.text((x, (h + 60) * SS / 2), c, font=ft, fill=tuple(col_l) + (255,), anchor='lm'); x += a + tr
    return done(im)

_PART = None
def endcard(tl):
    global _PART
    if _PART is None:
        rs = np.random.default_rng(11); _PART = [(rs.uniform(0, W), rs.uniform(0, H), rs.uniform(14, 40), rs.uniform(4, 10), rs.uniform(0, 6.28)) for _ in range(34)]
    fr = np.zeros((H, W, 3), np.uint8); B = ST.brand; G, GL = brand_gold(), brand_gold_l()
    for (x, y0, sp, r, ph) in _PART:
        y = (y0 - sp * tl) % H; a = (0.10 + 0.10 * math.sin(tl * 1.6 + ph)) * min(1, tl / 0.6)
        if a > 0.02: cv2.circle(fr, (int(x + 8 * math.sin(tl * 0.7 + ph)), int(y)), int(r), tuple(int(c * a * 4) for c in G[::-1]), -1, cv2.LINE_AA)
    CY = 905
    u = out_cubic(tl / 0.8); w = int(560 * u)
    if w > 4: overlay(fr, line_spr(w, G), W / 2, CY - 150, 1.0, min(1, tl / 0.3))
    u = (tl - 0.2) / 1.0
    if u > 0 and B.get('title'): overlay(fr, track_spr(B['title'], 96, int(lerp(46, 22, out_cubic(u))), WHITE, FM), W / 2, CY - 30 + 22 * (1 - out_cubic(u)), 1.0, out_cubic(u * 1.5))
    u = (tl - 0.7) / 0.6
    if u > 0 and B.get('tagline'): overlay(fr, track_spr(B['tagline'], 34, 9, GL, FL), W / 2, CY + 52 + 12 * (1 - out_cubic(u)), 1.0, out_cubic(u) * 0.95)
    u = (tl - 0.95) / 0.6
    if u > 0 and B.get('handle'): overlay(fr, track_spr(B['handle'], 46, 8, G, FM), W / 2, CY + 128 + 14 * (1 - out_cubic(u)), 1.0, out_cubic(u))
    u = (tl - 1.2) / 0.5
    if u > 0: overlay(fr, line_spr(int(120 * out_cubic(u)), G, 3), W / 2, CY + 192, 1.0, 1.0)
    u = (tl - 1.4) / 0.6
    if u > 0 and B.get('follow'): overlay(fr, track_spr(B['follow'], 28, 5, (150, 150, 150), FM), W / 2, CY + 245, 1.0, out_cubic(u) * 0.95)
    if tl > 1.7:
        p = out_back(min(1, (tl - 1.7) / 0.5)); pulse = 1 + 0.025 * math.sin(tl * 4.2); ga = 0.6 + 0.4 * math.sin(tl * 4.2)
        overlay(fr, follow_btn(round(ga, 1), G, GL), W / 2, CY + 365, min(p, 1.04) * pulse, min(1, (tl - 1.7) / 0.2))
    out_a = 1 - smooth((tl - (END_DUR - 0.4)) / 0.4)
    return fr if out_a >= 0.999 else (fr.astype(np.float32) * out_a).astype(np.uint8)

END_DUR = 4.0
