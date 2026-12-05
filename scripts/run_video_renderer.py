# scripts/run_video_renderer.py
import sys
import os
import json
import subprocess
import re
import random
import zlib
from datetime import date

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db
from src.video import (
    script_generator as video_script_generator,
    style as video_style,
    images as video_images,
    tts as video_tts,
)
from src.video.schema import AnimSpec
from dotenv import load_dotenv

load_dotenv()

_BAPAK_BRAND = {}
_DEFAULT_FOLLOW = "SIMPAN   \u00b7   BAGIKAN   \u00b7   FOLLOW"
_CALM_HOOK_FX = ["iris", "tarik", "dorong", "buka", "tenang"]
_TECH_FALLBACK_PROMPTS = [
    "Close-up of copper coils, circuit board traces, and precision metal gears on a dark workbench, moody studio lighting, vertical 9:16, no text, no people",
    "Clean cutaway view of a mechanical sensor and airflow channel inside a dark housing, soft rim lighting, vertical 9:16, no text, no people",
]


def _parse_tpl(brand: dict) -> dict:
    tpl = brand.get("video_template") or {}
    if isinstance(tpl, str):
        try:
            return json.loads(tpl)
        except ValueError:
            return {}
    return tpl if isinstance(tpl, dict) else {}


def _detect_profile(brand: dict, persona_prompt: str = "") -> str:
    raw = (
        brand.get("engine_profile")
        or brand.get("engine")
        or brand.get("slug")
        or brand.get("brand_name")
        or ""
    ).lower()
    if "story" in raw or "urban" in raw or "misteri" in raw:
        return "story"
    if "tech" in raw or "gaptek" in raw:
        return "tech"
    return video_script_generator.resolve_visual_profile(None, persona_prompt)


def resolve_video_brand(brand: dict, profile_key: str = "tech") -> dict:
    name = (brand.get("brand_name") or "").strip()
    tpl = _parse_tpl(brand)
    custom = tpl.get("brand") or {}
    if custom:
        base = {
            "tag": name.upper(),
            "title": name.upper(),
            "tagline": "",
            "handle": "",
            "follow": _DEFAULT_FOLLOW,
            "profile": profile_key,
        }
        base.update({k: v for k, v in custom.items() if v is not None})
        base["profile"] = profile_key
        return base
    if profile_key == "story":
        return {
            "tag": name.upper() or "URBAN STORIES",
            "title": name.upper() or "URBAN STORIES",
            "tagline": "ARSIP MISTERI & KISAH NYATA",
            "handle": "",
            "follow": _DEFAULT_FOLLOW,
            "color": "#C83232",
            "profile": "story",
        }
    if "gaptek" in name.lower() or profile_key == "tech":
        out = dict(_BAPAK_BRAND)
        out["profile"] = "tech"
        return out
    return {
        "tag": name.upper(),
        "title": name.upper(),
        "tagline": "",
        "handle": "",
        "follow": _DEFAULT_FOLLOW,
        "profile": profile_key,
    }


def resolve_video_style(brand: dict, topik: str, profile_key: str) -> dict:
    tpl = _parse_tpl(brand)
    if profile_key == "story":
        seed = zlib.crc32(f"{brand.get('brand_name','')}:{topik}".encode("utf-8"))
        hook_fx = _CALM_HOOK_FX[seed % len(_CALM_HOOK_FX)]
        style = {
            "pack": "sinema",
            "format": "bebas",
            "accent": "merah",
            "hook_fx": hook_fx,
            "hook_text": "naik",
        }
    else:
        topik_lower = (topik or "").lower()
        kata_kunci_hp_murni = [
            "whatsapp",
            "wa ",
            "android",
            "iphone",
            "aplikasi",
            "setelan",
            "pengaturan hp",
            "notifikasi",
        ]
        kata_kunci_bahaya = [
            "penipuan",
            "scam",
            "phishing",
            "korslet",
            "bahaya",
            "kebakaran",
            "sengatan",
            "racun",
        ]
        if any(k in topik_lower for k in kata_kunci_hp_murni):
            style = {"pack": "layar_hp", "format": "langkah"}
        elif any(k in topik_lower for k in kata_kunci_bahaya):
            style = {"pack": "sirene", "format": "mitos_fakta"}
        elif any(k in topik_lower for k in ("fakta", "unik", "trivia", "rahasia")):
            style = {"pack": "komik", "format": "countdown"}
        else:
            style = {
                "pack": "sinema",
                "format": "bebas",
                "hook_fx": "kilat",
                "hook_text": "naik",
            }

    style.update({k: v for k, v in (tpl.get("style") or {}).items() if v})
    if profile_key == "story" and style.get("hook_fx") == "getar":
        style["hook_fx"] = "iris"
    return style


