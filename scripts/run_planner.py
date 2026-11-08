# scripts/run_planner.py
import sys
import os
from datetime import date, timedelta

# Menambahkan root folder ke sys.path agar bisa import dari folder 'src'
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, llm, tg_bot, telegraph


def get_next_monday() -> date:
    """Menghitung tanggal Senin minggu depan."""
    today = date.today()
    days_ahead = 7 - today.weekday()
    return today + timedelta(days=days_ahead)


def get_this_week_range():
    """
    Menghitung (start_date, num_days) untuk SISA minggu berjalan ini --
    dari HARI INI sampai Minggu minggu ini (bukan minggu depan).

    Dipakai saat mode='this_week': misalnya kalau hari ini Rabu, hasilnya
    start_date=hari ini (Rabu), num_days=5 (Rabu, Kamis, Jumat, Sabtu, Minggu).
    Kalau hari ini Senin, num_days=7 (Senin s/d Minggu penuh, minggu ini).

    CATATAN: fungsi ini TIDAK menghapus data lama di Supabase -- pastikan baris
    'content_plans' untuk tanggal-tanggal yang mau di-generate ulang sudah
    dihapus manual dulu (lihat insert_content_plans di db.py, itu pakai INSERT
    biasa, bukan upsert, jadi kalau barisnya masih ada akan konflik/duplikat,
    bukan menimpa yang lama).
    """
    today = date.today()
    num_days = 7 - today.weekday()  # Senin=0 -> 7 hari, Rabu=2 -> 5 hari, dst.
    return today, num_days


def _normalize_plan_keys(plan: dict) -> dict:
    """
    Menerjemahkan key JSON dari Gemini agar sesuai dengan nama kolom di database Supabase.
    Gemini mengembalikan 'tanggal', tapi database kita menggunakan 'tanggal_rencana'.
    Juga memastikan slide_texts dipetakan dengan benar.
    """
    return {
        "tanggal_rencana": plan.get("tanggal"),
        "topik": plan.get("topik"),
        "caption": plan.get("caption"),
        "image_prompts": plan.get("image_prompts"),
        "photo_queries": plan.get("photo_queries"),
        "slide_texts": plan.get("slide_texts", []),
        "thread_script": plan.get("thread_script"),  # <-- TAMBAHKAN INI
        "thread_image_prompt": plan.get("thread_image_prompt"),
        # 1 = struktur lama (tanpa cover), 2 = slide 1 adalah judul cover.
        # Executor memakai ini untuk memutuskan apakah slide 1 dirender sebagai cover.
        "slide_schema_version": int(plan.get("slide_schema_version") or 1),
    }


