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
SLIDE_MAX_CHARS = 290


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

    ajakan_caption: str = Field(
        default="",
        description="Kalimat penutup caption yang mengajak interaksi (tanpa hashtag).",
    )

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


# --- Skema adegan terstruktur (alur "art director", dipakai profil tech) ---
class DirectedScene(BaseModel):
    frasa_slide: str = Field(default="", description="Inti slide dalam 3-6 kata.")
    jenis_visual: str = Field(
        default="foto", description="Salah satu: foto | cutaway | skema | proses"
    )
    subjek: str = Field(
        description="OBJEK UTAMA yang harus terlihat, spesifik: bentuk, bahan, warna, komponen (Inggris)."
    )
    detail: str = Field(
        default="",
        description="Detail permukaan konkret: bahan, tekstur, warna, keausan, jumlah, ukuran relatif (Inggris).",
    )
    aksi: str = Field(
        default="",
        description="Apa yang sedang terjadi / bagian mana yang disorot (Inggris).",
    )
    komposisi: str = Field(
        default="",
        description="Penataan ruang: apa di depan/tengah/belakang, kiri/kanan, ruang kosong (Inggris).",
    )
    latar: str = Field(default="", description="Lokasi/latar belakang (Inggris).")
    kamera: str = Field(
        default="",
        description="Sudut + lensa + framing, mis. 'macro 100mm, top-down view'.",
    )
    cahaya: str = Field(
        default="", description="Pencahayaan, mis. 'soft window light'."
    )
    kata_wajib: List[str] = Field(
        default_factory=list,
        description="2-4 kata benda Inggris yang HARUS terlihat jelas di gambar.",
    )
    photo_query: str = Field(
        default="", description="Kueri pencarian foto stok (Inggris)."
    )


class DirectedSceneResult(BaseModel):
    gaya_umum: str = Field(
        default="",
        description="Satu frasa palet warna + mood yang konsisten untuk semua slide.",
    )
    slides: List[DirectedScene]


# ==========================================
# PROFIL ENGINE (KONFIGURASI PER TIPE)
# ==========================================
ENGINE_PROFILES = {
    "tech": {
        "name": "Bapak Gaptek (Tech)",
        # Arc INFORMATIF: dipilih bergilir menurut tanggal agar pembuka tiap hari tidak seragam.
        "arcs": [
            {
                "name": "fakta_spesifik",
                "hook": "satu fakta spesifik atau angka nyata yang mengejutkan tentang benda ini",
                "awal": "mengapa fakta itu terasa janggal atau jarang disadari pengguna",
                "reveal": "mekanisme atau penyebab teknis di baliknya dengan analogi sederhana",
            },
            {
                "name": "salah_kaprah",
                "hook": "satu anggapan keliru yang sering dipercaya orang awam",
                "awal": "mengapa anggapan itu tampak masuk akal di keseharian",
                "reveal": "fakta sebenarnya dan cara kerja alat yang sesungguhnya",
            },
            {
                "name": "pertanyaan_sehari_hari",
                "hook": "satu kejanggalan konkret dari benda yang sering dipakai di rumah/jalan",
                "awal": "jawaban singkat yang langsung menohok inti masalah",
                "reveal": "urutan proses atau komponen di balik kejadian tersebut",
            },
            {
                "name": "dulu_vs_sekarang",
                "hook": "cara lama yang merepotkan atau batas kemampuan alat generasi lama",
                "awal": "keterbatasan atau risiko yang dulu sering terjadi",
                "reveal": "solusi pintar yang tertanam di perangkat modern sekarang",
            },
        ],
        "rotate_arcs": True,
        "no_first_person": True,
        "rules": "Fokus pada edukasi, cara kerja, atau tips. Bahasa lisan sehari-hari yang rapi. Informatif murni, tanpa POV pribadi.",
        "use_narrator_image": False,
        "closing": "interactive",
        "visual_kinds": {
            "foto": "photorealistic editorial photograph, true-to-life colors and textures, shallow depth of field",
            "cutaway": "photorealistic 3D cutaway render, crisp technical detail",
            "skema": "clean flat technical schematic illustration, simple bold shapes, uncluttered",
            "proses": "clear isometric 3D process illustration, uncluttered",
        },
        "style_tail": ", no text, no letters, no numbers, no labels, no watermarks, no logos, generous empty space in the lower third of the frame for text overlay",
        "thread_tail": ", wide landscape 16:9 composition, no text, no letters, no numbers, no watermarks, no logos",
        "style_anchor": ", realistic editorial photograph, natural lighting, true-to-life colors and textures, shallow depth of field, documentary feel, no text, no watermarks, no logos, generous empty space in the lower third of the frame for text overlay",
        "thread_style": ", realistic editorial photograph, natural lighting, true-to-life colors, landscape 16:9, no text, no watermarks, no logos",
    },
    "story": {
        "name": "Urban Stories (Horor)",
        "arcs": [
            {
                "name": "jejak_misteri",
                "hook": "pertanyaan menakutkan, larangan, atau fakta mustahil di lokasi tersebut (TANPA tahun di awal)",
                "awal": "kronologi awal sebelum keanehan terjadi",
                "reveal": "titik di mana kejanggalan memuncak dan jejak yang tersisa",
            },
            {
                "name": "fakta_di_balik_mitos",
                "hook": "satu mitos atau larangan terkenal yang ditakuti warga setempat",
                "awal": "asal-usul kemunculan kisah tersebut dari catatan sejarah/warga",
                "reveal": "fakta nyata atau peristiwa kelam yang melatarbelakanginya",
            },
            {
                "name": "investigasi_buntu",
                "hook": "satu teka-teki kasus nyata yang belum terpecahkan hingga kini",
                "awal": "detail lokasi, waktu kejadian, dan bukti terakhir yang ditemukan",
                "reveal": "kejanggalan utama yang membuat penyelidikan menemui jalan buntu",
            },
            {
                "name": "larangan_dan_kutukan",
                "hook": "satu pantangan turun-temurun di sebuah lokasi spesifik",
                "awal": "cerita di balik aturan tak tertulis yang dipatuhi warga",
                "reveal": "kejadian nyata yang membuat lokasi itu terus dikenang",
            },
        ],
        "rotate_arcs": True,
        "no_first_person": True,
        "rules": (
            "Ceritakan urban legend/mitos/kasus nyata dengan sudut pandang narator dokumenter orang ketiga. "
            "Bahasa serius, atmosferik, mencekam namun tetap faktual dan tanpa gore. "
            "Gunakan kata seperti 'dilaporkan', 'menurut catatan', 'kisah yang beredar'. "
            "DILARANG bahasa promosi/brosur wisata seperti 'menghadirkan', 'meramaikan', 'sorotan', 'warisan budaya'."
        ),
        "closing": "story_reflection",
        "style_anchor": ", analog 35mm film photograph, found footage horror aesthetic, heavy film grain, desaturated muted color palette, low-key lighting, deep shadows, thick fog, slight vignette, shot from a distance, no people, no faces, no text, no numbers, no watermarks, generous empty dark space in the lower third of the frame for text overlay",
        "thread_style": ", analog 35mm film photograph, found footage horror aesthetic, heavy film grain, desaturated muted color palette, low-key lighting, deep shadows, thick fog, slight vignette, shot from a distance, wide cinematic 16:9 landscape composition, no people, no faces, no text, no numbers, no watermarks",
    },
}


