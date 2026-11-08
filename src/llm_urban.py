# src/llm_urban.py  (v2)
#
# RINGKASAN PERUBAHAN DARI v1
# ---------------------------
# 1. RETRY PER HARI (seperti llm.py): hari yang lolos disimpan, hanya hari yang gagal yang
#    diminta ulang. Jumlah hari dari Gemini dicek (dulu zip() memotong diam-diam).
# 2. ATURAN KERAS vs LUNAK. Kesalahan "keras" (jumlah slide, panjang, hashtag di caption,
#    adegan berdarah, dst) selalu memicu ulang. Kesalahan "lunak" (topik/penutup/adegan mirip
#    histori, kata kunci SEO) memicu ulang juga, tapi kalau semua percobaan habis dan tidak ada
#    kesalahan keras, kandidat terbaik dipakai -- satu pengecekan kemiripan yang terlalu ketat
#    tidak lagi menggagalkan seluruh planner.
# 3. HISTORI DIPAKAI: topik (sampai 100 terbaru), penutup, dan adegan gambar sebelumnya masuk
#    prompt DAN dicek di Python. Dedupe antar-hari dalam satu batch juga.
# 4. BANK TOPIK PER WILAYAH. Python memilih fokus wilayah + kategori + alur secara
#    seimbang (bukan random.choice murni), dan pancingan topik yang mirip histori dibuang.
# 5. SPECIFIC_TOPIC dari workflow Regenerate sekarang dihormati (v1 mengabaikannya).
# 6. THREAD memakai fakta_inti yang sama dengan slide (v1 hanya diberi judul topik, jadi
#    thread bisa bertentangan dengan carousel). Ada cek: tidak menyalin slide, tanpa hashtag,
#    tanpa penomoran, panjang aman.
# 7. ADEGAN GAMBAR: dilarang gore/darah/mayat/senjata melukai (penyebab utama prompt
#    ditolak filter Cloudflare), wajib Inggris, tanpa teks di gambar, dedupe vs histori.
# 8. CAPTION dirakit Python: isi + tagline + hashtag (dasar per kategori + hashtag topik yang
#    divalidasi muncul di isi konten). Hashtag dibersihkan (tanpa spasi/##).
# 9. Pembersihan otomatis: emoji, em dash, tanda seru, markdown tebal dibuang dari slide,
#    caption, dan tweet (tanpa perlu ulang ke Gemini).
# 10. Metadata (kategori, arc_name, thread_tweets, image_scenes, asal_kisah) ikut dikembalikan,
#     sama seperti llm.py, jadi artikel Telegraph lengkap.
# 11. Model default disamakan dengan llm.py; GEMINI_MIN_INTERVAL_SEC dibaca dari env;
#     respons kosong (diblokir filter keamanan Gemini) di-retry; safety diset BLOCK_ONLY_HIGH
#     karena topik true crime sering salah terblokir di level default.

import difflib
import json
import os
import random
import re
import time
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv
from google import genai
from google.genai import types

from . import trends
from . import seo
from . import dedup
from pydantic import BaseModel, Field, ValidationError

load_dotenv()

# ==========================================
# INISIALISASI API
# ==========================================
api_key = os.environ.get("GEMINI_API_KEY")
if not api_key:
    raise ValueError("❌ Error: GEMINI_API_KEY wajib diset di environment variables!")
client = genai.Client(api_key=api_key)

# "or" (bukan default get): GitHub Actions mengirim secret yang tidak ada sebagai string KOSONG.
MODEL_NAME = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
GEMINI_MIN_INTERVAL_SEC = float(os.environ.get("GEMINI_MIN_INTERVAL_SEC") or "4")
API_MAX_RETRIES = 4  # jaringan / 429 / 5xx / JSON rusak / respons kosong
API_RETRY_BASE_SEC = 8
MAX_ATTEMPTS = 5  # pelanggaran aturan konten (validator)


class GenerationError(RuntimeError):
    """Konten gagal memenuhi aturan keras setelah semua percobaan ulang."""


# ==========================================
# ATURAN STRUKTUR (batas keras untuk validator)
# ==========================================
SLIDE_LIMITS: Dict[str, Tuple[int, int]] = {
    "hook": (5, 25),
    "awal": (10, 35),
    "reveal": (10, 35),
    "bagian": (10, 35),
    "penutup": (5, 25),
}
MIN_BAGIAN, MAX_BAGIAN = 1, 4
SLIDE_TOLERANCE = 2
MIN_TWEETS, MAX_TWEETS, MAX_TWEETS_HARD = 5, 10, 12
TWEET_HARD_MAX_CHARS = 275
TWEET_HARD_MIN_CHARS = 80
TWEET_LAST_MIN_CHARS = 60
TWEET_TARGET_MIN = 100  # hanya untuk teks prompt
TWEET_SIMILARITY_LIMIT = 0.75
CAPTION_ISI_MAX = 650
CAPTION_MAX_CHARS = 1000  # Telegram membatasi caption 1024 (setelah escape HTML)

CLOSING_SIMILARITY_LIMIT = 0.65
SCENE_SAME_DAY_LIMIT = 0.50
SCENE_HISTORY_LIMIT = 0.55

HISTORY_TOPICS_IN_PROMPT = 100
HISTORY_CLOSINGS_IN_PROMPT = 12
HISTORY_SCENES_IN_PROMPT = 24

VALID_CATEGORIES = ("urban_legend", "true_mystery")

# ==========================================
# VISUAL: GAYA URBAN STORIES (ANALOG FILM / FOUND FOOTAGE, GELAP)
# ==========================================
# Dipilih untuk Flux di Pollinations: grain film + warna pudar menyamarkan cacat khas AI (kulit
# plastik, tangan/wajah janggal) dan terasa seperti "arsip bukti", cocok untuk true mystery
# maupun urban legend. Adegan hanya lingkungan/benda/siluet dari jauh (lihat _scene_system).
# CATATAN: teks yang sama dipakai di image_gen.py (prompt cadangan) -- jaga tetap sinkron.
URBAN_STYLE_ANCHOR = (
    ", analog 35mm film photograph, found footage horror aesthetic, heavy film grain, "
    "desaturated muted color palette, low-key lighting, deep shadows, thick fog, slight vignette, "
    "shot from a distance, no text, no watermarks, "
    "generous empty dark space in the lower third of the frame for text overlay"
)

# Gaya gambar THREAD (X/Threads): sama dengan URBAN_STYLE_ANCHOR, tapi lanskap 16:9 dan TANPA
# ruang kosong untuk overlay teks (gambar thread polos).
URBAN_THREAD_STYLE_ANCHOR = (
    ", analog 35mm film photograph, found footage horror aesthetic, heavy film grain, "
    "desaturated muted color palette, low-key lighting, deep shadows, thick fog, slight vignette, "
    "shot from a distance, wide cinematic 16:9 landscape composition, no text, no watermarks"
)

# ==========================================
# BANK TOPIK PER WILAYAH (pancingan saja; model boleh memilih kisah lain)
# ==========================================
REGIONS_WEIGHTED: List[str] = [
    "Indonesia / Nusantara",
    "Indonesia / Nusantara",  # dua kali: penonton lokal lebih dekat dengan cerita sendiri
    "Asia (di luar Indonesia)",
    "Eropa",
    "Amerika",
    "Lintas negara / laut / langit",
]

TOPIC_BANK: Dict[str, List[str]] = {
    "Indonesia / Nusantara": [
        "Legenda Kuntilanak",
        "Legenda Nyi Roro Kidul dan larangan baju hijau di Pantai Selatan",
        "Mitos Pasar Setan di Gunung Lawu",
        "Legenda Wewe Gombel",
        "Mitos Genderuwo",
        "Legenda Leak dari Bali",
        "Mitos Orang Bunian di Sumatra",
        "Legenda Sundel Bolong",
        "Mitos Pocong",
        "Legenda Jenglot",
    ],
    "Asia (di luar Indonesia)": [
        "Kuchisake-onna (Wanita Bermulut Robek) dari Jepang",
        "Hutan Aokigahara di Jepang",
        "Legenda Hanako-san, hantu toilet sekolah di Jepang",
        "Mitos Jiangshi, vampir melompat dari Tiongkok",
        "Legenda Aswang di Filipina",
        "Legenda Manananggal di Filipina",
        "Misteri Desa Kuldhara di India",
        "Legenda Mae Nak dari Thailand",
        "Legenda Teke Teke dari Jepang",
    ],
    "Eropa": [
        "Misteri Dyatlov Pass di Rusia",
        "Misteri Hinterkaifeck di Jerman",
        "Legenda Kota Hantu Pripyat",
        "Mitos Hutan Hoia Baciu di Rumania",
        "Kasus Jack the Ripper di London",
        "Legenda Beast of Gevaudan di Prancis",
        "Misteri Lampu Suar Flannan Isles di Skotlandia",
        "Legenda Pied Piper dari Hamelin",
    ],
    "Amerika": [
        "Kasus Zodiac Killer",
        "Hilangnya Koloni Roanoke",
        "Mitos El Chupacabra",
        "Penampakan di Eastern State Penitentiary",
        "Hantu Resurrection Mary di Chicago",
        "Legenda Bell Witch di Tennessee",
        "Legenda Wendigo",
        "Misteri Lubang Oak Island di Kanada",
        "Legenda La Llorona",
    ],
    "Lintas negara / laut / langit": [
        "Misteri Hilangnya Penerbangan MH370",
        "Misteri Suara 'The Bloop' di Dasar Samudra",
        "Misteri Kapal Hantu Mary Celeste",
        "Misteri Segitiga Bermuda",
        "Misteri Sinyal Wow! dari Luar Angkasa",
        "Hilangnya Amelia Earhart di Pasifik",
        "Misteri Kapal Hantu SS Baychimo",
    ],
}

