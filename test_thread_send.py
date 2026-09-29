# test_thread_send.py
import sys
import os
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), ".")))
from src import db, tg_bot
from datetime import date

# Ambil data hari ini
today_plans = db.get_today_plans()

if not today_plans:
    print("️ Tidak ada data untuk hari ini.")
else:
    plan = today_plans[0]
    thread_script = plan.get("thread_script")
    
    if thread_script:
        print("📝 Thread Script ditemukan:")
        print(thread_script)
        print("\n" + "="*50 + "\n")
        
        # Kirim ke Telegram
        tg_token = plan["brands"]["tg_bot_token"]
        tg_chat = plan["brands"]["tg_chat_id"]
        
        thread_message = (
            f"🧵 <b>Draf Thread untuk X/Threads</b>\n\n"
            f"📌 Topik: {plan['topik']}\n\n"
            f"{thread_script}"
        )
        
        tg_bot.send_text_message(tg_token, tg_chat, thread_message)
        print("✅ Thread script berhasil dikirim ke Telegram!")
    else:
        print("⚠️ Tidak ada thread_script untuk hari ini.")