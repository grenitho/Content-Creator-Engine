# scripts/slop_score.py
"""
Auditor "anti-slop": menilai setiap draft 0-100 (makin tinggi makin manusiawi),
terinspirasi poros prose-linter (plain words / human voice / structure / cleanliness)
tapi dipetakan ke aturan persona Bapak Gaptek & Urban Stories.

Pemakaian:
    python scripts/slop_score.py 2026-10-18 2026-10-25
Keluaran: skor per baris + rata-rata per brand. Bukan gerbang validator — alat ukur
untuk melihat tren mingguan dan menunjuk hari mana yang perlu dikocok ulang.
"""
import os
import re
import statistics
import sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src import db  # noqa: E402
from src import llm as L  # noqa: E402
from src import openers as O  # noqa: E402

WARUNG = ("nggak", "udah", "cuma", "kayak", "lumayan", "bikin", "bareng", "ngopi")
FP = re.compile(r"\b(saya|aku|istri|anak|keponakan|mertua)\b", re.I)


def _words_of(t: str):
    return [w for w in re.findall(r"[a-zA-Z0-9']+", t or "")]


def score_text(slides, caption: str, thread: str = "", engine: str = "tech_bapak"):
    body_slides = " ".join(slides)
    all_text = " ".join([body_slides, caption or "", thread or ""])
    parts = {}

    # --- suara manusia (35) ---
    v = 0
    if engine == "tech_bapak":
        fp = [s for s in slides if FP.search(s)]
        v += 15 if len(fp) >= 2 else (8 if len(fp) == 1 else 0)
        v += 10 if any(w in body_slides.lower() for w in WARUNG) else 0
    else:
        # Urban: narator serius orang-ketiga. Suara manusiawi = spesifik & tidak brosur:
        # nama tempat/tahun/entitas nyata di >=2 slide, tanpa kata promosi.
        concr = [s for s in slides if re.search(r"\b(1[6-9]\d\d|20\d\d)\b|[A-Z][a-z]{3,}", s)]
        v += 15 if len(concr) >= 2 else (8 if len(concr) == 1 else 0)
        v += 10 if not re.search(r"(menghadirkan|meramaikan|sorotan|warisan budaya)", body_slides, re.I) else 0
    hard = len(L._AI_TELLS_HARD_RE.findall(all_text))
    soft = len(L._AI_TELLS_SOFT_RE.findall(all_text))
    if engine == "tech_bapak":
        # gaya penjelas (v13): klise penceramah AI/marketing dihitung di engine tech saja
        hard += len(L._AI_TELLS_TECH_HARD_RE.findall(all_text))
        soft += len(L._AI_TELLS_TECH_SOFT_RE.findall(all_text))
    if slides and O.FORMULA_OPENERS.search(slides[0]):
        hard += 1  # pembuka template = slop suara
    cliches = sum(1 for c in L.AI_CLICHES if c in all_text.lower())
    v -= 12 * hard + 5 * soft + 10 * cliches
    parts["suara(35)"] = max(0, min(35, v))

    # --- kata sederhana (25) ---
    sents = [s for s in re.split(r"[.!?]", body_slides) if len(s.split()) >= 3]
    avg_w = statistics.mean([len(s.split()) for s in sents]) if sents else 99
    longs = [w for w in _words_of(body_slides) if len(w) > 9]
    ratio_l = len(longs) / max(1, len(_words_of(body_slides)))
    p = (15 if avg_w <= 18 else max(0, 15 - int(avg_w - 18))) + (10 if ratio_l <= 0.18 else 4)
    parts["sederhana(25)"] = max(0, min(25, p))

    # --- struktur (20) ---
    openers = [ (s.split() or [""])[0].lower() for s in slides ]
    dup_open = len(openers) - len(set(openers))
    lens = [len(s.split()) for s in slides]
    stdev = statistics.pstdev(lens) if len(lens) > 1 else 0
    st = (10 if dup_open == 0 else max(0, 10 - 4 * dup_open)) + (10 if stdev >= 2.5 else 5)
    parts["struktur(20)"] = max(0, min(20, st))

    # --- kebersihan (20) ---
    c = (10 if "!" not in all_text else 0) + (10 if len(re.findall(r"[\U0001F300-\U0001FAFF]", all_text)) <= 2 else 3)
    parts["bersih(20)"] = max(0, min(20, c))

    total = sum(parts.values())
    return total, parts, {"hard": hard, "soft": soft, "cliches": cliches}


def main():
    a = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
    b = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else a
    supabase = db.get_supabase_client()
    rows = (
        supabase.table("content_plans")
        .select("tanggal_rencana, status, slide_texts, caption, thread_script, brands(brand_name)")
        .gte("tanggal_rencana", a.isoformat())
        .lte("tanggal_rencana", b.isoformat())
        .order("tanggal_rencana")
        .execute()
    ).data or []
    per_brand = {}
    for r in rows:
        br = (r.get("brands") or {}).get("brand_name", "?")
        slides = db.as_list(r.get("slide_texts"))
        br_engine = "urban_stories" if br == "Urban Stories" else "tech_bapak"
        total, parts, tells = score_text(slides, r.get("caption"), r.get("thread_script"), br_engine)
        per_brand.setdefault(br, []).append(total)
        flag = "✅" if total >= 75 else ("⚠️" if total >= 60 else "🚫")
        print(
            f"{flag} {br:<14} {r['tanggal_rencana']} [{r['status']}] skor {total:>3}/100  "
            f"| suara {parts['suara(35)']:>2}/35 sederhana {parts['sederhana(25)']:>2}/25 "
            f"struktur {parts['struktur(20)']:>2}/20 bersih {parts['bersih(20)']:>2}/20 "
            f"| tell hard={tells['hard']} soft={tells['soft']} klise={tells['cliches']}"
        )
    print()
    for br, vals in per_brand.items():
        print(f"rata-rata {br:<14}: {statistics.mean(vals):.1f}/100  (n={len(vals)})")


if __name__ == "__main__":
    main()
