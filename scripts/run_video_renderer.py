# scripts/run_video_renderer.py
import sys
import os
import json
import subprocess

# Tambahkan root repo ke sys.path agar bisa import src
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, video_script_generator, video_style, video_images, video_tts
from dotenv import load_dotenv

load_dotenv()


def main():
    print("[VIDEO RENDERER] Memulai proses pembuatan video...")

    plan = db.get_plan_for_video()
    if not plan:
        print("[INFO] Tidak ada draf yang siap dirender videonya.")
        return

    plan_id = plan["id"]
    brand_id = plan["brand_id"]
    topik = plan["topik"]

    idea_id = plan.get("idea_id")
    fakta = []
    if idea_id:
        idea = db.get_idea_by_id(idea_id)
        if idea:
            fakta = db.as_list(idea.get("fakta_inti"))

    # Fallback: Jika fakta_inti kosong, coba gunakan teks dari slide/caption yang sudah ada
    if not fakta:
        print(
            "[INFO] idea_id kosong atau fakta_inti tidak ditemukan. Menggunakan teks dari content_plans."
        )
        # Ambil dari slide_texts atau caption
        slide_texts = db.as_list(plan.get("slide_texts"))
        caption = plan.get("caption", "")

        # Gabungkan semua teks sebagai 'fakta' darurat
        fakta_str = " ".join(slide_texts) + " " + caption
        if len(fakta_str.strip()) > 20:
            # Pecah per kalimat sebagai fakta
            import re

            fakta = [
                s.strip() for s in re.split(r"(?<=[.!?])\s+", fakta_str) if s.strip()
            ]
        else:
            print(
                f"[GAGAL] Plan {plan_id} tidak memiliki teks yang cukup untuk dijadikan video."
            )
            db.update_video_status(plan_id, "failed")
            return

    db.update_video_status(plan_id, "rendering")

    brand = db.get_brand_by_id(brand_id)
    brand_name = brand["brand_name"]

    print(f"Memproses Plan: {topik}")

    try:
        # Gunakan os.path.join untuk kompatibilitas Windows/Linux
        slug_dir = os.path.join(
            "video_engine", f"proyek_{video_script_generator.slugify(topik)}"
        )
        # (Kita butuh fungsi slugify, kita akan buat di generator nanti, sementara pakai script.slug)

        style = video_style.pick_style(topic_type="tips")
        script = video_script_generator.generate_script(
            brand_name=brand_name, topik=topik, fakta_inti=fakta, style_data=style
        )

        slug_dir = os.path.join("video_engine", f"proyek_{script.slug}")
        inputs_dir = os.path.join(slug_dir, "inputs")
        os.makedirs(inputs_dir, exist_ok=True)

        with open(os.path.join(slug_dir, "script.json"), "w", encoding="utf-8") as f:
            f.write(script.model_dump_json(indent=2))
        with open(os.path.join(slug_dir, "style.json"), "w", encoding="utf-8") as f:
            json.dump(style, f)

        for i, sc in enumerate(script.scenes, 1):
            video_tts.tts(sc.text, os.path.join(inputs_dir, f"v{i}.mp3"))

        video_images._VIDEO_STATE = None
        for i, sc in enumerate(script.scenes, 1):
            video_images.generate_video_image(
                sc.prompt_gambar, os.path.join(inputs_dir, f"img{i}.jpg")
            )

        cmd_make = [sys.executable, "video_engine/make_video.py", slug_dir]
        subprocess.run(
            cmd_make, check=True, capture_output=True, text=True, encoding="utf-8"
        )

        original_dir = os.getcwd()
        os.chdir("video_engine")
        config_path = os.path.abspath(os.path.join("..", slug_dir, "config.json"))
        subprocess.run([sys.executable, "build.py", config_path, "all"], check=True)
        os.chdir(original_dir)

        final_mp4 = os.path.join(slug_dir, "out", f"{script.slug}.mp4")
        # db.update_video_success(plan_id, final_mp4) # Akan diimplementasikan setelah storage siap

        print(f"[SUKSES] Video selesai: {final_mp4}")

    except Exception as e:
        print(f"[GAGAL] Error saat memproses plan {plan_id}: {e}")
        db.update_video_status(plan_id, "failed")


if __name__ == "__main__":
    main()
