# scripts/run_executor.py
import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, tg_bot, image_gen
from src.tg_bot import parse_thread_script, send_thread


def main():
    print("📤 [EXECUTOR] Memulai proses posting harian...")

    # 1. Ambil rencana konten untuk hari ini
    today_plans = db.get_today_plans()

    if not today_plans:
        print("⚠️ Tidak ada rencana konten untuk hari ini. Selesai.")
        return

    print(f"📋 Ditemukan {len(today_plans)} konten untuk diposting hari ini.")

    # 2. Looping untuk setiap konten
    for plan in today_plans:
        plan_id = plan["id"]
        brand_name = plan["brands"]["brand_name"]
        tg_token = plan["brands"]["tg_bot_token"]
        tg_chat = plan["brands"]["tg_chat_id"]
        caption = plan["caption"]
        prompts = plan["image_prompts"]
        slide_texts = plan.get("slide_texts") or []  # Ambil slide_texts dari database

        print(f"\n--- Memposting untuk Brand: {brand_name} (ID: {plan_id}) ---")

        downloaded_images = []

        try:
            # Validasi: Pastikan slide_texts ada dan jumlahnya sama dengan prompts
            if not slide_texts or len(slide_texts) != len(prompts):
                raise Exception(
                    f"Jumlah slide_texts ({len(slide_texts)}) tidak sama dengan image_prompts ({len(prompts)}). Data tidak valid."
                )

            # A. Generate Gambar dengan Text Overlay dari Pollinations
            print("🖼️  Memulai generate gambar dengan text overlay...")
            downloaded_images = image_gen.generate_images(
                prompts, slide_texts, brand_name, plan_id
            )

            if len(downloaded_images) < 2:
                raise Exception(
                    "Jumlah gambar yang berhasil dibuat kurang dari 2. Tidak bisa membuat carousel."
                )

            # B. Kirim Carousel ke Telegram
            print("📤 Mengirim carousel ke Telegram...")
            tg_bot.send_carousel(tg_token, tg_chat, caption, downloaded_images)

            # B2. Kirim Draf Thread ke Telegram (jika ada)
            thread_script = plan.get("thread_script")
            if thread_script:
                print(" Mengirim draf Thread ke Telegram...")
                tweets = parse_thread_script(thread_script)
                sent = send_thread(tg_token, tg_chat, plan["topik"], tweets)
                print(f"✅ Draf Thread berhasil dikirim! ({sent} tweet)")
            else:
                print("⚠️ Tidak ada thread_script untuk hari ini.")

            # C. Tandai sebagai 'done' di Database
            print("✅ Menandai konten sebagai 'done'...")
            db.mark_plan_as_done(plan_id)
            print(f"🎉 Brand {brand_name} berhasil diposting!")

        except Exception as e:
            print(f"❌ Gagal memposting untuk {brand_name}: {e}")
            try:
                tg_bot.send_text_message(
                    tg_token,
                    tg_chat,
                    f"❌ <b>Error Executor:</b> Gagal posting konten hari ini untuk {brand_name}.\n\nDetail: {str(e)[:200]}",
                )
            except:
                pass
        finally:
            # D. Cleanup file gambar
            if downloaded_images:
                print("🧹 Membersihkan file gambar sementara...")
                image_gen.cleanup_images(downloaded_images)

    print("\n🏁 [EXECUTOR] Selesai memproses semua konten hari ini!")


if __name__ == "__main__":
    main()
