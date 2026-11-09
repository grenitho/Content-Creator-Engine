# scripts/run_researcher.py
import sys
import os
from datetime import date, timedelta

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, tg_bot
from tavily import TavilyClient


def get_next_monday() -> date:
    today = date.today()
    days_ahead = 7 - today.weekday()
    return today + timedelta(days=days_ahead)


def _get_tavily():
    key = os.environ.get("TAVILY_API_KEY")
    if not key:
        print("⚠️ TAVILY_API_KEY tidak diset. Researcher tidak bisa berjalan.")
        return None
    return TavilyClient(api_key=key)


def main():
    print("🕵️ [RESEARCHER] Memulai proses riset mingguan...")

    plan_mode = os.environ.get("PLAN_MODE", "next_week").strip() or "next_week"
    if plan_mode == "this_week":
        start_date = date.today()
        num_days = 7 - start_date.weekday()
    else:
        start_date = get_next_monday()
        num_days = 7

    print(
        f"📅 Mode: {plan_mode.upper()} -- mulai {start_date.isoformat()} ({num_days} hari)."
    )

    brands = db.get_active_brands()
    if not brands:
        print("⚠️ Tidak ada brand aktif.")
        return

    for brand in brands:
        brand_name = brand["brand_name"]
        brand_id = brand["id"]
        tg_token = brand["tg_bot_token"]
        tg_chat = brand["tg_chat_id"]
        engine_name = brand.get("engine", "tech_bapak")

        print(f"\n--- Meriset untuk Brand: {brand_name} ({engine_name}) ---")

        # Ambil histori topik agar tidak mengulang
        history = db.get_recent_content_history(brand_id)
        past_topics = history.get("topics", [])

        tavily_client = _get_tavily()
        if not tavily_client:
            continue

        ideas_to_insert = []

        for i in range(num_days):
            target_date = start_date + timedelta(days=i)

            # Tentukan query pencarian berdasarkan engine
            if engine_name == "urban_stories":
                query = f"kisah misteri nyata atau urban legend terkenal di Indonesia maupun dunia"
                kategori = "true_mystery"
            else:
                query = f"teknologi terbaru, cara kerja alat canggih, atau tips digital praktis"
                kategori = "info_teknologi"

            print(f"   🔍 Mencari fakta untuk {target_date.isoformat()}...")

            try:
                # Cari di Tavily
                res = tavily_client.search(
                    query=query, max_results=3, search_depth="advanced"
                )
                results = res.get("results", [])

                if not results:
                    print(
                        f"      ⚠️ Tidak ada hasil untuk {target_date.isoformat()}, dilewati."
                    )
                    continue

                # Ambil topik dari judul hasil pertama yang paling relevan
                topik_kasar = results[0].get("title", "Topik Tanpa Judul")

                # Kumpulkan fakta & sumber
                fakta_inti = []
                sumber_urls = []
                for r in results:
                    content = r.get("content", "")
                    if content:
                        # Ambil 1-2 kalimat pertama sebagai fakta
                        fakta_inti.append(content[:300] + "...")
                    if r.get("url"):
                        sumber_urls.append(r["url"])

                # Simpan ke antrean
                ideas_to_insert.append(
                    {
                        "brand_id": brand_id,
                        "tanggal_rencana": target_date.isoformat(),
                        "kategori": kategori,
                        "topik_kasar": topik_kasar,
                        "fakta_inti": fakta_inti,
                        "sumber_urls": sumber_urls,
                        "status": "pending",
                    }
                )

            except Exception as e:
                print(f"      ❌ Gagal mencari fakta: {e}")

        # Insert ke database
        if ideas_to_insert:
            try:
                # Hapus data lama untuk minggu ini jika ada (agar tidak duplikat)
                dates = [idea["tanggal_rencana"] for idea in ideas_to_insert]
                db.supabase.table("content_ideas").delete().eq(
                    "brand_id", brand_id
                ).in_("tanggal_rencana", dates).execute()

                # Insert data baru
                db.supabase.table("content_ideas").insert(ideas_to_insert).execute()
                print(
                    f"   ✅ {len(ideas_to_insert)} ide berhasil disimpan ke database."
                )

                # Kirim notifikasi
                tg_bot.send_text_message(
                    tg_token,
                    tg_chat,
                    f"🕵️ <b>Riset Mingguan Selesai ({brand_name})</b>\n\n"
                    f"Sebanyak {len(ideas_to_insert)} topik dan fakta mentah sudah siap di database.\n"
                    f"Menunggu Writer untuk menulis script pada jadwal berikutnya.",
                )
            except Exception as e:
                print(f"   ❌ Gagal menyimpan ke database: {e}")
                tg_bot.send_text_message(
                    tg_token, tg_chat, f"❌ <b>Gagal Researcher:</b> {str(e)[:200]}"
                )

    print("\n🎉 [RESEARCHER] Selesai!")


if __name__ == "__main__":
    main()