URBAN_ARC_TEMPLATES: List[Dict[str, str]] = [
    {
        "name": "jejak_misteri",
        "hook": "satu kejadian aneh atau kesaksian awal yang memicu rasa penasaran",
        "awal": "kronologi awal kejadian atau latar belakang tempat/waktu yang mencekam",
        "reveal": "titik di mana keanehan memuncak atau korban/saksi menghadapi hal tak terjelaskan",
    },
    {
        "name": "fakta_di_balik_mitos",
        "hook": "satu mitos atau urban legend terkenal yang sering dipercaya orang",
        "awal": "asal-usul mitos tersebut pertama kali muncul atau menyebar",
        "reveal": "fakta nyata, sains, atau peristiwa sejarah yang diduga memicu mitos tersebut",
    },
    {
        "name": "investigasi_buntu",
        "hook": "satu teka-teki atau kasus nyata yang hingga kini belum terpecahkan",
        "awal": "detail kejadian awal dan bukti-bukti fisik yang ditemukan",
        "reveal": "teori paling masuk akal, diakhiri dengan fakta bahwa kasus tetap dingin",
    },
    {
        "name": "larangan_dan_kutukan",
        "hook": "satu larangan, pantangan, atau peringatan yang diwariskan turun-temurun",
        "awal": "asal-usul larangan itu dan peristiwa yang dipercaya melahirkannya",
        "reveal": "kejadian-kejadian yang oleh orang setempat dianggap membuktikan larangan itu",
    },
]

CLOSING_TYPES: List[str] = [
    "pertanyaan retoris yang menggantung tentang apa yang sebenarnya terjadi",
    "peringatan misterius atau larangan terkait tempat/kejadian tersebut",
    "refleksi dingin tentang betapa tipisnya batas antara mitos dan kenyataan",
    "fakta tambahan yang baru diketahui belakangan dan membuat kisahnya makin janggal",
]

URBAN_TAGLINES: List[str] = [
    "Kisah berikutnya menunggu di jam yang sama.",
    "Ikuti akun ini agar kisah yang lain tidak terlewat.",
    "Simpan kisah ini dan baca lagi saat malam sudah sepi.",
]

BASE_HASHTAGS: Dict[str, List[str]] = {
    "urban_legend": ["urbanlegend", "ceritamisteri"],
    "true_mystery": ["misteridunia", "ceritamisteri"],
}

AI_CLICHES: List[str] = [
    "tahukah kamu",
    "tahukah anda",
    "pernahkah kamu",
    "pernahkah anda",
    "yuk simak",
    "simak selengkapnya",
    "di era digital",
    "di era modern",
    "sobat",
    "guys",
    "gaes",
    "halo semua",
    "jangan lupa like",
    "mari kita selami",
    "menyingkap tabir",
]


# ==========================================
# SKEMA OUTPUT (Structured Output via Pydantic)
# ==========================================
class CarouselDay(BaseModel):
    tanggal: str = Field(description="YYYY-MM-DD sesuai instruksi hari.")
    kategori: str = Field(
        description="Salinan PERSIS kategori hari ini: urban_legend / true_mystery."
    )
    judul_cover: str = Field(
        description=(
            "Headline besar untuk slide sampul (slide 1 gambar). 3-8 kata, HURUF KAPITAL SEMUA, "
            "tanpa tanda baca, tanpa emoji. Harus terasa seperti judul poster film misteri dan "
            "bikin orang penasaran menggeser. TERPISAH dari slide_texts; jangan dimasukkan ke dalamnya."
        )
    )
    topik: str = Field(
        description="Judul singkat maksimal 10 kata, bernada misterius, memuat nama kisah/tempat."
    )
    asal_kisah: str = Field(
        description=(
            "Isi SETELAH topik. Nama kisah/legenda/kasus yang BENAR-BENAR ada + negara/daerah + tahun "
            "jika ada. Contoh bentuk: 'Kasus X, negara Y, tahun Z'. Jangan karangan."
        )
    )
    kata_kunci_seo: List[str] = Field(
        description=(
            "2-3 frasa bahasa Indonesia (2-4 kata) yang benar-benar diketik orang saat mencari kisah "
            "ini. Frasa pertama = kata kunci utama dan harus muncul PERSIS di kalimat pertama "
            "caption_isi. Tanpa tanda baca."
        )
    )
    fakta_inti: List[str] = Field(
        description=(
            "4-7 fakta KONKRET (nama, tempat, tahun, urutan kejadian) yang menjadi dasar SEMUA konten "
            "hari ini. Berdasarkan kisah nyata/legenda yang sudah documented. Ragu soal angka/tahun? "
            "Pakai 'sekitar' atau buang angkanya."
        )
    )
    bagian_slide: List[str] = Field(
        description=(
            "1-4 item; tiap item label singkat isi SATU slide di antara slide reveal dan penutup. "
            "Jumlah slide_texts HARUS = 4 + jumlah item ini."
        )
    )
    slide_texts: List[str] = Field(
        description="Urutan: hook, awal, reveal, satu slide per item bagian_slide, penutup. Tanpa emoji."
    )
    caption_isi: str = Field(
        description=(
            "Caption storytelling serius, maksimal 650 karakter. Kalimat pertama memuat "
            "kata_kunci_seo[0] persis. Tanpa hashtag, tanpa emoji, tanpa tanda seru."
        )
    )
    hashtag_topik: List[str] = Field(
        description=(
            "2-3 hashtag spesifik, TANPA '#', tiap item 1-3 kata biasa yang benar-benar muncul di "
            "teks konten."
        )
    )


class CarouselBatch(BaseModel):
    hari: List[CarouselDay]


class TopicCandidate(BaseModel):
    topik: str = Field(
        description="Judul kisah singkat 3-12 kata, spesifik (nama tempat/kasus/tahun), bernada misterius."
    )
    alasan: str = Field(description="1 kalimat: kenapa kisah ini kuat minggu ini.")
    kategori: str = Field(description="Salah satu: urban_legend / true_mystery.")


class WeeklyShortlist(BaseModel):
    kandidat: List[TopicCandidate] = Field(
        description="8-10 kandidat kisah untuk minggu ini, urut dari yang terkuat."
    )


class ThreadResult(BaseModel):
    istilah_dijelaskan: List[str] = Field(
        description="Isi DULU. Maksimal 3 nama/istilah/lokasi yang perlu dijelaskan di thread; boleh kosong."
    )
    tweets: List[str] = Field(
        description="5-10 tweet, tanpa penomoran/penanda, tiap tweet maksimal 270 karakter."
    )


class SceneItem(BaseModel):
    frasa_slide: str = Field(
        description="Kutip 3-8 kata PERSIS dari teks slide yang digambarkan (bahasa Indonesia)."
    )
    adegan: str = Field(
        description=(
            "English, 12-30 kata: satu subjek utama yang jelas + atmosfer gelap/misterius. "
            "Tanpa teks/huruf, tanpa darah/gore, tanpa wajah orang nyata."
        )
    )


class SceneResult(BaseModel):
    slides: List[SceneItem]


# ==========================================
# HELPER TEKS
# ==========================================
_WORD_RE = re.compile(r"[a-z0-9]+")
_EMOJI_RE = re.compile(
    "[\U0001f300-\U0001faff\U0001f1e0-\U0001f1ff\u2600-\u27bf\u2b50\u2b55\ufe0f\u200d]"
)
_DASH_RE = re.compile(r"\s*[—–]\s*")
_BOLD_RE = re.compile(r"\*{1,3}([^*\n]+)\*{1,3}")
_NUMBERING_RE = re.compile(
    r"^\s*(\[?\s*TWEET\s*\d+\s*\]?|\d+\s*[/.)])\s*", re.IGNORECASE
)

# Kata umum yang tidak boleh menentukan "kisah yang sama".
_TOPIC_STOP = {
    "misteri",
    "legenda",
    "mitos",
    "kasus",
    "kisah",
    "hantu",
    "hilang",
    "hilangnya",
    "penerbangan",
    "pesawat",
    "rahasia",
    "tragedi",
    "kematian",
    "pembunuhan",
    "sebenarnya",
    "tersembunyi",
    "gelap",
    "kelam",
    "desa",
    "kota",
    "hutan",
    "gunung",
    "pulau",
    "kapal",
    "wanita",
    "makhluk",
    "sosok",
    "penampakan",
    "dari",
    "yang",
    "dan",
    "untuk",
    "dengan",
    "tentang",
    "true",
    "crime",
    "urban",
    "fakta",
    "asal",
    "usul",
    "terakhir",
    "belum",
    "terpecahkan",
    "dibalik",
    "balik",
    "tahun",
    "negara",
    "daerah",
    "lokal",
    "teror",
    "mencekam",
    "menyeramkan",
    "mengerikan",
    "aneh",
    "janggal",
    "tak",
    "terjelaskan",
    # nama wilayah umum: berbagi negara/benua tidak berarti kisahnya sama
    "indonesia",
    "jepang",
    "tiongkok",
    "china",
    "korea",
    "india",
    "thailand",
    "filipina",
    "malaysia",
    "rusia",
    "jerman",
    "inggris",
    "london",
    "prancis",
    "rumania",
    "skotlandia",
    "eropa",
    "amerika",
    "kanada",
    "meksiko",
    "tennessee",
    "chicago",
    "afrika",
    "asia",
    "samudra",
    "pasifik",
    "atlantik",
    "hindia",
    "jawa",
    "sumatra",
    "bali",
    "kalimantan",
    "sulawesi",
    "nusantara",
    "pantai",
    "selatan",
    "utara",
    "timur",
    "barat",
}

