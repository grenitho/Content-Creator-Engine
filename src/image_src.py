# src/image_src.py
"""
Pencarian FOTO NYATA gratis & legal untuk slide carousel (engine tech / bapakgaptek).

Prinsip:
  - Hanya sumber dengan lisensi aman: Wikimedia Commons (CC/PD), NASA (public domain),
    Openverse (agregat CC), serta Pexels/Pixabay bila API key gratis disetel lewat env.
  - Tidak ada scraping mesin pencari komersial (melanggar ToS & rapuh).
  - Setiap hasil membawa metadata (provider, url, lisensi) supaya bisa diaudit dan
    disimpan sebagai bukti sumber.
  - Bila tidak ada foto layak, pemanggil WAJIB jatuh ke generator gambar (realistic),
    sehingga produksi tidak pernah gagal karena sumber foto.

Query terbaik adalah image_prompts yang sudah berbahasa Inggris milik pipeline.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

import re

import requests

_UA = {"User-Agent": "ContentCreatorEngine/1.0 (https://github.com/grenitho/Content-Creator-Engine; edukasi nirlaba) python-requests"}
_TIMEOUT = 15

# urutan provider: yang ber-key dulu bila tersedia (kualitas foto modern),
# lalu sumber tanpa key.
_KEYED = ("pexels", "pixabay", "unsplash")
_KEYLESS = ("openverse", "wikimedia", "nasa")


def _ratio_ok(w: int, h: int) -> bool:
    if not w or not h:
        return False
    r = w / h
    return 0.55 <= r <= 0.95  # condong portrait, cocok kanvas 3:4


def _pexels(q: str) -> List[Dict[str, Any]]:
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return []
    try:
        r = requests.get(
            "https://api.pexels.com/v1/search",
            params={"query": q, "per_page": 8, "orientation": "portrait"},
            headers={**_UA, "Authorization": key},
            timeout=_TIMEOUT,
        )
        if r.status_code != 200:
            return []
        out = []
        for p in r.json().get("photos", []):
            src = p.get("src", {})
            w, h = p.get("width", 0), p.get("height", 0)
            if not _ratio_ok(w, h):
                continue
            out.append(
                {
                    "url": src.get("large2x") or src.get("large"),
                    "width": w,
                    "height": h,
                    "provider": "pexels",
                    "license": "Pexels License (gratis komersial, tanpa atribusi)",
                }
            )
        return out
    except Exception:
        return []


def _pixabay(q: str) -> List[Dict[str, Any]]:
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        return []
    try:
        r = requests.get(
            "https://pixabay.com/api/",
            params={
                "key": key,
                "q": q,
                "image_type": "photo",
                "orientation": "vertical",
                "per_page": 8,
            },
            headers=_UA,
            timeout=_TIMEOUT,
        )
        if r.status_code != 200:
            return []
        out = []
        for p in r.json().get("hits", []):
            w, h = p.get("imageWidth", 0), p.get("imageHeight", 0)
            if not _ratio_ok(w, h):
                continue
            out.append(
                {
                    "url": p.get("largeImageURL"),
                    "width": w,
                    "height": h,
                    "provider": "pixabay",
                    "license": "Pixabay License (gratis komersial, tanpa atribusi)",
                }
            )
        return out
    except Exception:
        return []


def _wikimedia(q: str) -> List[Dict[str, Any]]:
    try:
        r = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrsearch": "filetype:bitmap " + q,
                "gsrnamespace": 6,
                "gsrlimit": 10,
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
                "iiurlwidth": 1080,
            },
            headers=_UA,
            timeout=_TIMEOUT,
        )
        if r.status_code != 200:
            return []
        pages = (r.json().get("query") or {}).get("pages") or {}
        out = []
        for pg in pages.values():
            ii = (pg.get("imageinfo") or [{}])[0]
            if ii.get("mime") not in ("image/jpeg",):
                continue
            w, h = ii.get("width", 0), ii.get("height", 0)
            if not _ratio_ok(w, h):
                continue
            md = ii.get("extmetadata") or {}
            lic = (md.get("LicenseShortName") or {}).get("value", "CC/PD")
            out.append(
                {
                    "url": ii.get("thumburl") or ii.get("url"),
                    "width": w,
                    "height": h,
                    "provider": "wikimedia",
                    "license": lic,
                    "title": pg.get("title", ""),
                }
            )
        return out
    except Exception:
        return []


def _nasa(q: str) -> List[Dict[str, Any]]:
    try:
        r = requests.get(
            "https://images-api.nasa.gov/search",
            params={"q": q, "media_type": "image"},
            headers=_UA,
            timeout=_TIMEOUT,
        )
        if r.status_code != 200:
            return []
        items = (r.json().get("collection") or {}).get("items") or []
        out = []
        for it in items[:6]:
            href = ((it.get("links") or [{}])[0]).get("href")
            if not href:
                continue
            out.append(
                {
                    "url": href,
                    "width": 1024,
                    "height": 1024,
                    "provider": "nasa",
                    "license": "NASA public domain",
                }
            )
        return out
    except Exception:
        return []



def _openverse(q: str) -> List[Dict[str, Any]]:
    """Agregat Creative Commons + public domain, tanpa API key (rate limit gratis)."""
    try:
        r = requests.get(
            "https://api.openverse.org/v1/images/",
            params={"q": q, "page_size": 8, "license_type": "all-cc,pdm"},
            headers=_UA,
            timeout=_TIMEOUT,
        )
        if r.status_code != 200:
            return []
        out = []
        for it in r.json().get("results", []):
            w, h = it.get("width") or 0, it.get("height") or 0
            if not _ratio_ok(w, h):
                continue
            out.append(
                {
                    "url": it.get("url"),
                    "width": w,
                    "height": h,
                    "provider": "openverse/%s" % (it.get("provider") or "?"),
                    "license": "%s (%s)" % (it.get("license") or "?", it.get("license_version") or ""),
                }
            )
        return out
    except Exception:
        return []


def _unsplash(q: str) -> List[Dict[str, Any]]:
    key = os.environ.get("UNSPLASH_ACCESS_KEY")
    if not key:
        return []
    try:
        r = requests.get(
            "https://api.unsplash.com/search/photos",
            params={"query": q, "per_page": 8, "orientation": "squarish"},
            headers={**_UA, "Authorization": "Client-ID %s" % key},
            timeout=_TIMEOUT,
        )
        if r.status_code != 200:
            return []
        out = []
        for it in r.json().get("results", []):
            u = (it.get("urls") or {}).get("raw", "")
            if not u:
                continue
            out.append(
                {
                    "url": u + "&w=1200&fm=jpg&q=80",
                    "width": it.get("width") or 0,
                    "height": it.get("height") or 0,
                    "provider": "unsplash",
                    "license": "Unsplash License (gratis komersial, tanpa atribusi)",
                }
            )
        return out
    except Exception:
        return []


_PROVIDERS = {
    "pexels": _pexels,
    "pixabay": _pixabay,
    "unsplash": _unsplash,
    "openverse": _openverse,
    "wikimedia": _wikimedia,
    "nasa": _nasa,
}


def search_photos(query: str, limit: int = 6) -> List[Dict[str, Any]]:
    """Gabungan hasil semua provider yang tersedia, urut prioritas."""
    order = [p for p in _KEYED if os.environ.get(p.upper() + "_API_KEY")] + list(_KEYLESS)
    out: List[Dict[str, Any]] = []
    for name in order:
        out.extend(_PROVIDERS[name](query))
        if len(out) >= limit:
            break
    return out[:limit]


def _query_variants(query: str) -> List[str]:
    """Query panjang gaya prompt gambar sering terlalu spesifik; sederhanakan bertahap."""
    q = (query or "").strip()
    words = q.replace(",", " ").split()
    stops = {"a", "an", "the", "of", "in", "on", "with", "and", "at", "wide", "shot",
             "view", "scene", "style", "photo", "photograph", "realistic", "editorial",
             "natural", "lighting", "no", "text", "watermarks", "logos", "generous",
             "empty", "space", "lower", "third", "frame", "for", "depth", "field"}
    core = [w for w in words if w.lower() not in stops and len(w) > 2]
    variants = [q]
    if len(core) >= 6:
        variants.append(" ".join(core[:6]))
    if len(core) >= 4:
        variants.append(" ".join(core[:4]))
    if len(core) >= 3:
        variants.append(" ".join(core[:3]))
    out: List[str] = []
    for v in variants:
        if v and v not in out:
            out.append(v)
    return out


def _score(item: Dict[str, Any], query: str) -> float:
    """Overlap kata benda query dengan judul/deskripsi foto: melawan hasil meleset."""
    title = (item.get("title") or "").lower()
    qw = {w for w in re.split(r"[^a-z0-9]+", query.lower()) if len(w) > 3}
    if not qw:
        return 0.0
    hit = sum(1 for w in qw if w in title)
    return hit / len(qw)


def fetch_for_slide(query: str) -> Optional[Dict[str, Any]]:
    """Foto TERRELEVAN (bukan pertama) untuk query slide, atau None bila tidak ada."""
    best: Optional[Dict[str, Any]] = None
    best_score = -1.0
    for v in _query_variants(query):
        for item in search_photos(v, limit=6):
            sc = _score(item, v)
            if sc > best_score:
                best, best_score = item, sc
        if best and best_score >= 0.6:
            break
    return best


def download(url: str, path: str) -> bool:
    try:
        r = requests.get(url, headers=_UA, timeout=60, stream=True)
        if r.status_code != 200:
            return False
        with open(path, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
        return os.path.getsize(path) > 20_000
    except Exception:
        return False
