# src/image_gen.py
import os
import re
import time
import base64
import random
import requests
import urllib.parse
from typing import Any, Dict, List, Optional
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter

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
# MODEL DEFAULT: FLUX.2 [klein] 4B (@cf/black-forest-labs/flux-2-klein-4b).
#   - Mendukung width/height (256-1920) -> rasio 3:4 / 9:16 dihasilkan ASLI, tanpa crop sisi.
#   - Memakai multipart form (bukan JSON). Lihat _generate_image_cloudflare_account.
#   - Untuk kembali ke Schnell (hanya menerima prompt, hasil selalu persegi ~1024x1024, lalu
#     di-crop ke rasio final oleh _finalize_background), set:
#       CLOUDFLARE_IMAGE_MODEL=@cf/black-forest-labs/flux-1-schnell
#
# Model dipakai bersama oleh semua akun (via CLOUDFLARE_IMAGE_MODEL). Override per-akun juga
# didukung lewat CLOUDFLARE_IMAGE_MODEL_1/2/3 (opsional, lihat _load_cloudflare_accounts).
#
# Kompatibilitas mundur: kalau tidak ada CLOUDFLARE_ACCOUNT_ID_1 di .env, tapi ada
# CLOUDFLARE_ACCOUNT_ID (tanpa angka) dari setup lama, itu otomatis dipakai sebagai
# akun tunggal (akun-1) -- tidak perlu migrasi paksa.
# "or" (bukan default get): GitHub Actions mengirim secret yang tidak ada sebagai string KOSONG,
# dan os.environ.get(nama, default) mengembalikan "" (bukan default) kalau variabelnya ada tapi kosong.
CLOUDFLARE_IMAGE_MODEL = (
    os.environ.get("CLOUDFLARE_IMAGE_MODEL") or "@cf/black-forest-labs/flux-2-klein-4b"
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
            model = (
                os.environ.get(f"CLOUDFLARE_IMAGE_MODEL_{i}") or CLOUDFLARE_IMAGE_MODEL
            )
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
# Pollinations memindahkan API-nya ke gateway baru (gen.pollinations.ai/image/ + API key dari
# enter.pollinations.ai). Endpoint lama di bawah ini masih jadi default; kalau mulai gagal,
# cukup set env POLLINATIONS_BASE_URL=https://gen.pollinations.ai/image/ dan POLLINATIONS_API_KEY
# (key dikirim sebagai header Bearer oleh _download_single_image) -- tanpa ubah kode.
POLLINATIONS_BASE_URL = (
    os.environ.get("POLLINATIONS_BASE_URL") or "https://image.pollinations.ai/prompt/"
)
# Jeda minimal antar permintaan Pollinations (detik). Nilai dari env disimpan di
# _ENV_MIN_INTERVAL; nilai AKTIF (POLLINATIONS_MIN_INTERVAL_SEC) dihitung ulang tiap
# generate_images() dari env + profil engine, supaya jeda satu brand tidak "bocor" ke brand
# lain yang diproses di proses yang sama.
# Tanpa API key, akses anonim dibatasi ketat (kisaran 1 permintaan/15 dtk).
_ENV_MIN_INTERVAL = float(os.environ.get("POLLINATIONS_MIN_INTERVAL_SEC") or "0")
POLLINATIONS_MIN_INTERVAL_SEC = _ENV_MIN_INTERVAL
_last_pollinations_ts = 0.0
# State Cloudflare akhir dari generate_images() (akun yang sudah gagal/limit). Dipakai ulang oleh
# generate_thread_image() supaya tidak membuang request ke akun yang sudah jelas habis kuotanya.
_last_primary_state: Optional[dict] = None
IMAGE_WIDTH = 1080
IMAGE_HEIGHT = 1080

# Ukuran yang benar-benar diminta ke provider (Cloudflare Klein & Pollinations) untuk carousel
# yang sedang berjalan. Diset ulang di generate_images() sesuai profil engine.
_current_gen_size = (IMAGE_WIDTH, IMAGE_HEIGHT)

# Pollinations anonim menempelkan watermark kecil di pojok kanan bawah (+ sering membatasi
# resolusi). Kita potong strip bawah setinggi rasio ini, lalu skala ulang ke ukuran final.
# HANYA dipakai untuk gambar dari Pollinations (Cloudflare tidak ada watermark).
WATERMARK_CROP_RATIO = 0.07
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
# Hanya dipakai teks kecil non-judul (hint "geser") pada cover slide. Slide biasa
# tetap 100% FONT_BOLD_PATH seperti sebelumnya.
FONT_REGULAR_PATH = "assets/fonts/Poppins-Regular.ttf"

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


# ------------------------------------------------------------------
# PROFIL PER ENGINE (dipilih lewat kolom brands.engine, dikirim run_executor.py).
# 'tech_bapak' = akun tips teknologi. 'urban_stories' = akun cerita misteri.
# Keduanya sekarang memakai alur yang sama: Cloudflare (Klein 4B) dulu, Pollinations fallback,
# kanvas 3:4 (1080x1440).
#   - size              : kanvas final "LEBARxTINGGI". Ganti lewat env (BAPAK_IMAGE_SIZE /
#                         URBAN_IMAGE_SIZE), mis. "1080x1920" untuk 9:16 atau "1080x1080".
#   - film_grain        : tambah grain halus setelah upscale (cocok untuk gaya film urban).
#   - allow_cloudflare  : False = paksa Pollinations saja untuk engine ini (saklar darurat).
#   - cta_variants      : kalimat kecil di bawah penutup slide terakhir.
#   - fallback_prompts  : adegan netral dipakai HANYA untuk slide yang prompt aslinya ditolak
#                         moderasi (lebih baik carousel tetap utuh daripada dibatalkan).
#                         Ekor gaya = URBAN_STYLE_ANCHOR di llm_urban.py -- jaga tetap sinkron.
#   - autoshrink        : kecilkan font bila teks panjang (slide urban bisa sampai 35 kata).
#   - pollinations_min_interval : jeda minimal antar request Pollinations (hanya terpakai saat
#                         fallback ke Pollinations anonim).
# ------------------------------------------------------------------
_URBAN_STYLE_TAIL = (
    ", analog 35mm film photograph, found footage horror aesthetic, heavy film grain, "
    "desaturated muted color palette, low-key lighting, deep shadows, thick fog, slight vignette, "
    "shot from a distance, no text, no watermarks, "
    "generous empty dark space in the lower third of the frame for text overlay"
)
ENGINE_PROFILES: dict = {
    "tech_bapak": {
        "size": os.environ.get("BAPAK_IMAGE_SIZE") or "1080x1440",  # 3:4
        "film_grain": False,
        "allow_cloudflare": True,
        # foto nyata DINONAKTIFKAN: relevansi per-slide belum memuaskan untuk narasi
        # personal. Modul src/image_src.py tetap ada (tidur) untuk eksperimen kelak.
        "photo_first": False,
        # stiker maskot DIMATIKAN: generator realistic sudah memunculkan figur bapak
        # secara natural di beberapa slide, sehingga stiker menjadi redundant.
        # Fungsi add_mascot() & aset assets/maskot/ tetap ada; hidupkan lagi dengan
        # mengubah nilai ini ke True.
        "mascot": False,
        "cta_variants": CTA_VARIANTS,
        "fallback_prompts": [],
        "autoshrink": False,
        # --- COVER SLIDE (slide 1): judul besar gaya majalah di band bawah ---
        "cover": {
            "style": "band",             # teks raksasa di band gradient bawah
            "font_ratio": 0.085,         # x ref (sisi pendek kanvas)
            "band_height_ratio": 0.46,   # tinggi band = 46% tinggi kanvas
            "max_width_ratio": 0.88,     # lebar maks blok judul
            "bottom_margin_ratio": 0.12, # jarak dasar kanvas -> judul (naikkan judul)
            "hint": True,                # teks kecil "geser untuk membaca"
        },
    },
    "urban_stories": {
        "size": os.environ.get("URBAN_IMAGE_SIZE") or "1080x1440",  # 3:4
        "film_grain": True,
        # Sekarang memakai Cloudflare dulu, Pollinations sebagai fallback.
        # Saklar darurat: ubah jadi False untuk memaksa Pollinations saja.
        "allow_cloudflare": True,
        # Hanya terpakai saat fallback ke Pollinations anonim.
        "pollinations_min_interval": 15,
        "cta_variants": [
            "Kisah lengkapnya ada di caption.",
            "Detail lainnya kami tulis di caption.",
            "Baca selengkapnya di caption.",
        ],
        "fallback_prompts": [
            "a long empty corridor of an abandoned building at night, a single dim light far away"
            + _URBAN_STYLE_TAIL,
            "a narrow forest path disappearing into thick fog under a pale moon, seen from behind"
            + _URBAN_STYLE_TAIL,
            "an old wooden house alone in a misty field at dusk, one window faintly lit"
            + _URBAN_STYLE_TAIL,
            "a deserted road at night with distant streetlight glowing through heavy fog"
            + _URBAN_STYLE_TAIL,
        ],
        "autoshrink": True,
        # --- COVER SLIDE (slide 1): judul besar gaya poster di tengah frame ---
        "cover": {
            "style": "poster",           # judul di tengah + penggelapan seluruh frame
            "font_ratio": 0.115,         # x ref -> sangat besar (efek poster)
            "dim_opacity": 120,          # 0=terang .. 255=gelap total (alpha_composite)
            "vignette": True,            # tepi lebih gelap daripada tengah
            "max_width_ratio": 0.84,
            "hint": True,
        },
    },
}


def _get_profile(engine: Optional[str]) -> dict:
    return ENGINE_PROFILES.get(engine or "tech_bapak", ENGINE_PROFILES["tech_bapak"])


# ==========================================
# HELPER FUNCTIONS
# ==========================================


def _ensure_temp_dir() -> str:
    """Memastikan folder sementara untuk menyimpan gambar sudah ada."""
    if not os.path.exists(TEMP_DIR):
        os.makedirs(TEMP_DIR)
    return TEMP_DIR


def _parse_size(size_str: str, default=(1080, 1080)):
    """'1080x1920' -> (1080, 1920). Format salah -> default."""
    try:
        w, h = size_str.lower().replace(" ", "").split("x")
        w, h = int(w), int(h)
        if w > 0 and h > 0:
            return w, h
    except (ValueError, AttributeError):
        pass
    return default


def _gen_size_for(final_w: int, final_h: int):
    """
    Ukuran request ke provider: rasio sama dengan kanvas final, sisi pendek 720
    (kelipatan 16, aman untuk Flux). Contoh: 1080x1440 -> 720x960, 1080x1920 -> 720x1280.
    """
    short = 720
    if final_w <= final_h:
        w = short
        h = int(round(final_h * short / final_w / 16) * 16)
    else:
        h = short
        w = int(round(final_w * short / final_h / 16) * 16)
    return w, h


def _finalize_background(
    file_path: str,
    out_w: int,
    out_h: int,
    crop_watermark: bool,
    film_grain: bool = False,
) -> None:
    """
    Setelah gambar diunduh: (1) buang strip bawah yang berisi watermark Pollinations
    (hanya bila crop_watermark=True), (2) skala "cover" + crop tengah ke rasio final,
    (3) tajamkan sedikit bila di-upscale, (4) beri grain halus hanya bila film_grain=True.
    Provider kadang mengirim gambar lebih kecil/berbeda rasio dari yang diminta, jadi semua
    ukuran dihitung dari gambar yang BENAR-BENAR diterima, bukan dari yang diminta.
    """
    img = Image.open(file_path).convert("RGB")
    w, h = img.size
    if crop_watermark:
        img = img.crop((0, 0, w, int(h * (1 - WATERMARK_CROP_RATIO))))
        w, h = img.size
    scale = max(out_w / w, out_h / h)
    new_w, new_h = int(round(w * scale)), int(round(h * scale))
    img = img.resize((new_w, new_h), Image.LANCZOS)
    left, top = (new_w - out_w) // 2, (new_h - out_h) // 2
    img = img.crop((left, top, left + out_w, top + out_h))
    if scale > 1.2:
        img = img.filter(ImageFilter.UnsharpMask(radius=1.4, percent=70, threshold=2))
    if film_grain:
        grain = Image.effect_noise((out_w, out_h), 24).convert("RGB")
        img = Image.blend(img, grain, 0.045)
    img.save(file_path, quality=95, optimize=True)


def _is_multipart_model(model: str) -> bool:
    """Model FLUX.2 di Workers AI menerima multipart form; FLUX.1 schnell menerima JSON."""
    return "flux-2" in (model or "")


def _cf_request_size():
    """Ukuran request ke Cloudflare: dibulatkan ke kelipatan 16, dibatasi 256-1920 (batas Klein)."""

    def snap(v: int) -> int:
        return max(256, min(1920, int(round(v / 16)) * 16))

    return snap(_current_gen_size[0]), snap(_current_gen_size[1])


def _generate_image_cloudflare_account(
    account: dict, prompt: str, file_path: str, reject_flag: Optional[dict] = None
) -> bool:
    """
    Generate gambar lewat SATU akun Cloudflare tertentu. Return True kalau berhasil
    (file sudah ditulis ke file_path), False kalau gagal apapun alasannya (rate
    limit, auth salah, error lain) -- caller (_generate_image_cloudflare_multi)
    yang akan lanjut coba akun berikutnya kalau ini False.

    Tidak ada retry/wait di sini: begitu satu akun kena 429/limit, langsung pindah ke
    akun lain jauh lebih cepat daripada menunggu Retry-After.

    Format request tergantung model:
    - FLUX.2 (mis. klein-4b): multipart form dengan field prompt, width, height.
    - FLUX.1 schnell: JSON {"prompt": ...} (ukuran diabaikan server, hasil persegi).

    Cloudflare Workers AI bisa membalas gambar dalam 2 bentuk tergantung model:
    1. Bytes gambar MENTAH langsung di body response.
    2. JSON {"result": {"image": "<base64>"}, "success": true}.
    Kita tangani DUA-DUANYA supaya kode tetap jalan walau ganti model.
    """
    endpoint = _cloudflare_endpoint(account)
    auth_header = {"Authorization": f"Bearer {account['token']}"}

    try:
        if _is_multipart_model(account["model"]):
            w, h = _cf_request_size()
            # Tuple (None, nilai) membuat requests mengirim field form biasa (multipart).
            # JANGAN set Content-Type manual: boundary diisi otomatis oleh requests.
            fields = {
                "prompt": (None, prompt),
                "width": (None, str(w)),
                "height": (None, str(h)),
            }
            response = requests.post(
                endpoint,
                headers=auth_header,
                files=fields,
                timeout=CLOUDFLARE_REQUEST_TIMEOUT,
            )
        else:
            response = requests.post(
                endpoint,
                headers={**auth_header, "Content-Type": "application/json"},
                json={"prompt": prompt},
                timeout=CLOUDFLARE_REQUEST_TIMEOUT,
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
        if response.status_code == 400:
            body_low = (response.text or "").lower()
            if any(
                k in body_low
                for k in (
                    "nsfw",
                    "flagged",
                    "3030",
                    "safety",
                    "inappropriate",
                    "moderation",
                )
            ):
                # Prompt-nya yang ditolak, BUKAN akunnya: jangan tandai akun tidak tersedia.
                print(
                    f"      🛡️ {account['label']} menolak PROMPT ini (moderasi konten); "
                    f"akun tetap dianggap sehat."
                )
                if reject_flag is not None:
                    reject_flag["rejected"] = True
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
    state.pop("rejected", None)  # reset penanda "prompt ditolak" untuk panggilan ini

    order = [(state["next_start"] + k) % n for k in range(n)]
    for idx in order:
        if idx in state["unavailable"]:
            continue
        account = accounts[idx]
        print(f"   🎨 Mencoba generate lewat Cloudflare ({account['label']})...")
        if _generate_image_cloudflare_account(
            account, prompt, file_path, reject_flag=state
        ):
            # Slide berikutnya mulai dari akun SETELAH ini -- ini bagian "gilir"-nya,
            # supaya beban merata di antara akun-akun yang masih hidup.
            state["next_start"] = (idx + 1) % n
            return True
        if state.get("rejected"):
            # Prompt ditolak moderasi: akun lain pasti menolak juga; berhenti, jangan matikan akun.
            return False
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
        f"?width={_current_gen_size[0]}"
        f"&height={_current_gen_size[1]}"
        f"&model={IMAGE_MODEL}"
        f"&nologo=true"
        f"&seed={seed}"
    )
    return url


def _pollinations_throttle() -> None:
    """Patuhi jeda minimal antar permintaan Pollinations (POLLINATIONS_MIN_INTERVAL_SEC)."""
    global _last_pollinations_ts
    if POLLINATIONS_MIN_INTERVAL_SEC > 0:
        wait = POLLINATIONS_MIN_INTERVAL_SEC - (time.time() - _last_pollinations_ts)
        if wait > 0:
            time.sleep(wait)
    _last_pollinations_ts = time.time()


def _download_single_image(prompt: str, file_path: str, seed: int) -> bool:
    """Mengunduh satu gambar dari Pollinations.ai dengan mekanisme retry."""
    url = _build_pollinations_url(prompt, seed)
    headers = (
        {"Authorization": f"Bearer {POLLINATIONS_API_KEY}"}
        if POLLINATIONS_API_KEY
        else {}
    )

    for attempt in range(1, MAX_RETRIES + 1):
        retry_wait = RETRY_DELAY
        try:
            _pollinations_throttle()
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
                if response.status_code in (402, 429):
                    # 429 = rate limit. 402 dari Pollinations anonim terlihat intermiten
                    # (gagal lalu sukses beberapa detik kemudian) -> perlakukan sama:
                    # tunggu lebih lama (hormati Retry-After bila ada).
                    try:
                        hdr = int(response.headers.get("Retry-After", 0))
                    except (TypeError, ValueError):
                        hdr = 0
                    retry_wait = min(max(RETRY_DELAY * 3 * attempt, hdr), 60)
                    print(
                        f"      ⏳ Pollinations menolak sementara ({response.status_code}), menunggu {retry_wait}s..."
                    )

        except requests.exceptions.Timeout:
            print(f"      ⚠️ Timeout! Mencoba ulang...")
        except requests.exceptions.RequestException as e:
            print(f"      ⚠️ Error koneksi: {e}")

        if attempt < MAX_RETRIES:
            time.sleep(retry_wait)

    print(f"      ❌ Gagal mengunduh setelah {MAX_RETRIES} percobaan.")
    return False


def _generate_single_image(
    prompt: str,
    file_path: str,
    seed: int,
    primary_state: dict,
    fallback_prompt: Optional[str] = None,
) -> Optional[str]:
    """
    Generate SATU gambar dengan strategi: coba Cloudflare dulu, gilir (round-robin)
    di antara CLOUDFLARE_ACCOUNTS yang masih hidup, baru fallback ke Pollinations
    kalau SEMUA akun Cloudflare sudah gagal/limit (atau Cloudflare dimatikan untuk engine ini).

    Kalau Cloudflare menolak PROMPT-nya (moderasi konten), itu bukan masalah akun:
    Cloudflare tidak dimatikan untuk slide lain. Slide itu mencoba prompt cadangan
    (kalau ada), lalu Pollinations, supaya carousel tetap utuh.

    'primary_state' (dibagi antar slide dalam satu carousel): "available", "unavailable"
    (indeks akun yang gagal), "next_start" (round-robin).

    Return "cloudflare" / "pollinations" (provider yang berhasil), atau None kalau
    semua provider gagal.
    """
    if primary_state["available"]:
        if _generate_image_cloudflare_multi(prompt, file_path, primary_state):
            return "cloudflare"
        if primary_state.pop("rejected", False):
            print(
                "   🛡️  Prompt slide ini ditolak moderasi Cloudflare (akun tetap aktif)."
            )
            if fallback_prompt:
                print("   ♻️  Mencoba prompt cadangan yang netral...")
                if _generate_image_cloudflare_multi(
                    fallback_prompt, file_path, primary_state
                ):
                    return "cloudflare"
                primary_state.pop("rejected", None)
        else:
            print(
                "   ↪️  Semua akun Cloudflare gagal/limit, beralih ke Pollinations (fallback) untuk carousel ini..."
            )
            primary_state["available"] = False
    else:
        print(
            "   ↪️  Cloudflare tidak dipakai untuk carousel ini, langsung ke Pollinations..."
        )

    if _download_single_image(prompt, file_path, seed):
        return "pollinations"
    if fallback_prompt:
        print("   ♻️  Pollinations: mencoba prompt cadangan yang netral...")
        if _download_single_image(fallback_prompt, file_path, seed + 1000):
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

    Catatan: band ini TIDAK menutupi watermark Pollinations (watermark dibuang lewat crop
    di _finalize_background).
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


def _render_cover_slide(
    img: Image.Image,
    text: str,
    cfg: Dict[str, Any],
    brand_name: str,
) -> Image.Image:
    """
    Render khusus SLIDE 1 (cover / judul besar).

    Dipisahkan menjadi fungsi sendiri supaya jalur overlay untuk slide 2 dst TIDAK
    berubah satu baris pun -- prinsip blast-radius minimum untuk kode yang sudah stabil.

    Gaya dipilih lewat ENGINE_PROFILES[engine]["cover"]["style"]:

    - "poster" (urban_stories): judul raksasa di TENGAH frame. Penggelapan dilakukan
      dengan layer overlay terpisah + Image.alpha_composite, pola yang sama dengan
      _draw_bottom_gradient_band di bawah. JANGAN pakai ImageDraw.rectangle dengan
      fill ber-alpha: nilainya menimpa piksel (bukan blending), dan channel alpha
      dibuang saat convert("RGB") di akhir -> hasilnya kotak hitam PEKAT.
    - "band" (tech_bapak): judul raksasa di band bawah, memakai
      _draw_bottom_gradient_band yang sudah ada supaya satu keluarga dengan slide lain.

    cfg dibaca dari ENGINE_PROFILES; semua angka bisa diubah per-engine tanpa
    menyentuh logika render ini.
    """
    width, height = img.size
    ref = min(width, height)
    style = cfg.get("style", "band")
    max_w = int(width * float(cfg.get("max_width_ratio", 0.86)))

    if style == "poster":
        opacity = int(cfg.get("dim_opacity", 120))
        if cfg.get("vignette", True):
            grad = Image.new("L", (1, height))
            for y in range(height):
                t = abs(y - height / 2) / (height / 2)
                grad.putpixel(
                    (0, y), int(opacity + (255 - opacity) * (t**1.4) * 0.75)
                )
            alpha = grad.resize((width, height))
        else:
            alpha = Image.new("L", img.size, opacity)
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 255))
        overlay.putalpha(alpha)
        img = Image.alpha_composite(img.convert("RGBA"), overlay)
    else:
        img = _draw_bottom_gradient_band(
            img,
            band_height=int(height * float(cfg.get("band_height_ratio", 0.46))),
            max_opacity=int(cfg.get("band_max_opacity", 245)),
        )

    # Judul dipaksa kapital: ini headline, bukan narasi.
    font_size = int(ref * float(cfg.get("font_ratio", 0.09)))
    font = ImageFont.truetype(FONT_BOLD_PATH, font_size)
    lines = _wrap_text(text.upper(), font, max_w)

    # Pengaman: judul jangan menutupi lebih dari ~55% tinggi kanvas.
    guard = 0
    while (
        len(lines) * font_size * 1.12 > height * 0.55
        and font_size > int(ref * 0.05)
        and guard < 12
    ):
        font_size = int(font_size * 0.92)
        font = ImageFont.truetype(FONT_BOLD_PATH, font_size)
        lines = _wrap_text(text.upper(), font, max_w)
        guard += 1

    draw = ImageDraw.Draw(img)
    line_h = int(font_size * 1.12)
    stroke = max(3, int(font_size * 0.045))
    total = len(lines) * line_h

    if style == "poster":
        y0 = (height - total) // 2 + int(height * 0.02)
    else:
        is_tall = height / width > 1.6
        # bottom_margin_ratio bisa diatur per-engine: semakin besar, judul semakin
        # NAIK dari dasar kanvas. Tech Bapak memakai nilai lebih besar supaya judul
        # tidak terasa menempel di tepi bawah.
        bottom_margin = int(
            height * float(cfg.get("bottom_margin_ratio", 0.17 if is_tall else 0.07))
        )
        y0 = height - bottom_margin - total

    for i, ln in enumerate(lines):
        bb = draw.textbbox((0, 0), ln, font=font)
        x = (width - (bb[2] - bb[0])) // 2
        draw.text(
            (x, y0 + i * line_h),
            ln,
            font=font,
            fill=TEXT_COLOR,
            stroke_width=stroke,
            stroke_fill=STROKE_COLOR,
        )

    # Hint kecil di dasar cover, mendorong orang menggeser (opsional cfg["hint"]).
    if cfg.get("hint"):
        hfont = ImageFont.truetype(FONT_REGULAR_PATH, int(ref * 0.026))
        htext = "geser untuk membaca  ›"
        hb = draw.textbbox((0, 0), htext, font=hfont)
        draw.text(
            ((width - (hb[2] - hb[0])) // 2, height - int(ref * 0.075)),
            htext,
            font=hfont,
            fill=(255, 255, 255, 210),
        )
    return img


LAST_PHOTO_META: List[Dict[str, Any]] = []
MASKOT_DIR = os.path.join("assets", "maskot")
MASKOT_POSES = ("pose_hp", "pose_read", "pose_think", "pose_point", "pose_coffee", "pose_thumbs")


def add_mascot(img: Image.Image, pose: str = "pose_hp", height_ratio: float = 0.15,
               position: str = "top-left"):
    """
    Menempelkan stiker maskot di SUDUT ATAS KIRI (area yang hampir selalu kosong:
    nomor halaman di kanan atas, teks di tengah/bawah) sehingga tidak pernah
    menutupi naskah. Bila aset tidak ada, gambar dikembalikan apa adanya.
    """
    path = os.path.join(MASKOT_DIR, pose + ".png")
    if not os.path.exists(path):
        return img
    try:
        m = Image.open(path).convert("RGBA")
    except Exception:
        return img
    h = int(img.size[1] * height_ratio)
    w = int(m.width * h / m.height)
    m = m.resize((w, h), Image.LANCZOS)
    margin = int(img.size[0] * 0.03)
    if position == "center":
        x, y = (img.size[0] - w) // 2, (img.size[1] - h) // 2
    elif position == "bottom-left":
        x, y = margin, img.size[1] - h - margin
    elif position == "bottom-right":
        x, y = img.size[0] - w - margin, img.size[1] - h - margin
    else:
        x, y = margin, margin
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    sh.putalpha(m.getchannel("A").point(lambda a: int(a * 0.4)))
    shadow.paste(sh, (x + 4, y + 6), sh)
    img = Image.alpha_composite(img.convert("RGBA"), shadow)
    img.paste(m, (x, y), m)
    return img


def _role_of(i: int, n: int, has_cover: bool) -> str:
    """Peran slide ke-i (0-based): cover/hook/awal/reveal/bagian/penutup."""
    if has_cover and i == 0:
        return "cover"
    j = i - 1 if has_cover else i
    m = n - (1 if has_cover else 0)
    if j == 0:
        return "hook"
    if j == 1:
        return "awal"
    if j == 2:
        return "reveal"
    if j == m - 1:
        return "penutup"
    return "bagian"


def _ambient_background(path: str, blur: int = 16, dim: int = 110) -> None:
    """Ubah foto jadi latar ambien: blur + gelapkan, supaya teks & maskot tampil."""
    im = Image.open(path).convert("RGBA")
    im = im.filter(ImageFilter.GaussianBlur(blur))
    overlay = Image.new("RGBA", im.size, (0, 0, 0, 255))
    overlay.putalpha(Image.new("L", im.size, dim))
    Image.alpha_composite(im, overlay).convert("RGB").save(path, quality=95)


def _pick_mascot_pose(plan_id: str, slide_number: int) -> str:
    """Rotasi pose per hari+slide supaya maskot tidak membosankan."""
    seed = (sum(ord(ch) for ch in (plan_id or "")) + slide_number) % len(MASKOT_POSES)
    return MASKOT_POSES[seed]


def _prepare_photo_background(query: str, file_path: str, size) -> Optional[Dict[str, Any]]:
    """
    Coba ambil foto NYATA yang relevan untuk slide. Kembali metadata lisensi bila
    berhasil (file_path sudah berisi foto ter-crop ke `size`), selain itu None dan
    pemanggil jatuh ke generator gambar.
    """
    try:
        from . import image_src
    except ImportError:
        import image_src
    res = image_src.fetch_for_slide(query or "")
    if not res:
        return None
    tmp = file_path + ".src.jpg"
    if not image_src.download(res["url"], tmp):
        return None
    try:
        im = Image.open(tmp).convert("RGB")
        w, h = size
        r = max(w / im.width, h / im.height)
        im = im.resize((int(im.width * r), int(im.height * r)), Image.LANCZOS)
        x, y = (im.width - w) // 2, (im.height - h) // 2
        im.crop((x, y, x + w, y + h)).save(file_path, quality=95)
        return res
    except Exception:
        return None
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _overlay_text_on_image(
    image_path: str,
    text: str,
    slide_number: int,
    total_slides: int,
    cta_text: Optional[str] = None,
    autoshrink: bool = False,
    is_cover: bool = False,
    engine: Optional[str] = None,
    brand_name: Optional[str] = None,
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
    # ref = sisi pendek: ukuran font/stroke diturunkan dari sini, bukan dari tinggi, supaya
    # kanvas vertikal tidak membuat teks raksasa. Persegi: ref == height (sama persis).
    ref = min(width, height)

    # === JALUR COVER (SLIDE 1) -- kembali lebih awal, slide 2+ tidak tersentuh ===
    if is_cover:
        cover_cfg = _get_profile(engine).get("cover", {})
        img = _render_cover_slide(img, text, cover_cfg, brand_name or "")
        img.convert("RGB").save(image_path, quality=95, optimize=True)
        return image_path
    # ============================================================================

    is_tall = (
        height / width > 1.6
    )  # 9:16 -> sisi bawah/atas ditutup UI Reels/TikTok (3:4 tidak)

    is_hook = slide_number == 1
    font_ratio = 0.065 if is_hook else 0.048
    max_text_width = int(width * 0.86)

    # autoshrink (hanya engine yang meminta, mis. urban_stories dengan teks sampai ~35 kata):
    # kecilkan font bertahap supaya blok teks tidak menutupi lebih dari ~50% gambar.
    # Engine lain (autoshrink=False) berperilaku PERSIS seperti sebelumnya.
    while True:
        font_size = int(ref * font_ratio)
        font = ImageFont.truetype(FONT_BOLD_PATH, font_size)
        lines = _wrap_text(text, font, max_text_width)
        line_height = int(font_size * 1.25)
        total_text_height = len(lines) * line_height
        if (
            not autoshrink
            or total_text_height <= int(height * 0.50)
            or font_ratio <= 0.036
        ):
            break
        font_ratio = max(0.036, font_ratio - 0.004)

    # CTA (kalau ada) pakai font jauh lebih kecil dari teks utama supaya jelas
    # statusnya "keterangan tambahan", bukan bagian dari kalimat penutup itu sendiri.
    cta_font = None
    cta_lines: List[str] = []
    cta_line_height = 0
    cta_top_gap = 0
    if cta_text:
        cta_font_size = max(int(font_size * 0.42), int(ref * 0.022))
        cta_font = ImageFont.truetype(FONT_BOLD_PATH, cta_font_size)
        cta_lines = _wrap_text(cta_text, cta_font, max_text_width)
        cta_line_height = int(cta_font_size * 1.25)
        cta_top_gap = int(cta_font_size * 0.9)
        total_text_height += cta_top_gap + len(cta_lines) * cta_line_height

    # 9:16: sisakan zona aman bawah (~17%) karena caption/tombol Reels & TikTok menutupinya.
    bottom_margin = int(height * (0.17 if is_tall else 0.07))
    top_margin = int(height * 0.05)

    # Tinggi band dihitung dari kebutuhan teks yang sebenarnya, bukan rasio tetap --
    # supaya teks pendek tidak dapat band yang kebesaran, dan teks panjang tidak
    # terpotong band yang kekecilan.
    band_height = min(
        int(height * 0.75),
        max(
            int(height * (0.30 if is_tall else 0.40)),
            total_text_height + bottom_margin + top_margin,
        ),
    )

    img = _draw_bottom_gradient_band(img, band_height)

    # === BLOK PENOMORAN SLIDE - POJOK KANAN ATAS GAMBAR ===
    draw_temp = ImageDraw.Draw(img)
    slide_number_text = f"{slide_number}/{total_slides}"

    # Font nomor: 3% dari sisi pendek gambar
    number_font_size = int(ref * 0.03)
    number_font = ImageFont.truetype(FONT_BOLD_PATH, number_font_size)

    # Hitung dimensi teks nomor
    number_bbox = draw_temp.textbbox((0, 0), slide_number_text, font=number_font)
    number_width = number_bbox[2] - number_bbox[0]
    number_height = number_bbox[3] - number_bbox[1]

    # Posisi: Pojok Kanan Atas GAMBAR (bukan band)
    # Padding kanan: 4% dari lebar gambar
    # Padding atas: 3% dari tinggi gambar (7% untuk 9:16 karena UI Reels/TikTok)
    padding_right = int(width * 0.04)
    padding_top = int(height * (0.07 if is_tall else 0.03))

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
    image_prompts: List[str],
    slide_texts: List[str],
    brand_name: str,
    plan_id: str,
    image_provider: str = "auto",
    engine: str = "tech_bapak",
    has_cover: bool = False,
    photo_queries: Optional[List[str]] = None,
) -> List[str]:
    """
    Menghasilkan kumpulan gambar dengan teks overlay dari list prompt dan slide_texts.

    Parameter:
    - image_prompts: List string prompt bahasa Inggris untuk latar belakang.
    - slide_texts: List string teks yang akan ditempelkan di setiap gambar.
    - brand_name: Nama brand (untuk penamaan file).
    - plan_id: ID rencana konten (untuk penamaan file).
    - image_provider: "auto" atau "pollinations_only" (dari kolom brands.image_provider).
    - engine: "tech_bapak" (default) atau "urban_stories" -- menentukan ukuran kanvas, grain,
      CTA slide terakhir, prompt cadangan, dan autoshrink teks (lihat ENGINE_PROFILES).

    Returns:
    - List path file gambar final yang berhasil dibuat.
    """
    global _current_gen_size, POLLINATIONS_MIN_INTERVAL_SEC, _last_primary_state

    _ensure_temp_dir()
    successful_paths = []
    global LAST_PHOTO_META
    LAST_PHOTO_META = []
    profile = _get_profile(engine)
    if profile.get("force_provider"):
        image_provider = profile["force_provider"]

    # Ukuran kanvas per engine. Tanpa "size" di profil -> persegi lama.
    final_size = None
    if profile.get("size"):
        final_size = _parse_size(profile["size"])
        _current_gen_size = _gen_size_for(*final_size)
        print(
            f"   📐 Kanvas final {final_size[0]}x{final_size[1]} "
            f"(request ke provider {_current_gen_size[0]}x{_current_gen_size[1]})"
        )
    else:
        _current_gen_size = (IMAGE_WIDTH, IMAGE_HEIGHT)

    # Dihitung ulang dari env + profil engine SETIAP panggilan (tidak mengakumulasi dari
    # brand sebelumnya yang diproses di proses yang sama).
    POLLINATIONS_MIN_INTERVAL_SEC = max(
        _ENV_MIN_INTERVAL, float(profile.get("pollinations_min_interval", 0))
    )

    # Nama brand bisa berisi spasi/simbol; aman untuk nama file.
    safe_brand = re.sub(r"[^\w\-]+", "_", brand_name).strip("_") or "brand"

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

    cloudflare_allowed = image_provider != "pollinations_only" and profile.get(
        "allow_cloudflare", True
    )
    primary_state = {
        "available": (num_accounts > 0 and cloudflare_allowed),
        "unavailable": set(),
        "next_start": 0,
    }
    if not cloudflare_allowed:
        print(
            "   🎨 Mode: Pollinations Only (Cloudflare dinonaktifkan untuk carousel ini)"
        )
    _last_primary_state = primary_state
    provider_counts = {"cloudflare": 0, "pollinations": 0, "photo": 0}

    # CTA slide terakhir: dipilih SEKALI per carousel (bukan per slide), acak dari
    # CTA_VARIANTS -- lihat catatan di CTA_VARIANTS kenapa ini dihardcode di Python.
    chosen_cta = random.choice(profile["cta_variants"])
    print(f'   💬 CTA slide terakhir carousel ini: "{chosen_cta}"')

    for i in range(num_slides):
        prompt = image_prompts[i]
        text = slide_texts[i]
        slide_num = i + 1
        slide_seed = base_seed + i

        # Nama file unik: brand_planID_slideN.jpg
        file_name = f"{safe_brand}_{plan_id}_slide{slide_num}.jpg"
        file_path = os.path.join(TEMP_DIR, file_name)

        # 1. FOTO NYATA dulu (engine yang meminta); generator hanya fallback.
        #    Peran slide menentukan jalur: fakta/mekanisme = foto objek;
        #    naratif/penutup = latar ambien blur (TANPA orang asing acak).
        photo_meta = None
        provider_used = None
        role = _role_of(i, num_slides, has_cover)
        if profile.get("photo_first"):
            q = photo_queries[i] if photo_queries and i < len(photo_queries) else None
            ambient = role in ("hook", "awal", "penutup")
            photo_meta = _prepare_photo_background(
                q or prompt, file_path, final_size or (IMAGE_WIDTH, IMAGE_HEIGHT)
            )
            if photo_meta:
                provider_used = "photo"
                LAST_PHOTO_META.append(
                    {"slide": slide_num, "provider": photo_meta["provider"],
                     "license": photo_meta["license"], "url": photo_meta["url"],
                     "title": photo_meta.get("title", "")}
                )
                if ambient:
                    _ambient_background(file_path)
                print(
                    f"      📷 foto nyata [{role}]: {photo_meta['provider']} "
                    f"({photo_meta['license']}){' -> ambien' if ambient else ''}"
                )

        # 1b. Fallback generate (Cloudflare dulu, lalu Pollinations) bila foto tidak ada.
        if not provider_used:
            fallback_prompt = (
                random.choice(profile["fallback_prompts"])
                if profile["fallback_prompts"]
                else None
            )
            provider_used = _generate_single_image(
                prompt, file_path, slide_seed, primary_state, fallback_prompt
            )

        if provider_used and final_size and provider_used != "photo":
            try:
                _finalize_background(
                    file_path,
                    final_size[0],
                    final_size[1],
                    crop_watermark=(provider_used == "pollinations"),
                    film_grain=profile.get("film_grain", False),
                )
            except Exception as e:
                print(f"      ⚠️ Gagal menyesuaikan ukuran/watermark: {e}")

        if provider_used:
            provider_counts[provider_used] += 1
            # 1c. Slide PENUTUP: maskot besar di TENGAH sebagai subjek, ditempel
            #     SEBELUM teks sehingga naskah menimpa maskot, bukan tertutupinya.
            if profile.get("mascot") and slide_num == num_slides and num_slides > 1:
                bg = Image.open(file_path).convert("RGBA")
                bg = add_mascot(bg, pose=_pick_mascot_pose(plan_id, slide_num),
                                height_ratio=0.46, position="center")
                bg.convert("RGB").save(file_path, quality=95, optimize=True)
            # 2. Overlay teks di atas gambar
            print(f"   ✍️  Menempelkan teks pada slide {slide_num}...")
            try:
                is_last_slide = slide_num == num_slides
                # has_cover=False (baris lama / slide_schema_version 1) -> slide 1
                # dirender dengan jalur overlay biasa, persis seperti sebelumnya.
                is_cover_slide = (slide_num == 1) and has_cover
                _overlay_text_on_image(
                    file_path,
                    text,
                    slide_num,
                    num_slides,
                    cta_text=chosen_cta if is_last_slide else None,
                    autoshrink=profile["autoshrink"],
                    is_cover=is_cover_slide,
                    engine=engine,
                    brand_name=brand_name,
                )
                # 3. Cover: stiker maskot kecil kiri-atas (area kosong), sesudah teks.
                #    Penutup sudah ditangani langkah 1c (maskot di belakang teks).
                if profile.get("mascot") and is_cover_slide:
                    posed = add_mascot(
                        Image.open(file_path).convert("RGBA"),
                        pose=_pick_mascot_pose(plan_id, slide_num),
                        height_ratio=0.15,
                        position="top-left",
                    )
                    posed.convert("RGB").save(file_path, quality=95, optimize=True)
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
        f"Pollinations(fallback)={provider_counts['pollinations']}, "
        f"FotoNyata={provider_counts['photo']}\n"
    )

    if not successful_paths:
        raise Exception(
            "❌ Semua gambar gagal dibuat. Tidak ada yang bisa dikirim ke Telegram."
        )

    return successful_paths


