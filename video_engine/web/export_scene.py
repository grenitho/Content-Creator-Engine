"""v4: ekspor timeline v3 (ST) menjadi work/web/scene.js + gambar + font untuk renderer browser (Chrome)."""
import os, json, shutil, cv2
from engine.base import ST, W, H, FPS, HERE
from engine import visual as V

SUPPORTED_ANIMS = ('baki', 'bibit', 'cakar', 'pelampung', 'baris', 'turbin', 'poros', 'kompresor', 'dingin', 'katup', 'tapak', 'salur', 'apung', 'aus', 'sinyal', 'senyap', 'pantul', 'kilau', 'gabung', 'lentur', 'regang', 'harian', 'karpet', 'digit')
SUPPORTED_FX = ('debu', 'percikan', 'sweep', 'glow', 'flare', 'bintang')

def export(web_dir):
    os.makedirs(web_dir + '/img', exist_ok=True); os.makedirs(web_dir + '/fonts', exist_ok=True)
    for f in ('Poppins-Bold.ttf', 'Poppins-Medium.ttf', 'Poppins-Light.ttf'): shutil.copy(os.path.join(HERE, 'fonts', f), web_dir + '/fonts/' + f)
    for f in ('renderer.html', 'renderer.js', 'anims.js'): shutil.copy(os.path.join(HERE, 'web', f), web_dir + '/' + f)
    st = ST.style
    if st.get('motion') != 'cinematic' or st.get('subtitle') != 'karaoke':
        print('  PERINGATAN v4: hanya gaya Sinema (cinematic + karaoke) yang didukung mesin browser; gaya lain dipaksa ke Sinema.')
    scenes = []
    for i, (s, inf) in enumerate(zip(ST.S, ST.INFO)):
        cv2.imwrite(f'{web_dir}/img/s{i}.jpg', ST.bases[i], [cv2.IMWRITE_JPEG_QUALITY, 96])
        pr = V.PRESETS['cinematic'][i % len(V.PRESETS['cinematic'])]
        c0, c1 = (list(s['cam'][0]), list(s['cam'][1])) if s.get('cam') else (list(pr[0]), list(pr[1]))
        ez = s.get('ease') or pr[2]
        a = s.get('anim')
        if a and a not in SUPPORTED_ANIMS: raise ValueError(f"v4: animasi '{a}' belum ada di mesin browser (tersedia: {SUPPORTED_ANIMS}). Tulis di web/anims.js atau pakai v3.")
        fx = []
        for sp in ST.fxplan[i]:
            if sp['jenis'] in SUPPORTED_FX: fx.append(sp)
            else: print(f"  catatan v4: efek '{sp['jenis']}' adegan {i + 1} belum didukung mesin browser, dilewati.")
        scenes.append(dict(img=f'img/s{i}.jpg', start=inf['start'], end=inf['end'], c0=c0, c1=c1, ez=ez,
                           chunks=[[[w, a0, a1] for (w, a0, a1) in ch] for ch in inf['chunks']],
                           chips=[dict(t_in=c[0], title=c[1], sub=c[2], t_out=c[3], cta=bool(c[4])) for c in inf['chips']],
                           pills=[dict(t_in=p[0], text=p[1], x=p[2], y=p[3], t_out=p[4]) for p in inf['pills']],
                           anim=a, anim_at=float(s.get('anim_at', 0)), fx=fx))
    hk = None
    if ST.hook: hk = dict(line1=ST.hook['line1'], line2=ST.hook['line2'])
    D = dict(W=W, H=H, fps=FPS, total=ST.TOTAL, E0=ST.E0, accent=list(ST.accent), brand=ST.brand, hook=hk,
             hook_fx=ST.style.get('hook_fx', 'kilat'), hook_text=ST.style.get('hook_text', 'naik'), tr=0.6, scenes=scenes)
    open(web_dir + '/scene.js', 'w', encoding='utf-8').write('const D=' + json.dumps(D, ensure_ascii=False) + ';')
    return D
