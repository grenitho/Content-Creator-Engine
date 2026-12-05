#!/usr/bin/env python3
"""Pengundi gaya video Bapak Gaptek (anti-monoton).

Contoh:
  python3 pick_style.py --history-file style_history.json --topic keamanan --save style_history.json
  python3 pick_style.py --history "sirene,album,sinema" --mode pack
  python3 pick_style.py --mode mix --history-file style_history.json --save style_history.json

Aturan (styles.json -> rules):
  * tidak boleh sama dengan 3 video terakhir (pack ATAU kombinasi sumbu)
  * minimal 3 dari 5 sumbu utama (bingkai, gerak, subtitle, aksen, audio) berbeda dari video sebelumnya
  * format cerita tidak mengulang 2 video terakhir
  * --topic memberi bobot x3 pada pack yang cocok topiknya
  * v3.1: pembuka hook (hook_fx) tidak mengulang 3 video terakhir dan diberi bobot x3 bila cocok dengan TEMA topik (styles.json -> fx_themes);
    animasi teks hook (hook_text) tidak mengulang 2 video terakhir.
Keluaran: ringkasan + blok JSON 'style' untuk ditempel ke config.json + prefix prompt gambar."""
import argparse, json, os, random, sys, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import themes as TH

HERE = os.path.dirname(os.path.abspath(__file__))
CAT = json.load(open(os.path.join(HERE, 'styles.json'), encoding='utf-8'))
AX, RULES, PACKS = CAT['axes'], CAT['rules'], CAT['packs']
MAIN = RULES['main_axes']
AVOID = [({'frame': 'comic'}, {'motion': 'cinematic'}), ({'frame': 'cards'}, {'motion': 'whip'}),
         ({'frame': 'phone'}, {'motion': 'kinetic'})]

def entry_from_pack(pid):
    p = PACKS[pid]; e = {k: p.get(k) for k in ('frame', 'frame_alt', 'frame_hook', 'motion', 'subtitle', 'accent', 'audio')}
    e['pack'] = pid; e['image_style'] = p['image_style']; return e

def ndiff(a, b):
    return sum(1 for k in MAIN if a.get(k) != b.get(k)) if b else 5

def same_combo(a, b):
    return all(a.get(k) == b.get(k) for k in MAIN)

def load_history(args):
    h = []
    if args.history_file and os.path.exists(args.history_file):
        try: h = json.load(open(args.history_file, encoding='utf-8'))
        except Exception: h = []
    if args.history:
        for pid in [x.strip() for x in args.history.split(',') if x.strip()]:
            if pid in PACKS: h.append({**entry_from_pack(pid), 'format': None})
            else: print(f"(abaikan riwayat '{pid}': bukan pack yang dikenal)", file=sys.stderr)
    return h

def pick_pack(hist, topic, rnd):
    recent = hist[-RULES['history_window']:]; last = hist[-1] if hist else None
    used = {e.get('pack') for e in recent if e.get('pack')}
    cands = [p for p in PACKS if p not in used and ndiff(entry_from_pack(p), last) >= RULES['min_axes_different']]
    if not cands: cands = [p for p in PACKS if not last or p != last.get('pack')]
    w = [3.0 if topic and any(topic.lower() in t or t in topic.lower() for t in PACKS[p]['topik']) else 1.0 for p in cands]
    return entry_from_pack(rnd.choices(cands, weights=w)[0])

def ok_combo(e):
    for a, b in AVOID:
        if all(e.get(k) == v for k, v in {**a, **b}.items()): return False
    return True

def pick_mix(hist, rnd):
    recent = hist[-RULES['history_window']:]; last = hist[-1] if hist else None
    for _ in range(2000):
        e = {k: rnd.choice(AX[k]) for k in MAIN}
        if not ok_combo(e): continue
        if any(same_combo(e, r) for r in recent) or ndiff(e, last) < RULES['min_axes_different']: continue
        alts = [f for f in AX['frame'] if f != e['frame']]; e['frame_alt'] = rnd.choice(alts)
        e['frame_hook'] = 'full' if e['frame'] != 'full' else None
        used_img = {r.get('image_style') for r in recent}; imgs = [k for k in CAT['image_styles'] if k not in used_img] or list(CAT['image_styles'])
        e['image_style'] = rnd.choice(imgs); e['pack'] = None; return e
    return pick_pack(hist, None, rnd)

