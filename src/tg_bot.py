# src/tg_bot.py
import os
import json
import requests
from typing import List

# Base URL untuk Telegram Bot API
TELEGRAM_API_BASE = "https://api.telegram.org/bot{token}/{method}"

# ==========================================
# HELPER FUNCTIONS
# ==========================================


def _get_api_url(token: str, method: str) -> str:
    """Membentuk URL API Telegram yang dinamis berdasarkan token bot."""
    return TELEGRAM_API_BASE.format(token=token, method=method)


def _handle_telegram_response(response: requests.Response, method_name: str) -> dict:
    """
    Memeriksa respons dari Telegram API.
    Mengembalikan data JSON jika sukses, atau melempar Exception jika gagal.
    """
    result = response.json()
    if not result.get("ok"):
        error_desc = result.get("description", "Unknown error")
        raise Exception(f"❌ Telegram API Error pada {method_name}: {error_desc}")
    return result


# ==========================================
# FUNGSI KIRIM PESAN TEKS (Untuk Notifikasi)
# ==========================================


def send_text_message(bot_token: str, chat_id: str, text: str) -> dict:
    """
    Mengirim pesan teks biasa ke Telegram.
    Digunakan untuk notifikasi ringkasan mingguan atau konfirmasi regenerate.
    """
    url = _get_api_url(bot_token, "sendMessage")

    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",  # Memungkinkan penggunaan <b>, <i>, dll jika diperlukan
    }

    response = requests.post(url, data=payload, timeout=30)
    return _handle_telegram_response(response, "sendMessage")


# ==========================================
# FUNGSI KIRIM CAROUSEL (Untuk Daily Executor)
# ==========================================


def send_carousel(
    bot_token: str, chat_id: str, caption: str, image_paths: List[str]
) -> dict:
    """
    Mengirim kumpulan gambar (carousel) dengan satu caption menggunakan sendMediaGroup.

    Parameter:
    - bot_token: Token bot spesifik brand.
    - chat_id: Chat ID tujuan.
    - caption: Teks caption (hanya akan muncul di gambar pertama).
    - image_paths: List path file gambar lokal (misal: ['temp/img1.jpg', 'temp/img2.jpg']).
    """
    if not image_paths or len(image_paths) < 2:
        raise ValueError("❌ Carousel membutuhkan minimal 2 gambar.")

    # Telegram membatasi caption maksimal 1024 karakter. Kita potong jika kepanjangan agar tidak error.
    safe_caption = caption[:1020] + "..." if len(caption) > 1024 else caption

    url = _get_api_url(bot_token, "sendMediaGroup")

    # 1. Membentuk struktur JSON untuk 'media'
    # Gambar pertama akan membawa caption, sisanya hanya foto polos.
    media_array = []
    files_payload = {}

    for i, path in enumerate(image_paths):
        file_key = f"photo_{i}"

        # Format media untuk Telegram
        media_item = {"type": "photo", "media": f"attach://{file_key}"}

        # Hanya gambar pertama yang diberi caption
        if i == 0:
            media_item["caption"] = safe_caption
            media_item["parse_mode"] = "HTML"

        media_array.append(media_item)

        # Menambahkan file ke payload files untuk di-upload
        if os.path.exists(path):
            files_payload[file_key] = open(path, "rb")
        else:
            raise FileNotFoundError(f"❌ File gambar tidak ditemukan: {path}")

    # 2. Mengirim request ke Telegram
    # Kita gunakan 'data' untuk parameter JSON, dan 'files' untuk upload gambar multipart
    data_payload = {"chat_id": chat_id, "media": json.dumps(media_array)}

    try:
        response = requests.post(
            url, data=data_payload, files=files_payload, timeout=60
        )
        result = _handle_telegram_response(response, "sendMediaGroup")
    finally:
        # PENTING: Pastikan semua file yang terbuka ditutup kembali untuk mencegah memory leak
        for file_obj in files_payload.values():
            file_obj.close()

    return result
