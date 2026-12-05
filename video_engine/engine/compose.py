"""Penyusun: config -> style -> timeline -> frame(t) -> video/audio."""
from .base import *
from . import audio as A
from . import visual as V
from . import overlays as O
from . import fx as X
from . import explain as EX

CATALOG = json.load(open(os.path.join(HERE, 'styles.json'), encoding='utf-8'))
X.set_catalog(CATALOG)
GAP, LAST_TAIL = 0.38, 0.90
DEFAULT_BRAND = dict(tag='BAPAK GAPTEK', title='BAPAK GAPTEK', tagline='TEKNOLOGI ITU MUDAH', handle='@Bapak_Gaptek',
                     follow='SIMPAN   \u00b7   BAGIKAN   \u00b7   FOLLOW')

# ====================================================================== style
def resolve_style(sty):
    sty = dict(sty or {}); pack = sty.pop('pack', None)
    base = {}
    if pack:
        if pack not in CATALOG['packs']: raise ValueError(f"pack '{pack}' tidak ada. Pilihan: {list(CATALOG['packs'])}")
        base = {k: v for k, v in CATALOG['packs'][pack].items() if k in ('frame', 'frame_alt', 'frame_hook', 'frame_end', 'motion', 'subtitle', 'accent', 'audio')}
    res = dict(frame='full', motion='kenburns', subtitle='karaoke', accent='kuning', audio='hangat', format='bebas')
    res.update(base); res.update(sty)
    res.setdefault('interrupt_every', CATALOG['rules']['interrupt_every'])
    for k in ('frame', 'frame_alt', 'frame_hook', 'frame_end', 'motion', 'subtitle', 'accent', 'audio', 'format'):
        if k in res and res[k] is not None:
            ax = 'frame' if k.startswith('frame') else k
            if res[k] not in CATALOG['axes'][ax]: raise ValueError(f"style.{k}='{res[k]}' tidak valid. Pilihan: {CATALOG['axes'][ax]}")
    for k in ('hook_fx', 'hook_text'):  # v3.1: 'auto' (default) diundi deterministik dari judul; atau tulis langsung
        v = res.get(k) or 'auto'
        if v != 'auto' and v not in CATALOG['axes'][k]: raise ValueError(f"style.{k}='{v}' tidak valid. Pilihan: {CATALOG['axes'][k]} atau 'auto'")
        res[k] = v
    res['pack'] = pack
    return res

def set_style(sty):
    ST.style = resolve_style(sty)
    s = ST.style; ST.accent = ACCENTS[s['accent']]
    mo = V.MOTION[s['motion']]; ST.TR = mo['TR']; ST.trans = (ST.cfg.get('transitions') if s['motion'] == 'kenburns' and ST.cfg.get('transitions') else mo['trans'])
    V.clear_cache(); O.sub_karaoke.cache_clear(); O.chip_img.cache_clear()
    if ST.S:
        assign_frames(); X.plan()
        for ax in ('hook_fx', 'hook_text'):
            if s[ax] == 'auto': s[ax] = X.pick_auto(ax)

def assign_frames():
    s = ST.style; prim = s['frame']; alt = s.get('frame_alt') or prim
    fh = s.get('frame_hook') or prim; fe = s.get('frame_end') or prim
    every = float(s.get('interrupt_every', 9.0)); out = []; cur = prim; last = 0.0
    for i, (sc, inf) in enumerate(zip(ST.S, ST.INFO)):
        if sc.get('frame'): f = sc['frame']
        elif i == 0: f = fh
        elif i == len(ST.S) - 1: f = fe
        else:
            if inf['start'] - last >= every and alt != prim:
                cur = alt if cur == prim else prim; last = inf['start']
            f = cur
        out.append(f)
    ST.frames = out

# ====================================================================== config
def load_config(path):
    cfg = json.load(open(path, encoding='utf-8')); ST.cfg = cfg
    ST.work = cfg.get('work_dir', ST.work).rstrip('/') + '/'; ST.out = cfg.get('out_dir', ST.out).rstrip('/') + '/'
    ST.input_dirs = cfg.get('input_dirs', ST.input_dirs)
    os.makedirs(ST.work, exist_ok=True); os.makedirs(ST.out, exist_ok=True)
    ST.brand = {**DEFAULT_BRAND, **cfg.get('brand', {})}; ST.hook = cfg.get('hook')
    ST.S = []
    for sc in cfg['scenes']:
        d = dict(sc)
        if ST.cfg.get('engine_profile') == 'story' and d.get('fx') == 'vib': d['fx'] = None
        d['chips'] = [tuple(c) for c in sc.get('chips', [])]; d['pills'] = [tuple(p) for p in sc.get('pills', [])]; ST.S.append(d)
    steps = [int(s['step']) for s in ST.S if 'step' in s]; ST.step_total = max(steps + [3])
    return cfg

