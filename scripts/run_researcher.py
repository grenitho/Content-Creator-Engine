# scripts/run_researcher.py
import sys
import os
import random
import difflib
import time
import json
from datetime import date, timedelta

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, tg_bot
from tavily import TavilyClient
from google import genai
from google.genai import types

api_key = os.environ.get("GEMINI_API_KEY")
api_key_2 = os.environ.get("GEMINI_API_KEY_2")
_api_keys = [k for k in (api_key, api_key_2) if k] if api_key else []

_current_key_idx = 0
_last_call_ts = 0.0
GEMINI_MIN_INTERVAL_SEC = 7.0  # Dinaikkan agar aman dari 429


def _get_client():
    global _current_key_idx
    if not _api_keys:
        return None
    return genai.Client(api_key=_api_keys[_current_key_idx])


def _throttle():
    global _last_call_ts
    wait = GEMINI_MIN_INTERVAL_SEC - (time.time() - _last_call_ts)
    if wait > 0:
        time.sleep(wait)
    _last_call_ts = time.time()


EVERGREEN_TECH = [
    "civil engineering infrastructure",
    "renewable energy power plant",
    "high speed rail transportation",
    "space exploration rocket",
    "automated factory manufacturing",
    "modern agriculture technology",
    "marine engineering ship",
    "medical equipment technology",
]

EVERGREEN_URBAN = [
    "famous unsolved mystery case",
    "famous urban legend story",
    "creepy abandoned place history",
    "historical unsolved disappearance",
]


def _translate_to_id(text: str) -> str:
    client = _get_client()
    if not client:
        return text
    try:
        _throttle()
        res = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=f"Terjemahkan judul ini ke bahasa Indonesia yang natural dan menarik, tanpa tanda kutip: {text}",
        )
        return res.text.strip().replace('"', "")
    except Exception:
        return text


def _filter_topics_with_gemini(brand_name: str, persona: str, raw_titles: list) -> list:
    global _current_key_idx
    client = _get_client()
    if not client:
        return raw_titles[:7]

    titles_text = "\n".join([f"{i+1}. {t}" for i, t in enumerate(raw_titles)])
    prompt = f"""Kamu editor konten akun "{brand_name}".
Persona: {persona}

Daftar judul berita:
{titles_text}

TUGAS: Pilih maksimal 7 judul yang relevan dengan persona.
TOLAK KERAS judul dengan kriteria berikut:
1. Judul berupa nama rubrik/tag portal (misal: "Berita Teknologi Terbaru", "Tren Teknologi 2025").
2. Judul artikel opini/editorial/penelitian akademis yang tidak membahas cara kerja teknologi (misal: "Peran Teknik Sipil dalam Pembangunan", "Pengaruh AI terhadap Ekonomi").
3. Judul tentang bisnis, karier, kampus, atau promosi produk.
4. Judul yang tidak menyebutkan subjek teknologi/mesin/sistem secara spesifik.

Hanya pilih judul yang membahas CARA KERJA, PENJELASAN, atau FAKTA TEKNIS dari suatu benda/sistem.

Kembalikan HANYA JSON array nomor urut. Contoh: [1, 4, 7]"""

    for attempt in range(3):
        try:
            _throttle()
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json"
                ),
            )
            text = response.text.strip()
            if text.startswith("```json"):
                text = text[7:-3].strip()
            elif text.startswith("```"):
                text = text[3:-3].strip()

            indices = json.loads(text)
            return [
                raw_titles[idx - 1]
                for idx in indices
                if isinstance(idx, int) and 1 <= idx <= len(raw_titles)
            ]
        except Exception as e:
            if "429" in str(e) and len(_api_keys) > 1:
                _current_key_idx = (_current_key_idx + 1) % len(_api_keys)
            time.sleep(5 * (attempt + 1))
    return raw_titles[:7]


