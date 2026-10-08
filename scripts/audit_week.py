# scripts/audit_week.py
"""
Audit cepat draft/rencana seminggu: menandai hari yang berpusat pada satu brand,
memakai bahasa brosur/endorser, atau bercerita tentang sumber alih-alih isinya.

Pemakaian (agent/lokal):
    python3 scripts/audit_week.py 2026-10-07 2026-10-11
Keluaran: daftar baris + bendera; kode keluar 0 bila bersih, 1 bila ada bendera.
"""
import os
import re
import sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src import db, llm  # noqa: E402


def audit_row(topik: str, slides, caption: str):
    hard, notes = [], []
    body = " ".join(list(slides) + [caption or ""])
    suspects = llm._brand_suspects(topik or "")
    for sus in suspects:
        n = len(re.findall(re.escape(sus), body, re.I))
        if n > 2:
            notes.append(f"catatan: '{sus}' disebut {n}x (subjek ilmu atau promosi?)")
    if llm._PROMO_RE.search(body):
        hard.append("bahasa brosur/endorser")
    for i, s in enumerate(slides, 1):
        if llm._META_SOURCE_RE.search(s) or llm._DOMAIN_RE.search(s):
            hard.append(f"slide {i} meta-sumber/domain")
            break
    return hard, notes


def main() -> int:
    a = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
    b = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else a
    supabase = db.get_supabase_client()
    rows = (
        supabase.table("content_plans")
        .select("tanggal_rencana, status, topik, slide_texts, caption, brands(brand_name)")
        .gte("tanggal_rencana", a.isoformat())
        .lte("tanggal_rencana", b.isoformat())
        .order("tanggal_rencana")
        .execute()
    ).data or []
    dirty = 0
    for r in rows:
        br = r.get("brands") or {}
        brand = (br[0] if isinstance(br, list) else br).get("brand_name", "?")
        slides = db.as_list(r.get("slide_texts"))
        hard, notes = audit_row(r.get("topik"), slides, r.get("caption"))
        mark = "⚠️ " if hard else "✅"
        print(f"{mark} {brand:<14} {r['tanggal_rencana']} [{r['status']}] {r.get('topik','')[:52]}")
        for f in hard:
            print(f"      - BENDERA: {f}")
        for f in notes:
            print(f"      - {f}")
        if hard:
            dirty = 1
    print(f"\n{len(rows)} baris diperiksa, {dirty} bendera.")
    return dirty


if __name__ == "__main__":
    sys.exit(main())