# ==========================================
# VALIDASI ANGKA (Anti-Halusinasi)
# ==========================================
def _extract_numbers(text: str) -> set:
    if not text:
        return set()

    text = re.sub(r"\.(?=\d{3})", "", text)

    results = set()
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

    if re.search(r"\d", day.judul_cover):
        errors.append(
            f"Judul cover tidak boleh memuat angka: '{day.judul_cover}'. Ganti dengan kata (misal: 'jutaan', 'ribuan')."
        )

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
# PENUTUP INTERAKTIF & GAYA NARASI
# ==========================================
GEN_TEXT_ATTEMPTS = int(os.environ.get("GEN_TEXT_ATTEMPTS") or "4")

AJAKAN_TYPES = [
    {
        "key": "minta_topik",
        "desc": "Ajak audiens menulis di komentar teknologi/benda apa yang bikin mereka penasaran, supaya dibahas di konten berikutnya.",
        "contoh": "Teknologi apa yang bikin Anda penasaran? Tulis di komentar, nanti kita bahas.",
    },
    {
        "key": "pertanyaan_pengalaman",
        "desc": "Tanyakan kebiasaan/pengalaman audiens yang berhubungan LANGSUNG dengan topik hari ini.",
        "contoh": "Terakhir kali Anda mengecek hal ini kapan? Ceritakan di komentar.",
    },
    {
        "key": "pilih_berikutnya",
        "desc": "Beri dua pilihan topik teknologi berikutnya (sebut dua benda nyata) dan minta audiens memilih di komentar.",
        "contoh": "Mau bahas yang mana dulu, AC atau kulkas? Pilih di komentar.",
    },
    {
        "key": "tebak_ringan",
        "desc": "Beri tebakan atau teka-teki ringan terkait topik hari ini dan minta audiens menebak di komentar.",
        "contoh": "Menurut Anda, bagian mana yang paling cepat aus? Tebak di komentar.",
    },
]

_CLOSING_BANNED = re.compile(
    r"\b(?:follow|ikuti|subscribe|gaptek)\b|bikin bingung", re.IGNORECASE
)
_CLOSING_INTERACT = re.compile(
    r"\?|\b(?:komen|komentar|tulis|ceritakan|ceritain|kasih tahu|beri tahu|bilang|pilih|tebak|bahas|jawab)\b",
    re.IGNORECASE,
)
_STORY_PROMO_WORDS = re.compile(
    r"\b(?:menghadirkan|meramaikan|sorotan|warisan budaya|destinasi wisata)\b",
    re.IGNORECASE,
)
CLOSING_SLIDE_MAX_CHARS = 180
CLOSING_CAPTION_MAX_CHARS = 150
CLOSING_SIMILARITY_LIMIT = 0.7

_FIRST_PERSON = re.compile(r"\b(?:saya|aku|gue|gua|gw|kami)\b", re.IGNORECASE)
_FIRST_PERSON_OPENER = re.compile(
    r"(?:^|[.!?]\s+)(?:baru\s+(?:ngeh|tahu|tau|paham|sadar)|awalnya\s+(?:kira|mengira|sempat\s+mengira))\b",
    re.IGNORECASE,
)


_SLANG_AFTER_GUA = {
    "gak", "nggak", "ga", "enggak", "mau", "lagi", "udah", "sudah",
    "sih", "nih", "dong", "deh", "tuh", "kan", "aja", "doang", "mah",
    "bisa", "punya", "tau", "tahu", "kira", "rasa", "bilang", "lihat",
    "denger", "dengar", "pernah", "belum", "blom", "emang", "memang",
}

def _is_cave_noun_gua(text: str, match_start: int, match_end: int) -> bool:
    matched = text[match_start:match_end].strip()
    if matched[:1].isupper():
        return True
    next_m = re.match(r"[^A-Za-z]*([A-Za-z]+)", text[match_end:])
    next_w = next_m.group(1).lower() if next_m else ""
    return next_w not in _SLANG_AFTER_GUA

def _first_person_hits(items) -> List[str]:
    """items: [(label, teks)]. Return daftar pelanggaran (maks 5) untuk umpan balik ke Gemini."""
    hits: List[str] = []
    for label, t in items:
        txt = t or ""
        m = None
        for _cand in list(_FIRST_PERSON.finditer(txt)) + list(_FIRST_PERSON_OPENER.finditer(txt)):
            if _cand.group(0).strip().lower() == "gua" and _is_cave_noun_gua(txt, _cand.start(), _cand.end()):
                continue
            m = _cand
            break
        if m:
            hits.append(
                f"{label} memuat orang pertama ('{m.group(0).strip()}'): \"{(t or '')[:70]}...\""
            )
    return hits[:5]


def _validate_no_first_person(day: "CarouselDay") -> List[str]:
    items = [(f"Slide {i + 2}", t) for i, t in enumerate(day.slide_texts)]
    items += [("caption_isi", day.caption_isi), ("ajakan_caption", day.ajakan_caption)]
    return _first_person_hits(items)


def _validate_slide_pacing(day: "CarouselDay", is_story: bool = False) -> List[str]:
    """Pastikan slide tidak kepanjangan (wall of text) dan Urban Stories bebas bahasa brosur."""
    errors: List[str] = []
    if not (5 <= len(day.slide_texts) <= 8):
        errors.append(
            f"Jumlah slide_texts adalah {len(day.slide_texts)}; harus 5 sampai 8 slide."
        )
    for i, s in enumerate(day.slide_texts, 1):
        txt = (s or "").strip()
        if len(txt) > SLIDE_MAX_CHARS:
            errors.append(
                f"Slide {i} terlalu panjang ({len(txt)} karakter; maks {SLIDE_MAX_CHARS}). Ringkas jadi 2 kalimat tajam."
            )
        if is_story and _STORY_PROMO_WORDS.search(txt):
            errors.append(
                f"Slide {i} memakai kata promosi/brosur ('menghadirkan/meramaikan/sorotan/warisan budaya'). Ubah ke nada dokumenter."
            )
    if is_story and _STORY_PROMO_WORDS.search(day.caption_isi or ""):
        errors.append(
            "caption_isi memakai kata promosi/brosur; gunakan gaya penceritaan dokumenter."
        )
    return errors[:4]