_SCENE_STOP = {
    "a",
    "an",
    "the",
    "of",
    "in",
    "on",
    "at",
    "with",
    "and",
    "or",
    "to",
    "from",
    "by",
    "its",
    "his",
    "her",
    "their",
    "that",
    "this",
    "into",
    "over",
    "under",
    "near",
    "against",
    # kata suasana yang ada di hampir semua adegan gelap -- tidak membedakan adegan
    "dark",
    "darkness",
    "fog",
    "foggy",
    "mist",
    "misty",
    "shadow",
    "shadows",
    "moody",
    "eerie",
    "ominous",
    "mysterious",
    "night",
    "dim",
    "faint",
    "old",
    "abandoned",
    "empty",
    "silent",
    "cold",
    "pale",
    "thick",
    "single",
    "lone",
    "lonely",
}

_INDO_MARKERS = {
    "yang",
    "dan",
    "di",
    "ke",
    "dengan",
    "dari",
    "untuk",
    "adalah",
    "seorang",
    "sebuah",
    "pada",
    "itu",
    "ini",
    "malam",
    "hutan",
}

_GORE_RE = re.compile(
    r"\b(blood\w*|gore|gory|corpse\w*|dead bod(?:y|ies)|cadaver\w*|mutilat\w*|sever\w*|"
    r"dismember\w*|decapitat\w*|stab\w*|gunshot|bullet wound\w*|wound\w*|naked|nude|"
    r"tortur\w*|hanging bod\w*|noose|slit|entrails|guts)\b",
    re.IGNORECASE,
)
_TEXT_IN_IMAGE_RE = re.compile(
    r"\b(text|caption|subtitle\w*|words?|letters?|typography|written|inscription\w*|"
    r"headline\w*|newspaper|title|logo)\b",
    re.IGNORECASE,
)


def _words(text: str) -> List[str]:
    return _WORD_RE.findall(text.lower())


def _word_count(text: str) -> int:
    return len(text.split())


