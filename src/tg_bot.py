# src/tg_bot.py
import html
import json
import os
import re
import time
from typing import List, Optional

import requests

# Base URL untuk Telegram Bot API
TELEGRAM_API_BASE = "https://api.telegram.org/bot{token}/{method}"

TEXT_LIMIT = 4096  # batas pesan teks Telegram
CAPTION_LIMIT = 1024  # batas caption foto/media group
MAX_RETRIES = 3
THREAD_MESSAGE_DELAY_SEC = 1.2  # Telegram: ~1 pesan/detik per chat, 20/menit di grup


# ==========================================
# HELPER FUNCTIONS
# ==========================================


def _get_api_url(token: str, method: str) -> str:
    """Membentuk URL API Telegram yang dinamis berdasarkan token bot."""
    return TELEGRAM_API_BASE.format(token=token, method=method)


def _handle_telegram_response(response: requests.Response, method_name: str) -> dict:
    """Mengembalikan JSON jika sukses; melempar Exception dengan pesan jelas jika gagal."""
    try:
        result = response.json()
    except ValueError:
        raise Exception(
            f"❌ Telegram API pada {method_name} mengembalikan respons non-JSON "
            f"(status {response.status_code}): {response.text[:150]}"
        )
    if not result.get("ok"):
        error_desc = result.get("description", "Unknown error")
        raise Exception(f"❌ Telegram API Error pada {method_name}: {error_desc}")
    return result


def _retry_after(response: requests.Response) -> Optional[int]:
    """Kembalikan detik tunggu kalau responsnya 429 (rate limit), selain itu None."""
    if response.status_code != 429:
        return None
    try:
        return int(response.json().get("parameters", {}).get("retry_after", 5))
    except (ValueError, AttributeError):
        return 5


def _post_with_retry(url: str, method_name: str, make_kwargs) -> dict:
    """
    POST dengan retry saat kena rate limit (429) atau gangguan jaringan sesaat.
    `make_kwargs` adalah fungsi yang mengembalikan kwargs requests.post SEGAR tiap percobaan
    (penting untuk upload file: file handle harus dibuka ulang, dan ditutup lewat cleanup).
    """
    last_exc: Optional[Exception] = None
    for attempt in range(1, MAX_RETRIES + 1):
        kwargs, cleanup = make_kwargs()
        try:
            response = requests.post(url, **kwargs)
            wait = _retry_after(response)
            if wait is not None and attempt < MAX_RETRIES:
                print(
                    f"   ⏳ Telegram rate limit, menunggu {wait}s (percobaan {attempt}/{MAX_RETRIES})..."
                )
                time.sleep(min(wait, 30) + 1)
                continue
            return _handle_telegram_response(response, method_name)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            last_exc = e
            if attempt < MAX_RETRIES:
                time.sleep(3 * attempt)
                continue
        finally:
            cleanup()
    raise Exception(
        f"❌ Telegram {method_name} gagal setelah {MAX_RETRIES} percobaan: {last_exc}"
    )


def _split_text(text: str, limit: int = TEXT_LIMIT) -> List[str]:
    """Memecah teks panjang di batas paragraf/baris agar tiap bagian <= limit."""
    if len(text) <= limit:
        return [text]
    chunks: List[str] = []
    current = ""
    for para in text.split("\n\n"):
        candidate = f"{current}\n\n{para}" if current else para
        if len(candidate) <= limit:
            current = candidate
            continue
        if current:
            chunks.append(current)
            current = ""
        while len(para) > limit:  # satu paragraf melebihi batas: potong keras
            cut = para.rfind("\n", 0, limit)
            cut = cut if cut > limit // 2 else limit
            chunks.append(para[:cut])
            para = para[cut:].lstrip("\n")
        current = para
    if current:
        chunks.append(current)
    return chunks


def _prepare_caption(caption: str, escape: bool = True) -> str:
    """
    Menyiapkan caption untuk parse_mode=HTML:
      - escape karakter < > & (kalau tidak, satu '&' atau '<' saja bikin Telegram menolak request);
      - kalau melebihi 1024, potong di batas paragraf/kalimat -- bukan di tengah kata atau entity.
    """
    text = html.escape(caption, quote=False) if escape else caption
    if len(text) <= CAPTION_LIMIT:
        return text
    cut = text[: CAPTION_LIMIT - 4]
    for sep in ("\n\n", "\n", ". ", " "):
        pos = cut.rfind(sep)
        if pos > CAPTION_LIMIT // 2:
            cut = cut[:pos]
            break
    cut = re.sub(r"&[a-z]*$", "", cut)  # jangan sisakan entity setengah jadi
    return cut.rstrip() + "…"


def parse_thread_script(thread_script: Optional[str]) -> List[str]:
    """
    Memecah thread_script berformat "[TWEET 1] ...\\n\\n[TWEET 2] ..." menjadi list tweet.
    Kalau tidak ada penanda (format lama), seluruh teks dianggap satu bagian.
    """
    if not thread_script or not thread_script.strip():
        return []
    parts = re.split(r"\[TWEET\s*\d+\]", thread_script, flags=re.IGNORECASE)
    return [p.strip() for p in parts if p.strip()]


# ==========================================
# FUNGSI KIRIM PESAN TEKS
# ==========================================


