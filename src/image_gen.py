# src/image_gen.py
import os
import time
import base64
import random
import requests
import urllib.parse
from typing import List, Optional
from PIL import Image, ImageDraw, ImageFont, ImageEnhance

# ==========================================
# KONFIGURASI -- CLOUDFLARE WORKERS AI (PROVIDER UTAMA, MULTI-AKUN ROUND-ROBIN)
# ==========================================
# WAJIB diset lewat environment variable / .env -- JANGAN PERNAH hardcode token
# asli di kode ini.
#
# Mendukung sampai 3 akun Cloudflare: CLOUDFLARE_ACCOUNT_ID_1/2/3 +
# CLOUDFLARE_API_TOKEN_1/2/3. Kuota "Neuron" gratis Cloudflare ternyata refresh
# per-akun ~24 jam sejak request pertama (bukan jam 00:00 UTC serentak), jadi
# dengan 3 akun kita bisa menggilir (round-robin) supaya total kuota harian
# efektif jadi 3x lipat sebelum akhirnya jatuh ke Pollinations.
#
# Model tetap SATU dan dipakai bersama oleh ketiga akun (via CLOUDFLARE_IMAGE_MODEL).
# Kalau suatu saat perlu model berbeda per akun, override per-akun juga didukung
# lewat CLOUDFLARE_IMAGE_MODEL_1/2/3 (opsional, lihat _load_cloudflare_accounts).
#
# Kompatibilitas mundur: kalau tidak ada CLOUDFLARE_ACCOUNT_ID_1 di .env, tapi ada
# CLOUDFLARE_ACCOUNT_ID (tanpa angka) dari setup lama, itu otomatis dipakai sebagai
# akun tunggal (akun-1) -- tidak perlu migrasi paksa.
# "or" (bukan default get): GitHub Actions mengirim secret yang tidak ada sebagai string KOSONG,
# dan os.environ.get(nama, default) mengembalikan "" (bukan default) kalau variabelnya ada tapi kosong.
CLOUDFLARE_IMAGE_MODEL = (
    os.environ.get("CLOUDFLARE_IMAGE_MODEL") or "@cf/black-forest-labs/flux-1-schnell"
)
CLOUDFLARE_REQUEST_TIMEOUT = 60


def _load_cloudflare_accounts() -> List[dict]:
    """
    Membaca sampai 3 akun Cloudflare dari environment variable, dalam bentuk
    list of dict: {"id": ..., "token": ..., "model": ..., "label": "akun-N"}.
    Akun yang ID/token-nya kosong dilewati (tidak dimasukkan ke list).
    """
    accounts = []
    for i in range(1, 4):
        acc_id = os.environ.get(f"CLOUDFLARE_ACCOUNT_ID_{i}")
        token = os.environ.get(f"CLOUDFLARE_API_TOKEN_{i}")
        if acc_id and token:
            model = os.environ.get(f"CLOUDFLARE_IMAGE_MODEL_{i}") or CLOUDFLARE_IMAGE_MODEL
            accounts.append(
                {"id": acc_id, "token": token, "model": model, "label": f"akun-{i}"}
            )

    # Fallback kompatibilitas mundur: setup lama pakai CLOUDFLARE_ACCOUNT_ID tanpa
    # angka. Cuma dipakai kalau BELUM ada satupun akun bernomor yang kebaca di atas.
    if not accounts:
        legacy_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
        legacy_token = os.environ.get("CLOUDFLARE_API_TOKEN")
        if legacy_id and legacy_token:
            accounts.append(
                {
                    "id": legacy_id,
                    "token": legacy_token,
                    "model": CLOUDFLARE_IMAGE_MODEL,
                    "label": "akun-1",
                }
            )

    return accounts


CLOUDFLARE_ACCOUNTS = _load_cloudflare_accounts()


def _cloudflare_endpoint(account: dict) -> str:
    return (
        f"https://api.cloudflare.com/client/v4/accounts/{account['id']}"
        f"/ai/run/{account['model']}"
    )


