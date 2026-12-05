# src/video_images.py
import os
import time
from typing import Optional
from PIL import Image
from src import image_gen

# State global untuk rotasi akun Cloudflare antar gambar dalam 1 video
_VIDEO_STATE = None


def generate_video_image(
    prompt: str, out_path: str, fallback_prompt: Optional[str] = None
) -> str:
    """
    Generate gambar 9:16 (1080x1920) untuk video, menggunakan mesin Cloudflare
    multi-akun dari image_gen.py.
    """
    global _VIDEO_STATE

    # image_gen menggunakan variabel global _current_gen_size untuk request ke provider
    final_w, final_h = 1080, 1920
    image_gen._current_gen_size = image_gen._gen_size_for(final_w, final_h)

    # Inisialisasi state HANYA SEKALI untuk 1 video (agar rotasi akun berjalan)
    if _VIDEO_STATE is None:
        num_accounts = len(image_gen.CLOUDFLARE_ACCOUNTS)
        _VIDEO_STATE = {
            "available": num_accounts > 0,
            "unavailable": set(),
            "next_start": 0,
        }

    # Panggil fungsi internal image_gen dengan melempar state yang sudah ada
    seed = int(time.time())

    provider = image_gen._generate_single_image(
        prompt=prompt,
        file_path=out_path,
        seed=seed,
        primary_state=_VIDEO_STATE,  # <-- Ini kuncinya!
        fallback_prompt=fallback_prompt,  # dipakai bila prompt utama ditolak moderasi
    )

    if not provider:
        print("      ⚠️ Gagal generate AI, membuat placeholder hitam.")
        img = Image.new("RGB", (final_w, final_h), (20, 20, 25))
        img.save(out_path, "JPEG")
        return "placeholder"

    # Finalisasi ke ukuran asli 1080x1920
    try:
        image_gen._finalize_background(
            file_path=out_path,
            out_w=final_w,
            out_h=final_h,
            crop_watermark=(provider == "pollinations"),
            film_grain=False,
        )
    except Exception as e:
        print(f"      ⚠️ Gagal finalisasi background: {e}")

    return provider