def main():
    print("🚀 [PLANNER] Memulai proses perencanaan mingguan...")

    # PLAN_MODE dikirim dari input workflow_dispatch (lihat weekly-planner.yml).
    # 'next_week' (default) = perilaku lama, dipakai cron mingguan normal tiap
    # Sabtu -- generate 7 hari penuh mulai Senin depan.
    # 'this_week' = generate dari HARI INI sampai Minggu minggu ini saja, dipakai
    # kalau mau isi ulang/perbaiki sisa minggu yang sedang berjalan.
    plan_mode = os.environ.get("PLAN_MODE", "next_week").strip() or "next_week"

    if plan_mode == "this_week":
        start_date, num_days = get_this_week_range()
        print(
            f"📅 Mode: SISA MINGGU INI -- dari {start_date.isoformat()} "
            f"sampai Minggu ini ({num_days} hari)."
        )
    else:
        start_date = get_next_monday()
        num_days = 7
        print(
            f"📅 Mode: MINGGU DEPAN (default) -- mulai {start_date.isoformat()} "
            f"({num_days} hari)."
        )

    # 1. Ambil semua brand aktif
    brands = db.get_active_brands()
    # === TAMBAHKAN FILTER INI ===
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
    # ============================
    if not brands:
        print("⚠️ Tidak ada brand aktif yang ditemukan. Selesai.")
        return

    print(f"🏢 Ditemukan {len(brands)} brand aktif.")

    # 2. Looping untuk setiap brand
    for brand in brands:
        brand_name = brand["brand_name"]
        brand_id = brand["id"]
        persona = brand["persona_prompt"]
        tg_token = brand["tg_bot_token"]
        tg_chat = brand["tg_chat_id"]

        print(f"\n--- Memproses Brand: {brand_name} ---")

        try:
            # A. Ambil histori konten sebelumnya, supaya Gemini tidak mengulang topik/objek visual
            print("📚 Mengambil histori konten sebelumnya...")
            history = db.get_recent_content_history(brand_id)

            # B. Minta Gemini membuat rencana (jumlah hari sesuai mode di atas)
            engine_name = brand.get("engine", "tech_bapak")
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
                )
            except Exception as e_batch:  # noqa: BLE001
                # SATU hari bandel tidak boleh membunuh seminggu: selamatkan tanggal
                # lain dengan mode per-hari; tanggal yang tetap menolak dilewati
                # dan dilaporkan supaya operator bisa mengisi manual.
                print(
                    f"   ⚠️ Batch gagal ({str(e_batch)[:120]}); beralih ke mode per-hari."
                )
                from datetime import timedelta

                raw_plans = []
                skipped: List[str] = []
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
                            )
                        )
                    except Exception as e_day:  # noqa: BLE001
                        skipped.append(d.isoformat())
                        print(f"   🚫 {d.isoformat()} dilewati: {str(e_day)[:120]}")
                if skipped:
                    print(
                        "   ❗ Tanggal belum terisi (isi manual lewat reshuffle/regenerate): "
                        + ", ".join(skipped)
                    )
                    # Lapor ke operator segera, jangan tunggu ditemukan di Supabase.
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
                    except Exception as notify_err:  # noqa: BLE001
                        print(f"   ⚠️ Gagal kirim notifikasi Telegram: {notify_err}")
                if not raw_plans:
                    raise

            # C. Normalisasi key JSON dari Gemini agar cocok dengan database
            normalized_plans = [_normalize_plan_keys(p) for p in raw_plans]

            # C2. Jaring anti-kembar LINTAS-HARI (persis + semantik) sebelum simpan.
            from datetime import date as _date, timedelta as _td
            from src import dedup as _dd

            kept = []
            for p in normalized_plans:
                dup = next(
                    (k for k in kept if k["topik"].strip().lower() == p["topik"].strip().lower()),
                    None,
                ) or next(
                    (
                        k
                        for k in kept
                        if _dd.cosine(_dd.embed(p["topik"]), _dd.embed(k["topik"])) >= 0.80
                    ),
                    None,
                )
                if dup is not None:
                    print(
                        f"   🔁 {p['tanggal_rencana']} kembar dengan {dup['tanggal_rencana']}; "
                        "generate ulang dengan riwayat segar."
                    )
                    try:
                        fresh = db.get_recent_content_history(brand_id)
                        extra = llm_engine.regenerate_single_day(
                            brand_name,
                            persona,
                            _date.fromisoformat(p["tanggal_rencana"]),
                            previous_topics=fresh["topics"] + [k["topik"] for k in kept],
                            previous_visual_objects=fresh["visual_objects"],
                            previous_closings=fresh.get("closings"),
                        )
                        p = _normalize_plan_keys(extra)
                    except Exception as e_dup:  # noqa: BLE001
                        print(f"   🚫 {p['tanggal_rencana']} dibuang dari batch: {str(e_dup)[:100]}")
                        continue
                kept.append(p)

            # C3. Isi tanggal yang hilang (hari yang gugur saat mode per-hari).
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
                    )
                    np_ = _normalize_plan_keys(extra)
                    kept.append(np_)
                    print(f"   ➕ {d} diisi: {np_['topik'][:50]}")
                except Exception as e_gap:  # noqa: BLE001
                    print(f"   🚫 {d} tetap kosong: {str(e_gap)[:100]}")
            # C4. Kebijakan tema HP: maks 2/minggu dan Senin tidak bertema HP.
            from src.llm import HP_SUBJECT_RE, NON_HP_ANCHORS

            def _is_hp(plan):
                return bool(
                    HP_SUBJECT_RE.search(
                        plan["topik"] + " " + " ".join((plan.get("slide_texts") or [])[:3])
                    )
                )

            for idx, p in enumerate(kept):
                d = date.fromisoformat(p["tanggal_rencana"])
                hp_before = sum(1 for q in kept[:idx] if _is_hp(q))
                if _is_hp(p) and (d.weekday() == 0 or hp_before >= 2):
                    alasan = "Senin" if d.weekday() == 0 else "kuota HP penuh"
                    anchor = NON_HP_ANCHORS[(idx + len(kept)) % len(NON_HP_ANCHORS)]
                    print(f"   📵 {p['tanggal_rencana']} bertema HP ({alasan}); ganti ke non-HP.")
                    try:
                        fresh = db.get_recent_content_history(brand_id)
                        extra = llm_engine.regenerate_single_day(
                            brand_name,
                            persona,
                            d,
                            specific_topic=anchor,
                            category="info_teknologi",
                            previous_topics=fresh["topics"] + [k["topik"] for k in kept],
                            previous_visual_objects=fresh["visual_objects"],
                            previous_closings=fresh.get("closings"),
                        )
                        kept[idx] = _normalize_plan_keys(extra)
                    except Exception as e_hp:  # noqa: BLE001
                        print(f"   ⚠️ penggantian non-HP gagal ({str(e_hp)[:80]}); hari dibiarkan.")
            kept.sort(key=lambda x: x["tanggal_rencana"])
            normalized_plans = kept

            # D. Simpan ke Database
            print("💾 Menyimpan rencana ke Supabase...")
            db.insert_content_plans(brand_id, normalized_plans, on_existing="replace")

            # E. Buat Artikel Telegraph
            print("📰 Membuat artikel Telegraph...")
            article_url = telegraph.create_telegraph_article(
                brand_name=brand_name,
                start_date=start_date,
                plans=raw_plans,
            )

            # F. Kirim Notifikasi ke Telegram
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
                # Fallback jika Telegraph gagal
                label = (
                    "Sisa Minggu Ini" if plan_mode == "this_week" else "Minggu Depan"
                )
                summary_text = f"<b>Rencana Konten {label} ({brand_name})</b>\n\n"
                for plan in raw_plans:
                    summary_text += f"📅 <b>{plan['tanggal']}</b>\n{plan['topik']}\n\n"
                tg_bot.send_text_message(tg_token, tg_chat, summary_text)
            print(f"✅ Brand {brand_name} selesai diproses!")

        except Exception as e:
            # Error handling: Jika satu brand gagal, brand lain tetap lanjut
            print(f"❌ Gagal memproses brand {brand_name}: {e}")
            try:
                tg_bot.send_text_message(
                    tg_token,
                    tg_chat,
                    f"❌ <b>Error Planner:</b> Gagal membuat rencana untuk {brand_name}. Silakan cek log GitHub Actions.\n\nDetail: {str(e)[:200]}",
                )
            except:
                pass  # Abaikan jika gagal kirim notifikasi error

    print("\n🎉 [PLANNER] Selesai memproses semua brand!")


if __name__ == "__main__":
    main()
