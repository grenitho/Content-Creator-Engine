# video_engine/make_video.py
import os
import sys
import json
import argparse
import subprocess


def get_duration(mp3_path: str) -> float:
    """Mendapatkan durasi mp3 via ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        mp3_path,
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return float(res.stdout.strip())
    except Exception as e:
        print(f"Error ffprobe {mp3_path}: {e}")
        return 0.0


def main():
    if len(sys.argv) < 2:
        print("Usage: python make_video.py <folder_proyek>")
        print("Contoh: python make_video.py video_engine/test_atm_dobel")
        sys.exit(1)

    proyek_dir = sys.argv[1]
    script_path = os.path.join(proyek_dir, "script.json")
    style_path = os.path.join(proyek_dir, "style.json")
    inputs_dir = os.path.join(proyek_dir, "inputs")

    if not os.path.exists(script_path):
        print(f"Error: {script_path} tidak ditemukan.")
        sys.exit(1)

    with open(script_path, "r", encoding="utf-8") as f:
        script = json.load(f)

    style_data = {"pack": "sirene", "format": "mitos_fakta"}  # Default
    if os.path.exists(style_path):
        with open(style_path, "r", encoding="utf-8") as f:
            style_data = json.load(f)

    # Identitas brand (label atas, end card, warna). Tanpa file ini mesin memakai bawaan Bapak Gaptek.
    brand_path = os.path.join(proyek_dir, "brand.json")
    brand_data = {}
    if os.path.exists(brand_path):
        with open(brand_path, "r", encoding="utf-8") as f:
            brand_data = json.load(f)

    scenes = script.get("scenes", [])
    num_scenes = len(scenes)

    # Cek kelengkapan file
    mp3s = []
    total_voice_dur = 0.0
    for i in range(1, num_scenes + 1):
        v_path = os.path.join(inputs_dir, f"v{i}.mp3")
        if not os.path.exists(v_path):
            print(f"Error: File suara {v_path} tidak ditemukan.")
            sys.exit(1)
        mp3s.append(v_path)
        total_voice_dur += get_duration(v_path)

        img_path = os.path.join(inputs_dir, f"img{i}.jpg")
        if not os.path.exists(img_path):
            print(f"Error: File gambar {img_path} tidak ditemukan.")
            sys.exit(1)

    # Hitung estimasi total durasi (VO + jeda 0.15s per adegan + 4s end card)
    est_total = total_voice_dur + (0.38 * num_scenes) + 4.0
    if est_total > 75.0:
        print(
            f"[ERROR] GAGAL: Estimasi durasi video {est_total:.1f} detik (melebihi batas 75 detik)."
        )
        print(f"   Durasi VO: {total_voice_dur:.1f}s, Adegan: {num_scenes}")
        sys.exit(1)

    print(
        f"[OK] Durasi aman: {est_total:.1f} detik (VO {total_voice_dur:.1f}s, {num_scenes} adegan)."
    )

    # Bangun config.json
    config = {
        "output": f"{script.get('slug', 'video')}.mp4",
        "work_dir": os.path.abspath(os.path.join(proyek_dir, "work")),
        "out_dir": os.path.abspath(os.path.join(proyek_dir, "out")),
        "input_dirs": [os.path.abspath(inputs_dir)],
        "style": style_data,
        "hook": script.get("hook", {}),
        "scenes": [],
    }
    if brand_data:
        config["brand"] = brand_data

    os.makedirs(config["work_dir"], exist_ok=True)
    os.makedirs(config["out_dir"], exist_ok=True)

    # Ambil frame utama dari style untuk dikunci
    main_frame = style_data.get("frame")

    for i, sc in enumerate(scenes):
        scene_cfg = {"img": f"img{i+1}.jpg", "v": f"v{i+1}.mp3", "text": sc["text"]}

        # KUNCI TEMA: Paksa scene memakai frame yang sama dengan style utama
        if main_frame:
            scene_cfg["frame"] = main_frame

        # Salin field format cerita dan efek jika ada
        for field in ("label", "step", "num", "time", "big", "chips", "pills", "anim", "anim_at", "anim_spec", "fx", "fx2"):
            if field == "fx" and sc.get(field) == "vib" and (brand_data.get("profile") == "story" or "urban" in str(brand_data.get("tag", "")).lower()): continue
            if sc.get(field) is not None:
                scene_cfg[field] = sc[field]

        config["scenes"].append(scene_cfg)

    config_path = os.path.join(proyek_dir, "config.json")
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)

    print(f" config.json berhasil dibuat di: {config_path}")


if __name__ == "__main__":
    main()