def _summarize_with_gemini(topik: str, raw_texts: list) -> list:
    global _current_key_idx
    client = _get_client()
    if not client:
        return [" ".join(raw_texts)[:2000]]

    combined_text = "\n\n---\n\n".join(raw_texts)[:8000]
    prompt = f"""Rangkum teks berikut jadi bahan konten.
Topik: {topik}

TEKS:
{combined_text}

OUTPUT: JSON array string. ["Poin 1", "Poin 2", "Poin 3", "Ringkasan naratif 2 paragraf..."]
- 3-5 poin fakta kunci.
- Item terakhir: ringkasan naratif (min 100 kata).
- Bahasa Indonesia."""

    for attempt in range(3):
        try:
            _throttle()
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json"
                ),
            )
            text = response.text.strip()
            if text.startswith("```json"):
                text = text[7:-3].strip()
            elif text.startswith("```"):
                text = text[3:-3].strip()

            facts = json.loads(text)
            if isinstance(facts, list) and len(facts) >= 2:
                return [str(f).strip() for f in facts]
        except Exception as e:
            if "429" in str(e) and len(_api_keys) > 1:
                _current_key_idx = (_current_key_idx + 1) % len(_api_keys)
                print(f"      🔄 Pindah API Key ke-{_current_key_idx + 1}")
            time.sleep(5 * (attempt + 1))
    return [" ".join(raw_texts)[:2000]]


def get_next_monday() -> date:
    today = date.today()
    return today + timedelta(days=(7 - today.weekday()))


def _get_tavily():
    key = os.environ.get("TAVILY_API_KEY")
    return TavilyClient(api_key=key) if key else None


