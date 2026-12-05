"""Audio: muat voice, sinkron kata (deteksi jeda antar kalimat), dan sintesis musik + SFX per palet."""
from .base import *

def load_voice(path):
    af = 'highpass=f=70,acompressor=threshold=0.125:ratio=3:attack=5:release=80:makeup=2'
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-af', af, '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'],
                       capture_output=True)
    return np.frombuffer(r.stdout, dtype=np.float32).copy()

def word_times(text, a):
    """Perkiraan waktu tiap kata: deteksi jeda terpanjang = batas kalimat, lalu bagi proporsional panjang kata."""
    hop = int(SR * 0.01); n = len(a) // hop
    if n < 5: return [(w, 0.0, 0.3) for w in text.split()], 0.0, len(a) / SR
    rms = np.sqrt(np.mean(a[:n * hop].reshape(n, hop) ** 2, axis=1))
    sp = rms > 0.07 * np.percentile(rms, 95)
    runs = []; i = 0
    while i < n:
        if sp[i]:
            j = i
            while j + 1 < n and sp[j + 1]: j += 1
            runs.append([i, j + 1]); i = j + 1
        else: i += 1
    if not runs: return [(w, 0.0, 0.3) for w in text.split()], 0.0, len(a) / SR
    merged = [runs[0]]
    for r in runs[1:]:
        if r[0] - merged[-1][1] < 14: merged[-1][1] = r[1]
        else: merged.append(r)
    start = merged[0][0] * 0.01; end = merged[-1][1] * 0.01
    sents = re.split(r'(?<=[.?!])\s+', text.strip())
    gaps = [(merged[k][1] * 0.01, merged[k + 1][0] * 0.01) for k in range(len(merged) - 1)]
    spans = None
    if len(sents) > 1 and len(gaps) >= len(sents) - 1:
        top = sorted(sorted(range(len(gaps)), key=lambda k: gaps[k][1] - gaps[k][0], reverse=True)[:len(sents) - 1])
        spans = []; cur = start
        for k in top:
            spans.append((cur, gaps[k][0])); cur = gaps[k][1]
        spans.append((cur, end))
    def dist(words, t0, t1):
        wts = [len(clean(w)) + 1.2 + (2.5 if w.endswith(',') else 0) for w in words]
        tot = sum(wts); acc = t0; res = []
        for w, c in zip(words, wts):
            d = (t1 - t0) * c / tot; res.append((w, acc, acc + d * 0.92)); acc += d
        return res
    out = []
    if spans:
        for s, (t0, t1) in zip(sents, spans): out += dist(s.split(), t0, t1)
    else: out = dist(text.split(), start, end)
    return out, start, end

# ------------------------------------------------------------------ sintesis
# Semua palet sengaja ADEM: tanpa gelombang kotak/chiptune, tanpa hi-hat tajam, tanpa crackle.
# 'level' = RMS musik (sebelum di-duck oleh voice). Sudah diturunkan 8,5 dB dari versi awal; atur halus lewat config "music_db".
PALETTES = {
    # hangat: pad hangat + satu nada pluck lembut per ketukan, tanpa drum
    'hangat': dict(bpm=84, level=0.0150, kick=0.0, hat=0.0, swing=0.0, bass=0.16, bass_wave='sine', pad=0.75,
                   arp=0.26, arp_n=1, arp_wave='sine', arp_decay=4.5, echo=True, crackle=0.0, sfx='soft',
                   chords=[([146.83, 174.61, 220.0, 261.63], 73.42), ([116.54, 146.83, 174.61, 220.0], 58.27),
                           ([174.61, 220.0, 261.63, 329.63], 43.65), ([130.81, 164.81, 196.0, 246.94], 65.41)]),
    # santai: lo-fi lembut, piano elektrik, denyut kick sangat halus
    'santai': dict(bpm=82, level=0.0135, kick=0.14, hat=0.05, swing=0.28, bass=0.18, bass_wave='sine', pad=0.45,
                   arp=0.34, arp_n=1, arp_wave='epiano', arp_decay=3.2, echo=True, crackle=0.0, sfx='soft',
                   chords=[([261.63, 329.63, 392.0, 493.88], 65.41), ([220.0, 261.63, 329.63, 392.0], 55.0),
                           ([174.61, 220.0, 261.63, 329.63], 43.65), ([196.0, 246.94, 293.66, 349.23], 49.0)]),
    # embun: ambient, bel kotak musik yang pelan, tanpa drum sama sekali
    'embun': dict(bpm=72, level=0.0135, kick=0.0, hat=0.0, swing=0.0, bass=0.12, bass_wave='sine', pad=0.60,
                  arp=0.34, arp_n=2, arp_wave='epiano', arp_decay=3.6, echo=True, crackle=0.0, sfx='soft',
                  chords=[([146.83, 185.0, 220.0, 277.18], 73.42), ([123.47, 146.83, 185.0, 220.0], 61.74),
                          ([98.0, 123.47, 146.83, 185.0], 49.0), ([110.0, 138.59, 164.81, 185.0], 55.0)]),
    # cinematic: pad panjang yang tenang, nada jarang, timpani sangat lembut
    'cinematic': dict(bpm=66, level=0.0173, kick=0.0, hat=0.0, swing=0.0, bass=0.30, bass_wave='sine', pad=1.0,
                      arp=0.30, arp_n=0.5, arp_wave='epiano', arp_decay=2.0, echo=True, crackle=0.0, sfx='deep',
                      timpani=0.2,
                      chords=[([110.0, 164.81, 220.0], 55.0), ([87.31, 130.81, 174.61], 43.65),
                              ([130.81, 196.0, 261.63], 65.41), ([98.0, 146.83, 196.0], 49.0)]),
}