def load_base(name):
    im = cv2.imread(find_file(name))
    if im is None: raise ValueError(f'gambar tidak terbaca: {name}')
    s = max(W / im.shape[1], H / im.shape[0])
    im = cv2.resize(im, (int(round(im.shape[1] * s)), int(round(im.shape[0] * s))), interpolation=cv2.INTER_LANCZOS4)
    x0 = (im.shape[1] - W) // 2; y0 = (im.shape[0] - H) // 2; im = im[y0:y0 + H, x0:x0 + W]
    return cv2.addWeighted(im, 1.35, cv2.GaussianBlur(im, (0, 0), 1.2), -0.35, 0)

# ====================================================================== timeline
def build_timeline():
    voices = []; info = []; t = 0.0
    for s in ST.S:
        a = A.load_voice(find_file(s['v'])); wt, sp0, sp1 = A.word_times(s['text'], a); dur = len(a) / SR
        info.append(dict(start=t, adur=dur, words=wt, speech=(sp0, sp1))); voices.append(a); t += dur + GAP
    info[-1]['end'] = info[-1]['start'] + info[-1]['adur'] + LAST_TAIL
    for i in range(len(ST.S) - 1): info[i]['end'] = info[i + 1]['start']
    for s, inf in zip(ST.S, info):
        chips = []
        for c in s['chips']:
            trig, title, sub = c[0], c[1], c[2]; cta = len(c) > 3 and c[3] == 'cta'; tt = None
            for w, t0, t1 in inf['words']:
                if clean(w) == clean(trig): tt = inf['start'] + t0; break
            if tt is None:
                print(f"  PERINGATAN: kata pemicu chip '{trig}' tidak ditemukan di adegan '{s['text'][:30]}...' -> pakai +1.0s"); tt = inf['start'] + 1.0
            chips.append([tt, title, sub, None, cta])
        for k in range(len(chips)): chips[k][3] = chips[k + 1][0] if k + 1 < len(chips) else inf['end'] - 0.25
        inf['chips'] = chips
        pills = []
        for p in s['pills']:
            trig, text, px, py = p[0], p[1], float(p[2]), float(p[3]); tt = None
            for w, t0, t1 in inf['words']:
                if clean(w) == clean(trig): tt = inf['start'] + t0; break
            if tt is None:
                print(f"  PERINGATAN: kata pemicu pil '{trig}' tidak ditemukan di adegan '{s['text'][:30]}...' -> pakai +0.8s"); tt = inf['start'] + 0.8
            pills.append([tt, text, px, py, inf['end'] - 0.25])
        inf['pills'] = pills
        chunks = []; cur = []
        for (w, t0, t1) in inf['words']:
            cur.append((w, t0, t1))
            if len(cur) >= 3 or w[-1] in ',.?!:' or sum(len(x[0]) for x in cur) > 20: chunks.append(cur); cur = []
        if cur: chunks.append(cur)
        inf['chunks'] = chunks
        pulses = [inf['words'][0][1]] if inf['words'] else []
        for k in range(1, len(inf['words'])):
            if inf['words'][k - 1][0][-1] in '.?!': pulses.append(inf['words'][k][1])
        pulses += [c[0] - inf['start'] for c in chips]; inf['pulses'] = sorted(pulses)
        inf['side'] = 'center'
    return voices, info, info[-1]['end']

def init():
    voices, ST.INFO, ST.E0 = build_timeline(); ST.TOTAL = ST.E0 + O.END_DUR
    ST.bases = [load_base(s['img']) for s in ST.S]
    set_style(ST.cfg.get('style', {}))
    return voices

# ====================================================================== frame
def scene_at(t):
    for i in range(len(ST.S) - 1, -1, -1):
        if t >= ST.INFO[i]['start']: return i
    return 0

def render_scene(i, t, zmul=1.0):
    fr = V.FRAMES[ST.frames[i]](i, t, V.scene_view(i, t, zmul))
    fr = X.apply_scene(fr, i, t)                                   # efek bersyarat (glow/flare/sweep/partikel/paralaks)
    if i == 0 and ST.hook: fr = X.hook_post(fr, t - ST.INFO[0]['start'])  # pembuka hook (buka/kilat/glitch/iris/tenang)
    fr = V.post_motion(fr, i, t)
    return EX.draw(fr, i, t)                                       # v3.2: animasi penjelas (bila ada field 'anim')

