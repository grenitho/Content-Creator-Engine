# src/engine.py
import difflib
import json
import os
import random
import re
import time
from collections import Counter
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field, ValidationError
from tavily import TavilyClient

from . import dedup, openers, seo, trends

load_dotenv()

# ==========================================
# KONFIGURASI API & MODEL
# ==========================================
api_key = os.environ.get("GEMINI_API_KEY")
api_key_2 = os.environ.get("GEMINI_API_KEY_2")
api_key_3 = os.environ.get("GEMINI_API_KEY_3")
api_key_4 = os.environ.get("GEMINI_API_KEY_4")

_api_keys = [k for k in (api_key, api_key_2, api_key_3, api_key_4) if k]
if not _api_keys:
    raise ValueError("❌ Error: Tidak ada GEMINI_API_KEY yang diset!")

_current_key_idx = 0


def _get_client():
    global _current_key_idx
    return genai.Client(api_key=_api_keys[_current_key_idx])


client = _get_client()

MODEL_NAME = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
GEMINI_MIN_INTERVAL_SEC = float(os.environ.get("GEMINI_MIN_INTERVAL_SEC") or "4")
API_MAX_RETRIES = 6
API_RETRY_BASE_SEC = 8
MAX_ATTEMPTS = 5

tavily_api_key = os.environ.get("TAVILY_API_KEY")
tavily_client = TavilyClient(api_key=tavily_api_key) if tavily_api_key else None


class GenerationError(RuntimeError):
    pass


# ==========================================
# ATURAN STRUKTUR UMUM
# ==========================================
MIN_TWEETS, MAX_TWEETS = 5, 10
MAX_TWEETS_HARD = MAX_TWEETS + 2
TWEET_HARD_MAX_CHARS = 275
TWEET_HARD_MIN_CHARS = 70
TWEET_LAST_MIN_CHARS = 60
TWEET_SOFT_MIN_AVG = 100
TWEET_TARGET_MIN = 110
TWEET_SIMILARITY_LIMIT = 0.75
CAPTION_MAX_CHARS = 1000


# ==========================================
# SKEMA OUTPUT (DIGABUNG)
# ==========================================
class CarouselDay(BaseModel):
    tanggal: str = Field(description="YYYY-MM-DD")
    kategori: str = Field(description="Kategori hari ini.")
    judul_cover: str = Field(
        description="Headline besar cover. 3-8 kata, HURUF KAPITAL, tanpa tanda baca, TANPA ANGKA. HARUS dibuat dari Fakta Inti."
    )
    kata_kunci_seo: List[str] = Field(
        description="2-4 frasa SEO, frasa pertama di awal caption."
    )
    fakta_inti: List[str] = Field(description="4-7 fakta konkret sebagai dasar konten.")
    bagian_slide: List[str] = Field(
        description="1 sampai 4 item saja. JANGAN LEBIH DARI 4."
    )
    slide_texts: List[str] = Field(
        description="Urutan: hook, awal, penjelasan, bagian, penutup."
    )
    caption_isi: str = Field(
        description="Caption maks 650 karakter, memuat SEO, tanpa hashtag."
    )
    hashtag_topik: List[str] = Field(description="2-3 hashtag spesifik (tanpa #).")

    # Field Spesifik Tech
    momen_narator: Optional[str] = Field(default=None, description="Sudut masuk tech.")
    sumber_urls: List[str] = Field(
        default_factory=list, description="URL sumber info_terkini."
    )

    # Field Spesifik Story/Urban
    asal_kisah: Optional[str] = Field(
        default=None, description="Nama kisah/legenda/kasus nyata + lokasi/tahun."
    )


class CarouselBatch(BaseModel):
    hari: List[CarouselDay]


class ThreadResult(BaseModel):
    istilah_dijelaskan: List[str] = Field(default_factory=list)
    tweets: List[str]


