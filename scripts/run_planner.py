# scripts/run_planner.py
import sys
import os
from datetime import date, timedelta

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, llm, tg_bot, telegraph


def get_next_monday() -> date:
    today = date.today()
    days_ahead = 7 - today.weekday()
    return today + timedelta(days=days_ahead)


def get_this_week_range():
    today = date.today()
    num_days = 7 - today.weekday()
    return today, num_days


def _normalize_plan_keys(plan: dict) -> dict:
    return {
        "tanggal_rencana": plan.get("tanggal"),
        "topik": plan.get("topik"),
        "caption": plan.get("caption"),
        "image_prompts": plan.get("image_prompts"),
        "photo_queries": plan.get("photo_queries"),
        "slide_texts": plan.get("slide_texts", []),
        "thread_script": plan.get("thread_script"),
        "thread_image_prompt": plan.get("thread_image_prompt"),
        "slide_schema_version": int(plan.get("slide_schema_version") or 1),
    }


def main():
    print("🚀 [PLANNER] Memulai proses perencanaan mingguan...")

    plan_mode = os.environ.get("PLAN_MODE", "next_week").strip() or "next_week"

    if plan_mode == "this_week":
        start_date, num_days = get_this_week_range()
        print(
            f"📅 Mode: SISA MINGGU INI -- dari {start_date.isoformat()} sampai Minggu ini ({num_days} hari)."
        )
    else:
        start_date = get_next_monday()
        num_days = 7
        print(
            f"📅 Mode: MINGGU DEPAN (default) -- mulai {start_date.isoformat()} ({num_days} hari)."
        )

    brands = db.get_active_brands()
    target_brand_env = os.environ.get("TARGET_BRAND", "").strip()
    if target_brand_env:
        brands = [
            b for b in brands if b["brand_name"].lower() == target_brand_env.lower()
        ]
        if not brands:
            print(
                f"⚠️ Brand '{target_brand_env}' tidak ditemukan atau tidak aktif. Selesai."
            )
            return
        print(f"🎯 [FILTER] Hanya memproses brand: {target_brand_env}")

    if not brands:
        print("⚠️ Tidak ada brand aktif yang ditemukan. Selesai.")
        return

    print(f"🏢 Ditemukan {len(brands)} brand aktif.")

    for brand in brands:
        brand_name = brand["brand_name"]
        brand_id = brand["id"]
        persona = brand["persona_prompt"]
        tg_token = brand["tg_bot_token"]
        tg_chat = brand["tg_chat_id"]

        print(f"\n--- Memproses Brand: {brand_name} ---")

        try:
            print("📚 Mengambil histori konten sebelumnya...")
            history = db.get_recent_content_history(brand_id)

            engine_name = brand.get("engine", "tech_bapak")
            brand_config = db.get_brand_config(brand)

            if engine_name == "urban_stories":
                from src import llm_urban as llm_engine

                print("🧠 Menggunakan engine: Urban Stories (llm_urban)")
            else:
                from src import llm as llm_engine

                print("🧠 Menggunakan engine: Tech Bapak (llm)")

            try:
                raw_plans = llm_engine.generate_weekly_plan(
                    brand_name,
                    persona,
                    start_date,
                    num_days=num_days,
                    previous_topics=history["topics"],
                    previous_visual_objects=history["visual_objects"],
                    previous_closings=history.get("closings"),
                    brand_config=brand_config,
                )
            except Exception as e_batch:
                print(
                    f"   ⚠️ Batch gagal ({str(e_batch)[:120]}); beralih ke mode per-hari."
                )
                from datetime import timedelta

                raw_plans = []
                skipped = []
                for i in range(num_days):
                    d = start_date + timedelta(days=i)
                    try:
                        history = db.get_recent_content_history(brand_id)
                        raw_plans.append(
                            llm_engine.regenerate_single_day(
                                brand_name,
                                persona,
                                d,
                                previous_topics=history["topics"],
                                previous_visual_objects=history["visual_objects"],
                                previous_closings=history.get("closings"),
                                brand_config=brand_config,
                            )
                        )
                    except Exception as e_day:
                        skipped.append(d.isoformat())
                        print(f"   🚫 {d.isoformat()} dilewati: {str(e_day)[:120]}")
                if skipped:
                    print(
                        "   ❗ Tanggal belum terisi (isi manual lewat reshuffle/regenerate): "
                        + ", ".join(skipped)
                    )
                    try:
                        tg_bot.send_text_message(
                            tg_token,
                            tg_chat,
                            (
                                f"⚠️ <b>Planner {brand_name} tidak lengkap</b>\n\n"
                                f"Batch gagal: <code>{str(e_batch)[:200]}</code>\n"
                                f"Tanggal belum terisi ({len(skipped)}): "
                                + ", ".join(skipped)
                                + "\n\nIsi manual lewat workflow Regenerate."
                            ),
                        )
                    except Exception as notify_err:
                        print(f"   ⚠️ Gagal kirim notifikasi Telegram: {notify_err}")
                if not raw_plans:
                    raise

            normalized_plans = [_normalize_plan_keys(p) for p in raw_plans]

            from datetime import date as _date, timedelta as _td
            from src import dedup as _dd

            kept = []
            for p in normalized_plans:
                dup = next(
                    (
                        k
                        for k in kept
                        if k["topik"].strip().lower() == p["topik"].strip().lower()
                    ),
                    None,
                ) or next(
                    (
                        k
                        for k in kept
                        if _dd.cosine(_dd.embed(p["topik"]), _dd.embed(k["topik"]))
                        >= 0.80
                    ),
                    None,
                )
                if dup is not None:
                    print(
                        f"   🔁 {p['tanggal_rencana']} kembar dengan {dup['tanggal_rencana']}; generate ulang dengan riwayat segar."
                    )
                    try:
                        fresh = db.get_recent_content_history(brand_id)
                        extra = llm_engine.regenerate_single_day(
                            brand_name,
                            persona,
                            _date.fromisoformat(p["tanggal_rencana"]),
                            previous_topics=fresh["topics"]
                            + [k["topik"] for k in kept],
                            previous_visual_objects=fresh["visual_objects"],
                            previous_closings=fresh.get("closings"),
                            brand_config=brand_config,
                        )
                        p = _normalize_plan_keys(extra)
                    except Exception as e_dup:
                        print(
                            f"   🚫 {p['tanggal_rencana']} dibuang dari batch: {str(e_dup)[:100]}"
                        )
                        continue
                kept.append(p)

            have = {p["tanggal_rencana"] for p in kept}
            for i in range(num_days):
                d = (start_date + _td(days=i)).isoformat()
                if d in have:
                    continue
                try:
                    fresh = db.get_recent_content_history(brand_id)
                    extra = llm_engine.regenerate_single_day(
                        brand_name,
                        persona,
                        _date.fromisoformat(d),
                        previous_topics=fresh["topics"] + [k["topik"] for k in kept],
                        previous_visual_objects=fresh["visual_objects"],
                        previous_closings=fresh.get("closings"),
                        brand_config=brand_config,
                    )
                    np_ = _normalize_plan_keys(extra)
                    kept.append(np_)
                    print(f"   ➕ {d} diisi: {np_['topik'][:50]}")
                except Exception as e_gap:
                    print(f"   🚫 {d} tetap kosong: {str(e_gap)[:100]}")

            from src.llm import HP_SUBJECT_RE, NON_HP_ANCHORS

            def _is_hp(plan):
                return bool(
                    HP_SUBJECT_RE.search(
                        plan["topik"]
                        + " "
                        + " ".join((plan.get("slide_texts") or [])[:3])
                    )
                )

            for idx, p in enumerate(kept):
                d = date.fromisoformat(p["tanggal_rencana"])
                hp_before = sum(1 for q in kept[:idx] if _is_hp(q))
                if _is_hp(p) and (d.weekday() == 0 or hp_before >= 2):
                    alasan = "Senin" if d.weekday() == 0 else "kuota HP penuh"
                    anchor = NON_HP_ANCHORS[(idx + len(kept)) % len(NON_HP_ANCHORS)]
                    print(
                        f"   📵 {p['tanggal_rencana']} bertema HP ({alasan}); ganti ke non-HP."
                    )
                    try:
                        fresh = db.get_recent_content_history(brand_id)
                        extra = llm_engine.regenerate_single_day(
                            brand_name,
                            persona,
                            d,
                            specific_topic=anchor,
                            category="info_teknologi",
                            previous_topics=fresh["topics"]
                            + [k["topik"] for k in kept],
                            previous_visual_objects=fresh["visual_objects"],
                            previous_closings=fresh.get("closings"),
                            brand_config=brand_config,
                        )
                        kept[idx] = _normalize_plan_keys(extra)
                    except Exception as e_hp:
                        print(
                            f"   ⚠️ penggantian non-HP gagal ({str(e_hp)[:80]}); hari dibiarkan."
                        )
            kept.sort(key=lambda x: x["tanggal_rencana"])
            normalized_plans = kept

            print("💾 Menyimpan rencana ke Supabase...")
            db.insert_content_plans(brand_id, normalized_plans, on_existing="replace")

            print("📰 Membuat artikel Telegraph...")
            article_url = telegraph.create_telegraph_article(
                brand_name=brand_name,
                start_date=start_date,
                plans=raw_plans,
            )

            if article_url:
                print("📤 Mengirim notifikasi Telegraph ke Telegram...")
                telegraph.send_telegraph_notification(
                    tg_bot_token=tg_token,
                    tg_chat_id=tg_chat,
                    article_url=article_url,
                    brand_name=brand_name,
                    num_days=num_days,
                )
            else:
                label = (
                    "Sisa Minggu Ini" if plan_mode == "this_week" else "Minggu Depan"
                )
                summary_text = f"<b>Rencana Konten {label} ({brand_name})</b>\n\n"
                for plan in raw_plans:
                    summary_text += f"📅 <b>{plan['tanggal']}</b>\n{plan['topik']}\n\n"
                tg_bot.send_text_message(tg_token, tg_chat, summary_text)
            print(f"✅ Brand {brand_name} selesai diproses!")

        except Exception as e:
            print(f"❌ Gagal memproses brand {brand_name}: {e}")
            try:
                tg_bot.send_text_message(
                    tg_token,
                    tg_chat,
                    f"❌ <b>Error Planner:</b> Gagal membuat rencana untuk {brand_name}. Silakan cek log GitHub Actions.\n\nDetail: {str(e)[:200]}",
                )
            except:
                pass

    print("\n🎉 [PLANNER] Selesai memproses semua brand!")


if __name__ == "__main__":
    main()