# ==========================================
# KONFIGURASI -- POLLINATIONS (PROVIDER FALLBACK)
# ==========================================
POLLINATIONS_BASE_URL = "https://image.pollinations.ai/prompt/"
IMAGE_WIDTH = 1080
IMAGE_HEIGHT = 1080
TEMP_DIR = "temp_images"
MAX_RETRIES = 3
RETRY_DELAY = 5
REQUEST_TIMEOUT = 120

# Model Pollinations untuk gambar. "flux" dipilih sebagai default karena ini SATU-SATUNYA
# model yang secara resmi dikonfirmasi gratis & unlimited di Pollinations (model lain
# seperti nanobanana/seedream/kontext/gptimage pakai kredit "Pollen" berbayar).
# Flux juga jauh lebih kuat di foto semi-realistis dibanding gaya vektor/doodle ketat,
# yang cocok dengan gaya visual "lifestyle photography" yang kita pakai sekarang.
# Bisa dioverride lewat environment variable POLLINATIONS_IMAGE_MODEL tanpa ubah kode.
IMAGE_MODEL = os.environ.get("POLLINATIONS_IMAGE_MODEL") or "flux"

# Opsional: API key gratis dari https://enter.pollinations.ai. Tidak wajib (endpoint ini
# tetap bisa dipakai tanpa key), tapi API key biasanya memberi antrian/kestabilan lebih
# baik dibanding akses anonim sepenuhnya. Set POLLINATIONS_API_KEY di .env kalau punya.
POLLINATIONS_API_KEY = os.environ.get("POLLINATIONS_API_KEY")

# Path ke font. SEMUA slide sekarang pakai font BOLD yang sama (lihat alasan di
# _overlay_text_on_image) supaya tampilan teks konsisten dari slide 1 sampai terakhir.
FONT_BOLD_PATH = "assets/fonts/Poppins-Bold.ttf"

# Warna teks & garis outline (stroke). Dengan stroke_width bawaan Pillow, teks tetap
# kebaca di background apapun tanpa perlu bikin shadow manual berlapis-lapis.
TEXT_COLOR = (255, 255, 255)
STROKE_COLOR = (0, 0, 0)

# CTA kecil yang SELALU ditempel di SLIDE TERAKHIR SAJA, di bawah kalimat penutup,
# mengarahkan pembaca untuk baca caption (di sana ada tips lengkap + tagline brand
# yang sudah dirotasi otomatis oleh _apply_rotating_tagline di llm.py).
#
# SENGAJA di-hardcode di sini (bukan diminta ke Gemini lewat slide_texts) supaya:
# 1. 100% konsisten muncul tiap hari, tidak tergantung LLM "ingat" atau tidak.
# 2. Tidak makan jatah kata di slide_texts[terakhir] yang sudah dibatasi ketat
#    (maksimal 10 kata) untuk kalimat penutup yang merendah.
# 3. Bisa dirotasi acak antar hari tanpa perlu ubah system instruction llm.py.
CTA_VARIANTS: List[str] = [
    "Cara lengkapnya ada di caption.",
    "Detail langkahnya, cek caption ya.",
    "Selengkapnya ada di caption postingan ini.",
]


# ==========================================
# HELPER FUNCTIONS
# ==========================================


def _ensure_temp_dir() -> str:
    """Memastikan folder sementara untuk menyimpan gambar sudah ada."""
    if not os.path.exists(TEMP_DIR):
        os.makedirs(TEMP_DIR)
    return TEMP_DIR