class SceneItem(BaseModel):
    frasa_slide: str
    narrator_tampil: bool = False
    ekspresi_narator: str = ""
    adegan: str
    photo_query: str = ""


class SceneResult(BaseModel):
    slides: List[SceneItem]


# ==========================================
# PROFIL ENGINE (KONFIGURASI PER TIPE)
# ==========================================
ENGINE_PROFILES = {
    "tech": {
        "name": "Bapak Gaptek (Tech)",
        "arcs": [
            {
                "name": "penasaran_dulu",
                "hook": "satu hal kecil yang bikin narator mengernyit",
                "awal": "apa yang tadinya dia kira",
                "reveal": "apa yang sebenarnya terjadi",
            },
            {
                "name": "kejadian_dulu",
                "hook": "momen kejadian/kesalahan konyol",
                "awal": "akibat dari 'belum tahu'",
                "reveal": "ada fitur/cara yang mencegah",
            },
            {
                "name": "fakta_mengejutkan",
                "hook": "satu fakta spesifik",
                "awal": "apa yang narator lakukan",
                "reveal": "kenapa itu terjadi",
            },
            {
                "name": "dulu_vs_sekarang",
                "hook": "cara lama yang ribet",
                "awal": "ribetnya cara lama",
                "reveal": "ada cara yang lebih simpel",
            },
        ],
        "rules": "Fokus pada edukasi, cara kerja, atau tips. Bahasa lisan sehari-hari. POV opsional.",
        "style_anchor": ", realistic editorial photograph, natural lighting, true-to-life colors and textures, shallow depth of field, documentary feel, no text, no watermarks, no logos, generous empty space in the lower third of the frame for text overlay",
        "thread_style": ", realistic editorial photograph, natural lighting, true-to-life colors, landscape 16:9, no text, no watermarks, no logos",
    },
    "story": {
        "name": "Urban Stories (Horor)",
        "arcs": [
            {
                "name": "jejak_misteri",
                "hook": "satu kejadian aneh atau kesaksian awal",
                "awal": "kronologi awal kejadian",
                "reveal": "titik di mana keanehan memuncak",
            },
            {
                "name": "fakta_di_balik_mitos",
                "hook": "satu mitos terkenal",
                "awal": "asal-usul mitos",
                "reveal": "fakta nyata di baliknya",
            },
            {
                "name": "investigasi_buntu",
                "hook": "satu teka-teki kasus nyata",
                "awal": "detail kejadian awal",
                "reveal": "teori paling masuk akal",
            },
            {
                "name": "larangan_dan_kutukan",
                "hook": "satu larangan turun-temurun",
                "awal": "asal-usul larangan",
                "reveal": "kejadian yang membuktikan",
            },
        ],
        "rules": "Ceritakan urban legend/mitos nyata. Bahasa serius, atmosferik, tanpa gore. Gunakan kata 'mitos', 'legenda', 'dilaporkan'.",
        "style_anchor": ", analog 35mm film photograph, found footage horror aesthetic, heavy film grain, desaturated muted color palette, low-key lighting, deep shadows, thick fog, slight vignette, shot from a distance, no text, no watermarks, generous empty dark space in the lower third of the frame for text overlay",
        "thread_style": ", analog 35mm film photograph, found footage horror aesthetic, heavy film grain, desaturated muted color palette, low-key lighting, deep shadows, thick fog, slight vignette, shot from a distance, wide cinematic 16:9 landscape composition, no text, no watermarks",
    },
}


