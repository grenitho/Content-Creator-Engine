# src/image_gen.py
import os
import time
import base64
import requests
import urllib.parse
from typing import List, Optional
from PIL import Image, ImageDraw, ImageFont, ImageEnhance

# ==========================================
# KONFIGURASI -- GEMINI (PROVIDER UTAMA)
# ==========================================
# Model gambar Gemini (Nano Banana 2 Lite). Dipakai sebagai provider UTAMA karena
# prompt adherence & konsistensi gayanya lebih baik dibanding Pollinations/Flux.
# Bisa dioverride lewat environment variable GEMINI_IMAGE_MODEL tanpa ubah kode.
GEMINI_IMAGE_MODEL = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-lite-image")
# Pakai API key GEMINI yang SAMA dengan yang dipakai llm.py untuk generate teks --
# tidak perlu API key/akun terpisah.
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
GEMINI_IMAGE_ENDPOINT = (
    f"https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_IMAGE_MODEL}:generateContent"
)
GEMINI_REQUEST_TIMEOUT = 60
GEMINI_ASPECT_RATIO = "1:1"  # sesuai format carousel kita
GEMINI_IMAGE_SIZE = "1K"  # preset resolusi Gemini terdekat untuk kebutuhan kita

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
IMAGE_MODEL = os.environ.get("POLLINATIONS_IMAGE_MODEL", "flux")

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


# ==========================================
# HELPER FUNCTIONS
# ==========================================


def _ensure_temp_dir() -> str:
    """Memastikan folder sementara untuk menyimpan gambar sudah ada."""
    if not os.path.exists(TEMP_DIR):
        os.makedirs(TEMP_DIR)
    return TEMP_DIR