def pick_hook(hist, topic, rnd):
    """Pembuka hook: tidak mengulang N video terakhir; bobot x3 bila cocok dengan tema topik."""
    info = CAT['hook_fx_info']; opts = AX['hook_fx']
    recent = [h.get('hook_fx') for h in hist[-RULES.get('hook_window', 3):] if h.get('hook_fx')]
    cands = [o for o in opts if o not in recent] or [o for o in opts if not hist or o != hist[-1].get('hook_fx')] or list(opts)
    th, _ = TH.best(topic or '', CAT['fx_themes'])
    w = [0.5 if o == 'tenang' else (3.0 if th and th in info[o]['cocok'] else 1.0) for o in cands]
    return rnd.choices(cands, weights=w)[0], th

def pick_hook_text(hist, rnd):
    recent = [h.get('hook_text') for h in hist[-2:] if h.get('hook_text')]
    return rnd.choice([o for o in AX['hook_text'] if o not in recent] or list(AX['hook_text']))

def pick_format(e, hist, forced, rnd):
    if forced: return forced
    pool = [f for f in (PACKS[e['pack']]['formats'] if e.get('pack') else AX['format']) if f not in ('chat', 'bebas')] or ['bebas']
    last2 = {h.get('format') for h in hist[-2:]}
    pool2 = [f for f in pool if f not in last2] or pool
    return rnd.choice(pool2)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--history', help='id pack video terakhir, pisah koma (urut lama->baru)')
    ap.add_argument('--history-file', help='file riwayat JSON (dari --save sebelumnya)')
    ap.add_argument('--topic', help='jenis topik: keamanan | tips | sains | cerita | fakta unik | epik ...')
    ap.add_argument('--format', choices=AX['format'], help='paksa format cerita')
    ap.add_argument('--mode', choices=['pack', 'mix'], default='pack', help='pack = kombinasi siap pakai; mix = acak sumbu bebas')
    ap.add_argument('--seed', type=int, help='untuk hasil yang bisa diulang')
    ap.add_argument('--save', help='tulis riwayat terbaru ke file ini')
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    hist = load_history(a)
    e = pick_pack(hist, a.topic, rnd) if a.mode == 'pack' else pick_mix(hist, rnd)
    e['format'] = pick_format(e, hist, a.format, rnd)
    e['hook_fx'], tema = pick_hook(hist, a.topic, rnd); e['hook_text'] = pick_hook_text(hist, rnd)
    style = {k: e[k] for k in ('frame', 'frame_alt', 'frame_hook', 'motion', 'subtitle', 'accent', 'audio', 'format') if e.get(k)}
    if e.get('pack'): style = {'pack': e['pack'], 'format': e['format']}
    style['hook_fx'] = e['hook_fx']; style['hook_text'] = e['hook_text']
    fm = CAT['formats'][e['format']]
    print('=' * 60)
    nama = PACKS[e['pack']]['nama'] + f" ({e['pack']})" if e.get('pack') else 'MIX acak'
    print(f"GAYA HARI INI : {nama}")
    if e.get('pack'): print(f"                {PACKS[e['pack']]['deskripsi']}")
    print(f"  bingkai {e['frame']}" + (f" + {e['frame_alt']}" if e.get('frame_alt') else '') + f"  | gerak {e['motion']}  | subtitle {e['subtitle']}  | aksen {e['accent']}  | audio {e['audio']}")
    hi = CAT['hook_fx_info'][e['hook_fx']]
    print(f"PEMBUKA HOOK  : {hi['nama']} ({e['hook_fx']}) - {hi['deskripsi']}  | teks hook: {e['hook_text']}" + (f"  | tema topik: {tema}" if tema else ''))
    print(f"FORMAT CERITA : {fm['nama']}  -> field adegan: {fm['field']}")
    print(f"  alur: {fm['alur']}")
    print(f"PREFIX PROMPT GAMBAR ({e['image_style']}):\n  {CAT['image_styles'][e['image_style']]}, {CAT['image_common']}")
    print('BLOK config.json ->  "style": ' + json.dumps(style, ensure_ascii=False))
    print('=' * 60)
    if a.save:
        rec = {**e, 'tanggal': datetime.date.today().isoformat()}
        json.dump((hist + [rec])[-30:], open(a.save, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
        print('riwayat disimpan ->', a.save)
    return 0
if __name__ == '__main__': sys.exit(main())
