# scripts/run_regenerate.py
import html
import os
import sys
from datetime import date, timedelta

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, llm, tg_bot

# Mapping nama hari ke angka (0=Senin, 6=Minggu)
DAY_MAP = {
    "senin": 0,
    "monday": 0,
    "selasa": 1,
    "tuesday": 1,
    "rabu": 2,
    "wednesday": 2,
    "kamis": 3,
    "thursday": 3,
    "jumat": 4,
    "friday": 4,
    "sabtu": 5,
    "saturday": 5,
    "minggu": 6,
    "sunday": 6,
}


def get_target_date(day_name: str) -> date:
    """
    Tanggal untuk kejadian TERDEKAT dari hari yang dipilih -- termasuk HARI INI kalau
    hari yang dipilih sama dengan hari ini (selisih 0).

    Memakai db.today_local() (zona waktu Asia/Jakarta), bukan date.today(), supaya di
    GitHub Actions (UTC) tanggalnya tidak meleset sehari.
    """
    today = db.today_local()
    target_weekday = DAY_MAP.get(day_name.lower())

    if target_weekday is None:
        raise ValueError(f"Hari tidak valid: {day_name}")

    days_ahead = (target_weekday - today.weekday()) % 7
    return today + timedelta(days=days_ahead)


def _safe_send(tg_token: str, tg_chat: str, text: str) -> None:
    """Kirim pesan Telegram tanpa menutupi error asli kalau pengiriman ikut gagal."""
    try:
        tg_bot.send_text_message(tg_token, tg_chat, text)
    except Exception as send_err:  # noqa: BLE001
        print(f"⚠️ Gagal mengirim pesan ke Telegram: {send_err}")


def main():
    print("🔄 [REGENERATE] Memulai proses regenerate harian...")

    # 1. Baca input dari GitHub Actions (Environment Variables)
    target_brand_name = os.environ.get("TARGET_BRAND", "").strip()
    target_day = os.environ.get("TARGET_DAY", "").strip()
    specific_topic = os.environ.get("SPECIFIC_TOPIC", "").strip() or None

    if not target_brand_name or not target_day:
        raise ValueError(
            "❌ TARGET_BRAND dan TARGET_DAY wajib diisi dari GitHub Actions!"
        )

    print(f"🎯 Target: Brand '{target_brand_name}', Hari '{target_day}'")
    if specific_topic:
        print(f"💡 Topik spesifik: {specific_topic}")

    # 2. Cari brand di database
    all_brands = db.get_active_brands()
    target_brand = next(
        (b for b in all_brands if b["brand_name"].lower() == target_brand_name.lower()),
        None,
    )

    if not target_brand:
        raise ValueError(
            f"❌ Brand '{target_brand_name}' tidak ditemukan atau tidak aktif!"
        )

    brand_id = target_brand["id"]
    brand_name = target_brand["brand_name"]  # ejaan resmi dari database
    persona = target_brand["persona_prompt"]
    tg_token = target_brand["tg_bot_token"]
    tg_chat = target_brand["tg_chat_id"]

    try:
        # 3. Hitung tanggal target
        target_date = get_target_date(target_day)
        print(f"📅 Tanggal target: {target_date.isoformat()}")

        # 3b. Pastikan barisnya ada dan belum diposting -- SEBELUM memanggil Gemini
        # (hemat kuota; dan update_specific_day_plan me-reset status ke 'draft', jadi
        # baris 'done' yang di-regenerate akan diposting ulang oleh executor).
        existing = db.get_existing_plan_rows(brand_id, [target_date.isoformat()])
        if not existing:
            raise ValueError(
                f"Belum ada rencana untuk {target_date.isoformat()} di database. "
                "Jalankan Weekly Planner dulu."
            )
        if any(e.get("status") == "done" for e in existing):
            raise ValueError(
                f"Rencana {target_date.isoformat()} sudah berstatus 'done' (sudah diposting), "
                "tidak akan ditimpa."
            )

        # 4. Ambil histori (sama seperti planner) supaya topik, penutup, dan adegan
        # gambar tidak mengulang konten sebelumnya.
        print("📚 Mengambil histori konten sebelumnya...")
        history = db.get_recent_content_history(brand_id)

        # 5. Minta Gemini generate ulang
        engine_name = target_brand.get("engine", "tech_bapak")
        if engine_name == "urban_stories":
            from src import llm_urban as llm_engine

            print("🧠 Menggunakan engine: Urban Stories (llm_urban)")
        else:
            from src import llm as llm_engine

            print("🧠 Menggunakan engine: Tech Bapak (llm)")

        new_plan = llm_engine.regenerate_single_day(
            brand_name,
            persona,
            target_date,
            specific_topic,
            previous_topics=history["topics"],
            previous_visual_objects=history["visual_objects"],
            previous_closings=history.get("closings"),
        )

        # 6. Update database
        print("💾 Mengupdate Supabase...")
        db.update_specific_day_plan(
            brand_id=brand_id,
            target_date=target_date,
            new_topik=new_plan["topik"],
            new_caption=new_plan["caption"],
            new_prompts=new_plan["image_prompts"],
            new_slide_texts=new_plan.get("slide_texts"),
            new_thread_script=new_plan.get("thread_script"),
            new_thread_image_prompt=new_plan.get("thread_image_prompt"),
            new_slide_schema_version=new_plan.get("slide_schema_version"),
            allow_approved=True,
        )

        # 7. Kirim konfirmasi ke Telegram (parse_mode HTML -> semua teks dinamis di-escape)
        confirm_text = (
            f"✅ <b>Topik Berhasil Di-regenerate!</b>\n\n"
            f"🏢 Brand: <b>{html.escape(brand_name)}</b>\n"
            f"📅 Tanggal: {target_date.isoformat()}\n"
            f"📌 Topik Baru: <i>{html.escape(new_plan['topik'])}</i>\n"
            f"🖼️ {len(new_plan.get('slide_texts') or [])} slide\n\n"
            f"Caption:\n{html.escape(new_plan['caption'])}"
        )

        thread_script = new_plan.get("thread_script") or ""
        if thread_script:
            preview = thread_script[:500]
            more = "..." if len(thread_script) > 500 else ""
            confirm_text += (
                f"\n\n🧵 <b>Thread Script:</b>\n{html.escape(preview)}{more}"
            )

        print("📤 Mengirim konfirmasi ke Telegram...")
        tg_bot.send_text_message(tg_token, tg_chat, confirm_text)
        print("🎉 [REGENERATE] Selesai!")

    except Exception as e:
        print(f"❌ Gagal regenerate: {e}")
        _safe_send(
            tg_token,
            tg_chat,
            f"❌ <b>Error Regenerate:</b> {html.escape(str(e)[:300])}",
        )
        raise


if __name__ == "__main__":
    main()
