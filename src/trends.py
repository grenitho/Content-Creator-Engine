# src/trends.py
"""
Deteksi topik yang SEDANG RAMAI (tren) untuk memperkaya pemilihan topik mingguan.

Kenapa modul terpisah: supaya logika tren bisa diuji sendiri dan tidak memperumit
llm.py / llm_urban.py. Kedua modul itu cukup memanggil build_trends_block() dan
menempelkan hasilnya ke prompt bila tidak kosong.

Sumber: Tavily (topic=news). Bila TAVILY_API_KEY tidak ada atau TRENDS_ENABLED=0,
semua fungsi mengembalikan keadaan kosong sehingga perilaku sistem PERSIS seperti
sebelum fitur ini ada (tidak ada perubahan diam-diam).

Cara kerja skor:
  - tiap hasil berita diberi bobot berdasarkan umur publikasi (makin baru makin berat)
  - frasa 2-3 kata yang muncul lintas judul dihitung dengan bobot tersebut
  - frasa dengan akumulasi bobot tertinggi = "sedang ramai"
"""
from __future__ import annotations

import os
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

# Query per engine. Beberapa query (bukan satu) supaya frasa ramai benar-benar
# muncul lintas pencarian, bukan kebetulan satu artikel.
TREND_QUERIES: Dict[str, List[str]] = {
    "tech_bapak": [
        "berita teknologi yang sedang viral minggu ini indonesia",
        "fitur aplikasi atau hp baru yang ramai dibicarakan minggu ini",
        "keluhan pengguna smartphone yang sedang ramai minggu ini",
    ],
    "urban_stories": [
        "kisah misteri atau kejadian aneh yang sedang viral minggu ini",
        "kasus belum terpecahkan yang ramai dibicarakan kembali minggu ini",
    ],
}

_STOP = set(
    """yang dan di ke dari untuk dengan pada ini itu akan sudah juga bisa saat setelah
    sebelum karena namun tetapi atau adalah merupakan tentang dalam ada hari minggu
    bulan tahun baru paling lebih sangat tidak bukan apa siapa kenapa mengapa bagaimana
    cara tips guna oleh bagi tanpa meski meskipun walau hanya masih sedang lagi banget
    the a an of for in on to and or with after before new this that it is are was were
    be been how why what your you we they he she his her their its our my me us them
    than then so such can could will would should may might must do does did done have
    has had not no yes via per atas bawah antara serta hingga sampai sejak tentang
    terhadap secara banyak semua setiap satu dua tiga pertama kedua terakhir terbaru
    minggu ini hari ini bulan ini tahun ini minggu lalu pekan lalu""".split()
)

_WORD_RE = re.compile(r"[a-z0-9]+")


def trends_enabled() -> bool:
    return os.environ.get("TRENDS_ENABLED", "1").strip() not in ("0", "false", "off")


def _get_client():
    """Client Tavily sendiri supaya tidak import llm (hindari import sirkular)."""
    key = os.environ.get("TAVILY_API_KEY")
    if not key:
        return None
    try:
        from tavily import TavilyClient

        return TavilyClient(api_key=key)
    except Exception:
        return None


def _age_days(published: Optional[str]) -> Optional[float]:
    if not published:
        return None
    txt = published.strip().replace("Z", "+00:00")
    dt = None
    try:
        dt = datetime.fromisoformat(txt)
    except Exception:
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", txt)
        if m:
            try:
                dt = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except Exception:
                dt = None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400)
    except Exception:
        return None


def _weight(age: Optional[float]) -> float:
    # age None = Tavily tidak mengirim tanggal; karena pencarian dibatasi
    # time_range=week, anggap saja baru (tapi sedikit di bawah yang pasti baru).
    if age is None:
        return 0.8
    if age <= 3:
        return 1.0
    if age <= 7:
        return 0.7
    if age <= 14:
        return 0.45
    return 0.25


def fetch_trend_items(
    engine: str,
    client: Any = None,
    per_query: int = 4,
    time_range: str = "week",
) -> List[Dict[str, Any]]:
    """Ambil hasil berita mentah dari beberapa query. Tidak pernah raise."""
    if not trends_enabled():
        return []
    client = client or _get_client()
    if client is None:
        return []
    items: List[Dict[str, Any]] = []
    seen_urls = set()
    for q in TREND_QUERIES.get(engine, []):
        try:
            res = client.search(
                query=q,
                topic="news",
                time_range=time_range,
                max_results=per_query,
                search_depth="basic",
            )
        except Exception:
            continue
        for it in (res.get("results") or []) if isinstance(res, dict) else []:
            url = (it.get("url") or "").strip()
            title = (it.get("title") or "").strip()
            if not url or not title or url in seen_urls:
                continue
            seen_urls.add(url)
            items.append(
                {
                    "title": title,
                    "url": url,
                    "published": (it.get("published_date") or "").strip(),
                    "domain": url.split("/")[2] if "//" in url else url[:40],
                    "age_days": _age_days(it.get("published_date")),
                }
            )
    return items


def hot_phrases(items: List[Dict[str, Any]], top: int = 8) -> List[Tuple[str, float]]:
    """Frasa 2-3 kata dengan akumulasi bobot tertinggi lintas judul."""
    score: Dict[str, float] = defaultdict(float)
    for it in items:
        w = _weight(it.get("age_days"))
        words = [
            t
            for t in _WORD_RE.findall((it.get("title") or "").lower())
            if t not in _STOP and len(t) >= 3
        ]
        for n in (2, 3):
            for i in range(len(words) - n + 1):
                phrase = " ".join(words[i : i + n])
                score[phrase] += w
    ranked = sorted(score.items(), key=lambda kv: (-kv[1], kv[0]))
    out: List[Tuple[str, float]] = []
    for phrase, sc in ranked:
        if sc < 0.8:
            break
        # buang frasa yang sudah tercakup frasa lain yang lebih panjang & lebih kuat
        if any(phrase != p and phrase in p for p, _ in out):
            continue
        out.append((phrase, round(sc, 2)))
        if len(out) >= top:
            break
    return out


def build_trends_block(
    engine: str,
    client: Any = None,
    categories: Optional[List[str]] = None,
) -> str:
    """
    Blok teks untuk ditempel ke prompt sistem. Kembali "" bila tren tidak
    tersedia, sehingga perilaku lama tidak berubah.
    """
    items = fetch_trend_items(engine, client=client)
    if not items:
        return ""
    phrases = hot_phrases(items, top=5)
    if not phrases:
        return ""
    lines = [
        f"=== SEDANG RAMAI MINGGU INI (deteksi tren via Tavily, {len(items)} sumber berita) ===",
        "Frasa yang paling sering muncul lintas judul (bobot = frekuensi x kemutakhiran):",
    ]
    lines += [f"- \"{p}\" (skor {s})" for p, s in phrases]
    lines.append("Beberapa judul ramai sebagai konteks:")
    for it in items[:4]:
        when = f", {int(it['age_days'])} hari lalu" if it.get("age_days") is not None else ""
        lines.append(f"- {it['title']} ({it['domain']}{when})")
    cats = categories or ["info_teknologi", "info_terkini"]
    lines.append(
        "ATURAN PAKAI TREN: untuk hari kategori "
        + "/".join(cats)
        + ", UTAMAKAN topik yang bersinggungan dengan frasa ramai di atas selama masih "
        "bisa dijelaskan faktual dan masuk persona. Jangan memaksakan tren bila tidak "
        "nyambung; topik non-tren tetap boleh bila lebih kuat."
    )
    return "\n".join(lines)
