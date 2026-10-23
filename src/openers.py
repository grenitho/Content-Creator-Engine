# src/openers.py
"""
Memori & aturan PEMBUKA cerita (hook) untuk engine tech / Bapak Gaptek.

Masalah yang diselesaikan: pembuka harian jatuh ke rumus yang itu-itu saja
("kemarin sore saya duduk di teras...", "kalau saya tidak salah tangkap...",
"anak saya nanya...") sehingga terasa seperti template walau ejaannya berubah.

Tiga lapis pertahanan:
  1. FORMULA_OPENERS  -> rumus kalimat terlarang (hard error di validator).
  2. Tag situasi      -> lokasi / pemicu keluarga / pembuka-waktu disimpan lintas hari
                         di opener_history.json; pemakaian ulang dalam jendela waktu
                         tertentu ditolak.
  3. Gerbang semantik -> cosine embedding hook baru vs hook lama (di llm.py).
"""
from __future__ import annotations

import json
import os
import re
from typing import Dict, List, Set

_HISTORY_PATH = os.environ.get("OPENER_HISTORY_PATH") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "opener_history.json"
)
_HISTORY_MAX = 60

FORMULA_OPENERS = re.compile(
    r"(?:"
    r"^kalau (?:saya|aku) tidak salah (?:tangkap|kira|ingat)"
    r"|^(?:saya|aku) (?:tadi|baru|sempat|turut) (?:ngira|kira|ngebayangin|membayangkan|membaca|baca|melihat|lihat)"
    r"|^(?:kemarin|tadi|semalam)(?: (?:pagi|siang|sore|malam))?(?: ini)?\s+(?:saya|aku)\b"
    r"|^(?:pagi|siang|sore|malam) ini (?:saya|aku)\b"
    r"|^(?:kemarin|tadi|semalam) (?:pagi|siang|sore|malam) di \b"
    r"|^(?:kemarin|tadi) (?:pagi|siang|sore|malam)?\s*di (?:teras|warung|dapur|kantor|ruang)"
    r")",
    re.I,
)

LOC_TAGS: Dict[str, str] = {
    "teras": r"\b(teras|beranda)\b",
    "warung": r"\b(warung|pos ronda|kedai)\b",
    "dapur": r"\bdapur\b",
    "kantor": r"\b(kantor|meja kerja|ruang rapat)\b",
    "ruang_tengah": r"\b(ruang tengah|ruang tamu|sofa|televisi)\b",
    "jalan": r"\b(jalan raya|perjalanan|gerbang tol|halte|stasiun)\b",
    "kasur": r"\b(kasur|tempat tidur|selimut)\b",
    "kendaraan": r"\b(mobil|motor|parkiran)\b",
    "toko": r"\b(pasar|minimarket|toko|kasir)\b",
}
FAM_TAGS: Dict[str, str] = {
    "anak": r"\banak (saya|bungsu|sulung|remaja)\b|\banakku\b",
    "keponakan": r"\bkeponakan\b",
    "istri": r"\bistri\b",
    "cucu": r"\bcucu\b",
    "mertua": r"\bmertua\b",
    "tetangga": r"\btetangga\b",
    "kantor": r"\b(rekan kantor|anak magang|bos|atasan)\b",
}
TIME_OPENER = re.compile(r"^(kemarin|tadi|semalam|pagi|siang|sore|malam)\b", re.I)


def tags_of(text: str) -> Set[str]:
    t = text or ""
    out: Set[str] = set()
    for name, rx in LOC_TAGS.items():
        if re.search(rx, t, re.I):
            out.add("loc:" + name)
    for name, rx in FAM_TAGS.items():
        if re.search(rx, t, re.I):
            out.add("fam:" + name)
    if TIME_OPENER.match(t):
        out.add("time_opener")
    return out


def load_history() -> List[Dict]:
    try:
        with open(_HISTORY_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_history(entries: List[Dict]) -> None:
    try:
        with open(_HISTORY_PATH, "w", encoding="utf-8") as f:
            json.dump(entries[-_HISTORY_MAX:], f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def record(tanggal: str, hook: str, momen: str = "") -> None:
    h = load_history()
    h.append(
        {
            "tanggal": tanggal,
            "hook": (hook or "")[:140],
            "tags": sorted(tags_of((hook or "") + " " + (momen or ""))),
        }
    )
    save_history(h)


def conflicts(hook: str, momen: str = "", tanggal: str = "",
              loc_days: int = 7, fam_days: int = 5) -> List[str]:
    """Tag situasi yang dipakai ulang dalam jendela terlarang."""
    from datetime import date, timedelta

    tags = tags_of((hook or "") + " " + (momen or ""))
    if not tags or not tanggal:
        return []
    try:
        today = date.fromisoformat(tanggal)
    except Exception:
        return []
    out: List[str] = []
    for e in load_history():
        try:
            d = date.fromisoformat(e.get("tanggal", ""))
        except Exception:
            continue
        age = (today - d).days
        if age <= 0:
            continue
        same = set(e.get("tags") or []) & tags
        for t in same:
            kind, _, name = t.partition(":")
            window = loc_days if kind == "loc" else (fam_days if kind == "fam" else 0)
            if window and age <= window:
                out.append(
                    f"situasi pembuka '{name}' sudah dipakai {e.get('tanggal')} "
                    f"({age} hari lalu); cari pintu masuk lain."
                )
    # dedupe pesan
    return list(dict.fromkeys(out))


def recent_situations(days: int = 7) -> List[str]:
    """Daftar situasi terpakai pekan ini, untuk ditempel ke prompt."""
    from datetime import date, timedelta

    try:
        today = date.max
        entries = load_history()
        if entries:
            dates = [e.get("tanggal", "") for e in entries if e.get("tanggal")]
            if dates:
                today = max(date.fromisoformat(d) for d in dates)
    except Exception:
        return []
    out: List[str] = []
    for e in load_history():
        try:
            d = date.fromisoformat(e.get("tanggal", ""))
        except Exception:
            continue
        if (today - d).days <= days:
            hook = (e.get("hook") or "").strip()
            if hook:
                out.append(f"{e.get('tanggal')}: \"{hook[:60]}\"")
    return out[-8:]
