# scripts/run_regenerate.py
import sys
import os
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
    Menghitung tanggal untuk kejadian TERDEKAT dari hari yang dipilih --
    termasuk HARI INI sendiri kalau hari yang dipilih sama dengan hari ini.

    PENTING (bug lama): versi sebelumnya selalu memaksa hasil minimal 8-14 hari
    ke depan (ada blok "if days_ahead <= 7: days_ahead += 7"), jadi kalau Anda
    pilih hari yang sama dengan hari ini bermaksud regenerate topik HARI INI,
    yang ke-update malah baris database untuk 2 minggu ke depan -- bukan baris
    yang sedang dipakai daily-executor hari ini. Versi ini menghitung selisih
    hari modulo 7 (0..6), jadi kalau hari yang dipilih = hari ini, hasilnya
    tanggal hari ini juga (raw = 0), sesuai maksud "regenerate topik hari ini".
    """
    today = date.today()
    target_weekday = DAY_MAP.get(day_name.lower())

    if target_weekday is None:
        raise ValueError(f"Hari tidak valid: {day_name}")

    days_ahead = (target_weekday - today.weekday()) % 7
    return today + timedelta(days=days_ahead)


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
    all_brands = db.get_active_brands()  # Kita ambil semua, lalu filter
    target_brand = next(
        (b for b in all_brands if b["brand_name"].lower() == target_brand_name.lower()),
        None,
    )

    if not target_brand:
        raise ValueError(
            f"❌ Brand '{target_brand_name}' tidak ditemukan atau tidak aktif!"
        )

    brand_id = target_brand["id"]
    persona = target_brand["persona_prompt"]
    tg_token = target_brand["tg_bot_token"]
    tg_chat = target_brand["tg_chat_id"]

    try:
        # 3. Hitung tanggal target
        target_date = get_target_date(target_day)
        print(f"📅 Tanggal target: {target_date.isoformat()}")

        # 4. Minta Gemini generate ulang
        print("🧠 Memanggil Gemini untuk regenerate...")
        new_plan = llm.regenerate_single_day(
            target_brand_name, persona, target_date, specific_topic
        )

        # 5. Update database
        print("💾 Mengupdate Supabase...")
        db.update_specific_day_plan(
            brand_id=brand_id,
            target_date=target_date,
            new_topik=new_plan["topik"],
            new_caption=new_plan["caption"],
            new_prompts=new_plan["image_prompts"],
            new_slide_texts=new_plan.get("slide_texts"),
            new_thread_script=new_plan.get("thread_script"),            
        )

        # 6. Kirim konfirmasi ke Telegram
        confirm_text = (
            f"✅ <b>Topik Berhasil Di-regenerate!</b>\n\n"
            f"🏢 Brand: <b>{target_brand_name}</b>\n"
            f" Tanggal: {target_date.isoformat()}\n"
            f"📌 Topik Baru: <i>{new_plan['topik']}</i>\n\n"
            f"Caption:\n{new_plan['caption']}"
        )
    
        # Tambahkan preview thread jika ada
        if new_plan.get("thread_script"):
            confirm_text += f"\n\n🧵 <b>Thread Script:</b>\n{new_plan['thread_script'][:500]}..."
    
        print(" Mengirim konfirmasi ke Telegram...")
        tg_bot.send_text_message(tg_token, tg_chat, confirm_text)
        print("🎉 [REGENERATE] Selesai!")

    except Exception as e:
        print(f"❌ Gagal regenerate: {e}")
        tg_bot.send_text_message(
            tg_token, tg_chat, f"❌ <b>Error Regenerate:</b> {str(e)[:300]}"
        )
        raise


if __name__ == "__main__":
    main()
