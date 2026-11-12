# test_generate_voice.py
import os
import json
from dotenv import load_dotenv

load_dotenv()

from src.video_tts import tts

folder = "video_engine/test_kenapa_atm_tidak_dobel"
script_path = os.path.join(folder, "script.json")
inputs_dir = os.path.join(folder, "inputs")
os.makedirs(inputs_dir, exist_ok=True)

with open(script_path, "r", encoding="utf-8") as f:
    script = json.load(f)

scenes = script["scenes"]
print(f"Menghasilkan {len(scenes)} suara (ArdiNeural)...")

for i, sc in enumerate(scenes, 1):
    out_path = os.path.join(inputs_dir, f"v{i}.mp3")
    text = sc["text"]
    print(f"   Generate v{i}.mp3: {text[:40]}...")
    provider = tts(text, out_path, voice="id-ID-ArdiNeural", rate="+15%")
    print(f"      ✅ Berhasil via {provider}")

print("🎉 Semua suara berhasil dibuat!")
