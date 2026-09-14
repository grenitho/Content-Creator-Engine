# src/image_gen.py
import os
import time
import requests
import urllib.parse
from typing import List

# ==========================================
# KONFIGURASI
# ==========================================
POLLINATIONS_BASE_URL = "https://image.pollinations.ai/prompt/"
IMAGE_WIDTH = 1080
IMAGE_HEIGHT = 1080
TEMP_DIR = "temp_images"
MAX_RETRIES = 3  # Jumlah percobaan ulang jika gagal download
RETRY_DELAY = 5  # Jeda antar percobaan (detik)
REQUEST_TIMEOUT = 120  # Timeout per request (detik) - image gen bisa lambat


# ==========================================
# HELPER FUNCTIONS
# ==========================================


def _ensure_temp_dir() -> str:
    """
    Memastikan folder sementara untuk menyimpan gambar sudah ada.
    Jika belum, buat folder baru.
    """
    if not os.path.exists(TEMP_DIR):
        os.makedirs(TEMP_DIR)
    return TEMP_DIR


def _build_pollinations_url(prompt: str) -> str:
    """
    Membentuk URL lengkap untuk Pollinations.ai API.
    Prompt di-encode agar karakter khusus (spasi, koma, dll) tidak merusak URL.
    Parameter nologo=true memastikan tidak ada watermark Pollinations di gambar.
    """
    encoded_prompt = urllib.parse.quote(prompt, safe="")
    url = (
        f"{POLLINATIONS_BASE_URL}{encoded_prompt}"
        f"?width={IMAGE_WIDTH}"
        f"&height={IMAGE_HEIGHT}"
        f"&nologo=true"
        f"&seed={int(time.time())}"  # Seed unik agar gambar tidak sama persis setiap kali
    )
    return url


def _download_single_image(prompt: str, file_path: str) -> bool:
    """
    Mengunduh satu gambar dari Pollinations.ai dengan mekanisme retry.
    Mengembalikan True jika berhasil, False jika gagal setelah semua percobaan.
    """
    url = _build_pollinations_url(prompt)

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            print(f"   🎨 Mengunduh gambar (percobaan {attempt}/{MAX_RETRIES})...")
            print(f"      Prompt: {prompt[:80]}...")

            response = requests.get(url, timeout=REQUEST_TIMEOUT, stream=True)

            # Cek apakah response adalah gambar yang valid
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

        # Jeda sebelum mencoba ulang (kecuali percobaan terakhir)
        if attempt < MAX_RETRIES:
            time.sleep(RETRY_DELAY)

    print(f"      ❌ Gagal mengunduh setelah {MAX_RETRIES} percobaan.")
    return False


# ==========================================
# FUNGSI UTAMA (Dipanggil oleh Daily Executor)
# ==========================================


def generate_images(
    image_prompts: List[str], brand_name: str, plan_id: str
) -> List[str]:
    """
    Menghasilkan kumpulan gambar dari list prompt menggunakan Pollinations.ai.

    Parameter:
    - image_prompts: List string prompt bahasa Inggris (biasanya 3-4 prompt dari Gemini).
    - brand_name: Nama brand (untuk penamaan file agar tidak bentrok antar brand).
    - plan_id: ID rencana konten (untuk penamaan file agar unik).

    Returns:
    - List path file gambar lokal yang berhasil diunduh.
      Contoh: ['temp_images/bapakgaptek_abc123_1.jpg', ...]
    """
    _ensure_temp_dir()
    successful_paths = []

    print(
        f"\n🖼️  Mulai generate {len(image_prompts)} gambar untuk brand '{brand_name}'..."
    )

    for i, prompt in enumerate(image_prompts, start=1):
        # Nama file unik: brand_planID_nomor.jpg
        file_name = f"{brand_name}_{plan_id}_{i}.jpg"
        file_path = os.path.join(TEMP_DIR, file_name)

        success = _download_single_image(prompt, file_path)

        if success:
            successful_paths.append(file_path)
        else:
            print(f"   ⚠️ Gambar ke-{i} dilewati karena gagal diunduh.")

    print(
        f"\n📊 Hasil: {len(successful_paths)}/{len(image_prompts)} gambar berhasil diunduh.\n"
    )

    if not successful_paths:
        raise Exception(
            "❌ Semua gambar gagal diunduh. Tidak ada yang bisa dikirim ke Telegram."
        )

    return successful_paths


# ==========================================
# FUNGSI CLEANUP (Dipanggil setelah kirim ke Telegram)
# ==========================================


def cleanup_images(image_paths: List[str]) -> None:
    """
    Menghapus file gambar sementara setelah berhasil dikirim ke Telegram.
    Meskipun container GitHub Actions akan dihancurkan otomatis,
    ini adalah good practice untuk menjaga kebersihan sistem.
    """
    for path in image_paths:
        try:
            if os.path.exists(path):
                os.remove(path)
                print(f"   🗑️  File dihapus: {path}")
        except OSError as e:
            print(f"   ⚠️ Gagal menghapus {path}: {e}")

    # Hapus folder temp jika sudah kosong
    try:
        if os.path.exists(TEMP_DIR) and not os.listdir(TEMP_DIR):
            os.rmdir(TEMP_DIR)
            print(f"   🗑️  Folder temp dihapus.")
    except OSError:
        pass