def _ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _strip_fences(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _clean_prose(text: str) -> str:
    """Buang emoji, em dash, tanda seru, dan markdown tebal -- otomatis, tanpa ulang ke Gemini."""
    text = _EMOJI_RE.sub("", text or "")
    text = _BOLD_RE.sub(r"\1", text)
    text = _DASH_RE.sub(", ", text)
    text = re.sub(r"!+", ".", text)
    text = re.sub(r"\.{2}(?!\.)", ".", text)  # ".." sisa penggantian; "..." tetap
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def _find_cliche(text: str) -> Optional[str]:
    low = text.lower()
    return next((c for c in AI_CLICHES if c in low), None)


def _key_tokens(text: str) -> set:
    return {w for w in _words(text) if len(w) >= 4 and w not in _TOPIC_STOP}


def _topic_similar(a: str, b: str) -> bool:
    """Judul yang kemungkinan besar menceritakan kisah yang sama."""
    ta, tb = _key_tokens(a), _key_tokens(b)
    shared = ta & tb
    if len(shared) >= 2 or _jaccard(ta, tb) >= 0.5:
        return True
    # satu nama diri khas yang sama (mis. 'dyatlov') atau kode kasus (mis. 'mh370')
    if any(
        (len(w) >= 6 or any(c.isdigit() for c in w)) and not w.isdigit() for w in shared
    ):
        return True
    return _ratio(a, b) >= 0.75


def _story_same(a: str, b: str) -> bool:
    ta, tb = _key_tokens(a), _key_tokens(b)
    return len(ta & tb) >= 3 or _jaccard(ta, tb) >= 0.5


def _scene_tokens(text: str) -> set:
    return {w for w in _words(text) if len(w) >= 3 and w not in _SCENE_STOP}


def _prompt_to_scene(prompt: str) -> str:
    """Ambil bagian adegan dari image_prompt tersimpan (buang style anchor)."""
    head = prompt.split(URBAN_STYLE_ANCHOR)[0]
    # prompt tersimpan dari versi gaya lama / gaya lain
    head = head.split(", cinematic photography")[0].split(", analog 35mm")[0]
    return head.strip()


def _slide_role(i: int, n: int) -> str:
    if i == 0:
        return "hook"
    if i == 1:
        return "awal"
    if i == 2:
        return "reveal"
    if i == n - 1:
        return "penutup"
    return "bagian"


def _balanced_pick(options: List[Any], n: int) -> List[Any]:
    """Pilih n item dengan sebaran merata (tiap putaran diacak), bukan random.choice murni."""
    out: List[Any] = []
    while len(out) < n:
        block = list(options)
        random.shuffle(block)
        out.extend(block)
    return out[:n]


# ==========================================
# KONTEKS (histori + yang sudah dipakai di batch ini)
# ==========================================
class _Ctx:
    def __init__(
        self,
        previous_topics: Optional[List[str]],
        previous_closings: Optional[List[str]],
        previous_visual_objects: Optional[List[str]],
        enforce_topic_dedupe: bool = True,
    ):
        self.history_topics = [
            t for t in (previous_topics or []) if isinstance(t, str) and t.strip()
        ]
        self.history_closings = [
            c for c in (previous_closings or []) if isinstance(c, str) and c.strip()
        ]
        self.history_scenes = [
            s
            for s in (
                _prompt_to_scene(p)
                for p in (previous_visual_objects or [])
                if isinstance(p, str)
            )
            if s
        ]
        self.enforce_topic_dedupe = enforce_topic_dedupe
        self.topics_seen: List[str] = list(self.history_topics)
        self.stories_seen: List[str] = []
        self.closings_seen: List[str] = list(self.history_closings)
        self.scenes_taken: List[str] = list(self.history_scenes)
        # Blok teks "sedang ramai minggu ini" (src/trends.py). Kosong = perilaku lama.
        self.trends_block: str = ""
        # Tahap B: kandidat kisah mingguan + yang sudah terpakai di batch ini.
        self.weekly_candidates: List[str] = []
        self.weekly_used: set = set()
        # Tahap C: blok frasa pencarian nyata (Google Suggest). Kosong = perilaku lama.
        self.keyword_hints_block: str = ""
        # Tahap D: topik spesifik yang WAJIB dipakai (regenerate), None = bebas.
        self.specific_topic: Optional[str] = None
        # Kandidat kisah dari pencarian internet (src/dedup.fetch_topic_seeds).
        self.topic_seeds: List[str] = []

    def accept_day(self, day: CarouselDay) -> None:
        self.topics_seen.append(day.topik)
        self.stories_seen.append(day.asal_kisah)
        if day.slide_texts:
            self.closings_seen.append(day.slide_texts[-1])
        # Tahap B: tandai kandidat mingguan yang dipakai hari ini.
        if self.weekly_candidates:
            c, r = _match_candidate(day.topik, self.weekly_candidates)
            if c and r >= 0.45:
                self.weekly_used.add(c)

    def recent_topics(self, n: int) -> List[str]:
        new = self.topics_seen[
            len(self.history_topics) :
        ]  # yang baru dibuat di run ini
        return (new + self.history_topics)[:n]

    def recent_closings(self, n: int) -> List[str]:
        new = self.closings_seen[len(self.history_closings) :]
        return (new + self.history_closings)[:n]


def _match_candidate(topik: str, candidates: List[str]) -> Tuple[str, float]:
    """Kandidat mingguan yang paling mirip dengan topik, beserta skor kemiripannya."""
    best, best_c = 0.0, ""
    for c in candidates:
        r = _ratio(topik, c)
        if r > best:
            best, best_c = r, c
    return best_c, best


def _topic_covers(topik: str, target: str, threshold: float = 0.6) -> bool:
    """
    True bila >= `threshold` kata inti `target` muncul di `topik` (tahan parafrase).
    """
    if not target:
        return True
    tw = set(_words(topik))
    sig = [w for w in _words(target) if len(w) >= 4 and w not in _TOPIC_STOP]
    if not sig:
        return _ratio(topik, target) >= 0.5
    hit = sum(1 for w in sig if w in tw)
    return hit / len(sig) >= threshold


# ==========================================
# PROMPT BUILDER
# ==========================================
def _persona_rules(brand_name: str, persona_prompt: str) -> str:
    return f"""Kamu menulis untuk akun cerita misteri "{brand_name}". Karakter brand: {persona_prompt}

SIAPA YANG BICARA
Seorang storyteller yang tenang dan serius, seperti narator dokumenter misteri. Tidak ada humor, tidak ada bahasa gaul, tidak ada sapaan, tidak ada seruan.

CARA MENULIS
Bahasa Indonesia baku yang mengalir. Bangun ketegangan sedikit demi sedikit. Pilihan kata atmosferik (senyap, janggal, tak terjelaskan), tapi kalimatnya konkret: sebut nama tempat, tahun, nama saksi/korban jika memang tercatat. Spesifik mengalahkan umum. Tiap slide berdiri sendiri tapi mengalir ke slide berikutnya; jangan mengawali dua slide dengan kata yang sama.

SUMBER CERITA (ATURAN KERAS)
WAJIB menceritakan urban legend/mitos/folklor yang sudah ada, atau peristiwa misteri/true crime yang nyata dan terdokumentasi. DILARANG mengarang cerita fiksi, tokoh fiktif, atau kejadian yang tidak pernah dilaporkan.

AKURASI
Mitos disebut "mitos" atau "legenda". Kasus nyata memakai bahasa "dilaporkan", "menurut penyelidikan", "diduga". Teori disebut teori, bukan fakta. Hal supranatural tidak boleh dinyatakan sebagai kebenaran. Kalau ragu soal angka/tahun/nama, pakai "sekitar" atau buang detailnya; jangan menebak.

ETIKA TRUE CRIME
Hormati korban nyata: tanpa detail luka atau kondisi jasad, tanpa sensasi berlebihan. Jangan menuduh orang tertentu bersalah kecuali sudah diputus pengadilan; pakai "tersangka" atau "diduga".

HINDARI
Klise AI ({", ".join(AI_CLICHES[:6])}, dan sejenisnya). Emoji. Tanda seru. Em dash. Kalimat ceria atau menggurui."""


def _category_rules(category: Optional[str]) -> str:
    if category == "urban_legend":
        return "URBAN LEGEND: mitos, legenda kota, atau cerita rakyat. Jelaskan asal-usul dan ciri-ciri sosok/kejadiannya."
    if category == "true_mystery":
        return "TRUE MYSTERY: peristiwa nyata yang tak terjelaskan, kasus dingin, atau anomali sejarah. Gunakan detail penyelidikan."
    return "Pilih sendiri kategori yang paling cocok dengan topik: urban_legend (mitos/folklor) atau true_mystery (peristiwa nyata)."


def _day_block(spec: Dict[str, Any], ctx: _Ctx) -> str:
    cat = spec.get("category")
    arc = spec["arc"]
    ct = " / ".join(spec["closing_types"])
    lim = SLIDE_LIMITS
    region = spec.get("region") or "bebas"

    # Pancingan: dari wilayah hari ini, buang yang mirip histori.
    pool = TOPIC_BANK.get(region) or [t for v in TOPIC_BANK.values() for t in v]
    fresh = [t for t in pool if not any(_topic_similar(t, h) for h in ctx.topics_seen)]
    pancingan = "\n".join(
        f"  - {t}" for t in random.sample(fresh or pool, min(3, len(fresh or pool)))
    )

    cat_line = (
        f'kategori: "{cat}" (isi field kategori PERSIS ini)'
        if cat
        else "kategori: pilih urban_legend atau true_mystery sesuai topik (isi field kategori persis salah satunya)"
    )
    return f"""### Hari ke-{spec['index'] + 1} -- tanggal {spec['date'].isoformat()}
{cat_line}
{_category_rules(cat)}
fokus wilayah (preferensi kuat): {region}

Alur "{arc['name']}":
slide 1 hook ({lim['hook'][0]}-{lim['hook'][1]} kata): {arc['hook']}.
slide 2 awal ({lim['awal'][0]}-{lim['awal'][1]} kata): {arc['awal']}.
slide 3 reveal ({lim['reveal'][0]}-{lim['reveal'][1]} kata): {arc['reveal']}.
slide 4 dst = satu slide per item bagian_slide ({lim['bagian'][0]}-{lim['bagian'][1]} kata per slide).
slide terakhir penutup ({lim['penutup'][0]}-{lim['penutup'][1]} kata): salah satu dari: {ct}.

Pancingan ide (HANYA pancingan; boleh diabaikan, kisah lain yang nyata/terdokumentasi lebih disukai):
{pancingan}"""


def _carousel_system(
    brand_name: str, persona_prompt: str, specs: List[Dict[str, Any]], ctx: _Ctx
) -> str:
    history = ""
    topics = ctx.recent_topics(HISTORY_TOPICS_IN_PROMPT)
    if topics:
        history += (
            "\nKISAH YANG SUDAH PERNAH DIBAHAS (jangan ulangi kisah yang sama, walau judulnya diganti):\n"
            + "\n".join(f"- {t}" for t in topics)
            + "\n"
        )
    closings = ctx.recent_closings(HISTORY_CLOSINGS_IN_PROMPT)
    if closings:
        history += (
            "\nKALIMAT PENUTUP YANG SUDAH DIPAKAI (jangan mirip, ganti sudut dan susunan kalimat):\n"
            + "\n".join(f"- {c}" for c in closings)
            + "\n"
        )

    if ctx.trends_block:
        history += "\n" + ctx.trends_block + "\n"
    if ctx.weekly_candidates:
        history += (
            "\nKANDIDAT KISAH MINGGU INI (hasil seleksi tren; pilih SATU per hari, "
            "jangan dipakai dua kali; sudut pandang boleh disesuaikan tapi inti kisah harus sama):"
            "\n" + "\n".join(f"- {t}" for t in ctx.weekly_candidates) + "\n"
        )
    if ctx.keyword_hints_block:
        history += "\n" + ctx.keyword_hints_block + "\n"
    if ctx.trends_block or ctx.weekly_candidates or ctx.keyword_hints_block:
        history += (
            "\nPENGINGAT: blok tren/kandidat/kata kunci di atas HANYA membantu memilih topik "
            "dan frasa pencarian. ATURAN KEDALAMAN ISI (fakta konkret, angka, nama, mekanisme, "
            "bahasa obrolan) tetap prioritas tertinggi dan tidak boleh dikorbankan.\n"
        )
    blocks = "\n\n".join(_day_block(s, ctx) for s in specs)
    return f"""{_persona_rules(brand_name, persona_prompt)}

=== TUGAS: CAROUSEL + CAPTION ===
Keluarkan objek JSON {{"hari": [...]}} dengan TEPAT {len(specs)} item, berurutan sesuai hari.
Isi field menurut urutan skema: topik dulu, lalu asal_kisah (kisah nyata/legenda yang kamu pilih), lalu fakta_inti; semua slide, caption, dan thread nanti bertumpu pada fakta_inti yang sama.
ISI field 'judul_cover' DULU sebelum slide_texts: headline besar untuk slide sampul, 3-8 kata, HURUF KAPITAL SEMUA, tanpa tanda baca, seperti judul poster film. slide_texts TETAP narasi murni dimulai dari hook; JANGAN menaruh judul_cover di dalam slide_texts (sistem yang menempatkannya sebagai slide 1 gambar).
Jumlah slide_texts = 4 + jumlah bagian_slide (1-4 item -> 5-8 slide). Tanpa emoji, tanpa tanda seru.
Tiap hari WAJIB kisah yang berbeda dari hari lain dan dari daftar yang sudah dibahas.

=== INSTRUKSI PER HARI ===
{blocks}
{history}"""


def _carousel_user(
    n: int, fb: Dict[int, List[str]], specific_topic: Optional[str]
) -> str:
    text = f"Buat konten untuk {n} hari sesuai instruksi per hari."
    if specific_topic:
        text += (
            f"\n\nTOPIK DARI ADMIN (wajib dipakai sebagai kisah hari ini): {specific_topic}\n"
            "Tetap harus kisah nyata/legenda yang terdokumentasi; jika nama itu tidak dikenal, "
            "pilih kisah nyata yang paling dekat maknanya."
        )
    if fb:
        lines = []
        for k in sorted(fb):
            for e in fb[k][:6]:
                lines.append(f"- Hari ke-{k + 1}: {e}")
        text += (
            "\n\nPERBAIKAN WAJIB (percobaan sebelumnya melanggar aturan):\n"
            + "\n".join(lines)
        )
    return text


def _thread_system(brand_name: str, persona_prompt: str, category: str) -> str:
    return f"""{_persona_rules(brand_name, persona_prompt)}

=== TUGAS: THREAD X/THREADS ===
Thread ini menceritakan kisah yang sama dengan carousel, tapi LEBIH LENGKAP dan BERCERITA (bukan salinan slide).
JUMLAH: minimal {MIN_TWEETS} tweet, disarankan 6-8, maksimal {MAX_TWEETS}.
BATAS: tiap tweet {TWEET_TARGET_MIN}-270 karakter (maks {TWEET_HARD_MAX_CHARS}), satu gagasan per tweet, diakhiri tanda baca akhir kalimat. Tanpa hashtag, tanpa penomoran, tanpa penanda [TWEET].
FAKTA: pakai fakta_inti dari pengguna sebagai dasar. Boleh menambah detail yang terdokumentasi, tapi tidak boleh bertentangan dengan fakta_inti dan slide. Ragu soal angka/tahun? Buang atau pakai "sekitar".
ALUR:
Tweet 1: pembuka yang berbeda dari hook carousel (jangan menyalin).
Tweet tengah: kronologi, saksi, bukti, atau asal-usul kisah.
Tweet sebelum penutup: teori atau hal janggal yang tersisa.
Tweet terakhir: penutup yang menggantung, bukan ajakan.
Kata kunci utama dari pengguna WAJIB muncul di TWEET 1 secara natural.
Isi field istilah_dijelaskan DULU, baru tweets."""


def _thread_user(day: CarouselDay, feedback: List[str]) -> str:
    kw = day.kata_kunci_seo[0] if day.kata_kunci_seo else ""
    text = (
        f"Topik: {day.topik}\nKisah: {day.asal_kisah}\nKata kunci utama: {kw}\n\n"
        "fakta_inti:\n"
        + "\n".join(f"- {f}" for f in day.fakta_inti)
        + "\n\nTeks slide carousel (JANGAN disalin):\n"
        + "\n".join(f"{i + 1}. {s}" for i, s in enumerate(day.slide_texts))
    )
    if feedback:
        text += "\n\nPERBAIKAN WAJIB:\n" + "\n".join(f"- {e}" for e in feedback[:6])
    return text


def _scene_system(ctx: _Ctx) -> str:
    avoid = ""
    if ctx.history_scenes:
        avoid = (
            "\nADEGAN YANG SUDAH PERNAH DIPAKAI (jangan mirip):\n"
            + "\n".join(
                f"- {s[:140]}" for s in ctx.history_scenes[:HISTORY_SCENES_IN_PROMPT]
            )
            + "\n"
        )
    return f"""Kamu art director untuk carousel cerita misteri bergaya sinematik gelap. Tugas: tentukan ADEGAN GAMBAR untuk tiap slide.
Sistem menambahkan sendiri gaya visual (cinematic, dark, moody), jadi JANGAN menuliskannya.

ATURAN
- Isi frasa_slide dulu (kutipan persis 3-8 kata dari slide), lalu gambarkan HAL KONKRET yang disebut kalimat itu.
- Semua adegan berbahasa Inggris, 12-30 kata: satu subjek utama yang jelas + latar sederhana + atmosfer gelap.
- Tiap adegan harus berbeda jauh dari adegan lain: ganti subjek, sudut kamera, dan latar (bangunan, lanskap, benda, siluet dari jauh).
- DILARANG KERAS: darah, gore, mayat, luka, senjata yang sedang melukai, ketelanjangan, wajah orang nyata yang dikenali. Pakai siluet, bangunan terbengkalai, benda simbolis, kabut, cahaya redup, sosok dari jauh/membelakangi.
- DILARANG ada teks, huruf, angka, tanda, koran, atau logo di gambar.
- Jumlah item slides HARUS sama dengan jumlah slide, berurutan.
{avoid}"""


def _scene_user(slides: List[str], feedback: List[str], cover_first: bool = False) -> str:
    text = "Slide:\n" + "\n".join(
        (f"{i + 1}. [SAMPEL/COVER: buat adegan paling ikonik & mencekam dari kisah ini, "
         f"wide shot sinematik seperti poster film horor/thriller] {s}"
         if (cover_first and i == 0)
         else f"{i + 1}. {s}")
        for i, s in enumerate(slides)
    )
    text += f"\n\nJumlah item slides harus {len(slides)}."
    if feedback:
        text += "\n\nPERBAIKAN WAJIB:\n" + "\n".join(f"- {e}" for e in feedback[:6])
    return text


# ==========================================
# VALIDATOR  -> (hard, soft)
#   hard : selalu salah, wajib diperbaiki
#   soft : mutu/kemiripan; diperbaiki kalau bisa, tapi boleh dipakai bila percobaan habis
# ==========================================
# ==========================================
# ANTI-SLOP: pola tulisan khas AI (adaptasi Wikipedia "Signs of AI writing",
# blader/humanizer (MIT), dan poros prose-linter; dipetakan ke padanan Indonesia).
# HARD = ditolak validator; SOFT = peringatan.
# ==========================================
AI_TELLS_HARD = (
    r"turut (?:serta )?meramaikan|ikut meramaikan",
    r"membuka wawasan|menambah wawasan kita",
    r"perlu (?:untuk )?diketahui|perlu dicatat",
    r"tak dapat dipungkiri|tidak dapat dipungkiri",
    r"menjadi sorotan (?:publik|warga|masyarakat)?",
    r"menghadirkan (?:solusi|inovasi|pengalaman|terobosan)",
    r"hadir sebagai (?:solusi|jawaban)",
    r"secara signifikan",
    r"diharapkan (?:dapat|bisa|akan)",
    r"di era (?:yang )?(?:serba|digital|modern)",
    r"tidak hanya .{0,60} (?:tetapi|tapi) juga",
    r"baik .{0,40} maupun",
    r"tanpa disadari,",
    r"perlahan (?:tapi )?pasti,",
)
AI_TELLS_SOFT = (
    r"selain itu,",
    r"pada dasarnya,",
    r"secara umum,",
    r"dengan kata lain,",
    r"seiring (?:dengan )?perkembangan",
    r"tak kalah (?:penting|menarik)",
    r"perlu (?:kita )?ingat bahwa",
)
_AI_TELLS_HARD_RE = re.compile("|".join(AI_TELLS_HARD), re.I)
_AI_TELLS_SOFT_RE = re.compile("|".join(AI_TELLS_SOFT), re.I)


def _validate_carousel_day(
    day: CarouselDay, spec: Dict[str, Any], ctx: _Ctx
) -> Tuple[List[str], List[str]]:
    hard: List[str] = []
    soft: List[str] = []
    # Toleransi: kadang Gemini ikut menaruh judul_cover sebagai slide_texts[0]
    # walau sudah dilarang di prompt. Buang duplikatnya di sini (normalisasi),
    # bukan lewat retry yang membuang kuota Gemini.
    _cov = (day.judul_cover or "").strip().upper()
    if _cov and day.slide_texts and day.slide_texts[0].strip().upper() == _cov:
        day.slide_texts = list(day.slide_texts[1:])

    slides = [s.strip() for s in day.slide_texts]
    n = len(slides)

    # Slide harus berisi ISINYA, bukan cerita tentang sumber/medianya.
    for i, s in enumerate(slides, 1):
        if _META_SOURCE_RE.search(s) or _DOMAIN_RE.search(s):
            errors.append(
                f"slide {i} bercerita tentang sumber/medianya, bukan isinya. Sumber cukup "
                "disebut sekali sebagai atribusi di caption atau slide penutup."
            )
    nb = len(day.bagian_slide)

    # ---- anti-slop: pola khas AI (hard untuk urban juga) ----
    for m in _AI_TELLS_HARD_RE.finditer(" ".join(slides + [day.caption_isi])):
        hard.append(f'kalimat khas AI terlarang muncul: "{m.group(0)}".')
    for m in _AI_TELLS_SOFT_RE.finditer(" ".join(slides + [day.caption_isi])):
        soft.append(f'frasa khas AI sebaiknya dihindari: "{m.group(0)}".')
    cat = spec.get("category")

    # ---- judul cover (slide sampul) ----
    # slide_texts tetap naratif; judul_cover field terpisah yang disisipkan pipeline
    # sebagai slide gambar ke-1 (lihat _run_pipeline).
    cover = (day.judul_cover or "").strip()
    if not cover:
        hard.append("judul_cover kosong; wajib diisi sebagai headline slide sampul.")
    else:
        cw = len(cover.split())
        if not (3 <= cw <= 8):
            hard.append(f"judul_cover {cw} kata; harus 3-8 kata.")
        if re.search(r"[.!?,;:]", cover):
            hard.append("judul_cover tidak boleh memakai tanda baca.")
        if cover != cover.upper():
            soft.append("judul_cover sebaiknya HURUF KAPITAL semua.")

    # ---- keselarasan dengan kandidat mingguan (tahap B) ----
    if ctx.weekly_candidates:
        cand, skor = _match_candidate(day.topik, ctx.weekly_candidates)
        if cand and cand in ctx.weekly_used:
            hard.append(
                f'topik memakai kandidat mingguan yang sudah dipakai hari lain: "{cand[:60]}". Pilih kandidat lain.'
            )
        elif skor < 0.45:
            soft.append(
                "topik tidak berasal dari KANDIDAT KISAH MINGGU INI; pastikan memang lebih kuat daripada semua kandidat."
            )

    # ---- topik spesifik wajib (tahap D, jalur regenerate) ----
    if ctx.specific_topic and not _topic_covers(day.topik, ctx.specific_topic):
        hard.append(
            f'topik harus sesuai topik spesifik yang diminta: "{ctx.specific_topic[:60]}". '
            "Boleh diparafrase, tapi kata-kata intinya harus masuk."
        )

    if day.kategori not in VALID_CATEGORIES or (cat and day.kategori != cat):
        hard.append(
            f'kategori harus "{cat}".'
            if cat
            else "kategori harus urban_legend atau true_mystery."
        )
    if not (MIN_BAGIAN <= nb <= MAX_BAGIAN):
        hard.append(
            f"bagian_slide harus {MIN_BAGIAN}-{MAX_BAGIAN} item (sekarang {nb})."
        )
    if n != 4 + nb:
        hard.append(
            f"jumlah slide_texts ({n}) harus 4 + bagian_slide ({nb}) = {4 + nb}."
        )
    if not (4 + MIN_BAGIAN <= n <= 4 + MAX_BAGIAN):
        hard.append(
            f"jumlah slide harus {4 + MIN_BAGIAN}-{4 + MAX_BAGIAN} (sekarang {n})."
        )
    if not day.topik.strip() or len(day.topik.split()) > 12:
        hard.append("topik kosong atau lebih dari 12 kata.")
    if len(day.asal_kisah.strip()) < 5:
        hard.append("asal_kisah kosong; sebut nama kisah/kasus nyata + negara/tahun.")
    if len([f for f in day.fakta_inti if f.strip()]) < 3:
        hard.append("fakta_inti minimal 3 (idealnya 4-7) fakta konkret.")

    for i, s in enumerate(slides):
        if not s:
            hard.append(f"slide {i + 1} kosong.")
            continue
        role = _slide_role(i, n)
        lo, hi = SLIDE_LIMITS[role]
        wc = _word_count(s)
        if not (lo - SLIDE_TOLERANCE <= wc <= hi + SLIDE_TOLERANCE):
            hard.append(f"slide {i + 1} ({role}) {wc} kata, harus {lo}-{hi}.")
        if "#" in s:
            hard.append(f"slide {i + 1} berisi hashtag.")

    caption = day.caption_isi.strip()
    if not caption:
        hard.append("caption_isi kosong.")
    if len(caption) > CAPTION_ISI_MAX:
        hard.append(f"caption_isi {len(caption)} karakter, maksimal {CAPTION_ISI_MAX}.")
    if "#" in caption:
        hard.append("caption_isi tidak boleh berisi hashtag.")

    for label, txt in [(f"slide {i + 1}", s) for i, s in enumerate(slides)] + [
        ("caption_isi", caption)
    ]:
        c = _find_cliche(txt)
        if c:
            hard.append(f'{label} memakai frasa klise "{c}". Tulis ulang.')

    kws = [k.strip() for k in day.kata_kunci_seo if k.strip()]
    if not kws:
        hard.append("kata_kunci_seo kosong (isi 2-3 frasa).")
    elif kws[0].lower() not in re.split(r"(?<=[.?])\s", caption, maxsplit=1)[0].lower():
        soft.append(
            f'kalimat pertama caption_isi harus memuat kata kunci utama persis: "{kws[0]}".'
        )

    if ctx.enforce_topic_dedupe:
        dup = next((t for t in ctx.topics_seen if _topic_similar(day.topik, t)), None)
        if dup:
            soft.append(
                f'topik terlalu mirip dengan kisah yang sudah dibahas: "{dup}". Pilih kisah LAIN.'
            )
        same = next(
            (s for s in ctx.stories_seen if _story_same(day.asal_kisah, s)), None
        )
        if same:
            soft.append(
                f'kisah sama dengan hari lain di batch ini ("{same}"). Pilih kisah LAIN.'
            )

    if slides:
        for c in ctx.closings_seen:
            if _ratio(slides[-1], c) >= CLOSING_SIMILARITY_LIMIT:
                soft.append(
                    f'kalimat penutup terlalu mirip dengan yang pernah dipakai: "{c[:80]}".'
                )
                break
        starts = [" ".join(s.split()[:2]).lower() for s in slides if s]
        repeated = {x for x in starts if starts.count(x) > 1}
        if repeated:
            soft.append(
                f'beberapa slide dibuka dengan kata yang sama ("{sorted(repeated)[0]}").'
            )

    return hard, soft


def _validate_thread(
    tweets: List[str], day: CarouselDay
) -> Tuple[List[str], List[str]]:
    hard: List[str] = []
    soft: List[str] = []
    n = len(tweets)

    if n < MIN_TWEETS:
        hard.append(f"thread hanya {n} tweet (minimal {MIN_TWEETS}).")
    if n > MAX_TWEETS_HARD:
        hard.append(f"thread {n} tweet (maksimal {MAX_TWEETS}).")
    elif n > MAX_TWEETS:
        soft.append(f"thread {n} tweet, sebaiknya maksimal {MAX_TWEETS}.")

    for i, t in enumerate(tweets, 1):
        is_last = i == n
        min_len = TWEET_LAST_MIN_CHARS if is_last else TWEET_HARD_MIN_CHARS
        if len(t) > TWEET_HARD_MAX_CHARS:
            hard.append(f"tweet {i} {len(t)} karakter (maks {TWEET_HARD_MAX_CHARS}).")
        if len(t) < min_len:
            hard.append(f"tweet {i} hanya {len(t)} karakter (min {min_len}).")
        if "#" in t:
            hard.append(f"tweet {i} berisi hashtag.")
        c = _find_cliche(t)
        if c:
            hard.append(f'tweet {i} memakai frasa klise "{c}".')
        if not re.search(r"[.?…][\"')”’]?$", t):
            soft.append(f"tweet {i} harus diakhiri tanda baca akhir kalimat.")
        for s in day.slide_texts:
            if _ratio(t, s) >= TWEET_SIMILARITY_LIMIT:
                soft.append(
                    f"tweet {i} hampir sama dengan teks slide; tulis ulang dengan detail baru."
                )
                break

    if len(set(t.lower() for t in tweets)) < n:
        hard.append("ada tweet yang kembar.")

    kws = [k.strip().lower() for k in day.kata_kunci_seo if k.strip()]
    # Tahap D: diperketat dari soft "tweet 1 atau 2" menjadi hard WAJIB di tweet 1.
    if kws and kws[0] not in (tweets[0].lower() if tweets else ""):
        hard.append(
            f'kata kunci utama "{kws[0]}" harus muncul persis di TWEET 1, sebagai bagian kalimat yang mengalir.'
        )

    return hard, soft


def _validate_scenes(
    res: SceneResult, slides: List[str], ctx: _Ctx, cover_first: bool = False
) -> Tuple[List[str], List[str]]:
    hard: List[str] = []
    soft: List[str] = []

    if len(res.slides) != len(slides):
        hard.append(
            f"jumlah adegan ({len(res.slides)}) harus sama dengan jumlah slide ({len(slides)})."
        )

    day_tokens: List[set] = []
    for i, it in enumerate(res.slides):
        adegan = it.adegan.strip()
        wc = _word_count(adegan)
        # Slide 1 (bila cover_first) adalah SAMPEL berteks headline pendek:
        # aturan panjang adegan & grounding frasa_slide tidak berlaku di situ.
        is_cover_scene = cover_first and i == 0
        if not is_cover_scene and not (8 <= wc <= 40):
            hard.append(f"slide {i + 1}: adegan {wc} kata (harus 12-30).")
        if sum(1 for w in _words(adegan) if w in _INDO_MARKERS) >= 2:
            hard.append(f"slide {i + 1}: adegan harus berbahasa Inggris.")
        m = _GORE_RE.search(adegan)
        if m:
            hard.append(
                f'slide {i + 1}: adegan memuat "{m.group(0)}" (dilarang; pakai siluet/benda simbolis).'
            )
        m = _TEXT_IN_IMAGE_RE.search(adegan)
        if m:
            hard.append(
                f'slide {i + 1}: adegan menyebut "{m.group(0)}"; gambar tidak boleh memuat teks.'
            )

        if not is_cover_scene and i < len(slides):
            ft = set(_words(it.frasa_slide))
            overlap = len(ft & set(_words(slides[i]))) / len(ft) if ft else 0.0
            if overlap < 0.6:
                soft.append(
                    f"slide {i + 1}: frasa_slide harus kutipan persis dari teks slide."
                )

        tok = _scene_tokens(adegan)
        for j, prev in enumerate(day_tokens):
            if _jaccard(tok, prev) >= SCENE_SAME_DAY_LIMIT:
                soft.append(f"adegan slide {i + 1} terlalu mirip adegan slide {j + 1}.")
                break
        day_tokens.append(tok)
        for old in ctx.scenes_taken:
            if _jaccard(tok, _scene_tokens(old)) >= SCENE_HISTORY_LIMIT:
                soft.append(
                    f'adegan slide {i + 1} terlalu mirip adegan lama: "{old[:80]}".'
                )
                break

    return hard, soft


# ==========================================
# PEMANGGILAN GEMINI
# ==========================================
_SAFETY = [
    types.SafetySetting(category=c, threshold="BLOCK_ONLY_HIGH")
    for c in (
        "HARM_CATEGORY_HARASSMENT",
        "HARM_CATEGORY_HATE_SPEECH",
        "HARM_CATEGORY_SEXUALLY_EXPLICIT",
        "HARM_CATEGORY_DANGEROUS_CONTENT",
    )
]
_last_call_ts = 0.0


def _throttle() -> None:
    """Jeda minimal antar panggilan Gemini (menghormati batas RPM tier gratis)."""
    global _last_call_ts
    wait = GEMINI_MIN_INTERVAL_SEC - (time.time() - _last_call_ts)
    if wait > 0:
        time.sleep(wait)
    _last_call_ts = time.time()


def _call_gemini(
    system_instruction: str, prompt_user: str, schema, temperature: float = 0.9
):
    """
    Memanggil Gemini (MODEL_NAME) dengan structured output dan mengembalikan instance
    Pydantic `schema`. Retry otomatis untuk 429/5xx/timeout dan JSON yang tidak lolos skema.
    """
    config = types.GenerateContentConfig(
        system_instruction=system_instruction,
        response_mime_type="application/json",
        response_schema=schema,
        temperature=temperature,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    last_exc: Optional[Exception] = None
    for attempt in range(1, API_MAX_RETRIES + 1):
        _throttle()
        try:
            response = client.models.generate_content(
                model=MODEL_NAME, contents=prompt_user, config=config
            )
            text = response.text
            if not text:
                raise ValueError("Respons Gemini kosong")
            return schema.model_validate_json(_strip_fences(text))
        except (ValidationError, ValueError) as e:
            last_exc = e
            print(
                f"   ⚠️ Respons Gemini tidak lolos skema (percobaan {attempt}/{API_MAX_RETRIES}): {str(e)[:160]}"
            )
        except Exception as e:  # noqa: BLE001 - error SDK/jaringan beragam
            last_exc = e
            msg = str(e)
            transient = any(
                k in msg
                for k in (
                    "429",
                    "500",
                    "502",
                    "503",
                    "504",
                    "RESOURCE_EXHAUSTED",
                    "UNAVAILABLE",
                    "DEADLINE",
                    "timed out",
                )
            )
            if not transient:
                raise
            wait = API_RETRY_BASE_SEC * attempt
            print(
                f"   ⚠️ Error Gemini (percobaan {attempt}/{API_MAX_RETRIES}): {msg[:150]}\n"
                f"      ulang dalam {wait}s..."
            )
            time.sleep(wait)
    raise last_exc if last_exc else RuntimeError("Gemini gagal tanpa pesan")



# ==========================================
# PEMBERSIHAN HASIL + RAKITAN
# ==========================================
def _clean_day(day: CarouselDay) -> CarouselDay:
    return day.model_copy(
        update={
            "topik": _clean_prose(day.topik),
            "asal_kisah": _clean_prose(day.asal_kisah),
            "kata_kunci_seo": [
                _clean_prose(k).strip(" .,") for k in day.kata_kunci_seo
            ],
            "fakta_inti": [_clean_prose(f) for f in day.fakta_inti],
            "judul_cover": (day.judul_cover or "").strip().upper(),
            "slide_texts": [_clean_prose(s) for s in day.slide_texts],
            "caption_isi": _clean_prose(day.caption_isi),
        }
    )


def _clean_tweets(raw: List[str]) -> List[str]:
    out = []
    for t in raw:
        t = _NUMBERING_RE.sub("", _clean_prose(t or ""))
        if t.strip():
            out.append(t.strip())
    return out


def _build_hashtags(day: CarouselDay) -> List[str]:
    pool = " ".join(
        [
            day.topik,
            day.asal_kisah,
            day.caption_isi,
            " ".join(day.slide_texts),
            " ".join(day.fakta_inti),
        ]
    ).lower()
    pool_words = set(_words(pool))
    tags: List[str] = list(
        BASE_HASHTAGS.get(day.kategori, BASE_HASHTAGS["urban_legend"])
    )
    seen = {t.lower() for t in tags}
    for raw in day.hashtag_topik:
        parts = re.findall(r"\w+", raw.replace("#", ""))
        if not parts or len(parts) > 3:
            continue
        if not all(
            p.lower() in pool_words for p in parts
        ):  # kata harus benar-benar ada di konten
            continue
        tag = "".join(p[:1].upper() + p[1:] for p in parts)
        if tag.lower() not in seen:
            tags.append(tag)
            seen.add(tag.lower())
    return tags[:5]


def _compose_caption(day: CarouselDay, ordinal: int) -> str:
    isi = day.caption_isi.strip()
    tagline = URBAN_TAGLINES[ordinal % len(URBAN_TAGLINES)]
    tags = _build_hashtags(day)

    def build() -> str:
        return f"{isi}\n\n{tagline}\n\n{' '.join('#' + t for t in tags)}"

    caption = build()
    while len(caption) > CAPTION_MAX_CHARS and len(tags) > 2:
        tags.pop()
        caption = build()
    return caption


def _compose_image_prompt(scene: SceneItem) -> str:
    return scene.adegan.strip().rstrip(".,; ") + URBAN_STYLE_ANCHOR


def _compose_thread_image_prompt(scene: SceneItem) -> str:
    return scene.adegan.strip().rstrip(".,; ") + URBAN_THREAD_STYLE_ANCHOR


# ==========================================
# TAHAP 1-3 (dengan retry)
# ==========================================
def _generate_carousels(
    brand_name: str,
    persona_prompt: str,
    specs: List[Dict[str, Any]],
    ctx: _Ctx,
    specific_topic: Optional[str],
) -> List[CarouselDay]:
    results: Dict[int, CarouselDay] = {}
    fallback: Dict[int, CarouselDay] = {}  # lolos aturan keras, hanya kena aturan lunak
    feedback: Dict[int, List[str]] = {}
    pending = [s["index"] for s in specs]
    by_index = {s["index"]: s for s in specs}

    for attempt in range(1, MAX_ATTEMPTS + 1):
        sub = [by_index[i] for i in pending]
        remapped = [
            dict(s, index=k) for k, s in enumerate(sub)
        ]  # prompt tetap berurutan 1..n
        fb_remap = {
            k: feedback[s["index"]]
            for k, s in enumerate(sub)
            if feedback.get(s["index"])
        }
        print(
            f"   ✍️  Tahap 1 (carousel+caption), percobaan {attempt}/{MAX_ATTEMPTS}, {len(sub)} hari..."
        )

        batch = _call_gemini(
            _carousel_system(brand_name, persona_prompt, remapped, ctx),
            _carousel_user(len(sub), fb_remap, specific_topic),
            CarouselBatch,
            temperature=0.95,
        )
        days = batch.hari
        if len(days) != len(sub):
            for i in pending:
                feedback[i] = [f"jumlah item hari harus {len(sub)}, bukan {len(days)}."]
            print(f"      ↻ Jumlah hari salah ({len(days)} != {len(sub)}), ulang...")
            continue

        still: List[int] = []
        for orig_idx, raw_day in zip(pending, days):
            day = _clean_day(raw_day)
            hard, soft = _validate_carousel_day(day, by_index[orig_idx], ctx)
            if not hard and not soft:
                results[orig_idx] = day
                ctx.accept_day(day)
                continue
            if not hard:
                fallback[orig_idx] = day
            feedback[orig_idx] = hard + soft
            still.append(orig_idx)
            print(
                f"      ↻ Hari {by_index[orig_idx]['date']}: {(hard + soft)[0][:110]}"
            )
        pending = still
        if not pending:
            break

    for i in pending:
        if i in fallback:
            print(
                f"   ⚠️ Hari {by_index[i]['date']}: aturan lunak tidak sepenuhnya terpenuhi, kandidat terbaik dipakai."
            )
            results[i] = fallback[i]
            ctx.accept_day(fallback[i])
        else:
            raise GenerationError(
                f"Carousel hari {by_index[i]['date']} gagal memenuhi aturan keras setelah "
                f"{MAX_ATTEMPTS} percobaan. Kesalahan terakhir: {'; '.join(feedback.get(i, [])[:3])}"
            )
    return [results[s["index"]] for s in specs]


def _generate_thread(
    brand_name: str, persona_prompt: str, day: CarouselDay
) -> List[str]:
    feedback: List[str] = []
    fallback: Optional[List[str]] = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(
            f"   🧵 Tahap 2 (thread) {day.tanggal}, percobaan {attempt}/{MAX_ATTEMPTS}..."
        )
        res = _call_gemini(
            _thread_system(brand_name, persona_prompt, day.kategori),
            _thread_user(day, feedback),
            ThreadResult,
            temperature=0.8,
        )
        tweets = _clean_tweets(res.tweets)
        hard, soft = _validate_thread(tweets, day)
        if not hard and not soft:
            return tweets
        if not hard:
            fallback = tweets
        feedback = hard + soft
        print(f"      ↻ Thread perlu perbaikan: {feedback[0][:110]}")

    if fallback:
        print(
            "   ⚠️ Thread: aturan lunak tidak sepenuhnya terpenuhi, kandidat terbaik dipakai."
        )
        return fallback
    raise GenerationError(
        f"Thread {day.tanggal} gagal memenuhi aturan setelah {MAX_ATTEMPTS} percobaan: {'; '.join(feedback[:3])}"
    )


def _generate_scenes(
    day: CarouselDay,
    ctx: _Ctx,
    slides: Optional[List[str]] = None,
    cover_first: bool = False,
) -> List[SceneItem]:
    if slides is None:
        slides = [s.strip() for s in day.slide_texts]
    feedback: List[str] = []
    fallback: Optional[List[SceneItem]] = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(
            f"   🎨 Tahap 3 (adegan) {day.tanggal}, percobaan {attempt}/{MAX_ATTEMPTS}..."
        )
        res = _call_gemini(
            _scene_system(ctx),
            _scene_user(slides, feedback, cover_first=cover_first),
            SceneResult,
            temperature=0.9,
        )
        hard, soft = _validate_scenes(res, slides, ctx, cover_first=cover_first)
        if not hard and not soft:
            return res.slides
        if not hard:
            fallback = res.slides
        feedback = hard + soft
        print(f"      ↻ Adegan perlu perbaikan: {feedback[0][:110]}")

    if fallback:
        print(
            "   ⚠️ Adegan: aturan lunak tidak sepenuhnya terpenuhi, kandidat terbaik dipakai."
        )
        return fallback
    raise GenerationError(
        f"Adegan {day.tanggal} gagal memenuhi aturan setelah {MAX_ATTEMPTS} percobaan: {'; '.join(feedback[:3])}"
    )


# ==========================================
# TAHAP B: KANDIDAT KISAH MINGGUAN
# ==========================================
def _shortlist_system(brand_name: str, persona_prompt: str) -> str:
    return f"""{_persona_rules(brand_name, persona_prompt)}

=== TUGAS: DAFTAR KANDIDAT KISAH MINGGUAN ===
Anda menyusun KANDIDAT kisah untuk satu minggu konten, bukan konten jadi.
Aturan:
- 8-10 kandidat, urut dari yang terkuat.
- Prioritaskan kisah yang sedang ramai dibicarakan kembali (bila ada blok tren).
- Jangan mengulang atau memiripkan kisah yang sudah pernah dibahas.
- Tiap kandidat spesifik: nama tempat, kasus, atau tahun yang benar-benar ada.
"""


def _shortlist_user(specs, ctx) -> str:
    cats = "\n".join(f"- {s['date'].isoformat()}: {s['category']}" for s in specs)
    hist = "\n".join(f"- {t}" for t in ctx.history_topics[:30]) or "- (belum ada)"
    seeds = "\n".join(f"- {t}" for t in ctx.topic_seeds) or "- (tidak tersedia)"
    return f"""Hari yang harus diisi minggu ini:
{cats}

{ctx.trends_block or "(tidak ada sinyal tren minggu ini)"}

KISAH YANG SUDAH PERNAH DIBAHAS (jangan diulang atau dimiripkan):
{hist}

KANDIDAT DARI PENCARIAN INTERNET (kisah nyata terdokumentasi; boleh dipakai bila
cocok dengan persona, dan WAJIB tetap diverifikasi keberadaannya):
{seeds}
"""


def _has_concrete_marker(text: str) -> bool:
    """
    True bila teks memuat penanda konkret: angka, atau nama diri/tempat (token
    berhuruf kapital yang BUKAN kata pertama kalimat dan bukan kata umum).
    Dipakai untuk menolak kandidat topik yang terlalu umum.
    """
    if re.search(r"\d", text or ""):
        return True
    toks = (text or "").split()
    for i, t in enumerate(toks):
        if i == 0:
            continue
        if len(t) > 2 and t[:1].isupper() and t.lower() not in _TOPIC_STOP:
            return True
    return False


_META_SOURCE_RE = re.compile(
    r"(saya (membaca|baca|lihat) (ulasan|laporan|berita|artikel)|ulasan dari|menurut (laporan|media|portal))",
    re.I,
)
_DOMAIN_RE = re.compile(r"\b[\w-]+\.(com|id|co|net|org|io)\b", re.I)


def _validate_shortlist(sl: WeeklyShortlist, specs, ctx) -> List[str]:
    errors: List[str] = []
    if len(sl.kandidat) < len(specs) + 1:
        errors.append(f"jumlah kandidat {len(sl.kandidat)} kurang dari {len(specs) + 1}.")
    seen: List[str] = []
    for k in sl.kandidat:
        t = k.topik.strip()
        wc = len(t.split())
        if not (3 <= wc <= 12):
            errors.append(f"kandidat '{t[:40]}' {wc} kata (harus 3-12).")
        if any(_ratio(t, h) >= 0.6 for h in ctx.history_topics[:60]):
            errors.append(f"kandidat '{t[:40]}' mirip kisah yang sudah pernah dibahas.")
        if any(_ratio(t, s2) >= 0.6 for s2 in seen):
            errors.append(f"kandidat '{t[:40]}' mirip kandidat lain di daftar yang sama.")
        if not _has_concrete_marker(t):
            errors.append(
                f"kandidat '{t[:40]}' terlalu umum; wajib memuat angka, nama, atau tempat spesifik."
            )
        seen.append(t)
    return errors


def _generate_weekly_shortlist(brand_name, persona_prompt, specs, ctx) -> List[str]:
    feedback: List[str] = []
    last: List[str] = []
    for attempt in (1, 2):
        user = _shortlist_user(specs, ctx)
        if feedback:
            user += "\n\nPERBAIKAN WAJIB:\n" + "\n".join(f"- {e}" for e in feedback)
        res = _call_gemini(
            _shortlist_system(brand_name, persona_prompt), user, WeeklyShortlist, temperature=0.8
        )
        last = [k.topik.strip() for k in res.kandidat if k.topik.strip()]
        feedback = _validate_shortlist(res, specs, ctx)
        if not feedback:
            break
    return last


def _run_pipeline(
    brand_name: str,
    persona_prompt: str,
    specs: List[Dict[str, Any]],
    ctx: _Ctx,
    specific_topic: Optional[str] = None,
) -> List[Dict[str, Any]]:
    # Sinyal tren mingguan (src/trends.py). Gagal/tidak tersedia -> blok kosong,
    # sehingga pemilihan kisah berjalan PERSIS seperti sebelum fitur ini.
    if not ctx.trends_block:
        try:
            ctx.trends_block = trends.build_trends_block("urban_stories")
            if ctx.trends_block:
                print("   📈 Sinyal tren mingguan dimuat ke prompt pemilihan kisah.")
        except Exception as e:  # noqa: BLE001
            print(f"   ⚠️ Deteksi tren dilewati ({e}).")

    # Gudang kisah dari internet bila memori model menipis (anti-fiksi).
    if not ctx.topic_seeds:
        try:
            ctx.topic_seeds = dedup.fetch_topic_seeds("urban_stories", k=6)
            if ctx.topic_seeds:
                print(f"   🌐 {len(ctx.topic_seeds)} kandidat kisah dari pencarian internet.")
        except Exception as e:  # noqa: BLE001
            print(f"   ⚠️ Pencarian kandidat kisah dilewati ({e}).")

    # Tahap B: kandidat kisah mingguan (skip untuk regenerate 1 hari / batch kecil).
    if not specific_topic and len(specs) >= 3 and not ctx.weekly_candidates:
        try:
            ctx.weekly_candidates = _generate_weekly_shortlist(
                brand_name, persona_prompt, specs, ctx
            )
            if ctx.weekly_candidates:
                print(f"   🗂️ {len(ctx.weekly_candidates)} kandidat kisah mingguan siap.")
        except Exception as e:  # noqa: BLE001
            print(f"   ⚠️ Shortlist mingguan dilewati ({e}).")

    # Tahap C: frasa pencarian nyata (Google Suggest) untuk grounding kata_kunci_seo.
    if not ctx.keyword_hints_block:
        try:
            seed = ctx.weekly_candidates or (
                [specific_topic] if specific_topic else []
            )
            if seed:
                hints = seo.build_keyword_hints(seed[:6])
                ctx.keyword_hints_block = seo.build_hints_block(hints)
                if ctx.keyword_hints_block:
                    print(
                        f"   🔑 Frasa pencarian nyata termuat untuk {len(hints)} kisah."
                    )
        except Exception as e:  # noqa: BLE001
            print(f"   ⚠️ Grounding kata kunci dilewati ({e}).")

    ctx.specific_topic = specific_topic

    days = _generate_carousels(brand_name, persona_prompt, specs, ctx, specific_topic)

    plans: List[Dict[str, Any]] = []
    for spec, day in zip(specs, days):
        tweets = _generate_thread(brand_name, persona_prompt, day)
        # === SATU-SATUNYA titik penyisipan cover (lihat catatan di llm.py) ===
        narr = [s.strip() for s in day.slide_texts]
        cover = (day.judul_cover or "").strip().upper()
        cover_first = bool(cover)
        slides = ([cover] + narr) if cover_first else narr
        scenes = _generate_scenes(day, ctx, slides=slides, cover_first=cover_first)
        prompts = [_compose_image_prompt(s) for s in scenes]
        sigs = [s.adegan.strip() for s in scenes]
        ctx.scenes_taken.extend(sigs)

        plans.append(
            {
                "tanggal": spec["date"].isoformat(),
                "topik": day.topik.strip(),
                "caption": _compose_caption(day, spec["date"].toordinal()),
                "slide_texts": slides,
                "image_prompts": prompts,
                "thread_script": "\n\n".join(
                    f"[TWEET {i}] {t}" for i, t in enumerate(tweets, 1)
                ),
                # gambar pembuka thread: bila ada cover, scene[0] adalah scene sampul;
                # pembuka thread tetap scene narasi pertama (index 1).
                "thread_image_prompt": (
                    _compose_thread_image_prompt(scenes[1 if cover_first else 0])
                    if len(scenes) > (1 if cover_first else 0)
                    else None
                ),
                # penanda struktur slide: 1 = lama (tanpa cover), 2 = cover di index 0
                "slide_schema_version": 2 if cover_first else 1,
                # metadata tambahan (dipakai Telegraph/log; tidak disimpan ke database)
                "kategori": day.kategori,
                "arc_name": spec["arc"]["name"],
                "sumber_urls": [],
                # tahap C: ikutkan kata kunci supaya grounding bisa diaudit & dipakai
                # ulang oleh tahap D (Telegraph) tanpa memanggil Gemini lagi.
                "kata_kunci_seo": [k.strip() for k in day.kata_kunci_seo],
                "thread_tweets": tweets,
                "image_scenes": sigs,
                "asal_kisah": day.asal_kisah,
            }
        )
        print(
            f"   ✅ {spec['date']} [{day.kategori}/{spec['arc']['name']}] "
            f"{len(day.slide_texts)} slide, {len(tweets)} tweet: {day.topik}"
        )
    return plans


# ==========================================
# SPEC HARI
# ==========================================
def _build_day_specs(
    start_date: date,
    num_days: int,
    category: Optional[str] = None,
    arc_name: Optional[str] = None,
    specific_topic: Optional[str] = None,
) -> List[Dict[str, Any]]:
    if category in VALID_CATEGORIES:
        cats: List[Optional[str]] = [category] * num_days
    elif specific_topic:
        cats = [None] * num_days  # model memilih kategori yang cocok dengan topik admin
    else:
        cats = _balanced_pick(list(VALID_CATEGORIES), num_days)

    fixed_arc = next((a for a in URBAN_ARC_TEMPLATES if a["name"] == arc_name), None)
    arcs = (
        [fixed_arc] * num_days
        if fixed_arc
        else _balanced_pick(URBAN_ARC_TEMPLATES, num_days)
    )
    regions = _balanced_pick(REGIONS_WEIGHTED, num_days)

    return [
        {
            "index": i,
            "date": start_date + timedelta(days=i),
            "category": cats[i],
            "arc": arcs[i],
            "region": None if specific_topic else regions[i],
            "closing_types": random.sample(CLOSING_TYPES, 2),
        }
        for i in range(num_days)
    ]


def _log_distribution(plans: List[Dict[str, Any]]) -> None:
    from collections import Counter

    sl = Counter(len(p["slide_texts"]) for p in plans)
    tw = Counter(len(p["thread_tweets"]) for p in plans)
    ct = Counter(p["kategori"] for p in plans)
    print(
        "   📊 Distribusi slide -> "
        + ", ".join(f"{k} slide: {v} hari" for k, v in sorted(sl.items()))
        + " | thread -> "
        + ", ".join(f"{k} tweet: {v} hari" for k, v in sorted(tw.items()))
        + " | kategori -> "
        + ", ".join(f"{k}: {v}" for k, v in sorted(ct.items()))
    )


# ==========================================
# API PUBLIK (kompatibel dengan run_planner.py / run_regenerate.py)
# ==========================================
def generate_weekly_plan(
    brand_name: str,
    persona_prompt: str,
    start_date: date,
    num_days: int = 7,
    previous_topics: Optional[List[str]] = None,
    previous_visual_objects: Optional[List[str]] = None,
    enable_persona_rotation: bool = False,  # diterima demi kompatibilitas; tidak dipakai
    previous_closings: Optional[List[str]] = None,
    previous_hooks: Optional[
        List[str]
    ] = None,  # diterima demi kompatibilitas; tidak dipakai
) -> List[Dict[str, Any]]:
    """
    Membuat rencana konten `num_days` hari mulai `start_date`. Tiap item berisi: tanggal, topik,
    caption, slide_texts, image_prompts, thread_script, plus metadata (kategori, arc_name,
    sumber_urls, thread_tweets, image_scenes, asal_kisah).
    Raise GenerationError kalau ada hari yang gagal memenuhi aturan keras.
    """
    specs = _build_day_specs(start_date, num_days)
    ctx = _Ctx(previous_topics, previous_closings, previous_visual_objects)
    plans = _run_pipeline(brand_name, persona_prompt, specs, ctx)
    _log_distribution(plans)
    return plans


def regenerate_single_day(
    brand_name: str,
    persona_prompt: str,
    target_date: date,
    specific_topic: Optional[str] = None,
    previous_topics: Optional[List[str]] = None,
    previous_visual_objects: Optional[List[str]] = None,
    enable_persona_rotation: bool = False,  # kompatibilitas
    arc_name: Optional[str] = None,
    category: Optional[str] = None,
    previous_closings: Optional[List[str]] = None,
    previous_hooks: Optional[List[str]] = None,  # kompatibilitas
) -> Dict[str, Any]:
    """Membuat ulang SATU hari. Mengembalikan dict dengan kunci yang sama seperti generate_weekly_plan."""
    specs = _build_day_specs(target_date, 1, category, arc_name, specific_topic)
    ctx = _Ctx(
        previous_topics,
        previous_closings,
        previous_visual_objects,
        enforce_topic_dedupe=not specific_topic,  # topik yang diminta admin tidak di-dedupe
    )
    return _run_pipeline(brand_name, persona_prompt, specs, ctx, specific_topic)[0]