def osc(kind, f, t):
    ph = 2 * np.pi * f * t
    if kind == 'epiano': return np.sin(ph) + 0.5 * np.sin(2 * ph) * np.exp(-t * 6) + 0.25 * np.sin(3 * ph) * np.exp(-t * 9)
    return np.sin(ph) + 0.35 * np.sin(2 * ph)

def note_pad(freqs, n, rng):
    t = np.arange(n) / SR; out = np.zeros(n, np.float32)
    for f in freqs:
        for det in (-0.12, 0.13):
            ff = f * (1 + det / 100 * 5)
            for h in range(1, 7):
                out += (np.sin(2 * np.pi * ff * h * t + rng.uniform(0, 6.28)) / h * math.exp(-h / 3.5)).astype(np.float32)
    return out

def whoosh(dur, kind, rng):
    n = int(dur * SR); x = rng.normal(size=n).astype(np.float32); k = np.linspace(0, 1, n)
    a = 0.015 + 0.55 * k ** 2 if kind != 'down' else 0.5 - 0.47 * k
    y = np.zeros(n, np.float32); prev = 0.0
    for i in range(n):
        prev += a[i] * (x[i] - prev); y[i] = prev
    out = (np.concatenate([[0], np.diff(y)]) * 0.5 + y * 0.5) * np.sin(np.pi * k ** 0.8) ** 2
    return out / (np.abs(out).max() + 1e-9)

