"""Deteksi tema dari teks (kata kunci di styles.json -> fx_themes). Python murni, dipakai mesin & pick_style."""
import re


def tokens(text):
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def hits(text, kata):
    """Jumlah kata kunci yang cocok. Kata >= 5 huruf cocok juga sebagai awalan (roket -> roketnya)."""
    toks = tokens(text)
    joined = " " + " ".join(toks) + " "
    n = 0
    for k in kata:
        kt = tokens(k)
        if not kt:
            continue
        if len(kt) > 1:
            n += joined.count(" " + " ".join(kt) + " ")
        else:
            kk = kt[0]
            n += sum(1 for w in toks if w == kk or (len(kk) >= 5 and w.startswith(kk)))
    return n


def score(text, themes):
    return {name: hits(text, th["kata"]) for name, th in themes.items()}


def best(text, themes, prefer=None):
    """(nama_tema | None, skor_dict). Seri dimenangkan tema `prefer` bila ada."""
    sc = score(text, themes)
    top = max(sc.values()) if sc else 0
    if top <= 0:
        return None, sc
    cands = [n for n, v in sc.items() if v == top]
    if prefer in cands:
        return prefer, sc
    return cands[0], sc
