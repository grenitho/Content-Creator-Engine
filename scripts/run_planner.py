# scripts/run_planner.py
import sys
import os
from datetime import date, timedelta

# Menambahkan root folder ke sys.path agar bisa import dari folder 'src'
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, llm, tg_bot


def get_start_date() -> date:
    """Menghitung tanggal mulai. Untuk testing hari ini, kita set ke besok (Sabtu)."""
    # Nanti akan kita ubah lagi ke date.today() untuk produksi
    return date.today() + timedelta(days=1)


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
        "slide_texts": plan.get("slide_texts", []),  # <-- TAMBAHKAN INI
    }


def main():
    print("🚀 [PLANNER] Memulai proses perencanaan mingguan...")
    start_date = get_start_date()
    print(f"📅 Tanggal mulai: {start_date.isoformat()}")

    # 1. Ambil semua brand aktif
    brands = db.get_active_brands()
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

            # B. Minta Gemini membuat rencana 7 hari
            print("🧠 Memanggil Gemini untuk generate ide...")
            raw_plans = llm.generate_weekly_plan(
                brand_name,
                persona,
                start_date,
                num_days=7,
                previous_topics=history["topics"],
                previous_visual_objects=history["visual_objects"],
            )

            # C. Normalisasi key JSON dari Gemini agar cocok dengan database
            normalized_plans = [_normalize_plan_keys(p) for p in raw_plans]

            # D. Simpan ke Database
            print("💾 Menyimpan rencana ke Supabase...")
            db.insert_content_plans(brand_id, normalized_plans)

            # E. Kirim Notifikasi ke Telegram
            summary_text = f"<b>📋 Rencana Konten Minggu Depan ({brand_name})</b>\n\n"
            for (
                plan
            ) in (
                raw_plans
            ):  # Kita pakai raw_plans untuk notifikasi karena masih ada key 'tanggal'
                summary_text += f"📅 <b>{plan['tanggal']}</b>\n{plan['topik']}\n\n"
            summary_text += "Silakan review. Jika ada yang mau diganti, gunakan workflow <b>Regenerate Day</b> di GitHub."

            print("📤 Mengirim notifikasi ke Telegram...")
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