def _generate_image_gemini(prompt: str, file_path: str) -> bool:
    """
    Generate gambar lewat Gemini API (provider UTAMA). Return True kalau berhasil
    (file sudah ditulis ke file_path), False kalau gagal APAPUN alasannya (rate
    limit, error jaringan, ditolak safety filter, model tidak mengembalikan
    gambar, dll) -- caller (di _generate_single_image) yang akan fallback ke
    Pollinations kalau ini False, jadi di sini cukup log alasannya lalu return
    False, tidak perlu retry berkali-kali di level ini.
    """
    if not GEMINI_API_KEY:
        print("      ⚠️ GEMINI_API_KEY tidak diset, skip Gemini untuk gambar ini.")
        return False

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {
                "aspectRatio": GEMINI_ASPECT_RATIO,
                "imageSize": GEMINI_IMAGE_SIZE,
            },
        },
    }
    headers = {
        "x-goog-api-key": GEMINI_API_KEY,
        "Content-Type": "application/json",
    }

    try:
        response = requests.post(
            GEMINI_IMAGE_ENDPOINT,
            headers=headers,
            json=payload,
            timeout=GEMINI_REQUEST_TIMEOUT,
        )

        if response.status_code == 429:
            print("      ⚠️ Gemini kena rate limit (429).")
            return False
        if response.status_code != 200:
            print(
                f"      ⚠️ Gemini gagal (status {response.status_code}): "
                f"{response.text[:150]}"
            )
            return False

        data = response.json()
        candidates = data.get("candidates") or []
        if not candidates:
            print(
                "      ⚠️ Gemini tidak mengembalikan kandidat apapun (mungkin diblokir safety filter)."
            )
            return False

        parts = candidates[0].get("content", {}).get("parts", [])
        for part in parts:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                image_bytes = base64.b64decode(inline["data"])
                with open(file_path, "wb") as f:
                    f.write(image_bytes)
                file_size = os.path.getsize(file_path)
                print(f"      ✅ Berhasil (Gemini)! Ukuran: {file_size / 1024:.1f} KB")
                return True

        print("      ⚠️ Gemini merespons tapi tidak ada data gambar di dalamnya.")
        return False

    except requests.exceptions.Timeout:
        print("      ⚠️ Timeout menghubungi Gemini.")
        return False
    except requests.exceptions.RequestException as e:
        print(f"      ⚠️ Error koneksi ke Gemini: {e}")
        return False
    except (ValueError, KeyError, base64.binascii.Error) as e:
        print(f"      ⚠️ Respons Gemini tidak bisa diproses: {e}")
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
            print(f"      Prompt: {prompt[:80]}...")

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
    prompt: str, file_path: str, seed: int, gemini_state: dict
) -> Optional[str]:
    """
    Generate SATU gambar dengan strategi: coba Gemini dulu (provider utama),
    fallback ke Pollinations kalau Gemini gagal.

    'gemini_state' adalah dict mutable yang dibagi ANTAR SLIDE dalam satu carousel
    (lihat generate_images) berisi {"available": bool}. Begitu Gemini gagal SATU
    kali di carousel ini (rate limit, error, dll), 'available' langsung diset False
    supaya slide-slide berikutnya TIDAK ikut mencoba Gemini lagi (percuma, karena
    limit per-project biasanya berlaku untuk seluruh request berikutnya juga dalam
    window waktu yang sama) -- langsung ke Pollinations, hemat waktu & request.

    Return "gemini" / "pollinations" (provider yang berhasil), atau None kalau
    kedua provider gagal.
    """
    if gemini_state["available"]:
        print("   🎨 Mencoba generate lewat Gemini (provider utama)...")
        if _generate_image_gemini(prompt, file_path):
            return "gemini"
        print(
            "   ↪️  Gemini gagal/limit, beralih ke Pollinations (fallback) untuk carousel ini..."
        )
        gemini_state["available"] = False
    else:
        print(
            "   ↪️  Gemini sudah ditandai tidak tersedia untuk carousel ini, langsung pakai Pollinations..."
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
    image_path: str, text: str, slide_number: int, total_slides: int
) -> str:
    """
    Menempelkan teks di atas gambar.

    Berbeda dari versi sebelumnya (posisi & font beda-beda tiap slide: atas-tengah
    untuk slide 1, kiri-tengah untuk slide 2-4, bawah-tengah untuk slide terakhir),
    versi ini SELALU menaruh teks di band bawah untuk SEMUA slide. Yang boleh beda
    hanya ukuran font (slide 1 / hook sedikit lebih besar biar nge-grab perhatian
    saat jadi cover carousel) -- posisi & gaya font tetap satu keluarga.
    """
    img = Image.open(image_path).convert("RGBA")
    img = _normalize_tone(img)
    width, height = img.size

    is_hook = slide_number == 1
    font_size = int(height * (0.075 if is_hook else 0.058))
    font = ImageFont.truetype(FONT_BOLD_PATH, font_size)

    max_text_width = int(width * 0.86)
    lines = _wrap_text(text, font, max_text_width)
    line_height = int(font_size * 1.25)
    total_text_height = len(lines) * line_height

    bottom_margin = int(height * 0.07)
    top_margin = int(height * 0.05)

    # Tinggi band dihitung dari kebutuhan teks yang sebenarnya (dibatasi rentang
    # aman 28%-55% tinggi gambar), bukan rasio tetap -- supaya teks pendek tidak
    # dapat band yang kebesaran, dan teks panjang tidak terpotong band yang kekecilan.
    band_height = min(
        int(height * 0.60),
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
    # slide dapat seed = base + index. Gemini tidak pakai konsep seed ini.
    base_seed = int(time.time())
    print(
        f"   🎲 Base seed fallback carousel ini: {base_seed} (tiap slide: base_seed + index)"
    )

    # State dibagi ANTAR SLIDE dalam carousel ini -- lihat docstring _generate_single_image.
    gemini_state = {"available": True}
    provider_counts = {"gemini": 0, "pollinations": 0}

    for i in range(num_slides):
        prompt = image_prompts[i]
        text = slide_texts[i]
        slide_num = i + 1
        slide_seed = base_seed + i

        # Nama file unik: brand_planID_slideN.jpg
        file_name = f"{brand_name}_{plan_id}_slide{slide_num}.jpg"
        file_path = os.path.join(TEMP_DIR, file_name)

        # 1. Generate gambar latar belakang (Gemini dulu, fallback Pollinations)
        provider_used = _generate_single_image(
            prompt, file_path, slide_seed, gemini_state
        )

        if provider_used:
            provider_counts[provider_used] += 1
            # 2. Overlay teks di atas gambar
            print(f"   ✍️  Menempelkan teks pada slide {slide_num}...")
            try:
                _overlay_text_on_image(file_path, text, slide_num, num_slides)
                successful_paths.append(file_path)
                print(
                    f"      ✅ Slide {slide_num} selesai! (provider: {provider_used})"
                )
            except Exception as e:
                print(f"      ❌ Gagal overlay teks: {e}")
        else:
            print(
                f"   ⚠️ Slide {slide_num} dilewati -- Gemini & Pollinations dua-duanya gagal."
            )

    print(f"\n📊 Hasil: {len(successful_paths)}/{num_slides} gambar berhasil dibuat.")
    print(
        f"   Rincian provider: Gemini={provider_counts['gemini']}, "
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
