#!/usr/bin/env python3
"""Bapak Gaptek v3 - CLI.
  python3 build.py CONFIG timing                 daftar waktu adegan/kata/chip + gaya terpilih
  python3 build.py CONFIG preview T1 T2 ...      PNG pratinjau pada detik T1, T2 ... (work/preview.png)
  python3 build.py CONFIG gallery [pack ...]     contact sheet semua (atau sebagian) pack dengan naskah yang sama
  python3 build.py CONFIG hooks                  contact sheet 9 gaya pembuka hook (pakai hook + adegan 1 dari config)
  python3 build.py CONFIG fx [jenis ...]         contact sheet efek (glow flare sweep bintang debu percikan hujan gelembung bit parallax) pada adegan tengah
  python3 build.py CONFIG audio|video|final|all  render (all = audio+video+mux; pakai run_detached.sh)
  python3 build.py demo [DIR]                    buat aset demo + config lalu cetak path-nya"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def main():
    a = sys.argv[1:]
    if not a: print(__doc__); return 1
    if a[0] == 'demo':
        d = a[1] if len(a) > 1 else '/home/claude/demo'
        os.system(f'python3 "{os.path.dirname(os.path.abspath(__file__))}/tools/make_demo_assets.py" "{d}"'); return 0
    if len(a) < 2: print(__doc__); return 1
    from engine import compose as C
    from engine.base import ST, W, H, FPS, cv2, np, Image, ImageDraw, F, FB, FM
    C.load_config(a[0]); mode = a[1]; voices = C.init()
    if mode == 'timing':
        print('GAYA :', {k: v for k, v in ST.style.items() if v is not None})
        print('BINGKAI per adegan:', ST.frames)
        for i, inf in enumerate(ST.INFO):
            print(i + 1, round(inf['start'], 2), round(inf['end'], 2), 'bicara', [round(x, 2) for x in inf['speech']])
            print('   kata ', [(w, round(s, 2)) for w, s, e in inf['words']])
            print('   chip ', [(round(c[0], 2), c[1]) for c in inf['chips']])
        print('E0', round(ST.E0, 2), 'TOTAL', round(ST.TOTAL, 2))
        print('PEMBUKA HOOK:', ST.style.get('hook_fx'), '| teks hook:', ST.style.get('hook_text'), '| tema topik:', ST.topic_theme, '| fx_level:', ST.cfg.get('fx_level', 'normal'))
        for i, (pl, fi) in enumerate(zip(ST.fxplan, ST.fxinfo)):
            print(f"EFEK adegan {i + 1}: {fi['mode']:9s} tema={fi['tema']} skor={fi['hits']} ->", [ (sp['jenis'] + (':' + sp['warna'] if sp.get('warna') else '')) for sp in pl] or '-')
        for i, inf in enumerate(ST.INFO):
            if inf.get('pills'): print(f'PIL adegan {i + 1}:', [(round(p[0], 2), p[1]) for p in inf['pills']])
    elif mode == 'preview' and os.environ.get('V4_ENGINE') != 'python':
        from web import export_scene as XS, render as RW
        XS.export(ST.work + 'web'); RW.preview(ST.work + 'web', [float(x) for x in a[2:]], ST.work + 'preview.png'); print('preview ->', ST.work + 'preview.png')
    elif mode == 'preview':
        ims = [cv2.resize(C.compose(float(x)), (360, 640)) for x in a[2:]]
        cv2.imwrite(ST.work + 'preview.png', np.hstack(ims)); print('preview (python) ->', ST.work + 'preview.png')
    elif mode == 'gallery':
        packs = a[2:] or list(C.CATALOG['packs'])
        i1, i2, i3, i4 = ST.INFO[0], ST.INFO[1], ST.INFO[min(2, len(ST.INFO) - 1)], ST.INFO[min(3, len(ST.INFO) - 1)]
        times = [i1['start'] + 1.6, i2['start'] + 0.55, i3['start'] + 2.0, i4['start'] + 2.2, ST.E0 + 2.3]
        tw, th, lab = 216, 384, 250; rows = []
        for p in packs:
            C.set_style({'pack': p}); pk = C.CATALOG['packs'][p]
            tiles = [cv2.resize(C.compose(t), (tw, th), interpolation=cv2.INTER_AREA) for t in times]
            L = Image.new('RGB', (lab, th), (14, 14, 18)); d = ImageDraw.Draw(L)
            d.text((14, 16), pk['nama'], font=F(FB, 24), fill=(255, 214, 0)); y = 62
            for ln in (f"bingkai  {pk['frame']}" + (f" + {pk['frame_alt']}" if pk.get('frame_alt') else ''), f"gerak    {pk['motion']}", f"subtitle {pk['subtitle']}", f"aksen    {pk['accent']}", f"audio    {pk['audio']}"):
                d.text((14, y), ln, font=F(FM, 16), fill=(210, 210, 215)); y += 28
            rows.append(np.hstack([np.array(L)[..., ::-1]] + tiles))
        sheet = np.vstack(rows); cv2.imwrite(ST.work + 'gallery.png', sheet); print('gallery ->', ST.work + 'gallery.png', sheet.shape)
    elif mode == 'hooks':
        if not ST.hook: print('config tidak punya "hook"; pembuka hook hanya jalan bila ada.'); return 1
        times = [0.05, 0.2, 0.4, 0.7, 1.3]; tw, th, lab = 216, 384, 250; rows = []; keep = ST.style['hook_fx']
        for kd in C.CATALOG['axes']['hook_fx']:
            ST.style['hook_fx'] = kd; info = C.CATALOG['hook_fx_info'][kd]
            tiles = [cv2.resize(C.compose(t), (tw, th), interpolation=cv2.INTER_AREA) for t in times]
            L = Image.new('RGB', (lab, th), (14, 14, 18)); d = ImageDraw.Draw(L); d.text((14, 16), info['nama'], font=F(FB, 24), fill=(255, 214, 0))
            y = 62
            for ln in (kd, '', *__import__('textwrap').wrap(info['deskripsi'], 26)[:5]):
                d.text((14, y), ln, font=F(FM, 15), fill=(210, 210, 215)); y += 24
            rows.append(np.hstack([np.array(L)[..., ::-1]] + tiles))
        ST.style['hook_fx'] = keep
        sheet = np.vstack(rows); cv2.imwrite(ST.work + 'hooks.png', sheet); print('hooks ->', ST.work + 'hooks.png', sheet.shape)
    elif mode == 'fx':
        names = a[2:] or ['glow', 'flare', 'sweep', 'bintang', 'debu', 'percikan', 'hujan', 'gelembung', 'bit', 'parallax']
        i = min(1, len(ST.S) - 1); st = ST.INFO[i]['start']; times = [st + 0.9, st + 1.4, st + 2.2]; tw, th, lab = 216, 384, 200; rows = []; keep = ST.fxplan
        for nm in names:
            sp = {'jenis': nm}
            if nm == 'glow': sp.update(warna='api', mode='bawah')
            ST.fxplan = [[] for _ in ST.S]; ST.fxplan[i] = [sp]
            tiles = [cv2.resize(C.compose(t), (tw, th), interpolation=cv2.INTER_AREA) for t in times]
            L = Image.new('RGB', (lab, th), (14, 14, 18)); ImageDraw.Draw(L).text((14, 16), nm, font=F(FB, 24), fill=(255, 214, 0))
            rows.append(np.hstack([np.array(L)[..., ::-1]] + tiles))
        ST.fxplan = keep
        sheet = np.vstack(rows); cv2.imwrite(ST.work + 'fx.png', sheet); print('fx ->', ST.work + 'fx.png', sheet.shape)
    elif mode == 'audio': C.make_audio(voices); print('audio ok')
    elif mode == 'video' and os.environ.get('V4_ENGINE') != 'python':
        from web import export_scene as XS, render as RW
        XS.export(ST.work + 'web'); RW.video(ST.work + 'web', ST.TOTAL, FPS, ST.work + 'video.mp4', int(ST.cfg.get('crf') or 22))
    elif mode == 'video': C.render_video()
    elif mode == 'final': C.mux()
    elif mode == 'all':
        C.make_audio(voices); print('audio ok', flush=True)
        if os.environ.get('V4_ENGINE') == 'python': C.render_video()
        else:
            from web import export_scene as XS, render as RW
            XS.export(ST.work + 'web'); RW.video(ST.work + 'web', ST.TOTAL, FPS, ST.work + 'video.mp4', int(ST.cfg.get('crf') or 22))
        C.mux()
    else: print(__doc__); return 1
    return 0
if __name__ == '__main__': sys.exit(main())
