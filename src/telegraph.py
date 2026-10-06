# src/telegraph.py
import html
import json
import os
import re
from datetime import date
from typing import Any, Dict, List, Optional

import requests

TELEGRAPH_API_URL = "https://api.telegra.ph"
TOKEN_FILE = ".telegraph_token"

# Batas isi halaman Telegraph = 64 KB. Sisakan margin.
MAX_CONTENT_BYTES = 60_000

HARI_ID = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
BULAN_ID = [
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
]


# ==========================================
# TOKEN
# ==========================================
def _get_telegraph_token() -> str:
    """
    Urutan: env TELEGRAPH_ACCESS_TOKEN -> file .telegraph_token -> buat akun baru.

    Di GitHub Actions sistem file hilang tiap run, jadi akun baru dibuat tiap kali
    (tidak masalah, hanya artikelnya terikat ke akun berbeda). Kalau ingin akun tetap,
    simpan token di GitHub Secrets sebagai TELEGRAPH_ACCESS_TOKEN.
    """
    env_token = os.environ.get("TELEGRAPH_ACCESS_TOKEN", "").strip()
    if env_token:
        return env_token

    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, "r", encoding="utf-8") as f:
            saved = f.read().strip()
        if saved:
            return saved

    print("   🔑 Membuat akun Telegraph otomatis (hanya sekali)...")
    response = requests.post(
        f"{TELEGRAPH_API_URL}/createAccount",
        json={
            "short_name": "ContentEngine",
            "author_name": "Auto Creator",
            "author_url": "",
        },
        timeout=15,
    )
    result = response.json()
    if not result.get("ok"):
        raise Exception(f"Gagal membuat akun Telegraph: {result.get('error')}")

    token = result["result"]["access_token"]
    try:
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(token)
        print("   ✅ Token Telegraph berhasil dibuat dan disimpan!")
    except OSError as e:
        print(f"   ⚠️ Token dibuat tapi tidak bisa disimpan ke file: {e}")
    return token


