import json
# scripts/run_writer.py
import sys
import os
from datetime import date

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, tg_bot, telegraph

# Jika ide teratas gagal ditulis, coba ide berikutnya (maks. sekian) agar satu ide
# bermasalah tidak memblokir antrean selamanya. Tetap hanya 1 script sukses per run.
MAX_TRIES = 3


def _normalize_plan_keys(plan: dict, idea: dict) -> dict:
    """Ubah keluaran engine menjadi baris content_plans.

    PERBAIKAN:
    - idea_id ikut disimpan (sebelumnya dibuang sehingga semua plan idea_id = NULL
      dan plan tak bisa ditelusuri ke ide asalnya).
    - tanggal_rencana SELALU mengikuti tanggal ide, bukan tebakan engine.
    """
    return {
        "tanggal_rencana": idea["tanggal_rencana"],
        "idea_id": idea["id"],
        "topik": plan.get("topik"),
        "caption": plan.get("caption"),
        "image_prompts": plan.get("image_prompts"),
        "photo_queries": plan.get("photo_queries"),
        "slide_texts": plan.get("slide_texts", []),
        "thread_script": plan.get("thread_script"),
        "thread_image_prompt": plan.get("thread_image_prompt"),
        "slide_schema_version": int(plan.get("slide_schema_version") or 1),
    }


def _write_one(brand, idea, history, brand_config):
    """Tulis & simpan satu ide. Return plan (dict) bila sukses, None bila gagal."""
    from src import engine as llm_engine

    brand_name = brand["brand_name"]
    brand_id = brand["id"]
    tg_token = brand["tg_bot_token"]
    tg_chat = brand["tg_chat_id"]
    engine_profile = brand.get("engine_profile", "tech")

    target_date = date.fromisoformat(idea["tanggal_rencana"])
    topik = idea["topik_kasar"]
    print(f"   ✍️  Menulis: {topik[:50]} ({target_date.isoformat()})...")

    try:
        plan = llm_engine.generate_script_from_facts(
            brand_name=brand_name,
            persona_prompt=brand["persona_prompt"],
            target_date=target_date,
            topik=topik,
            fakta_inti=db.as_list(idea.get("fakta_inti")),
            sumber_urls=db.as_list(idea.get("sumber_urls")),
            kategori=idea["kategori"],
            engine_profile=engine_profile,
            previous_topics=history["topics"],
            previous_visual_objects=history["visual_objects"],
            previous_closings=history.get("closings"),
            brand_config=brand_config,
        )
    except Exception as e:
        print(f"      ❌ Gagal menulis topik ini: {str(e)[:150]}")
        return None

    plan["idea_id"] = idea["id"]
    normalized = _normalize_plan_keys(plan, idea)

    try:
        db.insert_content_plans(brand_id, [normalized], on_existing="replace")
    except Exception as e:
        msg = str(e)
        print(f"   ❌ Gagal menyimpan plan: {msg[:200]}")
        if "tidak akan ditimpa" in msg:
            # Tanggal itu sudah 'done'/'approved'. Ide tidak boleh menggantung selamanya
            # sebagai 'pending' (akan diulang tiap run), tetapi juga bukan 'written'.
            db.supabase.table("content_ideas").update({"status": "skipped"}).eq(
                "id", idea["id"]
            ).execute()
            try:
                tg_bot.send_text_message(
                    tg_token,
                    tg_chat,
                    f"⚠️ <b>Ide dilewati ({brand_name})</b>\n"
                    f"{topik[:80]}\nTanggal {target_date} sudah berstatus done/approved.",
                )
            except Exception:
                pass
        # selain itu: ide tetap 'pending' sehingga dicoba lagi pada run berikutnya
        return None

    # Khusus bapakgaptek (profil tech): rencanakan naskah video + animasi full-motion sejak fase Writer
    is_bg = ("gaptek" in brand_name.lower()) or (engine_profile == "tech" and "urban" not in brand_name.lower())
    if is_bg:
        try:
            print("   ?? Merencanakan storyboard & animasi full-motion (Animation Planner)...")
            from src.video import script_generator as vsg, animation_planner

            fakta_list = db.as_list(idea.get("fakta_inti")) or db.as_list(plan.get("slide_texts"))
            vid_script = vsg.generate_script(
                brand_name=brand_name,
                persona_prompt=brand["persona_prompt"],
                topik=topik,
                fakta_inti=fakta_list,
                style_data={"pack": "sinema", "format": "bebas"},
                engine_profile="tech",
            )
            script_dict = json.loads(vid_script.model_dump_json())
            script_dict["topik"] = topik
            m_plan = animation_planner.plan_motion_for_script(script_dict=script_dict, topik=topik)
            db.save_motion_plan(brand_id, target_date, m_plan)
            os.makedirs("motion_plans", exist_ok=True)
            with open(os.path.join("motion_plans", f"{vid_script.slug}.json"), "w", encoding="utf-8") as mf:
                json.dump(m_plan, mf, indent=2, ensure_ascii=False)
            print(f"   ? Blueprint animasi full-motion tersimpan ({len(m_plan.get('scenes', []))} adegan).")
        except Exception as pe:
            print(f"   ?? Animation Planner melewati draf ini ({str(pe)[:160]}); Executor akan memakai cadangan.")

    # Baru setelah plan benar-benar tersimpan, ide ditandai 'written'.
    # (Sebelumnya ditandai SEBELUM simpan: bila simpan gagal, ide hilang tanpa plan.)
    db.mark_idea_as_written(idea["id"])
    print("   ✅ 1 script berhasil disimpan ke draft.")

    try:
        article_url = telegraph.create_telegraph_article(
            brand_name=brand_name,
            start_date=target_date,
            plans=[plan],
        )
        if article_url:
            telegraph.send_telegraph_notification(
                tg_token, tg_chat, article_url, brand_name, 1
            )
        else:
            tg_bot.send_text_message(
                tg_token,
                tg_chat,
                "✍️ <b>1 Draf Script Baru Siap!</b>\nTelegraph gagal dibuat, cek Supabase.",
            )
    except Exception as e:
        print(f"   ⚠️ Plan tersimpan, tetapi notifikasi gagal: {e}")

    return plan


def main():
    print("✍️ [WRITER] Memulai proses penulisan script (Worker Ant Mode)...")

    brands = db.get_active_brands()
    if not brands:
        print("⚠️ Tidak ada brand aktif.")
        return

    for brand in brands:
        brand_name = brand["brand_name"]
        brand_id = brand["id"]
        engine_name = brand.get("engine", "tech_bapak")

        print(f"\n--- Menulis untuk Brand: {brand_name} ({engine_name}) ---")

        ideas = db.get_pending_ideas(brand_id)
        if not ideas:
            print(
                "   ℹ️ Tidak ada ide baru (status 'pending') untuk brand ini. Selesai."
            )
            continue

        print(f"   📝 Ditemukan {len(ideas)} ide pending.")
        brand_config = db.get_brand_config(brand)
        history = db.get_recent_content_history(brand_id)

        for idea in ideas[:MAX_TRIES]:
            if _write_one(brand, idea, history, brand_config):
                break  # 1 script sukses per run
        else:
            print("   ⚠️ Tidak ada ide yang berhasil ditulis pada run ini.")

    print("\n🎉 [WRITER] Selesai!")


if __name__ == "__main__":
    main()
