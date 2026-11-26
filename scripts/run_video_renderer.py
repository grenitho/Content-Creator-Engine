# scripts/run_video_renderer.py
import sys
import os
import json
import subprocess
import re
import random
from datetime import date

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, video_script_generator, video_style, video_images, video_tts
from dotenv import load_dotenv

load_dotenv()

# Identitas bawaan hanya untuk akun Bapak Gaptek (sama persis dengan DEFAULT_BRAND di compose.py).
_BAPAK_BRAND = {}  # kosong = mesin memakai DEFAULT_BRAND-nya sendiri
_DEFAULT_FOLLOW = "SIMPAN   \u00b7   BAGIKAN   \u00b7   FOLLOW"


def resolve_video_brand(brand: dict) -> dict:
    """
    Identitas video (label atas, end card, warna) per akun.
    Prioritas: kolom brands.video_template.brand  >  bawaan Bapak Gaptek (HANYA bila nama
    akun memuat 'gaptek')  >  turunan minimal dari brand_name (tanpa handle/tagline).
    Dengan begitu akun lain TIDAK PERNAH tampil sebagai "BAPAK GAPTEK" secara diam-diam.
    """
    name = (brand.get("brand_name") or "").strip()
    tpl = brand.get("video_template") or {}
    if isinstance(tpl, str):
        try:
            tpl = json.loads(tpl)
        except ValueError:
            tpl = {}
    custom = tpl.get("brand") or {}
    if custom:
        base = {
            "tag": name.upper(),
            "title": name.upper(),
            "tagline": "",
            "handle": "",
            "follow": _DEFAULT_FOLLOW,
        }
        base.update({k: v for k, v in custom.items() if v is not None})
        return base
    if "gaptek" in name.lower():
        return dict(_BAPAK_BRAND)
    return {
        "tag": name.upper(),
        "title": name.upper(),
        "tagline": "",
        "handle": "",
        "follow": _DEFAULT_FOLLOW,
    }


def resolve_video_style(brand: dict, topik: str, engine_profile) -> dict:
    """Gaya video. Aturan lama dipertahankan; akun cerita memakai 'sinema'. Override per akun
    lewat brands.video_template.style (mis. {"accent": "merah"})."""
    brand_name = brand.get("brand_name") or ""
    if "Urban" in brand_name or engine_profile == "story":
        style = {"pack": "sinema", "format": "bebas"}
    else:
        topik_lower = topik.lower()
        kata_kunci_hp = [
            "hp", "ponsel", "aplikasi", "whatsapp", "android", "iphone",
            "layar", "baterai", "memori", "internet", "sinyal",
        ]
        if any(k in topik_lower for k in kata_kunci_hp):
            style = {"pack": "layar_hp", "format": "langkah"}
        elif "fakta" in topik_lower or "unik" in topik_lower or "trivia" in topik_lower:
            style = {"pack": "komik", "format": "countdown"}
        else:
            style = {"pack": "sinema", "format": "bebas"}
    tpl = brand.get("video_template") or {}
    if isinstance(tpl, str):
        try:
            tpl = json.loads(tpl)
        except ValueError:
            tpl = {}
    style.update({k: v for k, v in (tpl.get("style") or {}).items() if v})
    return style