# ==========================================
# VALIDASI ANGKA (Anti-Halusinasi)
# ==========================================
def _extract_numbers(text: str) -> set:
    if not text:
        return set()

    # Normalisasi: hapus titik ribuan (1.600.000 -> 1600000)
    text = re.sub(r"\.(?=\d{3})", "", text)

    results = set()
    # Cari angka + unit
    pattern = r"(\d+(?:,\d+)?)\s*(juta|miliar|triliun|ribu|persen)?"

    for m in re.finditer(pattern, text.lower()):
        num_str = m.group(1).replace(",", ".")
        unit = (m.group(2) or "").lower()

        try:
            num = float(num_str)
        except ValueError:
            continue

        if unit == "juta":
            num *= 1_000_000
        elif unit == "miliar":
            num *= 1_000_000_000
        elif unit == "triliun":
            num *= 1_000_000_000_000
        elif unit == "ribu":
            num *= 1_000
        elif unit == "persen":
            results.add(f"{num}%")
            continue

        results.add(str(int(num)))

    return results


def _validate_numbers(day: CarouselDay, fakta_inti: List[str]) -> List[str]:
    errors = []

    # 1. Judul TIDAK BOLEH ada angka sama sekali
    if re.search(r"\d", day.judul_cover):
        errors.append(
            f"Judul cover tidak boleh memuat angka: '{day.judul_cover}'. Ganti dengan kata (misal: 'jutaan', 'ribuan')."
        )

    # 2. Bandingkan angka di slide & caption dengan fakta
    fakta_blob = " ".join(fakta_inti)
    angka_sah = _extract_numbers(fakta_blob)

    for i, slide in enumerate(day.slide_texts, 1):
        angka_slide = _extract_numbers(slide)
        angka_asing = angka_slide - angka_sah
        if angka_asing:
            errors.append(
                f"Slide {i} memuat angka yang tidak ada di fakta: {angka_asing}"
            )

    angka_cap = _extract_numbers(day.caption_isi)
    angka_asing_cap = angka_cap - angka_sah
    if angka_asing_cap:
        errors.append(
            f"Caption memuat angka yang tidak ada di fakta: {angka_asing_cap}"
        )

    return errors


# ==========================================
# FUNGSI UTAMA (Dipanggil oleh Writer)
# ==========================================
def _call_gemini_with_rotation(
    prompt: str, schema, temperature: float, system_instruction: str = None
):
    """Panggil Gemini dengan rotasi key Round-Robin (merata)."""
    global _current_key_idx
    for attempt in range(len(_api_keys)):
        current_idx = _current_key_idx
        _current_key_idx = (_current_key_idx + 1) % len(_api_keys)

        client = genai.Client(api_key=_api_keys[current_idx])

        try:
            config_args = {
                "response_mime_type": "application/json",
                "response_schema": schema,
                "temperature": temperature,
                "automatic_function_calling": types.AutomaticFunctionCallingConfig(
                    disable=True
                ),
            }
            if system_instruction:
                config_args["system_instruction"] = system_instruction

            response = client.models.generate_content(
                model=MODEL_NAME,
                contents=prompt,
                config=types.GenerateContentConfig(**config_args),
            )
            return response.text
        except Exception as e:
            print(f"      ⚠️ Gemini (Key {current_idx+1}) gagal: {str(e)[:100]}")
            time.sleep(2)
    return None