# ==========================================
# HELPER FORMAT
# ==========================================
def _parse_date(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _fmt_date(d: date, with_year: bool = True) -> str:
    text = f"{d.day:02d} {BULAN_ID[d.month - 1]}"
    return f"{text} {d.year}" if with_year else text


def _p(*children: Any) -> Dict[str, Any]:
    return {"tag": "p", "children": [c for c in children if c not in ("", None)]}


def _strong(text: str) -> Dict[str, Any]:
    return {"tag": "strong", "children": [text]}


def _ol(items: List[str]) -> Dict[str, Any]:
    return {
        "tag": "ol",
        "children": [{"tag": "li", "children": [t]} for t in items if t.strip()],
    }


def _tweets_of(plan: Dict[str, Any]) -> List[str]:
    tweets = plan.get("thread_tweets")
    if tweets:
        return [t for t in tweets if isinstance(t, str) and t.strip()]
    script = plan.get("thread_script") or ""
    parts = re.split(r"\[TWEET\s*\d+\]", script, flags=re.IGNORECASE)
    return [p.strip() for p in parts if p.strip()]


def _build_nodes(
    plans: List[Dict[str, Any]], include_caption: bool, include_thread: bool
) -> List[Dict[str, Any]]:
    """
    Node Telegraph terstruktur. PENTING: string di `children` diperlakukan sebagai TEKS
    biasa oleh Telegraph (bukan HTML), jadi tidak ada tag di dalam string dan tidak perlu
    escape -- format dibuat lewat node (strong, ol/li, br, a).
    """
    nodes: List[Dict[str, Any]] = [
        _p(
            "Berikut rencana konten yang sudah disiapkan. Silakan review; jika ada yang "
            "perlu diubah, jalankan workflow Regenerate Day. Konten berstatus draft akan "
            "diposting otomatis pada tanggalnya."
        ),
        {"tag": "hr"},
    ]

    for plan in plans:
        d = _parse_date(plan.get("tanggal"))
        hari = HARI_ID[d.weekday()] if d else ""
        tanggal = _fmt_date(d) if d else str(plan.get("tanggal", ""))
        topik = (plan.get("topik") or "").strip()
        nodes.append(
            {"tag": "h4", "children": [f"📅 {hari}, {tanggal} — {topik}".strip(", ")]}
        )

        meta = " · ".join(x for x in (plan.get("kategori"), plan.get("arc_name")) if x)
        if meta:
            nodes.append(_p(_strong("Jenis: "), meta))

        # Tahap D: kata kunci hari ini ikut ditampilkan supaya rencana bisa diaudit
        # terhadap grounding SEO (tahap C) tanpa membuka spreadsheet terpisah.
        kws = [k for k in (plan.get("kata_kunci_seo") or []) if isinstance(k, str) and k.strip()]
        if kws:
            nodes.append(_p(_strong("Kata kunci: "), " | ".join(kws)))

        slides = [s for s in (plan.get("slide_texts") or []) if isinstance(s, str)]
        if slides:
            nodes.append(_p(_strong(f"Isi Carousel ({len(slides)} slide):")))
            nodes.append(_ol(slides))

        if include_caption and plan.get("caption"):
            nodes.append(_p(_strong("Caption:")))
            for para in str(plan["caption"]).split("\n\n"):
                if para.strip():
                    nodes.append(_p(para.strip()))

        tweets = _tweets_of(plan) if include_thread else []
        if tweets:
            nodes.append(_p(_strong(f"Draf Thread ({len(tweets)} tweet):")))
            nodes.append(_ol(tweets))

        urls = [u for u in (plan.get("sumber_urls") or []) if isinstance(u, str)]
        if urls:
            children: List[Any] = [_strong("Sumber: ")]
            for i, u in enumerate(urls):
                if i:
                    children.append(" · ")
                children.append({"tag": "a", "attrs": {"href": u}, "children": [u]})
            nodes.append({"tag": "p", "children": children})

        nodes.append({"tag": "hr"})

    nodes.append(_p("Artikel ini dibuat otomatis oleh sistem Content Creator Engine."))
    return nodes


def _content_size(nodes: List[Dict[str, Any]]) -> int:
    return len(json.dumps(nodes, ensure_ascii=False).encode("utf-8"))


# ==========================================
# API PUBLIK (kompatibel dengan run_planner.py)
# ==========================================
def create_telegraph_article(
    brand_name: str,
    start_date: date,
    plans: List[Dict[str, Any]],
) -> Optional[str]:
    """
    Membuat artikel Telegraph berisi rencana konten. Judul dan nama hari dihitung dari
    tanggal tiap rencana (bukan diasumsikan Senin-Minggu), jadi cocok untuk mode
    'minggu depan' maupun 'sisa minggu ini'. Mengembalikan URL, atau None kalau gagal.
    """
    try:
        token = _get_telegraph_token()
    except Exception as e:  # noqa: BLE001
        print(f"❌ Tidak bisa menyiapkan akun Telegraph: {e}")
        return None

    dates = [d for d in (_parse_date(p.get("tanggal")) for p in plans) if d]
    first = min(dates) if dates else start_date
    last = max(dates) if dates else start_date
    if first == last:
        rentang = _fmt_date(first)
    elif first.year == last.year:
        rentang = f"{_fmt_date(first, with_year=False)} s/d {_fmt_date(last)}"
    else:
        rentang = f"{_fmt_date(first)} s/d {_fmt_date(last)}"
    title = f"Rencana Konten {brand_name.title()} - {rentang}"[:256]

    # Kalau terlalu besar untuk Telegraph: buang thread dulu, lalu caption.
    nodes: List[Dict[str, Any]] = []
    for include_caption, include_thread in (
        (True, True),
        (True, False),
        (False, False),
    ):
        nodes = _build_nodes(plans, include_caption, include_thread)
        if _content_size(nodes) <= MAX_CONTENT_BYTES:
            break
    else:
        print("⚠️ Artikel Telegraph masih besar; kemungkinan ditolak API.")

    payload = {
        "access_token": token,
        "title": title,
        "author_name": f"{brand_name.title()} Team"[:128],
        "content": nodes,
        "return_content": False,
    }

    try:
        response = requests.post(
            f"{TELEGRAPH_API_URL}/createPage", json=payload, timeout=30
        )
        result = response.json()
    except (requests.exceptions.RequestException, ValueError) as e:
        print(f"❌ Error koneksi/respons Telegraph API: {e}")
        return None

    if result.get("ok"):
        article_url = result["result"]["url"]
        print(f"✅ Artikel Telegraph berhasil dibuat: {article_url}")
        return article_url

    print(f"❌ Gagal membuat artikel Telegraph: {result.get('error', 'Unknown error')}")
    return None


def send_telegraph_notification(
    tg_bot_token: str,
    tg_chat_id: str,
    article_url: str,
    brand_name: str,
    num_days: int = 7,
    label: Optional[str] = None,
) -> bool:
    """Kirim link artikel ke Telegram. `label` opsional (mis. 'sisa minggu ini')."""
    from src import tg_bot

    periode = label or f"{num_days} hari ke depan"
    message_text = (
        f"📋 <b>Rencana Konten {html.escape(brand_name.title())} - {num_days} Hari</b>\n\n"
        f"Rencana konten ({html.escape(periode)}) sudah siap. "
        f"Detail lengkap (teks slide, caption, dan draf thread) ada di artikel berikut:\n\n"
        f'🔗 <a href="{html.escape(article_url, quote=True)}">Lihat Rencana Lengkap di Telegraph</a>\n\n'
        f"💡 <i>Konten berstatus draft akan diposting otomatis pada tanggalnya. "
        f"Jika ada topik yang ingin diubah, gunakan workflow <b>Regenerate Day</b> "
        f"di GitHub Actions sebelum hari tersebut.</i>"
    )

    try:
        tg_bot.send_text_message(tg_bot_token, tg_chat_id, message_text)
        print("📤 Notifikasi link Telegraph berhasil dikirim ke Telegram.")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"❌ Gagal kirim notifikasi link ke Telegram: {e}")
        return False