def _generate_image_cloudflare_account(
    account: dict, prompt: str, file_path: str
) -> bool:
    """
    Generate gambar lewat SATU akun Cloudflare tertentu. Return True kalau berhasil
    (file sudah ditulis ke file_path), False kalau gagal apapun alasannya (rate
    limit, auth salah, error lain) -- caller (_generate_image_cloudflare_multi)
    yang akan lanjut coba akun berikutnya kalau ini False.

    Tidak ada retry/wait di sini (beda dari versi single-akun sebelumnya): begitu
    satu akun kena 429/limit, langsung pindah ke akun lain jauh lebih cepat
    daripada menunggu Retry-After, karena sekarang ada 2 akun cadangan lain.

    Cloudflare Workers AI bisa membalas gambar dalam 2 bentuk tergantung model:
    1. Bytes gambar MENTAH langsung di body response.
    2. JSON {"result": {"image": "<base64>"}, "success": true}.
    Kita tangani DUA-DUANYA supaya kode tetap jalan walau ganti model.
    """
    endpoint = _cloudflare_endpoint(account)
    headers = {
        "Authorization": f"Bearer {account['token']}",
        "Content-Type": "application/json",
    }
    payload = {"prompt": prompt}

    try:
        response = requests.post(
            endpoint, headers=headers, json=payload, timeout=CLOUDFLARE_REQUEST_TIMEOUT
        )

        if response.status_code == 429:
            print(
                f"      ⚠️ {account['label']} kena rate limit / kuota Neuron habis (429)."
            )
            return False
        if response.status_code in (401, 403):
            print(
                f"      ⚠️ {account['label']} menolak akses (status {response.status_code}) "
                f"-- cek ID/token akun ini di .env."
            )
            return False
        if response.status_code != 200:
            print(
                f"      ⚠️ {account['label']} gagal (status {response.status_code}): "
                f"{response.text[:150]}"
            )
            return False

        content_type = response.headers.get("Content-Type", "")

        # Bentuk 1: bytes gambar mentah langsung di body.
        if "image" in content_type:
            with open(file_path, "wb") as f:
                f.write(response.content)
            file_size = os.path.getsize(file_path)
            print(
                f"      ✅ Berhasil ({account['label']})! Ukuran: {file_size / 1024:.1f} KB"
            )
            return True

        # Bentuk 2: JSON dengan gambar ter-base64 di dalamnya.
        if "json" in content_type:
            data = response.json()
            if not data.get("success", True):
                errors = data.get("errors", [])
                print(f"      ⚠️ {account['label']} mengembalikan error: {errors}")
                return False
            image_b64 = (data.get("result") or {}).get("image")
            if not image_b64:
                print(
                    f"      ⚠️ Respons JSON {account['label']} tidak berisi data gambar."
                )
                return False
            image_bytes = base64.b64decode(image_b64)
            with open(file_path, "wb") as f:
                f.write(image_bytes)
            file_size = os.path.getsize(file_path)
            print(
                f"      ✅ Berhasil ({account['label']})! Ukuran: {file_size / 1024:.1f} KB"
            )
            return True

        # Content-Type tidak dikenali -- coba tulis langsung sebagai fallback terakhir.
        with open(file_path, "wb") as f:
            f.write(response.content)
        if os.path.getsize(file_path) > 0:
            print(
                f"      ✅ Berhasil ({account['label']}, content-type tidak standar, ditulis mentah)"
            )
            return True
        return False

    except requests.exceptions.Timeout:
        print(f"      ⚠️ Timeout menghubungi Cloudflare ({account['label']}).")
        return False
    except requests.exceptions.RequestException as e:
        print(f"      ⚠️ Error koneksi ke Cloudflare ({account['label']}): {e}")
        return False
    except (ValueError, KeyError) as e:
        print(
            f"      ⚠️ Respons Cloudflare ({account['label']}) tidak bisa diproses: {e}"
        )
        return False


