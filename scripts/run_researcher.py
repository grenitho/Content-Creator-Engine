# scripts/run_researcher.py
import sys
import os
import random
import difflib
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
        print("⚠️ TAVILY_API_KEY tidak diset.")
        return None
    return TavilyClient(api_key=key)


def main():
    print("🕵️ [RESEARCHER] Memulai riset cerdas...")

    plan_mode = os.environ.get("PLAN_MODE", "next_week").strip() or "next_week"
    if plan_mode == "this_week":
        start_date = date.today()
        num_days = 7 - start_date.weekday()
    else:
        start_date = get_next_monday()
        num_days = 7

    print(f"📅 Target: {num_days} hari mulai {start_date.isoformat()}.")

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

        print(f"\n--- Meriset untuk Brand: {brand_name} ---")
        tavily_client = _get_tavily()
        if not tavily_client:
            continue

        # 1. Ambil riwayat topik yang sudah pernah dibahas agar tidak duplikat
        print("   📚 Membaca history topik untuk mencegah duplikasi...")
        history = db.get_recent_content_history(brand_id)
        past_topics = history.get("topics", [])

        # 2. Tentukan Query Pencarian berdasarkan engine
        if engine_name == "urban_stories":
            base_query = "kisah misteri nyata, urban legend terkenal, atau kasus belum terpecahkan"
            kategori = "true_mystery"
        else:
            base_query = "penemuan teknologi terbaru, cara kerja mesin canggih, atau tips digital praktis"
            kategori = "info_teknologi"

        # 3. Cari BANYAK kandidat topik sekaligus (bukan per hari)
        print("   📚 Mencari kandidat topik unik...")
        try:
            search_topics = tavily_client.search(
                query=base_query, max_results=20, search_depth="basic"
            )
            raw_results = search_topics.get("results", [])
        except Exception as e:
            print(f"   ❌ Gagal mencari kandidat topik: {e}")
            continue

        # 4. Filter judul yang unik dan belum pernah dibahas
        unique_candidates = []
        for r in raw_results:
            title = r.get("title", "").strip()
            url = r.get("url", "").strip()
            content = r.get("content", "").strip()

            # Bersihkan judul dari nama website (misal: "Judul - detik.com")
            title = title.split(" - ")[0].split(" | ")[0].strip()

            if len(title) < 10:  # Terlalu pendek
                continue

            # --- CEK DUPLIKAT DENGAN HISTORY ---
            is_dup = False
            for old_topic in past_topics:
                # Jika kemiripan teks > 60%, anggap duplikat
                if (
                    difflib.SequenceMatcher(
                        None, title.lower(), old_topic.lower()
                    ).ratio()
                    > 0.6
                ):
                    is_dup = True
                    break
            if is_dup:
                print(f"      🚫 Dilewati (sudah pernah dibahas): {title[:40]}...")
                continue
            # -----------------------------------

            # Cek duplikat dengan kandidat yang sudah lolos di sesi ini
            if any(title == c["topik"] for c in unique_candidates):
                continue

            unique_candidates.append(
                {"topik": title, "fakta_awal": content, "sumber_awal": url}
            )

        if len(unique_candidates) < num_days:
            print(
                f"   ⚠️ Hanya dapat {len(unique_candidates)} topik unik. Kurang dari {num_days} hari."
            )
            # Kita tetap lanjutkan dengan jumlah hari yang didapat (agar tidak crash)

        random.shuffle(unique_candidates)  # Acak agar bervariasi

        ideas_to_insert = []  # <-- DEKLARASI DIPINDAHKAN KE SINI

        # 5. Loop untuk setiap hari
        for i in range(min(num_days, len(unique_candidates))):
            target_date = start_date + timedelta(days=i)
            candidate = unique_candidates[i]
            topik_terpilih = candidate["topik"]

            print(
                f"   🔍 Memperdalam fakta: '{topik_terpilih[:40]}...' untuk {target_date.isoformat()}"
            )

            try:
                # Cari fakta yang lebih dalam khusus untuk topik ini
                deep_search = tavily_client.search(
                    query=topik_terpilih, max_results=3, search_depth="advanced"
                )
                results = deep_search.get("results", [])

                if not results:
                    results = [
                        {
                            "content": candidate["fakta_awal"],
                            "url": candidate["sumber_awal"],
                        }
                    ]

                fakta_inti = []
                sumber_urls = []

                for r in results:
                    content = r.get("content", "")
                    if content:
                        fakta_inti.append(content[:400].strip() + "...")
                    if r.get("url"):
                        sumber_urls.append(r["url"])

                ideas_to_insert.append(
                    {
                        "brand_id": brand_id,
                        "tanggal_rencana": target_date.isoformat(),
                        "kategori": kategori,
                        "topik_kasar": topik_terpilih,
                        "fakta_inti": fakta_inti,
                        "sumber_urls": list(set(sumber_urls)),  # Hilangkan URL duplikat
                        "status": "pending",
                    }
                )
            except Exception as e:
                print(f"      ❌ Gagal mendalami topik: {e}")

        # 6. Simpan ke Database (Ganti data lama)
        if ideas_to_insert:
            try:
                dates = [idea["tanggal_rencana"] for idea in ideas_to_insert]
                db.supabase.table("content_ideas").delete().eq(
                    "brand_id", brand_id
                ).in_("tanggal_rencana", dates).execute()
                db.supabase.table("content_ideas").insert(ideas_to_insert).execute()
                print(f"   ✅ {len(ideas_to_insert)} ide unik berhasil disimpan.")

                tg_bot.send_text_message(
                    tg_token,
                    tg_chat,
                    f"🕵️ <b>Riset Mingguan Selesai ({brand_name})</b>\n\n"
                    f"Sebanyak {len(ideas_to_insert)} topik UNIK dan fakta mendalam sudah siap di database.\n"
                    f"Menunggu Writer untuk menulis script.",
                )
            except Exception as e:
                print(f"   ❌ Gagal menyimpan ke database: {e}")

    print("\n🎉 [RESEARCHER] Selesai!")


if __name__ == "__main__":
    main()