def process_plan(plan):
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

    # Fallback: Jika fakta_inti kosong, gunakan slide_texts
    if not fakta:
        print("[INFO] idea_id kosong. Menggunakan teks dari content_plans.")
        slide_texts = db.as_list(plan.get("slide_texts"))
        caption = plan.get("caption", "")
        fakta_str = " ".join(slide_texts) + " " + caption
        if len(fakta_str.strip()) > 20:
            fakta = [
                s.strip() for s in re.split(r"(?<=[.!?])\s+", fakta_str) if s.strip()
            ]
        else:
            print(f"[GAGAL] Plan {plan_id} tidak memiliki teks yang cukup.")
            db.update_video_status(plan_id, "failed")
            return False

    db.update_video_status(plan_id, "rendering")

    brand = db.get_brand_by_id(brand_id)
    brand_name = brand["brand_name"]
    persona_prompt = brand.get("persona_prompt", "Pemandu teknologi yang ramah.")

    tg_token = brand.get("tg_bot_token")
    tg_chat = brand.get("tg_chat_id")
    if not tg_token or not tg_chat:
        print(
            f"[GAGAL KEAMANAN] Brand {brand_name} tidak memiliki konfigurasi Telegram."
        )
        db.update_video_status(plan_id, "failed")
        return False

    print(f"\nMemproses Plan: {topik}")
    print(f"Brand: {brand_name}")

    try:
        engine_profile = brand.get("engine_profile")
        style = resolve_video_style(brand, topik, engine_profile)
        brand_cfg = resolve_video_brand(brand)
        print(f"Gaya terpilih (Kunci Tema): {style}")
        print(f"Identitas video: {brand_cfg.get('tag', '(bawaan Bapak Gaptek)')}")

        script = video_script_generator.generate_script(
            brand_name=brand_name,
            persona_prompt=persona_prompt,
            topik=topik,
            fakta_inti=fakta,
            style_data=style,
            engine_profile=engine_profile,
        )
        print(f"Naskah sukses: {script.judul} ({len(script.scenes)} adegan)")

        slug_dir = os.path.join("video_engine", f"proyek_{script.slug}")
        inputs_dir = os.path.join(slug_dir, "inputs")
        os.makedirs(inputs_dir, exist_ok=True)

        with open(os.path.join(slug_dir, "script.json"), "w", encoding="utf-8") as f:
            f.write(script.model_dump_json(indent=2))
        with open(os.path.join(slug_dir, "style.json"), "w", encoding="utf-8") as f:
            json.dump(style, f)
        with open(os.path.join(slug_dir, "brand.json"), "w", encoding="utf-8") as f:
            json.dump(brand_cfg, f, ensure_ascii=False)

        for i, sc in enumerate(script.scenes, 1):
            print(f"  Generate v{i}.mp3...", end=" ", flush=True)
            video_tts.tts(sc.text, os.path.join(inputs_dir, f"v{i}.mp3"))
            print("OK")

        video_images._VIDEO_STATE = None
        # Prompt cadangan netral bila prompt utama ditolak moderasi (akun cerita, tema gelap).
        fb_prompts = []
        if engine_profile == "story":
            try:
                from src import image_gen

                fb_prompts = image_gen.ENGINE_PROFILES["urban_stories"].get("fallback_prompts") or []
            except Exception:  # noqa: BLE001
                fb_prompts = []
        for i, sc in enumerate(script.scenes, 1):
            print(f"  Generate img{i}.jpg...", end=" ", flush=True)
            video_images.generate_video_image(
                sc.prompt_gambar,
                os.path.join(inputs_dir, f"img{i}.jpg"),
                fallback_prompt=random.choice(fb_prompts) if fb_prompts else None,
            )
            print("OK")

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
                        db.update_video_status(plan_id, "done")
                        return True
                    else:
                        print(f"[GAGAL] Kirim Telegram: {resp.text}")
            except Exception as e:
                print(f"[GAGAL] Error saat kirim Telegram: {e}")

        # Jika sampai sini tanpa return True (gagal kirim), anggap gagal
        db.update_video_status(plan_id, "failed")
        return False

    except Exception as e:
        print(f"[GAGAL] Error saat memproses plan {plan_id}: {e}")
        db.update_video_status(plan_id, "failed")
        if "original_dir" in locals():
            os.chdir(original_dir)
        return False


def main():
    print("[VIDEO RENDERER] Memulai proses pembuatan video (Batch Mode)...")

    # Ambil maksimal 6 plan sekaligus
    plans = db.get_plans_for_video(limit=6)
    if not plans:
        print("[INFO] Tidak ada draf yang siap dirender videonya hari ini.")
        return

    print(f"Ditemukan {len(plans)} konten yang perlu dibuatkan video.")

    success_count = 0
    for i, plan in enumerate(plans):
        print(f"\n=== VIDEO {i+1}/{len(plans)} ===")
        if process_plan(plan):
            success_count += 1

    print(
        f"\n[VIDEO RENDERER] Selesai! {success_count} dari {len(plans)} video berhasil dibuat."
    )


if __name__ == "__main__":
    main()