def main():
    print("🕵️ [RESEARCHER] Memulai riset cerdas...")
    start_date = get_next_monday()
    num_days = 7
    print(f"📅 Target: 7 hari mulai {start_date.isoformat()}.")

    brands = db.get_active_brands()
    if not brands:
        return

    for brand in brands:
        brand_name = brand["brand_name"]
        brand_id = brand["id"]
        persona = brand["persona_prompt"]
        tg_token = brand["tg_bot_token"]
        tg_chat = brand["tg_chat_id"]
        engine_name = brand.get("engine", "tech_bapak")

        print(f"\n--- Meriset untuk Brand: {brand_name} ({engine_name}) ---")
        tavily_client = _get_tavily()
        if not tavily_client:
            continue

        history = db.get_recent_content_history(brand_id)
        past_topics = history.get("topics", [])
        unique_candidates = []

        kategori = (
            "true_mystery" if engine_name == "urban_stories" else "info_teknologi"
        )
        EV_CATS = EVERGREEN_URBAN if engine_name == "urban_stories" else EVERGREEN_TECH
        target_evergreen = 3 if engine_name == "tech_bapak" else 4

        # 1. CARI EVERGREEN DULU
        print(f"   🌲 Mencari {target_evergreen} topik Evergreen...")
        cats = random.sample(EV_CATS, k=min(target_evergreen, len(EV_CATS)))
        for cat in cats:
            try:
                res = tavily_client.search(
                    query=f"how does {cat} work massive scale", max_results=3
                )
                for r in res.get("results", []):
                    title = r.get("title", "").split(" - ")[0].strip()
                    if len(title) < 10 or any(
                        difflib.SequenceMatcher(
                            None, title.lower(), old.lower()
                        ).ratio()
                        > 0.6
                        for old in past_topics
                    ):
                        continue
                    if any(title == c["topik"] for c in unique_candidates):
                        continue

                    title_id = _translate_to_id(title)
                    unique_candidates.append(
                        {
                            "topik": title_id,
                            "fakta_awal": r.get("content", ""),
                            "sumber_awal": r.get("url", ""),
                        }
                    )
                    print(f"      🌲 {title_id[:50]}...")
                    break
            except Exception:
                pass

        # 2. CARI BERITA (Sisa)
        sisa = num_days - len(unique_candidates)
        print(f"   📰 Mencari {sisa} topik berita...")
        base_query = (
            "kisah misteri nyata atau urban legend"
            if engine_name == "urban_stories"
            else "teknologi terbaru"
        )
        try:
            search_topics = tavily_client.search(query=base_query, max_results=15)
            raw_results = search_topics.get("results", [])
            raw_titles = [
                r.get("title", "").split(" - ")[0].split(" | ")[0].strip()
                for r in raw_results
                if len(r.get("title", "")) >= 10
            ]

            filtered_titles = _filter_topics_with_gemini(
                brand_name, persona, raw_titles
            )
            for r in raw_results:
                if len(unique_candidates) >= num_days:
                    break
                title = r.get("title", "").split(" - ")[0].split(" | ")[0].strip()
                if title not in filtered_titles or any(
                    title == c["topik"] for c in unique_candidates
                ):
                    continue
                if any(
                    difflib.SequenceMatcher(None, title.lower(), old.lower()).ratio()
                    > 0.6
                    for old in past_topics
                ):
                    continue

                unique_candidates.append(
                    {
                        "topik": title,
                        "fakta_awal": r.get("content", ""),
                        "sumber_awal": r.get("url", ""),
                    }
                )
        except Exception:
            pass

        # 3. PAKSA PENUHI JIKA MASIH KURANG
        while len(unique_candidates) < num_days:
            cat = random.choice(EV_CATS)
            try:
                res = tavily_client.search(query=f"{cat} explanation", max_results=3)
                for r in res.get("results", []):
                    title = r.get("title", "").split(" - ")[0].strip()
                    if len(title) < 10 or any(
                        title == c["topik"] for c in unique_candidates
                    ):
                        continue
                    title_id = _translate_to_id(title)
                    unique_candidates.append(
                        {
                            "topik": title_id,
                            "fakta_awal": r.get("content", ""),
                            "sumber_awal": r.get("url", ""),
                        }
                    )
                    break
            except Exception:
                break

        random.shuffle(unique_candidates)
        ideas_to_insert = []

        for i in range(num_days):
            target_date = start_date + timedelta(days=i)
            candidate = unique_candidates[i]
            topik_terpilih = candidate["topik"]

            print(
                f"   🔍 Mendalami: '{topik_terpilih[:40]}...' ({target_date.isoformat()})"
            )
            try:
                deep_search = tavily_client.search(
                    query=topik_terpilih, max_results=4, search_depth="advanced"
                )
                results = deep_search.get("results", [])
                raw_texts = [r.get("content", "") for r in results if r.get("content")]
                sumber_urls = [r.get("url") for r in results if r.get("url")]

                print(f"      🧠 Merangkum...")
                fakta_inti = _summarize_with_gemini(topik_terpilih, raw_texts)

                ideas_to_insert.append(
                    {
                        "brand_id": brand_id,
                        "tanggal_rencana": target_date.isoformat(),
                        "kategori": kategori,
                        "topik_kasar": topik_terpilih,
                        "fakta_inti": fakta_inti,
                        "sumber_urls": list(set(sumber_urls)),
                        "status": "pending",
                    }
                )
                print(f"      ✅ Berhasil.")
            except Exception as e:
                print(f"      ❌ Gagal: {e}")

        if ideas_to_insert:
            try:
                dates = [idea["tanggal_rencana"] for idea in ideas_to_insert]
                db.supabase.table("content_ideas").delete().eq(
                    "brand_id", brand_id
                ).in_("tanggal_rencana", dates).execute()
                db.supabase.table("content_ideas").insert(ideas_to_insert).execute()
                print(f"   ✅ {len(ideas_to_insert)} ide disimpan.")
                tg_bot.send_text_message(
                    tg_token,
                    tg_chat,
                    f"🕵️ <b>Riset Selesai ({brand_name})</b>\n{len(ideas_to_insert)} topik siap.",
                )
            except Exception as e:
                print(f"   ❌ Gagal simpan DB: {e}")

    print("\n🎉 [RESEARCHER] Selesai!")


if __name__ == "__main__":
    main()