def _validate_closing(
    day: "CarouselDay", previous_closings: Optional[List[str]]
) -> List[str]:
    """Pastikan penutup slide & caption benar-benar ajakan interaksi, bukan slogan, dan tidak berulang."""
    errors: List[str] = []
    last = (day.slide_texts[-1] if day.slide_texts else "").strip()
    cap = (day.ajakan_caption or "").strip()

    if not _CLOSING_INTERACT.search(last):
        errors.append(
            "Slide TERAKHIR harus berisi ajakan interaksi (pertanyaan/ajakan komentar), bukan sekadar fakta."
        )
    if len(last) > CLOSING_SLIDE_MAX_CHARS:
        errors.append(
            f"Slide terakhir {len(last)} karakter; maksimal {CLOSING_SLIDE_MAX_CHARS}."
        )
    if _CLOSING_BANNED.search(last):
        errors.append(
            "Slide terakhir memuat kata terlarang (follow/ikuti/gaptek/bikin bingung)."
        )

    if not cap:
        errors.append("ajakan_caption wajib diisi (satu kalimat ajakan interaksi).")
    else:
        if not _CLOSING_INTERACT.search(cap):
            errors.append("ajakan_caption harus berupa ajakan interaksi.")
        if len(cap) > CLOSING_CAPTION_MAX_CHARS:
            errors.append(
                f"ajakan_caption {len(cap)} karakter; maksimal {CLOSING_CAPTION_MAX_CHARS}."
            )
        if _CLOSING_BANNED.search(cap):
            errors.append(
                "ajakan_caption memuat kata terlarang (follow/ikuti/gaptek/bikin bingung)."
            )
        if (
            last
            and difflib.SequenceMatcher(None, cap.lower(), last.lower()).ratio() > 0.8
        ):
            errors.append(
                "ajakan_caption terlalu mirip dengan penutup slide; buat redaksi berbeda."
            )

    for prev in (previous_closings or [])[:12]:
        if not isinstance(prev, str) or not prev.strip():
            continue
        for label, cur in (("slide terakhir", last), ("ajakan_caption", cap)):
            if (
                cur
                and difflib.SequenceMatcher(None, cur.lower(), prev.lower()).ratio()
                > CLOSING_SIMILARITY_LIMIT
            ):
                errors.append(
                    f"{label} terlalu mirip penutup konten sebelumnya: '{prev[:60]}'."
                )
                break
    return errors[:6]


def _closing_prompt_block(
    target_date: date, previous_closings: Optional[List[str]]
) -> str:
    n = target_date.toordinal()
    slide_t = AJAKAN_TYPES[n % len(AJAKAN_TYPES)]
    cap_t = AJAKAN_TYPES[(n + 2) % len(AJAKAN_TYPES)]
    recent = [
        c.strip()[:90]
        for c in (previous_closings or [])[:6]
        if isinstance(c, str) and c.strip() and _CLOSING_INTERACT.search(c)
    ]
    avoid = ""
    if recent:
        avoid = "\n- Jangan mirip dengan penutup terbaru ini: " + " | ".join(
            f'"{c}"' for c in recent
        )
    return f"""
PENUTUP INTERAKTIF (WAJIB, akun ini tidak memakai slogan/ajakan follow):
- Slide TERAKHIR (maks {CLOSING_SLIDE_MAX_CHARS} karakter) = rangkuman sangat singkat + ajakan interaksi.
  Jenis ajakan slide: {slide_t['key']} -> {slide_t['desc']}
  Contoh gaya (jangan disalin): "{slide_t['contoh']}"
- Field `ajakan_caption` (maks {CLOSING_CAPTION_MAX_CHARS} karakter) = SATU kalimat penutup caption.
  Jenis ajakan caption: {cap_t['key']} -> {cap_t['desc']}
  Contoh gaya (jangan disalin): "{cap_t['contoh']}"
  Redaksinya HARUS berbeda dari penutup slide.
- Sapa audiens dengan "Anda". Ajakan harus terkait topik hari ini atau mengundang usulan topik berikutnya.
- DILARANG: "follow", "ikuti", "subscribe", kata "gaptek", atau kalimat seperti "biar teknologi tidak bikin bingung".{avoid}
"""


def _story_closing_prompt_block() -> str:
    return f"""
PENUTUP ATMOSFERIK & REFLEKTIF (WAJIB untuk akun cerita misteri):
- Slide TERAKHIR (maks {CLOSING_SLIDE_MAX_CHARS} karakter) = gema misteri/pertanyaan yang menggantung di benak pembaca setelah fakta terakhir terungkap, diikuti 1 pertanyaan singkat untuk memancing diskusi di komentar.
  Contoh gaya (jangan disalin): "Hingga hari ini, catatan resmi tidak pernah menjelaskan ke mana rombongan itu pergi. Menurut Anda, kebetulan atau ada yang sengaja ditutupi?"
- Field `ajakan_caption` (maks {CLOSING_CAPTION_MAX_CHARS} karakter) = SATU kalimat penutup caption bernada serius/misterius yang mengundang pembaca berbagi pendapat atau kisah serupa di komentar.
- DILARANG kata "follow", "ikuti", "subscribe", atau ajakan klik link.
"""


# ==========================================
# ART DIRECTOR: PROMPT GAMBAR YANG SESUAI ISI SLIDE (khusus tech)
# ==========================================
IMAGE_SCENE_MIN_WORDS = int(os.environ.get("IMAGE_SCENE_MIN_WORDS") or "50")
IMAGE_SCENE_MAX_WORDS = int(os.environ.get("IMAGE_SCENE_MAX_WORDS") or "130")
SCENE_SIMILARITY_LIMIT = 0.7
SCENE_FIELD_MIN = {
    "subjek": 10,
    "detail": 8,
    "aksi": 6,
    "komposisi": 6,
    "latar": 6,
    "kamera": 4,
    "cahaya": 4,
}
_VAGUE_WORDS = re.compile(
    r"\b(?:beautiful|stunning|amazing|gorgeous|awesome|masterpiece|best quality|high quality|"
    r"ultra[- ]?detailed|highly detailed|4k|8k|hd|trending on artstation)\b",
    re.IGNORECASE,
)
ALLOWED_VISUAL_KINDS = ("foto", "cutaway", "skema", "proses")

_NARRATOR_WORDS = re.compile(
    r"\b(?:narrator|old man|elderly|grandfather|grandpa|moustache|mustache|"
    r"gr[ae]y[- ]hair(?:ed)?|round (?:black[- ]framed )?glasses|polo shirt|middle[- ]aged|aged man|bapak)\b",
    re.IGNORECASE,
)
_TEXT_WORDS = re.compile(
    r"\b(?:text|words?|letters?|labels?|captions?|typography|written|inscription|subtitles?|logos?|watermarks?|numbers?|digits?)\b",
    re.IGNORECASE,
)


def _scene_core(s: "DirectedScene") -> str:
    return " ".join(
        p.strip()
        for p in (s.subjek, s.detail, s.aksi, s.komposisi, s.latar, s.kamera, s.cahaya)
        if p and p.strip()
    )