def _generate_image_cloudflare_multi(prompt: str, file_path: str, state: dict) -> bool:
    """
    Coba generate gambar lewat akun-akun Cloudflare di CLOUDFLARE_ACCOUNTS secara
    ROUND-ROBIN: mulai dari state["next_start"] (indeks akun setelah yang terakhir
    dipakai sukses di slide sebelumnya), lalu berputar ke akun berikutnya.

    Akun yang sudah gagal (rate limit/auth/error) di carousel ini ditandai di
    state["unavailable"] dan otomatis dilewati di slide-slide berikutnya -- tidak
    dicoba ulang, langsung skip ke akun lain yang masih hidup.

    Return True kalau salah satu akun berhasil (file sudah ditulis), False kalau
    SEMUA akun yang tersisa gagal (caller lalu fallback ke Pollinations).
    """
    accounts = CLOUDFLARE_ACCOUNTS
    n = len(accounts)
    if n == 0:
        return False

    order = [(state["next_start"] + k) % n for k in range(n)]
    for idx in order:
        if idx in state["unavailable"]:
            continue
        account = accounts[idx]
        print(f"   🎨 Mencoba generate lewat Cloudflare ({account['label']})...")
        if _generate_image_cloudflare_account(account, prompt, file_path):
            # Slide berikutnya mulai dari akun SETELAH ini -- ini bagian "gilir"-nya,
            # supaya beban merata di antara akun-akun yang masih hidup.
            state["next_start"] = (idx + 1) % n
            return True
        state["unavailable"].add(idx)
        print(f"      ↪️  Coba akun Cloudflare berikutnya...")

    return False


def _build_pollinations_url(prompt: str, seed: int) -> str:
    """
    Membentuk URL lengkap untuk Pollinations.ai API.

    'seed' dikirim dari luar per-slide (lihat generate_images): base_seed + index slide.
    Ini beda dari versi sebelumnya yang memakai seed IDENTIK untuk semua slide dalam
    satu carousel -- itu justru berisiko membuat komposisi antar slide jadi mirip
    banget (mis. siluet objek nyaris sama) walau prompt teksnya berbeda jauh, karena
    proses diffusion "mengunci" noise awal yang sama. Dengan seed unik tapi berurutan
    per slide + style anchor yang sama di akhir setiap prompt (lihat llm.py), gaya
    visual (warna, pencahayaan, mood) tetap konsisten tanpa memaksa komposisinya ikut
    kembar.
    """
    encoded_prompt = urllib.parse.quote(prompt, safe="")
    url = (
        f"{POLLINATIONS_BASE_URL}{encoded_prompt}"
        f"?width={IMAGE_WIDTH}"
        f"&height={IMAGE_HEIGHT}"
        f"&model={IMAGE_MODEL}"
        f"&nologo=true"
        f"&seed={seed}"
    )
    return url


def _download_single_image(prompt: str, file_path: str, seed: int) -> bool:
    """Mengunduh satu gambar dari Pollinations.ai dengan mekanisme retry."""
    url = _build_pollinations_url(prompt, seed)
    headers = (
        {"Authorization": f"Bearer {POLLINATIONS_API_KEY}"}
        if POLLINATIONS_API_KEY
        else {}
    )

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            print(f"   🎨 Mengunduh gambar (percobaan {attempt}/{MAX_RETRIES})...")
            print(f"      Prompt: {prompt[:70]}...{prompt[-90:]}")

            response = requests.get(
                url, headers=headers, timeout=REQUEST_TIMEOUT, stream=True
            )

            content_type = response.headers.get("Content-Type", "")
            if response.status_code == 200 and "image" in content_type:
                with open(file_path, "wb") as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        f.write(chunk)

                file_size = os.path.getsize(file_path)
                print(f"      ✅ Berhasil! Ukuran: {file_size / 1024:.1f} KB")
                return True
            else:
                print(
                    f"      ⚠️ Respons tidak valid (Status: {response.status_code}, Type: {content_type})"
                )

        except requests.exceptions.Timeout:
            print(f"      ⚠️ Timeout! Mencoba ulang...")
        except requests.exceptions.RequestException as e:
            print(f"      ⚠️ Error koneksi: {e}")

        if attempt < MAX_RETRIES:
            time.sleep(RETRY_DELAY)

    print(f"      ❌ Gagal mengunduh setelah {MAX_RETRIES} percobaan.")
    return False


