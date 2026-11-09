# src/dedup.py
"""
Dedupe SEMANTIK (embedding Gemini) + verifikasi fakta (Tavily).
V2: Query pencarian untuk topik tidak lagi di-hardcode. Diambil dari config (Supabase).
"""

from __future__ import annotations

import math
import os
import time
from typing import List, Optional

_EMBED_MODEL = os.environ.get("GEMINI_EMBED_MODEL") or "gemini-embedding-001"
DUP_COSINE = float(os.environ.get("TOPIC_DUP_COSINE") or 0.80)
_cache: dict = {}


class EmbedUnavailableError(RuntimeError):
    """Embedding tidak tersedia setelah retry. Gerbang semantik harus FAIL-CLOSED
    (menolak kandidat) alih-alih lolos diam-diam. Dipakai hanya via strict=True
    (engine tech); perilaku default/Urban tidak berubah."""


def _embed_keys() -> List[str]:
    """Kunci Gemini untuk embedding, urut prioritas.

    Sumber: GEMINI_EMBED_KEYS (dipisah koma) ATAU GEMINI_API_KEY + GEMINI_API_KEY_2.
    Kunci kedua dipakai otomatis saat kunci pertama kena rate-limit (429) — kuota
    embedding free-tier cepat habis pada run planner/reshuffle besar (insiden 24 Okt).
    """
    ks = [
        x.strip()
        for x in (os.environ.get("GEMINI_EMBED_KEYS") or "").split(",")
        if x.strip()
    ]
    if not ks:
        ks = [
            k
            for k in (
                os.environ.get("GEMINI_API_KEY"),
                os.environ.get("GEMINI_API_KEY_2"),
            )
            if k
        ]
    return ks


def embed(text: str) -> Optional[List[float]]:
    """Embedding via REST langsung (SDK genai menutup client-nya di proses panjang)."""
    k = (text or "").strip().lower()
    if not k:
        return None
    if k in _cache:
        return _cache[k]
    keys = _embed_keys()
    if not keys:
        return None
    v = None
    transient = False
    for attempt in range(2):
        for key in keys:
            try:
                import requests

                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{_EMBED_MODEL}:embedContent",
                    params={"key": key},
                    json={"content": {"parts": [{"text": k}]}},
                    timeout=20,
                )
                if r.status_code == 200:
                    v = (r.json().get("embedding") or {}).get("values") or None
                    break
                if r.status_code in (429, 500, 502, 503, 504):
                    transient = True
            except Exception:
                transient = True
        if v:
            break
        if attempt == 0 and transient:
            time.sleep(3)
    if not v:
        return None
    _cache[k] = v
    return v


def cosine(a: Optional[List[float]], b: Optional[List[float]]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    num = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return num / (na * nb) if na and nb else 0.0


def find_duplicate(
    topic: str,
    others: List[str],
    threshold: Optional[float] = None,
    strict: bool = False,
) -> Optional[str]:
    """Topik dari `others` yang secara MAKNA sama dengan `topic`, atau None."""
    thr = threshold if threshold is not None else DUP_COSINE
    v = embed(topic)
    if not v:
        if strict:
            raise EmbedUnavailableError(f"embedding topik gagal: '{topic[:40]}'")
        return None
    best, best_t, failed = 0.0, None, 0
    for o in others:
        ov = embed(o)
        if ov is None:
            failed += 1
            continue
        c = cosine(v, ov)
        if c > best:
            best, best_t = c, o
    if best_t is not None and best >= thr:
        return best_t
    if strict and failed:
        raise EmbedUnavailableError(
            f"embedding {failed} topik riwayat gagal -- tidak bisa memastikan 'bukan duplikat'"
        )
    return None


def _to_search_english(topik: str) -> str:
    """Terjemahkan topik ke query pencarian Inggris."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return topik
    try:
        import requests

        r = requests.post(
            "https://generativelanguage.googleapis.com/v1beta/models/"
            "gemini-3.5-flash-lite:generateContent",
            params={"key": key},
            json={
                "contents": [{"parts": [{"text": topik}]}],
                "systemInstruction": {
                    "parts": [
                        {
                            "text": "Terjemahkan menjadi SATU query pencarian bahasa "
                            "Inggris yang menyebut nama/peristiwa intinya. "
                            "Balas query saja, tanpa penjelasan."
                        }
                    ]
                },
            },
            timeout=20,
        )
        if r.status_code != 200:
            return topik
        t = (r.json()["candidates"][0]["content"]["parts"][0]["text"] or "").strip()
        return t or topik
    except Exception:
        return topik


def story_documented(topik: str, min_domains: int = 2, min_cos: float = 0.72) -> bool:
    """
    True bila kisah benar-benar terdokumentasi: minimal `min_domains` domain berbeda
    memuat halaman yang MAKNA-nya dekat dengan topik.
    """
    key = os.environ.get("TAVILY_API_KEY")
    if not key:
        return True
    SELF = (
        "telegra.ph",
        "t.me",
        "telegram.me",
        "telegram.org",
        "instagram.com",
        "tiktok.com",
        "facebook.com",
        "fb.com",
        "x.com",
        "twitter.com",
        "threads.net",
        "youtube.com",
        "youtu.be",
        "pinterest.com",
        "medium.com",
    )
    q_en = _to_search_english(topik)
    vt = embed(q_en + " " + topik)
    if not vt:
        return True
    try:
        from tavily import TavilyClient

        res = TavilyClient(api_key=key).search(
            q_en, max_results=8, search_depth="basic"
        )
        doms = set()
        for it in res.get("results", []) or []:
            u = (it.get("url") or "").strip()
            title = (
                (it.get("title") or "") + " " + (it.get("content") or "")[:220]
            ).strip()
            if not u or not title or "//" not in u:
                continue
            dom = u.split("//", 1)[1].split("/", 1)[0].replace("www.", "")
            if dom in doms or any(dom == d or dom.endswith("." + d) for d in SELF):
                continue
            if cosine(vt, embed(title)) >= min_cos:
                doms.add(dom)
            if len(doms) >= min_domains:
                return True
        return False
    except Exception:
        return True


def fetch_topic_seeds(queries: List[str], k: int = 6) -> List[str]:
    """
    Kandidat topik dari pencarian internet, dipakai bila gudang internal menipis
    atau seluruh kandidat ditolak verifikasi fakta.
    """
    key = os.environ.get("TAVILY_API_KEY")
    if not key or not queries:
        return []

    out: List[str] = []
    try:
        from tavily import TavilyClient

        tc = TavilyClient(api_key=key)
        for q in queries:
            res = tc.search(q, max_results=4, search_depth="basic")
            for it in res.get("results", []) or []:
                t = (it.get("title") or "").strip()
                if t and t not in out:
                    out.append(t)
    except Exception:
        pass
    return out[:k]
