# scripts/run_video_renderer.py
import sys
import os
import json
import subprocess
import re
from datetime import date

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

    # 1. Ambil fakta dari content_ideas
    idea_id = plan.get("idea_id")
    fakta = []
    if idea_id and idea_id != "null":
        idea = db.get_idea_by_id(idea_id)
        if idea:
            fakta = db.as_list(idea.get("fakta_inti"))

    # Fallback: Jika fakta_inti kosong, gunakan slide_texts dari content_plans
    if not fakta:
        print("[INFO] idea_id kosong. Menggunakan teks dari content_plans.")
        slide_texts = db.as_list(plan.get("slide_texts"))
        caption = plan.get("caption", "")
        fakta_str = " ".join(slide_texts) + " " + caption

        if len(fakta_str.strip()) > 20:
            # Pisahkan per kalimat agar Gemini tahu mana fakta utuh
            fakta = [
                s.strip() for s in re.split(r"(?<=[.!?])\s+", fakta_str) if s.strip()
            ]
        else:
            print(f"[GAGAL] Plan {plan_id} tidak memiliki teks yang cukup.")
            db.update_video_status(plan_id, "failed")
            return

    db.update_video_status(plan_id, "rendering")

    brand = db.get_brand_by_id(brand_id)
    brand_name = brand["brand_name"]
    persona_prompt = brand.get("persona_prompt", "Pemandu teknologi yang ramah.")

    # 2. CEK KEAMANAN TELEGRAM: Pastikan token & chat ID milik brand ini ada
    tg_token = brand.get("tg_bot_token")
    tg_chat = brand.get("tg_chat_id")
    if not tg_token or not tg_chat:
        print(
            f"[GAGAL KEAMANAN] Brand {brand_name} tidak memiliki konfigurasi Telegram (token/chat_id)."
        )
        db.update_video_status(plan_id, "failed")
        return

    print(f"Memproses Plan: {topik}")
    print(f"Brand: {brand_name}")

    try:
        # 3. Tentukan preferensi gaya berdasarkan brand
        if "Urban" in brand_name:
            style = {"pack": "sinema", "format": "bebas"}
        else:
            # Bapak Gaptek (Tech) -> Analisis topik untuk memilih tema
            topik_lower = topik.lower()
            kata_kunci_hp = [
                "hp",
                "ponsel",
                "aplikasi",
                "whatsapp",
                "android",
                "iphone",
                "layar",
                "baterai",
                "memori",
                "internet",
                "sinyal",
            ]

            if any(k in topik_lower for k in kata_kunci_hp):
                style = {"pack": "layar_hp", "format": "langkah"}
            elif (
                "fakta" in topik_lower
                or "unik" in topik_lower
                or "trivia" in topik_lower
            ):
                style = {"pack": "komik", "format": "countdown"}
            else:
                style = {"pack": "sinema", "format": "bebas"}

        print(f"Gaya terpilih (Kunci Tema): {style}")

        # 4. Generate script dengan persona yang benar
        script = video_script_generator.generate_script(
            brand_name=brand_name,
            persona_prompt=persona_prompt,
            topik=topik,
            fakta_inti=fakta,
            style_data=style,
        )
        print(f"Naskah sukses: {script.judul} ({len(script.scenes)} adegan)")

        # 5. Siapkan Folder
        slug_dir = os.path.join("video_engine", f"proyek_{script.slug}")
        inputs_dir = os.path.join(slug_dir, "inputs")
        os.makedirs(inputs_dir, exist_ok=True)

        with open(os.path.join(slug_dir, "script.json"), "w", encoding="utf-8") as f:
            f.write(script.model_dump_json(indent=2))
        with open(os.path.join(slug_dir, "style.json"), "w", encoding="utf-8") as f:
            json.dump(style, f)

        # 6. Generate Voice & Images
        for i, sc in enumerate(script.scenes, 1):
            print(f"  Generate v{i}.mp3...", end=" ", flush=True)
            video_tts.tts(sc.text, os.path.join(inputs_dir, f"v{i}.mp3"))
            print("OK")

        video_images._VIDEO_STATE = None
        for i, sc in enumerate(script.scenes, 1):
            print(f"  Generate img{i}.jpg...", end=" ", flush=True)
            video_images.generate_video_image(
                sc.prompt_gambar, os.path.join(inputs_dir, f"img{i}.jpg")
            )
            print("OK")

        # 7. Rakit Config & Render
        print("Merakit config.json...")
        cmd_make = [sys.executable, "video_engine/make_video.py", slug_dir]
        res = subprocess.run(cmd_make, capture_output=True, text=True, encoding="utf-8")

        if res.returncode != 0:
            print("[GAGAL MERAKIT CONFIG]")
            print(res.stdout.strip())
            print(res.stderr.strip())
            raise RuntimeError("make_video.py gagal (durasi melebihi batas?).")

        print(res.stdout.strip())

        print("Merender video...")
        original_dir = os.getcwd()
        os.chdir("video_engine")
        config_path = os.path.abspath(os.path.join("..", slug_dir, "config.json"))
        subprocess.run([sys.executable, "build.py", config_path, "all"], check=True)
        os.chdir(original_dir)

        final_mp4 = os.path.join(slug_dir, "out", f"{script.slug}.mp4")
        print(f"[SUKSES] Video selesai: {final_mp4}")

        # 8. Kirim ke Telegram
        if os.path.exists(final_mp4):
            caption = f"🎬 <b>Video Baru: {script.judul}</b>\n\nTopik: {topik}"
            print("Mengirim video ke Telegram...")
            try:
                import requests

                url = f"https://api.telegram.org/bot{tg_token}/sendVideo"
                with open(final_mp4, "rb") as video_file:
                    files = {"video": video_file}
                    data = {
                        "chat_id": tg_chat,
                        "caption": caption,
                        "parse_mode": "HTML",
                    }
                    resp = requests.post(url, files=files, data=data, timeout=120)
                    if resp.status_code == 200:
                        print("[OK] Video berhasil dikirim ke Telegram.")
                        db.update_video_status(
                            plan_id, "done"
                        )  # Update status jadi done
                    else:
                        print(f"[GAGAL] Kirim Telegram: {resp.text}")
            except Exception as e:
                print(f"[GAGAL] Error saat kirim Telegram: {e}")

    except Exception as e:
        print(f"[GAGAL] Error saat memproses plan {plan_id}: {e}")
        db.update_video_status(plan_id, "failed")
        if "original_dir" in locals():
            os.chdir(original_dir)


if __name__ == "__main__":
    main()
