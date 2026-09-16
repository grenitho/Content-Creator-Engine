# src/telegraph.py
import os
import requests
from typing import List, Dict, Any
from datetime import date, timedelta

TELEGRAPH_API_URL = "https://api.telegra.ph"
TOKEN_FILE = ".telegraph_token"


def _get_telegraph_token() -> str:
    """
    Mengambil atau membuat access_token Telegraph secara otomatis.
    Token disimpan lokal di .telegraph_token agar tidak perlu daftar manual.
    """
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, "r", encoding="utf-8") as f:
            return f.read().strip()

    print("   🔑 Membuat akun Telegraph otomatis (hanya sekali)...")
    url = f"{TELEGRAPH_API_URL}/createAccount"
    payload = {
        "short_name": "ContentEngine",
        "author_name": "Auto Creator",
        "author_url": "",
    }

    response = requests.post(url, json=payload, timeout=10)
    result = response.json()

    if result.get("ok"):
        token = result["result"]["access_token"]
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(token)
        print("   ✅ Token Telegraph berhasil dibuat dan disimpan!")
        return token
    else:
        raise Exception(f"Gagal membuat akun Telegraph: {result.get('error')}")


def create_telegraph_article(
    brand_name: str,
    start_date: date,
    plans: List[Dict[str, Any]],
) -> str:
    """Membuat artikel Telegraph berisi ringkasan rencana konten mingguan."""

    token = _get_telegraph_token()
    end_date = start_date + timedelta(days=6)
    title = f"Rencana Konten {brand_name.title()} - {start_date.strftime('%d')} s/d {end_date.strftime('%d %B %Y')}"

    content_nodes = []
    content_nodes.append(
        {
            "tag": "p",
            "children": [
                f"Berikut adalah rencana konten untuk minggu depan. Silakan review, jika ada yang perlu diubah gunakan workflow Regenerate Day."
            ],
        }
    )
    content_nodes.append({"tag": "hr"})

    hari_nama = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]

    for idx, plan in enumerate(plans):
        tanggal = plan.get("tanggal", "")
        topik = plan.get("topik", "")
        slide_texts = plan.get("slide_texts", [])
        hari_index = idx % 7

        content_nodes.append(
            {"tag": "h4", "children": [f"📅 {hari_nama[hari_index]} - {topik}"]}
        )

        content_nodes.append({"tag": "p", "children": [f"<em>{tanggal}</em>"]})

        if slide_texts:
            slides_html = "<strong>Isi Carousel:</strong><br>"
            for i, text in enumerate(slide_texts, 1):
                safe_text = text.replace("<", "&lt;").replace(">", "&gt;")
                slides_html += f"• <strong>Slide {i}:</strong> {safe_text}<br>"

            content_nodes.append({"tag": "p", "children": [slides_html]})

        content_nodes.append({"tag": "hr"})

    content_nodes.append(
        {
            "tag": "p",
            "children": [
                "<em>Artikel ini dibuat otomatis oleh sistem Content Creator Engine.</em>"
            ],
        }
    )

    payload = {
        "access_token": token,  # <-- INI KUNCINYA
        "title": title,
        "author_name": f"{brand_name.title()} Team",
        "content": content_nodes,
        "return_content": False,
    }

    try:
        response = requests.post(
            f"{TELEGRAPH_API_URL}/createPage", json=payload, timeout=30
        )
        result = response.json()

        if result.get("ok"):
            article_url = result["result"]["url"]
            print(f"✅ Artikel Telegraph berhasil dibuat: {article_url}")
            return article_url
        else:
            error_msg = result.get("error", "Unknown error")
            print(f"❌ Gagal membuat artikel Telegraph: {error_msg}")
            return None

    except requests.exceptions.RequestException as e:
        print(f"❌ Error koneksi ke Telegraph API: {e}")
        return None


def send_telegraph_notification(
    tg_bot_token: str,
    tg_chat_id: str,
    article_url: str,
    brand_name: str,
    num_days: int = 7,
) -> bool:
    from src import tg_bot

    message_text = (
        f"📋 <b>Rencana Konten {brand_name.title()} - {num_days} Hari</b>\n\n"
        f"Saya sudah menyiapkan rencana konten untuk minggu depan. "
        f"Detail lengkap (termasuk teks per slide) bisa dibaca di artikel berikut:\n\n"
        f"🔗 <a href='{article_url}'>Lihat Rencana Lengkap di Telegraph</a>\n\n"
        f"💡 <i>Jika ada topik yang ingin diubah, silakan gunakan workflow "
        f"<b>Regenerate Day</b> di GitHub Actions.</i>"
    )

    try:
        tg_bot.send_text_message(tg_bot_token, tg_chat_id, message_text)
        print(f"📤 Notifikasi link Telegraph berhasil dikirim ke Telegram.")
        return True
    except Exception as e:
        print(f"❌ Gagal kirim notifikasi link ke Telegram: {e}")
        return False
