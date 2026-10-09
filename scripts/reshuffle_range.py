# scripts/reshuffle_range.py
"""
Kocok ulang rentang tanggal TANPA menyentuh baris yang sudah tayang ('done')
atau yang dikunci suntingan manual ('approved').

Pemakaian (PowerShell / bash, dari root repo):
    python scripts/reshuffle_range.py 2026-10-08 2026-10-11
    python scripts/reshuffle_range.py 2026-10-08 2026-10-11 --brand bapakgaptek

Skrip ini:
  1. membaca baris existing untuk rentang tersebut per brand,
  2. mengunci (lewati) tanggal berstatus done/approved,
  3. meng-generate ulang sisa tanggal dalam SATU batch per brand
     (supaya shortlist mingguan & koherensi tetap bekerja),
  4. menulis hasilnya lewat update_specific_day_plan (status jadi 'draft').
"""
import argparse
import importlib
import os
import sys
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

from src import db  # noqa: E402  (import db dulu agar load_dotenv() jalan)
import run_planner  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="Kocok ulang rentang tanggal, lewati done/approved.")
    ap.add_argument("start", help="tanggal mulai YYYY-MM-DD")
    ap.add_argument("end", help="tanggal akhir YYYY-MM-DD")
    ap.add_argument("--brand", help="nama brand persis; kosongkan untuk semua brand aktif")
    a = ap.parse_args()

    d0, d1 = date.fromisoformat(a.start), date.fromisoformat(a.end)
    if d1 < d0:
        raise SystemExit("tanggal akhir sebelum tanggal awal")
    days = [d0 + timedelta(days=i) for i in range((d1 - d0).days + 1)]
    iso = [d.isoformat() for d in days]

    supabase = db.get_supabase_client()
    brands = db.get_active_brands()
    if a.brand:
        brands = [b for b in brands if b["brand_name"].lower() == a.brand.lower()]
        if not brands:
            raise SystemExit(f"brand tidak ditemukan: {a.brand}")

    for b in brands:
        eng = b["engine"]
        existing = (
            supabase.table("content_plans")
            .select("tanggal_rencana, status")
            .eq("brand_id", b["id"])
            .in_("tanggal_rencana", iso)
            .execute()
        ).data or []
        locked = sorted(
            e["tanggal_rencana"] for e in existing if e.get("status") in ("done", "approved")
        )
        target = [d for d in days if d.isoformat() not in locked]
        print(f"\n=== {b['brand_name']} ({eng}) ===")
        if locked:
            print(f"   🔒 dilewati (done/approved): {', '.join(locked)}")
        if not target:
            print("   tidak ada yang perlu dikocok ulang.")
            continue

        hist = db.get_recent_content_history(b["id"])
        mod = importlib.import_module(
            "src.llm_urban" if eng == "urban_stories" else "src.llm"
        )
        try:
            plans = mod.generate_weekly_plan(
                b["brand_name"],
                b["persona_prompt"],
                d0,
                num_days=len(days),
                previous_topics=hist["topics"],
                previous_visual_objects=hist["visual_objects"],
                previous_closings=hist["closings"],
            )
        except Exception as e:  # noqa: BLE001 - satu hari bandel tidak boleh membatalkan semua
            print(f"   ⚠️ Batch gagal ({str(e)[:120]}); coba per-hari untuk tanggal target.")
            plans = []
            for d in target:
                try:
                    plans.append(
                        mod.regenerate_single_day(
                            b["brand_name"], b["persona_prompt"], d,
                            previous_topics=hist["topics"],
                            previous_visual_objects=hist["visual_objects"],
                            previous_closings=hist["closings"],
                        )
                    )
                except Exception as e2:  # noqa: BLE001
                    print(f"   🚫 {d.isoformat()} dilewati: {str(e2)[:120]}")
        written = 0
        for p in plans:
            r = run_planner._normalize_plan_keys(p)
            if r["tanggal_rencana"] in locked:
                continue
            db.update_specific_day_plan(
                brand_id=b["id"],
                target_date=date.fromisoformat(r["tanggal_rencana"]),
                new_topik=r["topik"],
                new_caption=r["caption"],
                new_prompts=r["image_prompts"],
                new_slide_texts=r["slide_texts"],
                new_thread_script=r["thread_script"],
                new_thread_image_prompt=r["thread_image_prompt"],
                new_slide_schema_version=r["slide_schema_version"],
                new_photo_queries=r.get("photo_queries"),
            )
            written += 1
            print(f"   ✍️  {r['tanggal_rencana']} -> {r['topik'][:60]}")
        print(f"   tersimpan {written} baris draft baru.")
    print("\nSELESAI. Lanjutkan dengan: python scripts/audit_week.py <start> <end>")


if __name__ == "__main__":
    main()