def crackle(dur, rng):
    n = int(dur * SR); x = rng.normal(size=n).astype(np.float32)
    gate = np.repeat(rng.random(n // 600 + 1) > 0.45, 600)[:n].astype(np.float32)
    out = x * gate * np.sin(np.pi * np.linspace(0, 1, n))
    return out / (np.abs(out).max() + 1e-9)

def add(buf, sig, t0, gain):
    i0 = int(t0 * SR)
    if i0 < 0: sig = sig[-i0:]; i0 = 0
    i1 = min(len(buf), i0 + len(sig))
    if i1 > i0: buf[i0:i1] += sig[:i1 - i0] * gain

def tone(f, dur, decay, harm=0.3):
    n = int(dur * SR); t = np.arange(n) / SR
    return ((np.sin(2 * np.pi * f * t) + harm * np.sin(2 * np.pi * f * 2 * t)) * np.exp(-t * decay)).astype(np.float32)

def make_music(total, N, pal, rng):
    beat = 60 / pal['bpm']; seg = 8 * beat; chords = pal['chords']
    music = np.zeros(N, np.float32); pad = np.zeros(N, np.float32); arp = np.zeros(N, np.float32)
    for s in range(int(total / seg) + 2):
        fr, root = chords[s % 4]; n = int((seg + 1.2) * SR); sig = note_pad(fr, n, rng); t = np.arange(n) / SR
        env = np.minimum(1, t / 1.0) * np.minimum(1, (seg + 1.2 - t) / 1.2)
        add(pad, sig * env.astype(np.float32), s * seg, 1.0)
    pad /= (np.abs(pad).max() + 1e-9); music += pad * pal['pad']
    for b in range(int(total / beat) + 2):
        t0 = b * beat; fr, root = chords[int(t0 // seg) % 4]
        if pal['kick']:
            n = int(0.28 * SR); t = np.arange(n) / SR
            kick = np.sin(2 * np.pi * np.cumsum(48 + 60 * np.exp(-t * 28)) / SR) * np.exp(-t * 11)
            add(music, kick.astype(np.float32), t0, pal['kick'])
        n = int(beat * SR * 0.95); t = np.arange(n) / SR
        bs = osc(pal['bass_wave'], root * 2, t) * np.exp(-t * 3.0) * np.minimum(1, t / 0.01)
        add(music, bs.astype(np.float32), t0, pal['bass'])
        if pal['hat']:
            n = int(0.05 * SR); h = rng.normal(size=n).astype(np.float32)
            h = np.diff(np.concatenate([[0], h])) * np.exp(-np.arange(n) / SR * 90)
            add(music, h.astype(np.float32), t0 + beat / 2 + pal['swing'] * beat * 0.16, pal['hat'])
        if pal.get('timpani') and b % 4 == 0:
            n = int(1.6 * SR); t = np.arange(n) / SR
            tp = np.sin(2 * np.pi * np.cumsum(70 - 30 * (1 - np.exp(-t * 6))) / SR) * np.exp(-t * 2.2)
            add(music, tp.astype(np.float32), t0, pal['timpani'])
        an = pal['arp_n']
        if an >= 1:
            for k in range(int(an)):
                tt = t0 + k * beat / an
                f = fr[[0, 1, 2, 1, 0, 1, 2, 1][(b * int(an) + k) % 8] % len(fr)] * 2
                n = int(0.5 * SR); t = np.arange(n) / SR
                pl = osc(pal['arp_wave'], f, t) * np.exp(-t * pal['arp_decay']) * np.minimum(1, t / 0.004)
                add(arp, pl.astype(np.float32), tt, 0.5)
        elif b % 2 == 0:  # arp jarang (sinematik)
            f = fr[(b // 2) % len(fr)] * 4; n = int(1.4 * SR); t = np.arange(n) / SR
            add(arp, (osc(pal['arp_wave'], f, t) * np.exp(-t * pal['arp_decay'])).astype(np.float32), t0, 0.5)
    if pal['echo']:
        d = int(0.75 * beat * SR); echo = arp.copy()
        for k in range(1, 4): echo[d * k:] += arp[:N - d * k] * (0.42 ** k)
        arp = echo
    music += arp * pal['arp']
    if pal['crackle']:
        music += (rng.normal(size=N) * (rng.random(N) > 0.9995) * 6).astype(np.float32) * pal['crackle']
    return music / (np.abs(music).max() + 1e-9)

def synth_audio(voices, info, total, events, palette, out_wav):
    rng = np.random.default_rng(3); pal = PALETTES[palette]; N = int((total + 0.6) * SR)
    vbuf = np.zeros(N, np.float32)
    for v, inf in zip(voices, info): add(vbuf, v, inf['start'], 1.0)
    act = np.abs(vbuf) > 0.01
    vbuf *= 0.11 / (math.sqrt(np.mean(vbuf[act] ** 2)) if act.any() else 0.1)
    music = make_music(total, N, pal, rng)
    hop = int(SR * 0.02); nf = N // hop
    vr = np.sqrt(np.mean(vbuf[:nf * hop].reshape(nf, hop) ** 2, axis=1)); pres = (vr > 0.012).astype(np.float32)
    env = np.zeros(nf, np.float32); cur = 0.0
    for k in range(nf):
        cur += (0.35 if pres[k] > cur else 0.05) * (pres[k] - cur); env[k] = cur
    music *= 1 - 0.58 * np.interp(np.arange(N) / hop, np.arange(nf) + 0.5, env).astype(np.float32)
    music *= pal['level'] * 10 ** (float(ST.cfg.get('music_db', 0.0)) / 20) / (math.sqrt(np.mean(music ** 2)) + 1e-9)
    music *= np.clip((total - np.arange(N) / SR) / 1.2, 0, 1).astype(np.float32)
    if ST.cfg.get('music', True) is False: music *= 0  # v3.2: tanpa backsound, SFX tetap
    sfx = np.zeros(N, np.float32); mode = pal['sfx']
    for (t0, kind, g) in events:
        if kind == 'boom':
            n = int(1.4 * SR); t = np.arange(n) / SR
            add(sfx, (np.sin(2 * np.pi * (38 + 90 * np.exp(-t * 9)) * t) * np.exp(-t * 2.6)).astype(np.float32), t0, 0.55 * g)
            add(sfx, whoosh(0.7, 'down', rng), t0, 0.30 * g)
        elif kind == 'whoosh':
            if mode == 'soft': add(sfx, whoosh(0.7, 'up', rng), t0, 0.22 * g)
            elif mode == 'deep': add(sfx, whoosh(1.0, 'up', rng), t0 - 0.2, 0.30 * g)
            else: add(sfx, whoosh(0.6, 'up', rng), t0, 0.40 * g)
        elif kind == 'glitch':
            add(sfx, crackle(0.3, rng), t0, 0.22 * g); add(sfx, whoosh(0.4, 'up', rng), t0 - 0.05, 0.25 * g)
        elif kind == 'tick':
            add(sfx, tone(220, 0.12, 40, 0.0) + crackle(0.05, rng)[:int(0.05 * SR)].mean() * 0, t0, 0.45 * g)
            add(sfx, crackle(0.06, rng), t0, 0.30 * g)
        elif kind == 'thud':
            n = int(0.6 * SR); t = np.arange(n) / SR
            add(sfx, (np.sin(2 * np.pi * (60 + 140 * np.exp(-t * 25)) * t) * np.exp(-t * 7)).astype(np.float32), t0, 0.7 * g)
            add(sfx, crackle(0.08, rng), t0, 0.25 * g)
        elif kind == 'blip':
            f = 760 if mode != 'soft' else 560
            add(sfx, tone(f, 0.25, 14, 0.2), t0, 0.20 * g); add(sfx, tone(f * 1.5, 0.25, 14, 0.2), t0 + 0.07, 0.12 * g)
        elif kind == 'ting':
            for f, gg in ((1568, 0.25), (2349, 0.14), (3136, 0.08)): add(sfx, tone(f, 1.0, 4.5, 0.0), t0, gg * g)
        elif kind == 'hum':
            n = int(2.6 * SR); t = np.arange(n) / SR
            h = (np.sin(2 * np.pi * 100 * t) + 0.5 * np.sin(2 * np.pi * 200 * t + 1.0) + 0.25 * np.sin(2 * np.pi * 300 * t)) * (0.75 + 0.25 * np.sin(2 * np.pi * 7 * t))
            add(sfx, (h * np.clip(t / 0.25, 0, 1) * np.clip((2.6 - t) / 0.5, 0, 1) * 0.5).astype(np.float32), t0, 0.5 * g)
        elif kind == 'sizzle':
            add(sfx, crackle(1.4, rng), t0, 0.35 * g); add(sfx, whoosh(1.4, 'up', rng), t0, 0.10 * g)
        elif kind == 'chime':
            for k, f in enumerate((1046.5, 1318.5, 1568.0, 2093.0)): add(sfx, tone(f, 1.8, 2.4, 0.3), t0 + k * 0.13, 0.18 * g)
            n = int(2.5 * SR); t = np.arange(n) / SR
            sw = note_pad([130.81, 196.0, 261.63], n, rng)
            add(sfx, (sw / (np.abs(sw).max() + 1e-9) * np.sin(np.pi * np.clip(t / 2.5, 0, 1)) ** 2).astype(np.float32), t0 - 0.5, 0.18 * g)
    mix = np.clip(vbuf + music + sfx * 0.5, -1, 1)
    pcm = (np.stack([mix, mix], axis=1) * 32000).astype(np.int16)
    with wave.open(out_wav, 'wb') as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR); wf.writeframes(pcm.tobytes())