def _resolve_tts_cfg(brand: dict, profile_key: str) -> tuple:
    tpl = _parse_tpl(brand)
    tcfg = tpl.get("tts") or {}
    default_voice = "id-ID-ArdiNeural"
    default_rate = "-6%" if profile_key == "story" else "+2%"
    voice = tcfg.get("voice") or os.environ.get("TTS_VOICE") or default_voice
    rate = tcfg.get("rate") or os.environ.get("TTS_RATE") or default_rate
    return voice, rate


def _find_word_offset(text: str, trigger_word: str) -> float:
    if not text or not trigger_word:
        return 0.4
    words = re.findall(r"[\w]+", text.lower())
    trig = re.sub(r"[^\w]", "", trigger_word.lower())
    if not trig or trig not in words:
        return 0.4
    idx = words.index(trig)
    # Estimasi rata-rata ~0.34s per kata
    return round(min(4.0, max(0.1, idx * 0.34)), 2)


def _is_bapak_gaptek(brand: dict, profile_key: str) -> bool:
    raw = f"{brand.get('brand_name', '')} {brand.get('slug', '')}".lower()
    return ("gaptek" in raw) or (profile_key == "tech" and "urban" not in raw and "story" not in raw)


def _send_telegram_video(tg_token: str, tg_chat: str, video_path: str, caption: str) -> bool:
    import time as _t_tg
    import requests

    if not os.path.exists(video_path):
        return False
    url = f"https://api.telegram.org/bot{tg_token}/sendVideo"
    for attempt in range(1, 4):
        try:
            with open(video_path, "rb") as video_file:
                files = {"video": video_file}
                data = {
                    "chat_id": tg_chat,
                    "caption": caption,
                    "parse_mode": "HTML",
                }
                resp = requests.post(url, files=files, data=data, timeout=300)
            if resp.status_code == 200:
                print(f"[OK] Video terkirim ke Telegram: {os.path.basename(video_path)}")
                return True
            print(
                f"   ?? Telegram percobaan {attempt}/3 gagal ({resp.status_code}): {resp.text[:160]}"
            )
        except Exception as e:
            print(f"   ?? Telegram percobaan {attempt}/3 error: {e}")
        if attempt < 3:
            _t_tg.sleep(3 * attempt)
    return False


