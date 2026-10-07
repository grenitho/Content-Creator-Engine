# src/seo.py
"""
Grounding kata kunci SEO via Google Suggest (autocomplete) — gratis, tanpa API key.

Masalah yang diperbaiki: field `kata_kunci_seo` sebelumnya murni tebakan Gemini.
Di sini kita mengambil frasa yang BENAR-BENAR diketik orang di kolom pencarian,
lalu menyodorkannya ke prompt supaya Gemini memilih dari frasa nyata, bukan mengarang.

Kenapa grounding lewat prompt (bukan koreksi sesudah jadi):
validator mewajibkan kata_kunci_seo[0] muncul PERSIS di 200 karakter pertama caption
dan di tweet 1-2. Bila frasa diganti SETELAH caption/thread ditulis, kewajiban itu
langsung batal dan memicu retry sia-sia. Jadi frasa nyata disuntikkan SEBELUM Gemini
menulis caption/thread.

Endpoint: suggestqueries.google.com (client=firefox). Tidak resmi tapi stabil dan
tanpa kunci. Semua fungsi menelan kegagalan jaringan dan mengembalikan kosong,
sehingga tanpa internet / diblokir pun perilaku sistem = perilaku lama.
"""
from __future__ import annotations

import os
from typing import Dict, List

import requests

_SUGGEST_URL = "https://suggestqueries.google.com/complete/search"
_TIMEOUT = 8


def seo_enabled() -> bool:
    return os.environ.get("SEO_SUGGEST_ENABLED", "1").strip() not in ("0", "false", "off")


def suggest(query: str, lang: str = "id", max_results: int = 8) -> List[str]:
    """Frasa autocomplete Google untuk `query`. Tidak pernah raise."""
    if not seo_enabled() or not query or not query.strip():
        return []
    try:
        r = requests.get(
            _SUGGEST_URL,
            params={"client": "firefox", "hl": lang, "q": query.strip()},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=_TIMEOUT,
        )
        if r.status_code != 200:
            return []
        data = r.json()
        items = data[1] if isinstance(data, list) and len(data) > 1 else []
        out = [s.strip() for s in items if isinstance(s, str) and s.strip()]
        return out[:max_results]
    except Exception:
        return []


def is_grounded(phrase: str) -> bool:
    """
    True bila frasa benar-benar dipakai orang: saat frasa itu sendiri diketik ke
    kolom pencarian, Google menawarkannya kembali sebagai awalan/pilihan.
    """
    p = (phrase or "").strip().lower()
    if not p:
        return False
    sugg = [s.lower() for s in suggest(p)]
    if not sugg:
        return False
    return any(s == p or s.startswith(p) for s in sugg)


def build_keyword_hints(topics: List[str], per_topic: int = 3) -> Dict[str, List[str]]:
    """
    Ambil frasa pencarian nyata untuk tiap topik/kandidat.

    Autocomplete Google tidak menjawab kalimat panjang, jadi seed dipendekkan
    bertahap (utuh -> 6 kata -> 4 kata) sampai ada saran yang kembali.
    """
    hints: Dict[str, List[str]] = {}
    for t in topics:
        t = (t or "").strip()
        if not t:
            continue
        words = t.split()
        variants = [t]
        if len(words) > 6:
            variants.append(" ".join(words[:6]))
        if len(words) > 4:
            variants.append(" ".join(words[:4]))
        for v in variants:
            s = suggest(v, max_results=per_topic)
            if s:
                hints[t] = s
                break
    return hints


def build_hints_block(hints: Dict[str, List[str]]) -> str:
    """Blok teks untuk prompt sistem. Kosong bila tidak ada hints."""
    if not hints:
        return ""
    lines = ["=== FRASA PENCARIAN NYATA (Google Suggest) per kandidat topik ==="]
    for topik, frasa in hints.items():
        lines.append(f"- topik \"{topik}\": " + " | ".join(f"\"{f}\"" for f in frasa))
    lines.append(
        "ATURAN KATA KUNCI: isi field kata_kunci_seo dengan memilih dari frasa nyata di "
        "atas yang paling cocok dengan topik hari itu (boleh dirapikan huruf "
        "kapital/tanda bacanya). Hanya bila sungguh tidak ada yang cocok, boleh memakai "
        "frasa lain yang paling mungkin diketik orang."
    )
    return "\n".join(lines)
