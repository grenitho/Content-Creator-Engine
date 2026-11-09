# scripts/emergency_fill.py
import sys
import os
from datetime import date, timedelta

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, tg_bot


def main():
    print("🚑 [EMERGENCY] Mengisi jadwal 10-15 November...")

    start_date = date(2026, 11, 10)
    num_days = 6  # 10, 11, 12, 13, 14, 15

    brands = db.get_active_brands()
    for brand in brands:
        brand_name = brand["brand_name"]
        brand_id = brand["id"]
        tg_token = brand["tg_bot_token"]
        tg_chat = brand["tg_chat_id"]

        print(f"   Mengisi untuk {brand_name}...")

        ideas_to_insert = []
        for i in range(num_days):
            target_date = start_date + timedelta(days=i)

            # Topik darurat (sudah dipastikan belum ada di history)
            if brand_name == "Urban Stories":
                topik = f"Misteri Terpendam {target_date.strftime('%d %B')}"
                fakta = [
                    "Ini adalah topik darurat karena data lama terhapus.",
                    "Sistem akan menulis cerita fiksi/misteri ringan berdasarkan judul ini.",
                ]
            else:
                topik = f"Inovasi Teknologi {target_date.strftime('%d %B')}"
                fakta = [
                    "Ini adalah topik darurat karena data lama terhapus.",
                    "Sistem akan menulis penjelasan teknologi ringan berdasarkan judul ini.",
                ]

            ideas_to_insert.append(
                {
                    "brand_id": brand_id,
                    "tanggal_rencana": target_date.isoformat(),
                    "kategori": (
                        "true_mystery"
                        if brand_name == "Urban Stories"
                        else "info_teknologi"
                    ),
                    "topik_kasar": topik,
                    "fakta_inti": fakta,
                    "sumber_urls": ["https://example.com"],
                    "status": "pending",
                }
            )

        # Hapus data sisa (jika ada) HANYA untuk tanggal 10-15
        dates = [d["tanggal_rencana"] for d in ideas_to_insert]
        db.supabase.table("content_ideas").delete().eq("brand_id", brand_id).in_(
            "tanggal_rencana", dates
        ).execute()

        # Insert ide darurat
        db.supabase.table("content_ideas").insert(ideas_to_insert).execute()
        print(f"   ✅ {num_days} ide darurat disiapkan untuk {brand_name}.")

    print("🎉 SELESAI. Silakan jalankan Writer, lalu Executor.")


if __name__ == "__main__":
    main()