def process_plan(plan):
    plan_id = plan["id"]
    brand_id = plan["brand_id"]
    topik = plan["topik"]

    idea_id = plan.get("idea_id")
    fakta = []
    if idea_id and idea_id != "null":
        idea = db.get_idea_by_id(idea_id)
        if idea:
            fakta = db.as_list(idea.get("fakta_inti"))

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
        profile_key = _detect_profile(brand, persona_prompt)
        style = resolve_video_style(brand, topik, profile_key)
        brand_cfg = resolve_video_brand(brand, profile_key)
        tts_voice, tts_rate = _resolve_tts_cfg(brand, profile_key)

        print(f"Profil: {profile_key} | Gaya: {style} | TTS: {tts_voice} ({tts_rate})")
        print(f"Identitas video: {brand_cfg.get('tag', '(bawaan Bapak Gaptek)')}")

        pre_motion_plan = plan.get("motion_plan")
        if isinstance(pre_motion_plan, str):
            try:
                pre_motion_plan = json.loads(pre_motion_plan)
            except Exception:
                pre_motion_plan = None

        if isinstance(pre_motion_plan, dict) and pre_motion_plan.get("script"):
            print("[EXECUTOR] Memakai naskah & blueprint animasi terencana dari database.")
            from src.video.schema import VideoScript
            script = VideoScript.model_validate(pre_motion_plan["script"])
        else:
            script = video_script_generator.generate_script(
                brand_name=brand_name,
                persona_prompt=persona_prompt,
                topik=topik,
                fakta_inti=fakta,
                style_data=style,
                engine_profile=profile_key,
            )
        print(f"Naskah sukses: {script.judul} ({len(script.scenes)} adegan)")

        # Lengkapi anim_at otomatis dari anim_word bila belum ada
        for sc in script.scenes:
            if profile_key == "story":
                if sc.fx == "vib":
                    sc.fx = None
                sc.anim = None
                sc.anim_spec = None
            elif sc.anim and getattr(sc, "anim_word", None):
                offset = _find_word_offset(sc.text, sc.anim_word)
                if sc.anim_spec is None:
                    from src.video.schema import AnimSpec

                    sc.anim_spec = AnimSpec()
                setattr(sc.anim_spec, "_anim_at", offset)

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
            video_tts.tts(
                sc.text,
                os.path.join(inputs_dir, f"v{i}.mp3"),
                voice=tts_voice,
                rate=tts_rate,
            )
            print("OK")

        video_images._VIDEO_STATE = None
        fb_prompts = []
        if profile_key == "story":
            try:
                from src import image_gen

                fb_prompts = (
                    image_gen.ENGINE_PROFILES["urban_stories"].get("fallback_prompts")
                    or []
                )
            except Exception:
                fb_prompts = []
        else:
            fb_prompts = list(_TECH_FALLBACK_PROMPTS)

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

        # Sisipkan anim_at hasil _anim_at & engine_profile ke config.json
        cfg_file = os.path.join(slug_dir, "config.json")
        if os.path.exists(cfg_file):
            with open(cfg_file, "r", encoding="utf-8") as f:
                cfg_obj = json.load(f)
            cfg_obj["engine_profile"] = profile_key
            for idx_s, sc_obj in enumerate(script.scenes):
                if idx_s < len(cfg_obj.get("scenes", [])) and sc_obj.anim:
                    off = (
                        getattr(sc_obj.anim_spec, "_anim_at", 0.4)
                        if sc_obj.anim_spec
                        else 0.4
                    )
                    cfg_obj["scenes"][idx_s]["anim_at"] = off
            with open(cfg_file, "w", encoding="utf-8") as f:
                json.dump(cfg_obj, f, indent=2, ensure_ascii=False)

        print(res.stdout.strip())

        print("Merender video...")
        original_dir = os.getcwd()
        os.chdir("video_engine")
        config_path = os.path.abspath(os.path.join("..", slug_dir, "config.json"))
        subprocess.run([sys.executable, "build.py", config_path, "all"], check=True)
        os.chdir(original_dir)

        final_mp4 = os.path.join(slug_dir, "out", f"{script.slug}.mp4")
        print(f"[SUKSES] Video Mesin 1 (Visual Gambar) selesai: {final_mp4}")

        # Khusus bapakgaptek: render Mesin 2 (Full Motion tanpa AI image generation)
        motion_mp4 = None
        is_bg = _is_bapak_gaptek(brand, profile_key)
        if is_bg and os.path.exists(os.path.join("video_engine_motion", "build.py")):
            try:
                print("Menyiapkan Mesin 2 (Full Motion) khusus bapakgaptek...")
                from src.video import motion_generator

                motion_slug_dir = os.path.join("video_engine_motion", f"proyek_{script.slug}")
                script_dict = json.loads(script.model_dump_json())
                script_dict["topik"] = topik
                motion_cfg_path = motion_generator.prepare_motion_project(
                    script_dict=script_dict,
                    brand_cfg=brand_cfg,
                    audio_src_dir=inputs_dir,
                    motion_slug_dir=motion_slug_dir,
                    motion_engine_dir="video_engine_motion",
                    motion_plan=pre_motion_plan if isinstance(pre_motion_plan, dict) else None,
                )
                print("Merender video Mesin 2 (Full Motion)...")
                orig_dir_m = os.getcwd()
                try:
                    os.chdir("video_engine_motion")
                    subprocess.run([sys.executable, "build.py", motion_cfg_path, "all"], check=True)
                finally:
                    os.chdir(orig_dir_m)

                cand_motion = os.path.join(motion_slug_dir, "out", f"{script.slug}_fullmotion.mp4")
                if os.path.exists(cand_motion):
                    motion_mp4 = cand_motion
                    print(f"[SUKSES] Video Mesin 2 (Full Motion) selesai: {motion_mp4}")
            except Exception as me:
                print(f"[PERINGATAN] Mesin 2 (Full Motion) gagal ({me}); tetap mengirim Mesin 1.")

        if os.path.exists(final_mp4):
            if is_bg and motion_mp4:
                cap_1 = f"?? <b>[Versi 1: Visual Gambar] {script.judul}</b>\n\nTopik: {topik}"
                cap_2 = f"?? <b>[Versi 2: Full Motion] {script.judul}</b>\n\nTopik: {topik}"
                print("Mengirim 2 versi video bapakgaptek ke Telegram...")
                sent_1 = _send_telegram_video(tg_token, tg_chat, final_mp4, cap_1)
                sent_2 = _send_telegram_video(tg_token, tg_chat, motion_mp4, cap_2)
                sent_tg = sent_1 or sent_2
            else:
                caption = f"?? <b>Video Baru: {script.judul}</b>\n\nTopik: {topik}"
                print("Mengirim video ke Telegram...")
                sent_tg = _send_telegram_video(tg_token, tg_chat, final_mp4, caption)

            db.update_video_status(plan_id, "done")
            if not sent_tg:
                print(
                    f"[INFO] File lokal sudah jadi di {final_mp4}; pengiriman Telegram melewati batas waktu."
                )
            return True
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