def generate_script_from_facts(
    brand_name: str,
    persona_prompt: str,
    target_date: date,
    topik: str,
    fakta_inti: List[str],
    sumber_urls: List[str],
    kategori: str,
    engine_profile: str = "tech",
    previous_topics: Optional[List[str]] = None,
    previous_visual_objects: Optional[List[str]] = None,
    previous_closings: Optional[List[str]] = None,
    brand_config: Optional[dict] = None,
) -> Dict[str, Any]:

    profile = ENGINE_PROFILES.get(engine_profile, ENGINE_PROFILES["tech"])

    try:
        _seo_hints = seo.suggest(topik, max_results=8)
    except Exception:
        _seo_hints = []
    _seo_block = ""
    if _seo_hints:
        _seo_block = "\n\nFRASA PENCARIAN NYATA (Google Suggest):\n" + "\n".join(
            f'- "{h}"' for h in _seo_hints
        )

    system_prompt = f"""Kamu menulis untuk akun "{brand_name}".
KARAKTER BRAND: {persona_prompt}
GAYA VISUAL: {profile['rules']}

DILARANG KERAS:
1. Mengarang fakta baru. HANYA gunakan fakta dari blok DATA FAKTA MUTLAK.
2. Memakai klise AI: "menariknya", "di balik layar", "tak hanya itu", "perkembangan pesat", "di era digital".
3. Membuka slide 1 dengan: "banyak orang", "sebagian orang", "di zaman", "seiring".

ATURAN JUDUL:
ABAIKAN judul topik mentah: '{topik}'.
Buat judul konten (field `judul_cover`) 100% BERDASARKAN Fakta Inti.
DILARANG menulis ANGKA (0-9) di judul_cover. Ganti angka dengan kata (misal: "jutaan", "ribuan", "sebagian besar").

INSTRUKSI OUTPUT:
Kembalikan JSON objek sesuai skema CarouselDay.
- {profile['arcs'][0]['hook']} untuk slide 1.
- ATURAN KAKU: Jumlah `slide_texts` WAJIB 5 sampai 8 slide. JANGAN LEBIH DARI 8. 
  Jika fakta terlalu banyak, RANGKUM atau pilih yang paling penting. 
  Jangan memecah satu gagasan menjadi beberapa slide.
- Caption maks 650 karakter, memuat SEO.
{_seo_block}
"""

    user_prompt = f"""Tanggal: {target_date.isoformat()}
Kategori: {kategori}

=== DATA FAKTA MUTLAK ===
{chr(10).join(f"- {f}" for f in fakta_inti)}

=== SUMBER (Hanya referensi, jangan dijadikan judul) ===
{', '.join(sumber_urls)}
"""

    day = None
    for attempt in range(3):
        try:
            response_text = _call_gemini_with_rotation(
                prompt=user_prompt,
                schema=CarouselDay,
                temperature=0.8,
                system_instruction=system_prompt,
            )
            if not response_text:
                raise Exception("Gagal mendapatkan respons dari semua API Key")
            day = CarouselDay.model_validate_json(response_text)

            num_errors = _validate_numbers(day, fakta_inti)
            if num_errors:
                print(f"      ⚠️ Validasi angka gagal: {num_errors[0]}")
                user_prompt += f"\n\nPERBAIKAN WAJIB: {', '.join(num_errors)}. Gunakan HANYA angka dari fakta."
                day = None
                continue

            break
        except Exception as e:
            print(f"      ⚠️ Gemini gagal (percobaan {attempt+1}/3): {str(e)[:100]}")
            time.sleep(5)

    if not day:
        raise GenerationError(
            "Gagal generate carousel setelah 3 percobaan. Cek log validasi."
        )

    day.tanggal = target_date.isoformat()
    day.slide_texts = [
        re.sub(r"[^\w\s.,!?;:\-\'\"]", "", s).strip() for s in day.slide_texts
    ]

    if engine_profile == "story" and not day.asal_kisah:
        day.asal_kisah = day.judul_cover
    if engine_profile == "tech" and not day.momen_narator:
        day.momen_narator = day.judul_cover

    # ==========================================
    # TAHAP 2: SCENES (Dengan Retry)
    # ==========================================
    # Buat daftar slide lengkap: judul_cover + slide isi
    slides_for_scene = [day.judul_cover] + day.slide_texts

    scene_prompt = f"""Buat adegan gambar untuk {len(slides_for_scene)} slide berikut:
{chr(10).join(f"{i+1}. {s}" for i, s in enumerate(slides_for_scene))}

Slide 1 adalah JUDUL COVER, buat adegan yang paling ikonik, dramatis, dan mewakili keseluruhan topik.
Slide 2 dst adalah isi, buat adegan yang sinkron dengan teks masing-masing.

Kembalikan JSON SceneResult (slides array). 
Setiap adegan 12-30 kata bahasa Inggris.
"""
    scenes = []
    for attempt in range(3):
        try:
            res_text = _call_gemini_with_rotation(
                prompt=scene_prompt, schema=SceneResult, temperature=0.9
            )
            if not res_text:
                raise Exception("Gagal mendapatkan scenes")
            scenes = SceneResult.model_validate_json(res_text).slides
            break
        except Exception as e:
            print(
                f"      ⚠️ Gagal generate scenes (percobaan {attempt+1}/3): {str(e)[:100]}"
            )
            time.sleep(5)

    # Fallback Scenes (Jika 3 kali gagal ATAU jumlahnya tidak sinkron)
    if not scenes or len(scenes) != len(slides_for_scene):
        print("      ⚠️ Fallback Scenes: Membuat prompt gambar standar.")
        scenes = [
            SceneItem(
                frasa_slide=s[:30],
                adegan=f"A cinematic documentary shot illustrating {topik}",
                photo_query=topik,
            )
            for s in slides_for_scene
        ]

    image_prompts = []
    photo_queries = []
    for s in scenes:
        adegan = s.adegan
        if engine_profile == "tech" and s.narrator_tampil:
            adegan = f"a realistic photo of an Indonesian man in his 40s-50s, gray hair, round black-framed glasses, thick gray mustache, wearing a brown striped collared polo shirt, {s.ekspresi_narator}, {adegan}"

        image_prompts.append(adegan.strip().rstrip(".,; ") + profile["style_anchor"])
        photo_queries.append(s.photo_query or topik)

    # ==========================================
    # TAHAP 3: THREAD (Dengan Retry & Fallback)
    # ==========================================
    thread_prompt = f"""Buat thread Twitter 6-8 tweet untuk topik: {day.judul_cover}
Fakta: {chr(10).join(fakta_inti)}
Jangan salin teks slide. Akhiri dengan pertanyaan ringan.
Kembalikan JSON ThreadResult (istilah_dijelaskan, tweets).
"""
    tweets = []
    for attempt in range(3):
        try:
            res_text = _call_gemini_with_rotation(
                prompt=thread_prompt, schema=ThreadResult, temperature=0.85
            )
            if not res_text:
                raise Exception("Gagal mendapatkan thread")
            tweets = ThreadResult.model_validate_json(res_text).tweets
            break
        except Exception as e:
            print(
                f"      ⚠️ Gagal generate thread (percobaan {attempt+1}/3): {str(e)[:100]}"
            )
            time.sleep(5)

    # Fallback Thread (Jika 3 kali gagal)
    if not tweets:
        print("      ⚠️ Fallback Thread: Menggunakan potongan slide.")
        tweets = [
            s for s in day.slide_texts[:6]
        ]  # Ambil 6 slide pertama sebagai thread sederhana

    taglines = (
        brand_config.get("taglines", ["Tetap produktif."])
        if brand_config
        else ["Tetap produktif."]
    )
    hashtags = brand_config.get("hashtags", {}) if brand_config else {}
    tagline = taglines[target_date.toordinal() % len(taglines)]
    tags = "#" + " #".join(day.hashtag_topik) if day.hashtag_topik else ""
    caption_final = f"{day.caption_isi.strip()}\n\n{tagline}\n\n{tags}"

    return {
        "tanggal": day.tanggal,
        "topik": day.judul_cover,
        "caption": caption_final,
        "slide_texts": [day.judul_cover] + day.slide_texts,
        "image_prompts": image_prompts,
        "photo_queries": photo_queries,
        "thread_script": "\n\n".join(
            f"[TWEET {i}] {t}" for i, t in enumerate(tweets, 1)
        ),
        "thread_image_prompt": image_prompts[0] if image_prompts else None,
        "slide_schema_version": 2,
        "kategori": kategori,
        "arc_name": "engine_v3",
        "sumber_urls": sumber_urls,
        "kata_kunci_seo": day.kata_kunci_seo,
        "thread_tweets": tweets,
        "image_scenes": [s.adegan for s in scenes],
    }