def _generate_single_image(
    prompt: str, file_path: str, seed: int, primary_state: dict
) -> Optional[str]:
    """
    Generate SATU gambar dengan strategi: coba Cloudflare dulu, gilir (round-robin)
    di antara CLOUDFLARE_ACCOUNTS yang masih hidup, baru fallback ke Pollinations
    kalau SEMUA akun Cloudflare sudah gagal/limit.

    'primary_state' adalah dict mutable yang dibagi ANTAR SLIDE dalam satu carousel
    (lihat generate_images), isinya:
      - "available": bool -- masih ada akun Cloudflare yang bisa dicoba?
      - "unavailable": set indeks akun yang sudah gagal di carousel ini (di-skip
        di slide-slide berikutnya, tidak dicoba ulang).
      - "next_start": indeks akun tempat mulai mencoba di panggilan berikutnya
        (round-robin -- geser setiap kali ada akun yang sukses).

    Return "cloudflare" / "pollinations" (provider yang berhasil), atau None kalau
    semua provider gagal.
    """
    if primary_state["available"]:
        if _generate_image_cloudflare_multi(prompt, file_path, primary_state):
            return "cloudflare"
        print(
            "   ↪️  Semua akun Cloudflare gagal/limit, beralih ke Pollinations (fallback) untuk carousel ini..."
        )
        primary_state["available"] = False
    else:
        print(
            "   ↪️  Cloudflare (semua akun) sudah ditandai tidak tersedia untuk carousel ini, langsung pakai Pollinations..."
        )

    if _download_single_image(prompt, file_path, seed):
        return "pollinations"

    return None


def _wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> List[str]:
    """
    Memecah teks panjang menjadi beberapa baris agar tidak keluar dari frame.
    """
    words = text.split()
    lines = []
    current_line = []

    dummy_draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    for word in words:
        test_line = " ".join(current_line + [word])
        bbox = dummy_draw.textbbox((0, 0), test_line, font=font)
        width = bbox[2] - bbox[0]

        if width <= max_width:
            current_line.append(word)
        else:
            if current_line:
                lines.append(" ".join(current_line))
            current_line = [word]

    if current_line:
        lines.append(" ".join(current_line))

    return lines


def _normalize_tone(img: Image.Image) -> Image.Image:
    """
    Menyamakan sedikit kontras, saturasi, dan brightness antar gambar.

    Sekarang tiap slide di-generate dengan seed BERBEDA (lihat _build_pollinations_url),
    jadi ada risiko kecil satu-dua slide keluar sedikit lebih pucat/gelap dibanding yang
    lain. Faktor di bawah sengaja dekat 1.0 -- tujuannya cuma menghaluskan perbedaan
    kecil itu, bukan mengubah foto secara drastis.
    """
    img = ImageEnhance.Contrast(img).enhance(1.05)
    img = ImageEnhance.Color(img).enhance(1.08)
    img = ImageEnhance.Brightness(img).enhance(1.02)
    return img