def _validate_scenes(res: "DirectedSceneResult", expected: int) -> List[str]:
    errors: List[str] = []
    if len(res.slides) != expected:
        errors.append(
            f"Jumlah adegan {len(res.slides)}; harus TEPAT {expected} (satu per slide, urut)."
        )
        return errors

    if _NARRATOR_WORDS.search(res.gaya_umum or "") or _TEXT_WORDS.search(
        res.gaya_umum or ""
    ):
        errors.append(
            "gaya_umum hanya boleh palet warna + mood (tanpa orang, tulisan, atau logo)."
        )

    cores: List[str] = []
    for i, s in enumerate(res.slides, 1):
        core = _scene_core(s)
        n = len(core.split())
        thin = [
            f"{f} ({len((getattr(s, f) or '').split())}/{m})"
            for f, m in SCENE_FIELD_MIN.items()
            if len((getattr(s, f) or "").split()) < m
        ]
        if thin:
            errors.append(
                f"Adegan {i} kurang detail pada bidang: {', '.join(thin)} (kata/minimal). Perkaya dengan bahan, warna, posisi, jumlah."
            )
        elif n < IMAGE_SCENE_MIN_WORDS:
            errors.append(
                f"Adegan {i} terlalu singkat ({n} kata); minimal {IMAGE_SCENE_MIN_WORDS} kata gabungan."
            )
        elif n > IMAGE_SCENE_MAX_WORDS:
            errors.append(
                f"Adegan {i} terlalu panjang ({n} kata); maksimal {IMAGE_SCENE_MAX_WORDS}."
            )
        if _VAGUE_WORDS.search(core):
            errors.append(
                f"Adegan {i} memuat kata pengisi ('beautiful', 'high quality', '4k', dst). Ganti dengan deskripsi visual konkret."
            )
        if _NARRATOR_WORDS.search(core):
            errors.append(
                f"Adegan {i} memuat sosok narator/bapak-bapak. Hapus; tampilkan objek teknologinya."
            )
        if _TEXT_WORDS.search(core):
            errors.append(
                f"Adegan {i} meminta tulisan/angka/logo di gambar. Model gambar tidak bisa menulis; "
                "ganti dengan visual murni."
            )
        kata = [k.strip() for k in s.kata_wajib if k and k.strip()]
        if len(kata) < 2:
            errors.append(f"Adegan {i}: kata_wajib minimal 2 kata benda Inggris.")
        else:
            low = core.lower()
            missing = [k for k in kata if k.lower().split()[0] not in low]
            if missing:
                errors.append(
                    f"Adegan {i}: kata_wajib {missing} harus benar-benar tertulis di subjek/aksi/latar."
                )
        for j, prev in enumerate(cores, 1):
            if (
                difflib.SequenceMatcher(None, core.lower(), prev.lower()).ratio()
                > SCENE_SIMILARITY_LIMIT
            ):
                errors.append(
                    f"Adegan {i} terlalu mirip adegan {j}; ubah subjek dan sudut kamera."
                )
                break
        cores.append(core)
    return errors[:6]


