#!/usr/bin/env python3
"""Bapak Gaptek v3 - CLI.
  python3 build.py CONFIG timing                 daftar waktu adegan/kata/chip + gaya terpilih
  python3 build.py CONFIG preview T1 T2 ...      PNG pratinjau pada detik T1, T2 ... (work/preview.png)
  python3 build.py CONFIG gallery [pack ...]     contact sheet semua (atau sebagian) pack dengan naskah yang sama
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
    elif mode == 'preview':
        ims = [cv2.resize(C.compose(float(x)), (360, 640)) for x in a[2:]]
        cv2.imwrite(ST.work + 'preview.png', np.hstack(ims)); print('preview ->', ST.work + 'preview.png')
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
    elif mode == 'audio': C.make_audio(voices); print('audio ok')
    elif mode == 'video': C.render_video()
    elif mode == 'final': C.mux()
    elif mode == 'all':
        C.make_audio(voices); print('audio ok', flush=True); C.render_video(); C.mux()
    else: print(__doc__); return 1
    return 0
if __name__ == '__main__': sys.exit(main())