def _draw_bottom_gradient_band(
    img: Image.Image, band_height: int, max_opacity: int = 245
) -> Image.Image:
    """
    Menggambar band gradient gelap (transparan -> gelap) di bagian BAWAH gambar,
    sebagai pengganti kotak scrim rounded-rectangle di versi sebelumnya.

    Kenapa diganti: kotak scrim posisinya "nempel" di tengah foto dan gampang
    kelihatan aneh kalau menutupi sebagian objek utama. Band gradient full-width
    di dasar gambar terlihat lebih menyatu dengan foto, dan sekaligus menyamakan
    posisi teks di SEMUA slide (selalu di bawah) -- itu yang bikin carousel
    kerasa satu kesatuan pas di-swipe, bukan lompat-lompat posisi tiap slide.

    Efek samping yang menguntungkan: band ini otomatis menutupi watermark kecil
    "pollinations.ai" di pojok kanan bawah yang masih muncul walau nologo=true.
    """
    w, h = img.size
    band_height = min(band_height, h)

    gradient = Image.new("L", (1, band_height))
    for y in range(band_height):
        t = y / band_height
        # Kurva dipangkatkan (t ** 1.6) supaya bagian atas band tetap terang/
        # transparan dulu, dan hanya menggelap tajam mendekati dasar gambar.
        gradient.putpixel((0, y), int(max_opacity * (t**1.6)))
    gradient = gradient.resize((w, band_height))

    alpha = Image.new("L", img.size, 0)
    alpha.paste(gradient, (0, h - band_height))

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 255))
    overlay.putalpha(alpha)

    return Image.alpha_composite(img.convert("RGBA"), overlay)


def _overlay_text_on_image(
    image_path: str,
    text: str,
    slide_number: int,
    total_slides: int,
    cta_text: Optional[str] = None,
) -> str:
    """
    Menempelkan teks di atas gambar.

    Berbeda dari versi sebelumnya (posisi & font beda-beda tiap slide: atas-tengah
    untuk slide 1, kiri-tengah untuk slide 2-4, bawah-tengah untuk slide terakhir),
    versi ini SELALU menaruh teks di band bawah untuk SEMUA slide. Yang boleh beda
    hanya ukuran font (slide 1 / hook sedikit lebih besar biar nge-grab perhatian
    saat jadi cover carousel) -- posisi & gaya font tetap satu keluarga.

    'cta_text': opsional, HANYA dipakai di slide terakhir (lihat generate_images).
    Ditempel sebagai baris kecil TAMBAHAN di bawah kalimat penutup, mengarahkan
    pembaca ke caption -- lihat CTA_VARIANTS untuk alasan kenapa ini dihardcode
    di Python, bukan diminta ke Gemini.
    """
    img = Image.open(image_path).convert("RGBA")
    img = _normalize_tone(img)
    width, height = img.size

    is_hook = slide_number == 1
    font_size = int(height * (0.065 if is_hook else 0.048))
    font = ImageFont.truetype(FONT_BOLD_PATH, font_size)

    max_text_width = int(width * 0.86)
    lines = _wrap_text(text, font, max_text_width)
    line_height = int(font_size * 1.25)
    total_text_height = len(lines) * line_height

    # CTA (kalau ada) pakai font jauh lebih kecil dari teks utama supaya jelas
    # statusnya "keterangan tambahan", bukan bagian dari kalimat penutup itu sendiri.
    cta_font = None
    cta_lines: List[str] = []
    cta_line_height = 0
    cta_top_gap = 0
    if cta_text:
        cta_font_size = max(int(font_size * 0.42), int(height * 0.022))
        cta_font = ImageFont.truetype(FONT_BOLD_PATH, cta_font_size)
        cta_lines = _wrap_text(cta_text, cta_font, max_text_width)
        cta_line_height = int(cta_font_size * 1.25)
        cta_top_gap = int(cta_font_size * 0.9)
        total_text_height += cta_top_gap + len(cta_lines) * cta_line_height

    bottom_margin = int(height * 0.07)
    top_margin = int(height * 0.05)

    # Tinggi band dihitung dari kebutuhan teks yang sebenarnya (dibatasi rentang
    # aman 28%-55% tinggi gambar), bukan rasio tetap -- supaya teks pendek tidak
    # dapat band yang kebesaran, dan teks panjang tidak terpotong band yang kekecilan.
    band_height = min(
        int(height * 0.75),
        max(int(height * 0.40), total_text_height + bottom_margin + top_margin),
    )

    img = _draw_bottom_gradient_band(img, band_height)

    # === BLOK PENOMORAN SLIDE - POJOK KANAN ATAS GAMBAR ===
    draw_temp = ImageDraw.Draw(img)
    slide_number_text = f"{slide_number}/{total_slides}"

    # Font nomor: 3% dari tinggi gambar
    number_font_size = int(height * 0.03)
    number_font = ImageFont.truetype(FONT_BOLD_PATH, number_font_size)

    # Hitung dimensi teks nomor
    number_bbox = draw_temp.textbbox((0, 0), slide_number_text, font=number_font)
    number_width = number_bbox[2] - number_bbox[0]
    number_height = number_bbox[3] - number_bbox[1]

    # Posisi: Pojok Kanan Atas GAMBAR (bukan band)
    # Padding kanan: 4% dari lebar gambar
    # Padding atas: 3% dari tinggi gambar
    padding_right = int(width * 0.04)
    padding_top = int(height * 0.03)

    number_x = width - padding_right - number_width
    number_y = padding_top  # <-- KUNCI: Langsung dari atas gambar, bukan dari band

    # Gambar nomor dengan stroke hitam tebal agar kontras maksimal di foto apapun
    draw_temp.text(
        (number_x, number_y),
        slide_number_text,
        font=number_font,
        fill=(255, 255, 255),
        stroke_width=3,  # Stroke lebih tebal untuk visibilitas di area foto
        stroke_fill=(0, 0, 0),
    )
    # === AKHIR BLOK PENOMORAN ===

    draw = ImageDraw.Draw(img)

    start_y = height - bottom_margin - total_text_height
    stroke_width = max(2, int(font_size * 0.045))

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=font)
        text_width = bbox[2] - bbox[0]
        x = (width - text_width) // 2
        y = start_y + (i * line_height)
        draw.text(
            (x, y),
            line,
            font=font,
            fill=TEXT_COLOR,
            stroke_width=stroke_width,
            stroke_fill=STROKE_COLOR,
        )

    # === BLOK CTA (HANYA SLIDE TERAKHIR) -- digambar di bawah kalimat penutup ===
    if cta_text and cta_font and cta_lines:
        cta_start_y = start_y + total_text_height - (len(cta_lines) * cta_line_height)
        cta_stroke_width = max(1, int(cta_font.size * 0.05))
        for i, line in enumerate(cta_lines):
            bbox = draw.textbbox((0, 0), line, font=cta_font)
            text_width = bbox[2] - bbox[0]
            x = (width - text_width) // 2
            y = cta_start_y + (i * cta_line_height)
            draw.text(
                (x, y),
                line,
                font=cta_font,
                fill=TEXT_COLOR,
                stroke_width=cta_stroke_width,
                stroke_fill=STROKE_COLOR,
            )
    # === AKHIR BLOK CTA ===

    # Simpan gambar final (timpa yang lama). Konversi balik ke RGB karena
    # format JPEG tidak mendukung channel alpha (RGBA) yang dipakai untuk band.
    img.convert("RGB").save(image_path, quality=95, optimize=True)
    return image_path


