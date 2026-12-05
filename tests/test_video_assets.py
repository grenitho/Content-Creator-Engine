import os as _os, sys as _sys
_ROOT_REPO = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), '..'))
if _ROOT_REPO not in _sys.path:
    _sys.path.insert(0, _ROOT_REPO)
from dotenv import load_dotenv as _load_dotenv
_load_dotenv()

# test_video_assets.py
import os
import json
from dotenv import load_dotenv
import sys

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.video import (
    script_generator as video_script_generator,
    style as video_style,
    images as video_images,
)

load_dotenv()

from src.video import script_generator as video_script_generator
from src.video import style as video_style
from src.video import images as video_images

topik = "Kenapa ATM tidak pernah mengeluarkan uang dobel?"
fakta = [
    "Uang di ATM disimpan di dalam kaset khusus.",
    "Satu kaset hanya berisi satu jenis pecahan uang.",
    "ATM memiliki sensor optik untuk menghitung uang keluar.",
    "Jika terjadi error, sistem akan membatalkan transaksi secara otomatis.",
]

print("1. Mengundi gaya...")
style = video_style.pick_style(topic_type="cara kerja")
print(f"   Gaya terpilih: {style}")

print("\n2. Generate naskah via Gemini...")
script = video_script_generator.generate_script(
    persona_prompt="Pemandu teknologi yang ramah, santai, dan mudah dipahami.",
    brand_name="Bapak Gaptek", topik=topik, fakta_inti=fakta, style_data=style
)
print(f"   Sukses: {script.judul} ({len(script.scenes)} adegan)")

print("\n3. Generate gambar (9:16)...")
slug_dir = f"video_engine/test_{script.slug}"
inputs_dir = os.path.join(slug_dir, "inputs")
os.makedirs(inputs_dir, exist_ok=True)

with open(os.path.join(slug_dir, "script.json"), "w", encoding="utf-8") as f:
    f.write(script.model_dump_json(indent=2))

for i, scene in enumerate(script.scenes, 1):
    out_path = os.path.join(inputs_dir, f"img{i}.jpg")
    print(f"   Generate img{i}.jpg ...", end=" ", flush=True)
    provider = video_images.generate_video_image(scene.prompt_gambar, out_path)
    print(f"({provider})")

print(f"\n✅ Selesai! Cek folder: {slug_dir}")