def _build_scene_prompt(
    judul_cover: str,
    fakta_inti: List[str],
    slides: List[str],
    profile: dict,
    feedback: str = "",
) -> str:
    daftar = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(slides))
    fakta = "\n".join(f"- {f}" for f in fakta_inti[:10])
    max_human = max(1, len(slides) // 4)
    return f"""Kamu ART DIRECTOR untuk carousel edukasi teknologi. Tulis adegan gambar (untuk model text-to-image)
yang SESUAI HARFIAH dengan isi tiap slide.

TOPIK: {judul_cover}

FAKTA (sumber detail visual: nama komponen, bahan, bentuk, cara kerja):
{fakta}

SLIDE ({len(slides)} slide; slide 1 = cover):
{daftar}

ATURAN:
1. Tiap adegan WAJIB menggambarkan benda/proses yang DISEBUT di kalimat slide itu, bukan suasana umum.
   Orang yang melihat gambar harus langsung paham kaitannya dengan teks slide.
2. Pakai detail nyata dari FAKTA (nama komponen, bahan, warna, bentuk). Sebut nama objek teknis yang
   spesifik dalam bahasa Inggris (misal "turbine wheel", "retroreflective lens", "tread groove").
3. Konsep abstrak (risiko, hasil, manfaat) ubah menjadi benda atau akibat konkret yang bisa difoto/di-render.
4. TANPA tokoh, narator, orang tua, atau wajah. Bila manusia benar-benar perlu, tampilkan hanya tangan atau
   siluet dari belakang, paling banyak {max_human} dari {len(slides)} slide.
5. TANPA tulisan di gambar: jangan meminta teks, huruf, angka, label, logo, atau panah bertulisan.
6. jenis_visual pilih per slide: foto = benda/situasi nyata; cutaway = potongan bagian dalam; skema = prinsip
   atau alur sederhana tanpa teks; proses = urutan langkah berbentuk ilustrasi isometrik. Variasikan.
7. Tiap slide beda subjek, sudut kamera, dan pencahayaan dari slide lain. Slide 1 (cover): objek paling
   ikonik, besar, dramatis.
8. TINGKAT DETAIL. Isi TUJUH bidang, masing-masing sekurang-kurangnya sepanjang yang diminta:
   subjek (>=10 kata: objek utama + bentuk, bahan, warna, komponen yang terlihat),
   detail (>=8 kata: tekstur permukaan, keausan, kilap, warna spesifik, jumlah, ukuran relatif),
   aksi (>=6 kata: apa yang sedang terjadi, bagian mana yang disorot),
   komposisi (>=6 kata: apa di depan/tengah/belakang, kiri/kanan, di mana ruang kosongnya),
   latar (>=6 kata), kamera (>=4 kata: sudut + lensa + framing), cahaya (>=4 kata: arah + warna + kualitas cahaya).
   Gabungan tiap adegan {IMAGE_SCENE_MIN_WORDS}-{IMAGE_SCENE_MAX_WORDS} kata Inggris. Pakai deskripsi yang bisa DILIHAT
   (bahan, warna, posisi, jumlah); DILARANG kata pengisi ("beautiful", "stunning", "high quality", "4k", "masterpiece").
9. kata_wajib: 2-4 kata benda Inggris dari subjek yang harus terlihat jelas, dan harus tertulis di subjek/aksi.
10. gaya_umum: satu frasa palet warna + mood yang konsisten untuk SEMUA slide (tanpa orang/merek).

CONTOH FORMAT (topik lain, JANGAN disalin; hanya menunjukkan tingkat detail yang diharapkan):
subjek: "a cutaway turbocharger with a polished aluminum compressor wheel on the left and a dark cast-iron turbine housing on the right, thin curved fins visible on both wheels"
detail: "machined metal with fine concentric tooling marks, a faint blue-gold heat discoloration on the turbine side, tiny oil beads near the shaft seal"
aksi: "a translucent stream of hot exhaust gas swirls into the turbine while cooler intake air spirals out of the compressor"
komposisi: "the shaft assembly centered in the foreground with the compressor sharp and the turbine softly blurred behind it, empty dark space above"
latar: "a clean dark engineering workshop bench with a blurred engine block far behind"
kamera: "three-quarter view, 85mm lens, shallow depth of field"
cahaya: "warm key light from the left, cool rim light from behind, soft specular highlights on the metal"
{feedback}
Kembalikan JSON DirectedSceneResult dengan TEPAT {len(slides)} item `slides`, urut sesuai slide."""


def _sentence(p: str) -> str:
    p = (p or "").strip().rstrip(".,; ")
    return (p[0].upper() + p[1:] + ".") if p else ""


def _compose_scene_prompt(
    scene: "DirectedScene", gaya_umum: str, profile: dict, thread: bool = False
) -> str:
    kinds = profile.get("visual_kinds") or {}
    kind = scene.jenis_visual if scene.jenis_visual in kinds else "foto"
    parts = [
        _sentence(scene.subjek),
        _sentence(scene.detail),
        _sentence(scene.aksi),
        _sentence(scene.komposisi),
        (_sentence("Setting: " + scene.latar) if (scene.latar or "").strip() else ""),
        (_sentence("Camera: " + scene.kamera) if (scene.kamera or "").strip() else ""),
        (
            _sentence("Lighting: " + scene.cahaya)
            if (scene.cahaya or "").strip()
            else ""
        ),
        (
            _sentence("Color palette and mood: " + gaya_umum)
            if (gaya_umum or "").strip()
            else ""
        ),
    ]
    body = " ".join(p for p in parts if p)
    style = kinds.get(kind, "")
    tail = profile["thread_tail"] if thread else profile["style_tail"]
    return f"{body} {style[0].upper() + style[1:] if style else ''}{tail}".replace(
        "  ", " "
    )


def _generic_scene_prompt(topik: str, fokus: str, profile: dict) -> str:
    kinds = profile["visual_kinds"]
    return (
        f"A detailed close-up of {fokus or topik}, sharp focus on its key components, "
        f"{kinds['foto']}{profile['style_tail']}"
    )


def _generate_directed_scenes(
    topik: str,
    judul_cover: str,
    fakta_inti: List[str],
    slides: List[str],
    profile: dict,
):
    feedback = ""
    valid = None
    last = None
    for attempt in range(3):
        try:
            text = _call_gemini_with_rotation(
                prompt=_build_scene_prompt(
                    judul_cover, fakta_inti, slides, profile, feedback
                ),
                schema=DirectedSceneResult,
                temperature=0.5,
            )
            if not text:
                raise Exception("Gagal mendapatkan scenes")
            res = DirectedSceneResult.model_validate_json(text)
            last = res
            errors = _validate_scenes(res, len(slides))
            if errors:
                print(
                    f"      ⚠️ Validasi adegan gagal (percobaan {attempt + 1}/3): {errors[0]}"
                )
                feedback = (
                    "\nPERBAIKAN WAJIB (dari percobaan sebelumnya):\n"
                    + "\n".join(f"- {e}" for e in errors)
                    + "\n"
                )
                continue
            valid = res
            break
        except Exception as e:
            print(
                f"      ⚠️ Gagal generate scenes (percobaan {attempt + 1}/3): {str(e)[:100]}"
            )
            time.sleep(5)

    result = valid or last
    if result is None or len(result.slides) != len(slides):
        print(
            "      ⚠️ Fallback Scenes: Membuat prompt gambar standar (tanpa narator)."
        )
        generic = [_generic_scene_prompt(topik, "", profile) for _ in slides]
        return generic, [topik for _ in slides], list(generic), generic[0]

    def _unsafe(txt: str) -> bool:
        return bool(_NARRATOR_WORDS.search(txt or "") or _TEXT_WORDS.search(txt or ""))

    gaya = "" if _unsafe(result.gaya_umum) else result.gaya_umum
    prompts, queries, cores = [], [], []
    thread_img = None
    for i, s in enumerate(result.slides):
        core = _scene_core(s)
        if _unsafe(core):
            fokus = ", ".join(k for k in s.kata_wajib[:2] if not _unsafe(k))
            print(
                f"      🧹 Adegan {i + 1} diganti prompt generik (masih melanggar aturan)."
            )
            prompt = _generic_scene_prompt(topik, fokus, profile)
            thread_prompt = prompt.replace(
                profile["style_tail"], profile["thread_tail"]
            )
            core = prompt
        else:
            prompt = _compose_scene_prompt(s, gaya, profile)
            thread_prompt = _compose_scene_prompt(s, gaya, profile, thread=True)
        if i == 0:
            thread_img = thread_prompt
        prompts.append(prompt)
        queries.append(s.photo_query or " ".join(s.kata_wajib[:3]) or topik)
        cores.append(core)
    return prompts, queries, cores, thread_img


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
    is_story = engine_profile == "story"

    try:
        _seo_hints = seo.suggest(topik, max_results=8)
    except Exception:
        _seo_hints = []
    _seo_block = ""
    if _seo_hints:
        _seo_block = "\n\nFRASA PENCARIAN NYATA (Google Suggest):\n" + "\n".join(
            f'- "{h}"' for h in _seo_hints
        )

    arcs = profile["arcs"]
    arc = (
        arcs[target_date.toordinal() % len(arcs)]
        if profile.get("rotate_arcs")
        else arcs[0]
    )
    if is_story:
        arc_lines = (
            f"- POLA ALUR CAROUSEL URBAN STORIES - RUMUS H-T-K-J-P ({arc['name']}, 5-8 slide, ideal 6-7 agar alur utuh dan lega dibaca):\n"
            f"  * Slide 1 (H - Hook + Anomali Inti): {arc['hook']}. Langsung lempar kejadian/kejanggalan utama yang relevan dengan judul_cover (bukan pertanyaan geografis kabur). DILARANG mulai dengan tahun.\n"
            "  * Slide 2 (T - Tempat & Konteks Nyambung): sebutkan lokasi spesifik + latar singkat dari DATA FAKTA. WAJIB: jangan menyebut 'sejarah kelam' atau janji cerita lain kecuali langsung dijelaskan di slide berikutnya.\n"
            "  * Slide K (Kejadian Berurutan, 1-2 slide): ceritakan SATU kejadian dengan kronologi JELAS (sebelum -> saat kejadian -> sesudah). DILARANG melompat mundur (mis. sudah bilang 'ditemukan tewas' lalu slide berikutnya baru bilang 'mengaku...').\n"
            "  * Slide J (Kejanggalan, 1-2 slide): pakai kontras 'Padahal...', 'Tapi...', atau 'Anehnya...' untuk menonjolkan bukti yang tidak masuk akal dari kejadian di atas.\n"
            "  * Slide Terakhir (P - Penutup Menggantung): sambungkan kembali ke anomali inti/judul_cover lalu tutup dengan 1 pertanyaan terbuka yang spesifik. DILARANG kalimat tempelan kosong seperti 'dokumen teknis menyimpan rapat seluruh aktivitas'.\n"
            "- ATURAN KUALITAS CERITA (WAJIB):\n"
            "  1. DILARANG mengisi slide dengan data administratif/infrastruktur kering (tarif tol, pelebaran lajur, struktur perusahaan, proposal jalan) yang tidak berkaitan langsung dengan misteri.\n"
            "  2. Setiap slide harus mengalir logis dari slide sebelumnya seperti cerita bersambung (1 carousel = 1 tempat = 1 misteri).\n"
            "  3. Tulis semua angka/tahun dalam bentuk DIGIT (mis. 1990, 6 lajur, 3 kali) dan cek ejaan Indonesia agar bebas salah ketik.\n"
            "  4. Unsur utama di judul_cover (mis. 'bisikan', 'penampakan', 'jejak') wajib sudah muncul di bagian kejadian, bukan baru disebut di slide penutup.\n"
        )
    else:
        arc_lines = (
            f"- POLA ALUR HARI INI ({arc['name']}):\n"
            f"  * Slide 1 (Hook): {arc['hook']}. Langsung ciptakan celah rasa penasaran (curiosity gap) agar pembaca wajib swipe.\n"
            f"  * Slide 2 (Jembatan/Awal): {arc['awal']}.\n"
            f"  * Slide Tengah (3 s.d. sebelum klimaks): {arc['reveal']}. Bangun ketegangan/rasa ingin tahu bertahap; "
            f"akhiri tiap slide dengan transisi alami yang menggantung ke slide berikutnya (open loop).\n"
            f"  * Slide Sebelum Penutup (Klimaks / Aha! Moment): ungkap temuan paling mengejutkan atau inti jawaban paling tajam.\n"
        )

    style_block = ""
    if profile.get("no_first_person"):
        sapaan_rule = (
            '- Bila perlu menyapa pembaca, pakai "Anda". Pertanyaan retoris ke pembaca boleh.'
            if not is_story
            else "- Pertahankan sudut pandang narator dokumenter orang ketiga yang serius dan menghanyutkan."
        )
        style_block = f"""
GAYA PENULISAN (WAJIB; mengalahkan bagian KARAKTER BRAND yang menyuruh bicara sebagai "saya"):
- Murni berbagi informasi/cerita secara objektif. DILARANG kata ganti orang pertama (saya, aku, gue, kami)
  dan kalimat pengalaman/reaksi pribadi ("saya baru tahu", "baru ngeh", "awalnya saya kira", "kemarin saya").
- Subjek kalimat adalah benda, mekanisme, peristiwa, atau lokasi, bukan penulisnya.
{sapaan_rule}
"""

    interactive_closing = profile.get("closing") == "interactive"
    if interactive_closing:
        closing_block = _closing_prompt_block(target_date, previous_closings)
    elif profile.get("closing") == "story_reflection":
        closing_block = _story_closing_prompt_block()
    else:
        closing_block = ""

    if is_story:
        miniblog_guide = (
            "- CAPTION IG & TIKTOK (`caption_isi`, RUMUS H-K-T-H, DILARANG seperti cerpen, maks 260 karakter, tanpa hashtag):\n"
            "  * Baris 1 (H - HOOK): 1 kalimat larangan / pertanyaan / fakta mustahil yang memicu klik (bukan 'Misteri ... yang terkenal angker').\n"
            "  * Baris 2 (K - KONTEKS): 1 kalimat saja yang menyebut tempat spesifik + misterinya dan memuat `kata_kunci_seo[0]` secara alami.\n"
            "  * Jangan mengulang isi seluruh slide/video. Berhenti setelah Baris 2 agar langsung disambung `ajakan_caption` (T - TANYA).\n"
            "- `ajakan_caption`: 1 pertanyaan terbuka singkat untuk memancing komentar (mis. 'Menurutmu, suara itu dari siapa?').\n"
            "- `hashtag_topik`: isi 3-4 hashtag spesifik saja (2 niche besar seperti UrbanLegend/MisteriIndonesia + 1-2 spesifik tempat). DILARANG KERAS menulis FYP, Viral, Reels, Trending, atau ForYou.\n"
        )
    else:
        miniblog_guide = (
            "- CAPTION TIKTOK / REELS (`caption_isi`, WAJIB 3 baris pendek, JANGAN ceritakan isi video):\n"
            "  * Baris 1 (HOOK ULANG, beda dari hook video): 1 kalimat lokal/pengalaman yang bikin penasaran.\n"
            "  * Baris 2 (PADAHAL): diawali 'Padahal, ...' berisi 1 kejanggalan inti dari fakta riset.\n"
            "  * Jangan pakai 'Follow untuk info lainnya', 'Semoga bermanfaat', atau bahasa buku pelajaran.\n"
            "- `ajakan_caption`: 1 pertanyaan debat tanpa benar/salah + ajakan komen (mis. 'Kamu tim A atau tim B? Coba komen!').\n"
            "- `hashtag_topik`: MAKSIMAL 3 hashtag spesifik (tanpa #), contoh: ['bapakgaptek', 'otomotif', 'remblong'].\n"
        )

    tech_title_rules = (
        ""
        if is_story
        else (
            "\n- KHUSUS BAPAK GAPTEK: DILARANG mengawali judul_cover dengan kata 'RAHASIA', 'FAKTA UNIK', atau 'TERNYATA'."
            "\n- Variasikan gaya judul: gunakan pernyataan kontras yang konkret, peringatan ('JANGAN ...'), perbandingan ('... VS ...'), atau pertanyaan tajam (mis. 'SENTIL SEKALI SEISI BOTOL BEKU', 'KENAPA PINTU KULKAS BERAT DITARIK?')."
            "\n- CEK EJAAN KETAT: periksa setiap kata KAPITAL di judul_cover huruf demi huruf agar bebas salah ketik (contoh salah: 'ANCAHAN' harusnya 'ANCAMAN')."
        )
    )

    system_prompt = f"""Kamu menulis untuk akun "{brand_name}".
KARAKTER BRAND: {persona_prompt}
GAYA VISUAL: {profile['rules']}
{style_block}
DILARANG KERAS:
1. Mengarang fakta baru. HANYA gunakan fakta dari blok DATA FAKTA MUTLAK.
2. Memakai klise AI: "menariknya", "di balik layar", "tak hanya itu", "perkembangan pesat", "di era digital", "perlu diketahui".
3. Membuka slide 1 dengan: "banyak orang", "sebagian orang", "di zaman", "seiring", "tahukah kamu", "pernahkah".

ATURAN JUDUL:
ABAIKAN judul topik mentah: '{topik}'.
Buat judul konten (field `judul_cover`) 100% BERDASARKAN Fakta Inti (3-8 kata, KAPITAL, memicu rasa penasaran).
DILARANG menulis ANGKA (0-9) di judul_cover. Ganti angka dengan kata (misal: "jutaan", "ribuan", "sebagian besar").{tech_title_rules}

INSTRUKSI OUTPUT & RETENSI PEMBACA:
Kembalikan JSON objek sesuai skema CarouselDay.
{arc_lines}- ATURAN KAKU: Jumlah `slide_texts` WAJIB 5 sampai 8 slide (untuk Urban Stories ideal 6-7 slide agar tiap slide ringkas dan mudah dibaca). JANGAN LEBIH DARI 8.
- KEPADATAN SLIDE: Satu slide = SATU gagasan utama (maks 2 kalimat pendek, <= {SLIDE_MAX_CHARS} karakter per slide) agar nyaman dibaca di layar HP dan pembaca betah menggeser sampai akhir.
{miniblog_guide}{closing_block}{_seo_block}
"""

    user_prompt = f"""Tanggal: {target_date.isoformat()}
Kategori: {kategori}

=== DATA FAKTA MUTLAK ===
{chr(10).join(f"- {f}" for f in fakta_inti)}

=== SUMBER (Hanya referensi, jangan dijadikan judul) ===
{', '.join(sumber_urls)}
"""

    day = None
    for attempt in range(GEN_TEXT_ATTEMPTS):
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

            if (
                not is_story
                and attempt < GEN_TEXT_ATTEMPTS - 1
                and re.match(r"^\s*(?:RAHASIA|FAKTA\s+(?:UNIK|MENARIK)|TERNYATA)\b", day.judul_cover or "", re.IGNORECASE)
            ):
                print(f"      [RETRY] Judul cover pembuka klise: {day.judul_cover}")
                user_prompt += (
                    f"\n\nPERBAIKAN JUDUL WAJIB: Dilarang mengawali judul_cover dengan 'RAHASIA'/'FAKTA UNIK'/'TERNYATA'. "
                    f"Tulis ulang '{day.judul_cover}' menjadi judul kontras, peringatan, perbandingan, atau pertanyaan tajam bebas salah ketik."
                )
                day = None
                continue

            num_errors = _validate_numbers(day, fakta_inti)
            if num_errors:
                print(f"      ⚠️ Validasi angka gagal: {num_errors[0]}")
                user_prompt += f"\n\nPERBAIKAN WAJIB: {', '.join(num_errors)}. Gunakan HANYA angka dari fakta."
                day = None
                continue

            if (
                is_story
                and attempt < GEN_TEXT_ATTEMPTS - 1
                and day.slide_texts
                and re.match(r"^(?:pada\s+)?tahun\s+\d{3,4}\b", day.slide_texts[0].strip(), re.IGNORECASE)
            ):
                print(f"      [RETRY] Slide 1 Urban Stories dibuka dengan tahun: {day.slide_texts[0][:45]}")
                user_prompt += (
                    "\n\nPERBAIKAN H-T-K-J-P WAJIB: Slide 1 dilarang dimulai dengan tahun. "
                    "Buka dengan pertanyaan menakutkan, larangan, atau fakta mustahil; pindahkan tahun ke Slide 2."
                )
                day = None
                continue

            pacing_errors = _validate_slide_pacing(day, is_story=is_story)
            if pacing_errors:
                print(f"      ⚠️ Validasi ritme slide gagal: {pacing_errors[0]}")
                user_prompt += "\n\nPERBAIKAN RITME SLIDE WAJIB:\n" + "\n".join(
                    f"- {e}" for e in pacing_errors
                )
                day = None
                continue

            if profile.get("no_first_person"):
                fp_errors = _validate_no_first_person(day)
                if fp_errors:
                    print(
                        f"      ⚠️ Validasi gaya gagal (orang pertama): {fp_errors[0][:90]}"
                    )
                    user_prompt += (
                        "\n\nPERBAIKAN WAJIB (tanpa kata ganti orang pertama; tulis murni informasi):\n"
                        + "\n".join(f"- {e}" for e in fp_errors)
                    )
                    day = None
                    continue

            if interactive_closing:
                closing_errors = _validate_closing(day, previous_closings)
                if closing_errors:
                    print(f"      ⚠️ Validasi penutup gagal: {closing_errors[0]}")
                    user_prompt += "\n\nPERBAIKAN PENUTUP WAJIB:\n" + "\n".join(
                        f"- {e}" for e in closing_errors
                    )
                    day = None
                    continue

            break
        except Exception as e:
            print(f"      ⚠️ Gemini gagal (percobaan {attempt+1}/3): {str(e)[:100]}")
            time.sleep(5)

    if not day:
        raise GenerationError(
            f"Gagal generate carousel setelah {GEN_TEXT_ATTEMPTS} percobaan. Cek log validasi."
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
    slides_for_scene = [day.judul_cover] + day.slide_texts

    use_directed = engine_profile == "tech" and not profile.get(
        "use_narrator_image", False
    )
    if use_directed:
        image_prompts, photo_queries, scene_texts, thread_image_prompt = (
            _generate_directed_scenes(
                topik, day.judul_cover, fakta_inti, slides_for_scene, profile
            )
        )
    else:
        story_visual_rule = (
            "Gaya dokumenter misteri/urban legend: tiap adegan menggambarkan lokasi nyata, jejak peristiwa, "
            "benda peninggalan, atau suasana malam/kabut yang sesuai harfiah dengan isi slide tersebut, "
            "dengan ketegangan visual meningkat dari slide awal menuju klimaks. "
            "DILARANG menampilkan wajah manusia secara jelas, teks, angka, papan bertulisan, atau logo."
            if is_story
            else "Buat adegan yang sinkron dengan teks masing-masing, tanpa teks/angka/logo di gambar."
        )
        scene_prompt = f"""Buat adegan gambar untuk {len(slides_for_scene)} slide berikut:
{chr(10).join(f"{i+1}. {s}" for i, s in enumerate(slides_for_scene))}

Slide 1 adalah JUDUL COVER, buat adegan yang paling ikonik, dramatis, dan mewakili keseluruhan topik.
Slide 2 dst adalah isi. {story_visual_rule}

Kembalikan JSON SceneResult (slides array).
Setiap adegan 15-35 kata bahasa Inggris.
"""
        scenes = []
        for attempt in range(3):
            try:
                res_text = _call_gemini_with_rotation(
                    prompt=scene_prompt, schema=SceneResult, temperature=0.85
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

            image_prompts.append(
                adegan.strip().rstrip(".,; ") + profile["style_anchor"]
            )
            photo_queries.append(s.photo_query or topik)

        scene_texts = [s.adegan for s in scenes]
        thread_image_prompt = (
            scenes[0].adegan.strip().rstrip(".,; ") + profile["thread_style"]
            if scenes and profile.get("thread_style")
            else (image_prompts[0] if image_prompts else None)
        )

    # ==========================================
    # TAHAP 3: THREAD / MINIBLOG X (Dengan Retry & Fallback)
    # ==========================================
    seo_utama = day.kata_kunci_seo[0] if day.kata_kunci_seo else day.judul_cover
    fakta_str = "\n".join(f"- {_f}" for _f in (fakta_inti[:10] if "fakta_inti" in locals() and fakta_inti else (day.slide_texts or [])))
    if is_story:
        thread_prompt = f"""Buat thread Twitter/X 5-6 tweet yang CEPAT, KERAS, dan MENAMPAR untuk topik: {day.judul_cover}
Kata kunci SEO utama (WAJIB muncul alami di TWEET 1): "{seo_utama}"
Fakta:
{chr(10).join(f"- {f}" for f in fakta_inti)}

RUMUS X WAJIB (H - F - K - T, 5-6 tweet, 1-2 kalimat pendek per tweet):
- Tweet 1 (H - HOOK, maks 1-2 kalimat pendek): Tempat + Hal Mustahil + sisipkan "{seo_utama}".
  Contoh gaya: "Penjara Alcatraz punya 1 sel yang tidak ada napi yang sanggup tidur lebih dari 1 malam. Sel 14D."
  DILARANG mulai dengan "Thread tentang...", "A thread...", "Utas", atau "Pada tahun...".
- Tweet 2-4 (F - FAKTA, 1 fakta pendek menampar per tweet): jangan cerita mengalir panjang. Pecah fakta nyata paling seram/ganjil (100-220 karakter per tweet).
- Tweet 5 (K - KEJANGGALAN): mulai dengan "Padahal..." / "Tapi..." / "Anehnya..." untuk menunjukkan kenapa hal itu tidak masuk akal.
- Tweet Terakhir (T - PENUTUP + CTA): WAJIB gunakan tantangan BERANI / TIDAK BERANI (bukan "menurutmu?").
  Contoh gaya: "Kalau kamu dikasih 1 miliar untuk tidur 1 malam di sini, berani?"
\1\n- Tweet 1 berfungsi sebagai caption/hook: DILARANG memakai lebih dari 1 hashtag (ideal 0 hashtag).
{"- Murni informatif/objektif: DILARANG kata ganti orang pertama (saya/aku/gue/kami) dan cerita pengalaman pribadi." + chr(10) if profile.get("no_first_person") else ""}Kembalikan JSON ThreadResult (istilah_dijelaskan, tweets).
"""
    else:
        thread_prompt = f"""Buat utas X (Twitter) TEPAT 5 POST untuk topik: {day.judul_cover}
Kata kunci SEO utama (WAJIB muncul alami di POST 1): "{seo_utama}"
FAKTA RISET:\n{fakta_str}\n\n
STRUKTUR WAJIB 5 POST (1 ide per post, maksimal 2 kalimat pendek, MAKSIMAL 260 karakter per post):
- Post 1 (Hook): 1 kalimat paradoks + 1 kalimat yang bikin orang klik baca lanjut. Dilarang 'Thread tentang...', 'Tahukah kamu...', atau 'Pada tahun...'.
- Post 2 (Benda + Angka): sebutkan bendanya secara spesifik + 1 angka nyata dari fakta riset.
- Post 3 (Kejadian): 1 kejadian konkret saja (siapa + apa yang terjadi).
- Post 4 (Padahal...): WAJIB diawali kata 'Padahal,' yang membalik logika awam.
- Post 5 (Penutup + Pertanyaan Debat): 1 pertanyaan yang tidak ada benar/salah + ajak cerita di komentar.

ATURAN KERAS:
- Gaya ngobrol bapak-bapak warung kopi, bukan bahasa buku.
- TANPA hashtag (#), TANPA 'Follow saya', TANPA 'Semoga bermanfaat'.
- Kembalikan JSON ThreadResult (istilah_dijelaskan, tweets) dengan tepat 5 item."""
    tweets = []
    for attempt in range(3):
        try:
            res_text = _call_gemini_with_rotation(
                prompt=thread_prompt, schema=ThreadResult, temperature=0.85
            )
            if not res_text:
                raise Exception("Gagal mendapatkan thread")
            tweets = ThreadResult.model_validate_json(res_text).tweets
            if profile.get("no_first_person"):
                fp = _first_person_hits(
                    [(f"Tweet {i}", t) for i, t in enumerate(tweets, 1)]
                )
                if fp:
                    if attempt < 2:
                        print(
                            f"      ⚠️ Thread memuat orang pertama (percobaan {attempt + 1}/3); diulang."
                        )
                        thread_prompt += (
                            "\nPERBAIKAN WAJIB (tanpa kata ganti orang pertama):\n"
                            + "\n".join(f"- {e}" for e in fp)
                            + "\n"
                        )
                        tweets = []
                        continue
                    tweets = [t for t in tweets if not _first_person_hits([("t", t)])]
            break
        except Exception as e:
            print(
                f"      ⚠️ Gagal generate thread (percobaan {attempt+1}/3): {str(e)[:100]}"
            )
            time.sleep(5)

    if not tweets:
        print("      ?? Fallback Thread: Menggunakan potongan slide.")
        tweets = [s for s in day.slide_texts[:6]]

    threads_posts = []
    if is_story:
        threads_prompt = f"""Buat utas THREADS TEPAT 5 POST (cerita teks, 1 ide per post) untuk topik: {day.judul_cover}
FAKTA RISET:\n{fakta_str}\n\nSTRUKTUR WAJIB 5 POST (maksimal 2 kalimat pendek per post):
- Post 1 (Hook berdiri sendiri): 1 kalimat paradoks + 1 kalimat pemicu klik 'Lihat lainnya'.
- Post 2 (Benda + Angka): sebutkan benda spesifik + 1 angka dari fakta riset.
- Post 3 (Kejadian): 1 kejadian nyata yang dekat dengan keseharian.
- Post 4 (Padahal...): WAJIB diawali kata 'Padahal,' yang membalik logika awam.
- Post 5 (Penutup + Pertanyaan Debat): 1 pertanyaan debat (tim A atau tim B) untuk memancing komentar.

ATURAN KERAS:
- TANPA hashtag (#), TANPA 'Follow saya', TANPA 'Semoga bermanfaat'.
- Kembalikan JSON ThreadResult (istilah_dijelaskan, tweets) dengan tepat 5 item."""
        for attempt in range(3):
            try:
                res_text = _call_gemini_with_rotation(
                    prompt=threads_prompt, schema=ThreadResult, temperature=0.85
                )
                if not res_text:
                    raise Exception("Gagal mendapatkan utas Threads")
                threads_posts = ThreadResult.model_validate_json(res_text).tweets
                if profile.get("no_first_person"):
                    fp = _first_person_hits(
                        [(f"Post {i}", t) for i, t in enumerate(threads_posts, 1)]
                    )
                    if fp and attempt < 2:
                        print(f"      ?? Threads memuat orang pertama (percobaan {attempt + 1}/3); diulang.")
                        threads_posts = []
                        continue
                    threads_posts = [t for t in threads_posts if not _first_person_hits([("t", t)])]
                break
            except Exception as e:
                print(f"      ?? Gagal generate Threads (percobaan {attempt + 1}/3): {str(e)[:100]}")
                time.sleep(5)

    taglines = (
        brand_config.get("taglines", ["Tetap produktif."])
        if brand_config
        else ["Tetap produktif."]
    )
    tagline = taglines[target_date.toordinal() % len(taglines)]
    if is_story:
        _spam_tags = {"fyp", "viral", "reels", "trending", "foryou", "foryoupage", "fyp?", "explore", "arsipurban"}
        _clean_tags = [
            t.lstrip("#").strip()
            for t in (day.hashtag_topik or [])
            if t and t.lstrip("#").strip().lower() not in _spam_tags
        ][:4]
        _clean_tags.append("ArsipUrban")
        tags = "#" + " #".join(_clean_tags)
    else:
        tags = "#" + " #".join(day.hashtag_topik[:3]) if day.hashtag_topik else ""
    closing_line = (
        (day.ajakan_caption or "").strip()
        if profile.get("closing") in ("interactive", "story_reflection")
        else ""
    )
    if not closing_line:
        closing_line = tagline
    # Pastikan semua angka ejaan otomatis jadi digit di slide, caption, X, dan Threads
    try:
        from src.video.script_generator import normalize_digits_in_text as _norm_dig
    except Exception:
        _norm_dig = lambda _t: _t
    caption_final = _norm_dig(f"{day.caption_isi.strip()}\n\n{closing_line}\n\n{tags}")
    slide_texts_final = [day.judul_cover] + [_norm_dig(s) for s in day.slide_texts]
    tweets_final = [_norm_dig(t) for t in tweets]
    threads_final = [_norm_dig(t) for t in threads_posts] if threads_posts else []

    return {
        "tanggal": day.tanggal,
        "topik": day.judul_cover,
        "caption": caption_final,
        "slide_texts": slide_texts_final,
        "image_prompts": image_prompts,
        "photo_queries": photo_queries,
        "thread_script": (
            "\n\n".join(f"[TWEET {i}] {t}" for i, t in enumerate(tweets_final, 1))
            + (
                "\n\n" + "\n\n".join(f"[THREADS {i}] {t}" for i, t in enumerate(threads_final, 1))
                if threads_final
                else ""
            )
        ),
        "thread_image_prompt": thread_image_prompt,
        "slide_schema_version": 2,
        "kategori": kategori,
        "arc_name": arc["name"],
        "sumber_urls": sumber_urls,
        "kata_kunci_seo": day.kata_kunci_seo,
        "thread_tweets": tweets,
        "threads_posts": threads_posts,
        "image_scenes": scene_texts,
    }