def compose(t):
    if t >= ST.E0: return O.endcard(t - ST.E0)
    i = scene_at(t); inf = ST.INFO[i]; B = inf['end']; last = i == len(ST.S) - 1
    tq = math.floor(t * V.STOP_FPS) / V.STOP_FPS if ST.style['motion'] == 'stopmotion' else t
    rng = np.random.default_rng(int(t * 1000) % 100000); TR = ST.TR
    if TR > 0 and not last and t > B - TR:
        q = (t - (B - TR)) / TR; kind = ST.trans[i % len(ST.trans)]; zA, zB = V.transition_zoom(kind, q)
        fr = V.transition(kind, render_scene(i, tq, zA), render_scene(i + 1, tq, zB), q, rng, i)
    else:
        fr = render_scene(i, tq)
        if last and t > B - 0.4: fr = (fr.astype(np.float32) * (1 - smooth((t - (B - 0.4)) / 0.4))).astype(np.uint8)
    lay = V.LAYOUT[ST.frames[i]]
    O.draw_big(fr, tq, i, lay); O.draw_badge(fr, tq, i, lay)
    if i == 0 and ST.hook: O.draw_hook(fr, tq, lay)
    O.draw_chips(fr, tq, i, lay); X.draw_pills(fr, tq, i); O.draw_subs(fr, tq - inf['start'], i, lay); O.draw_tag_progress(fr, t)
    return fr

# ====================================================================== audio events / render
def build_events():
    hk, hg = X.hook_sfx(); ev = [(0.0, hk, hg)] + X.sfx_events(); kinds = {'glitch': 'glitch', 'snapcut': 'tick', 'cut': 'tick'}
    for i in range(len(ST.S) - 1):
        B = ST.INFO[i]['end']; k = ST.trans[i % len(ST.trans)]; sk = kinds.get(k, 'whoosh')
        ev.append((B - ST.TR - (0.18 if sk == 'whoosh' else 0.0) if ST.TR > 0 else B, sk, 1.0))
    for s, inf in zip(ST.S, ST.INFO):
        for c in inf['chips']: ev.append((c[0], 'blip', 1.0))
        lab = str(s.get('label', '')).upper()
        if lab in O.STAMP_RED | O.STAMP_GREEN: ev.append((inf['start'] + 0.12, 'thud', 1.0))
        elif 'num' in s or 'step' in s: ev.append((inf['start'] + 0.1, 'blip', 1.0))
    ht = O.hook_times(ST.INFO[0]) if ST.hook else None
    if ht: ev.append((ht[1], 'ting', 1.0))
    ev += EX.sfx_events()
    ev.append((ST.E0 + 0.3, 'chime', 1.0)); return [e for e in ev if e[0] >= 0]

def make_audio(voices):
    A.synth_audio(voices, ST.INFO, ST.TOTAL, build_events(), ST.style['audio'], ST.work + 'mix.wav')

def render_video(limit_s=None):
    total = ST.TOTAL if not limit_s else min(ST.TOTAL, limit_s); nfr = int(total * FPS)
    crf = str(ST.cfg.get('crf') or {'stopmotion': 22, 'cinematic': 22}.get(ST.style['motion'], 18))  # gerak ber-grain butuh CRF lebih tinggi
    cmd = ['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
           '-c:v', 'libx264', '-preset', os.environ.get('V3_PRESET', 'medium'), '-crf', crf, '-pix_fmt', 'yuv420p',
           '-profile:v', 'high', '-level', '4.2', '-movflags', '+faststart', '-an', ST.work + 'video.mp4']
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in range(nfr):
        pr.stdin.write(compose(f / FPS).tobytes())
        if f % 150 == 0: print('frame', f, '/', nfr, flush=True)
    pr.stdin.close(); pr.wait(); print('video ok')

def mux():
    out = ST.out + ST.cfg.get('output', 'video_bapak_gaptek.mp4')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', ST.work + 'video.mp4', '-i', ST.work + 'mix.wav', '-map', '0:v', '-map', '1:a',
                    '-c:v', 'copy', '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11', '-c:a', 'aac', '-b:a', '192k', '-ar', '44100',
                    '-shortest', '-movflags', '+faststart', out], check=True)
    print('final ->', out); return out