# ==========================================
# FUNGSI UTAMA (Dipanggil oleh Daily Executor)
# ==========================================


def generate_images(
    image_prompts: List[str], slide_texts: List[str], brand_name: str, plan_id: str
) -> List[str]:
    """
    Menghasilkan kumpulan gambar dengan teks overlay dari list prompt dan slide_texts.

    Parameter:
    - image_prompts: List string prompt bahasa Inggris untuk latar belakang.
    - slide_texts: List string teks yang akan ditempelkan di setiap gambar.
    - brand_name: Nama brand (untuk penamaan file).
    - plan_id: ID rencana konten (untuk penamaan file).

    Returns:
    - List path file gambar final yang berhasil dibuat.
    """
    _ensure_temp_dir()
    successful_paths = []

    num_slides = min(len(image_prompts), len(slide_texts))
    print(
        f"\n🖼️  Mulai generate {num_slides} gambar dengan text overlay untuk brand '{brand_name}'..."
    )

    # Base seed (dipakai kalau fallback ke Pollinations) dari waktu sekarang, tiap
    # slide dapat seed = base + index. Cloudflare tidak pakai konsep seed ini.
    base_seed = int(time.time())
    print(
        f"   🎲 Base seed fallback carousel ini: {base_seed} (tiap slide: base_seed + index)"
    )

    # State dibagi ANTAR SLIDE dalam carousel ini -- lihat docstring _generate_single_image.
    num_accounts = len(CLOUDFLARE_ACCOUNTS)
    if num_accounts > 0:
        print(
            f"   ☁️  Akun Cloudflare terdeteksi: {num_accounts} "
            f"({', '.join(a['label'] for a in CLOUDFLARE_ACCOUNTS)})"
        )
    else:
        print(
            "   ⚠️ Tidak ada akun Cloudflare terdeteksi di .env, langsung pakai Pollinations."
        )

    primary_state = {
        "available": num_accounts > 0,
        "unavailable": set(),
        "next_start": 0,
    }
    provider_counts = {"cloudflare": 0, "pollinations": 0}

    # CTA slide terakhir: dipilih SEKALI per carousel (bukan per slide), acak dari
    # CTA_VARIANTS -- lihat catatan di CTA_VARIANTS kenapa ini dihardcode di Python.
    chosen_cta = random.choice(CTA_VARIANTS)
    print(f'   💬 CTA slide terakhir carousel ini: "{chosen_cta}"')

    for i in range(num_slides):
        prompt = image_prompts[i]
        text = slide_texts[i]
        slide_num = i + 1
        slide_seed = base_seed + i

        # Nama file unik: brand_planID_slideN.jpg
        file_name = f"{brand_name}_{plan_id}_slide{slide_num}.jpg"
        file_path = os.path.join(TEMP_DIR, file_name)

        # 1. Generate gambar latar belakang (Cloudflare dulu, fallback Pollinations)
        provider_used = _generate_single_image(
            prompt, file_path, slide_seed, primary_state
        )

        if provider_used:
            provider_counts[provider_used] += 1
            # 2. Overlay teks di atas gambar
            print(f"   ✍️  Menempelkan teks pada slide {slide_num}...")
            try:
                is_last_slide = slide_num == num_slides
                _overlay_text_on_image(
                    file_path,
                    text,
                    slide_num,
                    num_slides,
                    cta_text=chosen_cta if is_last_slide else None,
                )
                successful_paths.append(file_path)
                print(
                    f"      ✅ Slide {slide_num} selesai! (provider: {provider_used})"
                )
            except Exception as e:
                print(f"      ❌ Gagal overlay teks: {e}")
        else:
            print(
                f"   ⚠️ Slide {slide_num} dilewati -- Cloudflare & Pollinations dua-duanya gagal."
            )

    print(f"\n📊 Hasil: {len(successful_paths)}/{num_slides} gambar berhasil dibuat.")
    print(
        f"   Rincian provider: Cloudflare={provider_counts['cloudflare']}, "
        f"Pollinations(fallback)={provider_counts['pollinations']}\n"
    )

    if not successful_paths:
        raise Exception(
            "❌ Semua gambar gagal dibuat. Tidak ada yang bisa dikirim ke Telegram."
        )

    return successful_paths


# ==========================================
# FUNGSI CLEANUP
# ==========================================


def cleanup_images(image_paths: List[str]) -> None:
    """Menghapus file gambar sementara setelah berhasil dikirim ke Telegram."""
    for path in image_paths:
        try:
            if os.path.exists(path):
                os.remove(path)
                print(f"   🗑️  File dihapus: {path}")
        except OSError as e:
            print(f"   ⚠️ Gagal menghapus {path}: {e}")

    try:
        if os.path.exists(TEMP_DIR) and not os.listdir(TEMP_DIR):
            os.rmdir(TEMP_DIR)
            print(f"   🗑️  Folder temp dihapus.")
    except OSError:
        pass