# ==========================================
# GAMBAR UNTUK THREAD (X/Threads) -- polos, tanpa teks overlay
# ==========================================
# Ukuran final gambar thread. 1600x900 (16:9) = rasio yang pas di timeline X. Ganti lewat env
# THREAD_IMAGE_SIZE (mis. "1200x675").
THREAD_IMAGE_SIZE = os.environ.get("THREAD_IMAGE_SIZE") or "1600x900"

# Prompt gambar carousel berakhiran petunjuk "ruang kosong untuk teks". Untuk gambar thread
# (tanpa teks) petunjuk itu dibuang dan diganti komposisi lanskap. Hanya dipakai sebagai
# cadangan untuk baris lama yang belum punya thread_image_prompt.
_OVERLAY_HINT_RE = re.compile(
    r",?\s*generous empty[^,]*?(?:for text overlay)", re.IGNORECASE
)


def prompt_for_thread_from_slide(slide_prompt: str) -> str:
    """Ubah prompt gambar carousel menjadi prompt gambar thread (tanpa petunjuk ruang teks)."""
    p = _OVERLAY_HINT_RE.sub("", slide_prompt or "").rstrip(" ,")
    return p + ", wide 16:9 landscape composition, no text"


def generate_thread_image(
    prompt: str,
    brand_name: str,
    plan_id: str,
    image_provider: str = "auto",
    engine: str = "tech_bapak",
) -> Optional[str]:
    """
    Membuat SATU gambar polos (tanpa teks) untuk tweet pertama thread.
    Memakai alur provider yang sama dengan carousel (Cloudflare dulu, Pollinations fallback).

    Return path file, atau None kalau gagal. TIDAK pernah raise: kegagalan gambar thread tidak
    boleh membatalkan pengiriman draf thread.
    """
    global _current_gen_size, POLLINATIONS_MIN_INTERVAL_SEC

    if not (prompt and prompt.strip()):
        return None

    try:
        _ensure_temp_dir()
        profile = _get_profile(engine)
        final_w, final_h = _parse_size(THREAD_IMAGE_SIZE, default=(1600, 900))
        _current_gen_size = _gen_size_for(final_w, final_h)
        POLLINATIONS_MIN_INTERVAL_SEC = max(
            _ENV_MIN_INTERVAL, float(profile.get("pollinations_min_interval", 0))
        )
        print(
            f"\n🧵🖼️  Membuat gambar thread {final_w}x{final_h} "
            f"(request ke provider {_current_gen_size[0]}x{_current_gen_size[1]})..."
        )

        safe_brand = re.sub(r"[^\w\-]+", "_", brand_name).strip("_") or "brand"
        file_path = os.path.join(TEMP_DIR, f"{safe_brand}_{plan_id}_thread.jpg")

        cloudflare_allowed = image_provider != "pollinations_only" and profile.get(
            "allow_cloudflare", True
        )
        if _last_primary_state is not None:
            state = _last_primary_state  # lanjutkan dari kondisi akun setelah carousel
            state["available"] = state["available"] and cloudflare_allowed
        else:
            state = {
                "available": bool(CLOUDFLARE_ACCOUNTS) and cloudflare_allowed,
                "unavailable": set(),
                "next_start": 0,
            }

        fallback_prompt = (
            random.choice(profile["fallback_prompts"])
            if profile["fallback_prompts"]
            else None
        )
        provider_used = _generate_single_image(
            prompt, file_path, int(time.time()) + 500, state, fallback_prompt
        )
        if not provider_used:
            print("   ⚠️ Gambar thread gagal dibuat; draf thread dikirim tanpa gambar.")
            return None

        _finalize_background(
            file_path,
            final_w,
            final_h,
            crop_watermark=(provider_used == "pollinations"),
            film_grain=profile.get("film_grain", False),
        )
        print(f"   ✅ Gambar thread siap (provider: {provider_used}).")
        return file_path
    except Exception as e:  # noqa: BLE001
        print(f"   ⚠️ Gambar thread gagal: {e}")
        return None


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