def send_text_message(
    bot_token: str, chat_id: str, text: str, disable_web_page_preview: bool = False
) -> dict:
    """
    Mengirim pesan teks (parse_mode HTML). Pesan > 4096 karakter otomatis dipecah.
    Pemanggil bertanggung jawab meng-escape teks dinamis dengan html.escape().
    Mengembalikan respons pesan TERAKHIR.
    """
    url = _get_api_url(bot_token, "sendMessage")
    result: dict = {}
    for chunk in _split_text(text):
        payload = {
            "chat_id": chat_id,
            "text": chunk,
            "parse_mode": "HTML",
            "disable_web_page_preview": "true" if disable_web_page_preview else "false",
        }
        result = _post_with_retry(
            url,
            "sendMessage",
            lambda p=payload: ({"data": p, "timeout": 30}, lambda: None),
        )
    return result


def send_photo(
    bot_token: str, chat_id: str, image_path: str, caption: Optional[str] = None
) -> dict:
    """
    Mengirim SATU foto via sendPhoto. `caption` harus HTML-aman (maks 1024 karakter) dan
    dikirim apa adanya; pemanggil bertanggung jawab meng-escape.
    """
    if not os.path.exists(image_path):
        raise FileNotFoundError(f"❌ File gambar tidak ditemukan: {image_path}")
    url = _get_api_url(bot_token, "sendPhoto")
    data = {"chat_id": chat_id}
    if caption:
        data["caption"] = caption
        data["parse_mode"] = "HTML"

    def make_kwargs():
        fh = open(image_path, "rb")
        return {"data": data, "files": {"photo": fh}, "timeout": 90}, fh.close

    return _post_with_retry(url, "sendPhoto", make_kwargs)


def send_thread(
    bot_token: str,
    chat_id: str,
    topik: str,
    tweets: List[str],
    delay: float = THREAD_MESSAGE_DELAY_SEC,
    image_path: Optional[str] = None,
    platform_label: str = "X/Threads",
    item_label: str = "tweet",
) -> int:
    """
    Mengirim draf thread ke Telegram: satu pesan header + SATU PESAN PER TWEET dalam <code>
    (ketuk untuk menyalin, langsung tempel ke X/Threads). Menampilkan jumlah karakter tiap
    tweet. Mengembalikan jumlah tweet yang terkirim.

    Kalau `image_path` diberikan, tweet PERTAMA dikirim sebagai foto dengan teks tweet sebagai
    caption (gambar tinggal disimpan dan dilampirkan ke tweet pertama). Kalau pengiriman foto
    gagal, tweet pertama tetap dikirim sebagai teks biasa.
    """
    if not tweets:
        return 0
    total = len(tweets)
    header = (
        f"?? <b>Draf Thread untuk {html.escape(platform_label)}</b>\n"
        f"Topik: {html.escape(topik)}\n"
        f"{total} {item_label} ? ketuk tiap {item_label} untuk menyalin"
    )
    send_text_message(bot_token, chat_id, header, disable_web_page_preview=True)
    sent = 0
    for i, tweet in enumerate(tweets, 1):
        time.sleep(delay)
        body = f"<code>{html.escape(tweet)}</code>\n\n<i>{i}/{total} · {len(tweet)} karakter</i>"
        if i == 1 and image_path and len(body) <= CAPTION_LIMIT:
            try:
                send_photo(
                    bot_token,
                    chat_id,
                    image_path,
                    caption=body + "\n🖼️ <i>Simpan gambar ini untuk tweet 1</i>",
                )
                sent += 1
                continue
            except Exception as e:  # noqa: BLE001
                print(
                    f"   ⚠️ Gagal kirim gambar thread, tweet 1 dikirim sebagai teks: {e}"
                )
        send_text_message(bot_token, chat_id, body, disable_web_page_preview=True)
        sent += 1
    return sent


# ==========================================
# FUNGSI KIRIM CAROUSEL
# ==========================================


def send_carousel(
    bot_token: str,
    chat_id: str,
    caption: str,
    image_paths: List[str],
    escape_caption: bool = True,
) -> dict:
    """
    Mengirim gambar (carousel) dengan satu caption via sendMediaGroup (2-10 gambar).
    Caption otomatis di-escape dan dipotong rapi kalau > 1024 karakter (lihat _prepare_caption).
    """
    if not image_paths or len(image_paths) < 2:
        raise ValueError("❌ Carousel membutuhkan minimal 2 gambar.")
    if len(image_paths) > 10:
        raise ValueError("❌ Telegram membatasi media group maksimal 10 gambar.")

    # Validasi semua file SEBELUM membuka apa pun (tidak ada handle bocor kalau ada yang hilang).
    for path in image_paths:
        if not os.path.exists(path):
            raise FileNotFoundError(f"❌ File gambar tidak ditemukan: {path}")

    safe_caption = _prepare_caption(caption, escape=escape_caption)
    url = _get_api_url(bot_token, "sendMediaGroup")

    media_array = []
    for i in range(len(image_paths)):
        item = {"type": "photo", "media": f"attach://photo_{i}"}
        if i == 0:  # hanya gambar pertama yang membawa caption
            item["caption"] = safe_caption
            item["parse_mode"] = "HTML"
        media_array.append(item)
    data_payload = {"chat_id": chat_id, "media": json.dumps(media_array)}

    def make_kwargs():
        handles = {f"photo_{i}": open(p, "rb") for i, p in enumerate(image_paths)}

        def cleanup():
            for fh in handles.values():
                fh.close()

        return {"data": data_payload, "files": handles, "timeout": 90}, cleanup

    return _post_with_retry(url, "sendMediaGroup", make_kwargs)
