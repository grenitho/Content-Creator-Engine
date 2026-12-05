"""v5: ekspor timeline + template full-canvas 1080x1920 tersinkronisasi kata_pemicu TTS."""
import os, json, shutil, cv2
from engine.base import ST, W, H, FPS, HERE, clean
from engine import visual as V

SUPPORTED_ANIMS = ('baki', 'bibit', 'cakar', 'pelampung', 'baris', 'turbin', 'poros', 'kompresor', 'dingin', 'katup', 'tapak', 'salur', 'apung', 'aus', 'sinyal', 'senyap', 'pantul', 'kilau', 'gabung', 'lentur', 'regang', 'harian', 'karpet', 'digit', 'sensor', 'percik', 'tembaga', 'tunda', 'padam', 'tanpatangki', 'pagi', 'ventilasi', 'penutup')
SUPPORTED_FX = ('debu', 'percikan', 'sweep', 'glow', 'flare', 'bintang')


def _resolve_trigger_offset(inf, trig_word, default_ratio=0.42):
    dur = max(0.5, inf['end'] - inf['start'])
    if trig_word:
        tw = clean(str(trig_word))
        if tw:
            for w, t0, t1 in inf.get('words', []):
                cw = clean(w)
                if cw == tw or (len(tw) >= 4 and tw in cw):
                    return round(max(0.15, min(dur - 0.35, t0)), 3)
    return round(max(0.25, min(dur - 0.4, dur * default_ratio)), 3)


def export(web_dir):
    os.makedirs(web_dir + '/img', exist_ok=True)
    os.makedirs(web_dir + '/fonts', exist_ok=True)
    for f in ('Poppins-Bold.ttf', 'Poppins-Medium.ttf', 'Poppins-Light.ttf'):
        shutil.copy(os.path.join(HERE, 'fonts', f), web_dir + '/fonts/' + f)
    for f in ('renderer.html', 'renderer.js', 'anims.js'):
        shutil.copy(os.path.join(HERE, 'web', f), web_dir + '/' + f)

    tpl_js = os.path.join(HERE, 'web', 'scene_templates.js')
    if os.path.exists(tpl_js):
        with open(tpl_js, 'r', encoding='utf-8') as tf, open(web_dir + '/anims.js', 'a', encoding='utf-8') as af:
            af.write('\n// --- FULL CANVAS SCENE TEMPLATES (v5) ---\n' + tf.read() + '\n')

    custom_js = ST.cfg.get('custom_anims_js')
    if custom_js and os.path.exists(custom_js):
        with open(custom_js, 'r', encoding='utf-8') as cf, open(web_dir + '/anims.js', 'a', encoding='utf-8') as af:
            af.write('\n// --- CUSTOM TOPIC ANIMS ---\n' + cf.read() + '\n')

    st = ST.style
    if st.get('motion') != 'cinematic' or st.get('subtitle') != 'karaoke':
        print('  PERINGATAN v4: hanya gaya Sinema (cinematic + karaoke) yang didukung mesin browser; gaya lain dipaksa ke Sinema.')

    scenes = []
    custom_names = set(ST.cfg.get('custom_anim_names') or [])
    for i, (s, inf) in enumerate(zip(ST.S, ST.INFO)):
        cv2.imwrite(f'{web_dir}/img/s{i}.jpg', ST.bases[i], [cv2.IMWRITE_JPEG_QUALITY, 96])
        pr = V.PRESETS['cinematic'][i % len(V.PRESETS['cinematic'])]
        c0, c1 = (list(s['cam'][0]), list(s['cam'][1])) if s.get('cam') else (list(pr[0]), list(pr[1]))
        ez = s.get('ease') or pr[2]
        a = s.get('anim')
        tpl = dict(s['tpl']) if isinstance(s.get('tpl'), dict) else None
        if tpl is not None:
            tpl['trig_t'] = _resolve_trigger_offset(inf, tpl.get('kata_pemicu'))
        elif a and a not in SUPPORTED_ANIMS and a not in custom_names:
            raise ValueError(f"v4: animasi '{a}' belum ada di mesin browser.")

        fx = []
        for sp in ST.fxplan[i]:
            if sp['jenis'] in SUPPORTED_FX:
                fx.append(sp)

        scenes.append(dict(
            img=f'img/s{i}.jpg',
            start=inf['start'],
            end=inf['end'],
            c0=c0,
            c1=c1,
            ez=ez,
            chunks=[[[w, a0, a1] for (w, a0, a1) in ch] for ch in inf['chunks']],
            chips=[dict(t_in=c[0], title=c[1], sub=c[2], t_out=c[3], cta=bool(c[4])) for c in inf['chips']],
            pills=[dict(t_in=p[0], text=p[1], x=p[2], y=p[3], t_out=p[4]) for p in inf['pills']],
            anim=a,
            anim_at=float(s.get('anim_at', 0)),
            tpl=tpl,
            fx=fx,
        ))

    hk = None
    if ST.hook:
        hk = dict(line1=ST.hook['line1'], line2=ST.hook['line2'])
    D = dict(
        W=W,
        H=H,
        fps=FPS,
        total=ST.TOTAL,
        E0=ST.E0,
        accent=list(ST.accent),
        brand=ST.brand,
        hook=hk,
        hook_fx=ST.style.get('hook_fx', 'kilat'),
        hook_text=ST.style.get('hook_text', 'naik'),
        tr=0.45,
        scenes=scenes,
    )
    open(web_dir + '/scene.js', 'w', encoding='utf-8').write('const D=' + json.dumps(D, ensure_ascii=False) + ';')
    return D
