# scripts/run_writer.py
import sys
import os
from datetime import date

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, tg_bot, telegraph


def main():
    print("✍️ [WRITER] Memulai proses penulisan script...")

    brands = db.get_active_brands()
    if not brands:
        print("⚠️ Tidak ada brand aktif.")
        return

    for brand in brands:
        brand_name = brand["brand_name"]
        brand_id = brand["id"]
        persona = brand["persona_prompt"]
        tg_token = brand["tg_bot_token"]
        tg_chat = brand["tg_chat_id"]
        engine_name = brand.get("engine", "tech_bapak")

        print(f"\n--- Menulis untuk Brand: {brand_name} ({engine_name}) ---")

        ideas = db.get_pending_ideas(brand_id)
        if not ideas:
            print("   ℹ️ Tidak ada ide baru (status 'pending') untuk brand ini.")
            continue

        print(f"   📝 Ditemukan {len(ideas)} ide baru. Mulai menulis...")

        brand_config = db.get_brand_config(brand)
        history = db.get_recent_content_history(brand_id)

        if engine_name == "urban_stories":
            from src import llm_urban as llm_engine
        else:
            from src import llm as llm_engine

        plans_to_insert = []

        for idea in ideas:
            target_date = date.fromisoformat(idea["tanggal_rencana"])
            topik = idea["topik_kasar"]
            print(f"   ✍️  Menulis: {topik[:50]} ({target_date.isoformat()})...")

            try:
                # Ambil data JSONB
                fakta_inti = db.as_list(idea.get("fakta_inti"))
                sumber_urls = db.as_list(idea.get("sumber_urls"))

                plan = llm_engine.generate_script_from_facts(
                    brand_name=brand_name,
                    persona_prompt=persona,
                    target_date=target_date,
                    topik=topik,
                    fakta_inti=fakta_inti,
                    sumber_urls=sumber_urls,
                    kategori=idea["kategori"],
                    previous_topics=history["topics"],
                    previous_visual_objects=history["visual_objects"],
                    previous_closings=history.get("closings"),
                    brand_config=brand_config,
                )
                # Masukkan idea_id untuk tracking (opsional, tapi baik untuk relasi)
                plan["idea_id"] = idea["id"]
                plans_to_insert.append(plan)

                # Tandai ide sudah selesai ditulis
                db.mark_idea_as_written(idea["id"])

            except Exception as e:
                print(f"      ❌ Gagal menulis topik ini: {str(e)[:150]}")
                # Jika gagal, biarkan status 'pending' agar bisa dicoba lagi nanti

        # Simpan script ke content_plans
        if plans_to_insert:
            try:
                # Normalisasi key
                from scripts.run_planner import _normalize_plan_keys

                normalized = [_normalize_plan_keys(p) for p in plans_to_insert]

                db.insert_content_plans(brand_id, normalized, on_existing="replace")
                print(
                    f"   ✅ {len(plans_to_insert)} script berhasil disimpan ke draft."
                )

                # Buat Telegraph
                start_d = min(
                    date.fromisoformat(p["tanggal_rencana"]) for p in normalized
                )
                article_url = telegraph.create_telegraph_article(
                    brand_name=brand_name,
                    start_date=start_d,
                    plans=plans_to_insert,
                )
                if article_url:
                    telegraph.send_telegraph_notification(
                        tg_token, tg_chat, article_url, brand_name, len(plans_to_insert)
                    )
                else:
                    tg_bot.send_text_message(
                        tg_token,
                        tg_chat,
                        f"✍️ <b>{len(plans_to_insert)} Draf Script Baru Siap!</b>\nTelegraph gagal dibuat, cek Supabase.",
                    )
            except Exception as e:
                print(f"   ❌ Gagal menyimpan plans: {e}")

    print("\n🎉 [WRITER] Selesai!")


if __name__ == "__main__":
    main()
