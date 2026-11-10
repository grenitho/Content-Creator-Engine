# test_engine_urban.py
import os
from datetime import date
from dotenv import load_dotenv

load_dotenv()

from src import db, engine


def main():
    # Ambil ide pertama yang pending untuk Urban
    ideas = db.get_pending_ideas("d06de5a9-599d-4ef0-aacd-b669c986e690")
    if not ideas:
        print("Tidak ada ide pending.")
        return

    idea = ideas[0]
    print(f"Menguji engine.py untuk: {idea['topik_kasar']}")

    brand = next(b for b in db.get_active_brands() if b["id"] == idea["brand_id"])

    plan = engine.generate_script_from_facts(
        brand_name=brand["brand_name"],
        persona_prompt=brand["persona_prompt"],
        target_date=date.fromisoformat(idea["tanggal_rencana"]),
        topik=idea["topik_kasar"],
        fakta_inti=db.as_list(idea["fakta_inti"]),
        sumber_urls=db.as_list(idea["sumber_urls"]),
        kategori=idea["kategori"],
        engine_profile=brand.get("engine_profile", "story"),
        brand_config=db.get_brand_config(brand),
    )

    print("\n=== HASIL ===")
    print("Judul Cover:", plan["slide_texts"][0])
    print("Topik:", plan["topik"])
    print("Jumlah Slide:", len(plan["slide_texts"]))
    print("Jumlah Tweet:", len(plan["thread_tweets"]))
    print("Caption:", plan["caption"][:200], "...")


if __name__ == "__main__":
    main()
