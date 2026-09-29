# src/llm.py  (v10)
#
# RINGKASAN PERUBAHAN DARI v9
# ---------------------------
# 1. STRUCTURED OUTPUT (response_schema + Pydantic). Template JSON tulisan tangan yang
#    rusak (kurung/koma hilang, key ber-spasi) dan field "scratch" yang di-pop() sudah
#    tidak perlu lagi -- skema dipaksa oleh Gemini sendiri.
# 2. TIGA TAHAP, bukan satu prompt raksasa (menghindari "instruction overload" di model lite):
#      Tahap 1  carousel + caption   (batch semua hari, supaya antar-hari saling tahu)
#      Tahap 2  thread X/Threads     (per hari; TIDAK boleh menyalin teks slide)
#      Tahap 3  adegan gambar        (per hari; dedupe terhadap histori + hari lain)
#    Ketiganya berbagi SATU basis fakta ("fakta_inti") sehingga caption, slide, dan
#    thread tidak saling bertentangan.
# 3. VALIDASI + RETRY di Python. Sebelumnya semua pengecekan hanya print(). Sekarang
#    aturan keras (jumlah slide, jumlah tweet, panjang, duplikasi gambar, dst) memicu
#    regenerasi dengan umpan balik spesifik; kalau tetap gagal -> GenerationError.
# 4. Gaya visual & deskripsi narator ditempel oleh PYTHON (bukan diminta ke Gemini),
#    jadi 100% konsisten dan tidak memakan token. Gemini hanya menulis "adegan".
# 5. Caption dirakit Python: isi + tagline + hashtag. Hashtag divalidasi terhadap isi
#    konten (kata harus benar-benar muncul) -> tidak ada lagi hashtag typo.
# 6. Contoh kalimat penutup/ekspresi TIDAK lagi ditulis di prompt (model kecil menyalinnya
#    mentah-mentah). Yang ada hanya daftar frasa TERLARANG + cek kemiripan terhadap histori.
# 7. "info_terkini": sumber (URL) wajib berasal dari hasil Tavily; kalau Tavily gagal,
#    hari itu otomatis turun jadi "info_teknologi" (tidak menggagalkan seluruh planner).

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

load_dotenv()

# ==========================================
# INISIALISASI API
# ==========================================
api_key = os.environ.get("GEMINI_API_KEY")
if not api_key:
    raise ValueError("❌ Error: GEMINI_API_KEY wajib diset di environment variables!")

client = genai.Client(api_key=api_key)

# Bisa dioverride lewat env GEMINI_MODEL tanpa ubah kode.
MODEL_NAME = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"

# Jeda minimum antar panggilan (detik) -- menjaga free tier tetap di bawah batas RPM.
GEMINI_MIN_INTERVAL_SEC = float(os.environ.get("GEMINI_MIN_INTERVAL_SEC") or "4")
API_MAX_RETRIES = 4  # untuk error jaringan/429/5xx/JSON rusak
API_RETRY_BASE_SEC = 8
MAX_ATTEMPTS = 5  # untuk pelanggaran aturan konten (validator)

tavily_api_key = os.environ.get("TAVILY_API_KEY")
tavily_client = TavilyClient(api_key=tavily_api_key) if tavily_api_key else None


class GenerationError(RuntimeError):
    """Konten gagal memenuhi aturan keras setelah semua percobaan ulang."""


# ==========================================
# ATURAN STRUKTUR (SATU SUMBER KEBENARAN -- dipakai prompt DAN validator)
# ==========================================
# Jumlah slide = 4 + len(bagian_slide): hook, awal, penjelasan inti, [bagian x N], penutup.
# N=1..4  ->  5..8 slide. N ditentukan Gemini dari daftar "bagian_slide" yang konkret,
# bukan dari "perasaan" -- itu yang membuat slide fleksibel benar-benar aktif.
SLIDE_LIMITS: Dict[str, Tuple[int, int]] = {
    "hook": (5, 25),
    "awal": (8, 35),
    "reveal": (8, 35),
    "bagian": (8, 35),
    "penutup": (3, 20),
}
MIN_BAGIAN, MAX_BAGIAN = 1, 4
SLIDE_TOLERANCE = (
    2  # toleransi kata di validator; prompt tetap meminta rentang SLIDE_LIMITS
)

# Thread: minimal 5, disarankan 6-8, maksimal 10. Batas karakter aman untuk X & Threads.
MIN_TWEETS, MAX_TWEETS = 5, 10
MAX_TWEETS_HARD = (
    MAX_TWEETS + 2
)  # batas validator; prompt tetap meminta maks MAX_TWEETS
TWEET_HARD_MAX_CHARS = 275
TWEET_HARD_MIN_CHARS = 100
TWEET_LAST_MIN_CHARS = 80
TWEET_SOFT_MIN_AVG = 130
TWEET_TARGET_MIN = 150  # hanya untuk teks prompt (target panjang per tweet)
TWEET_SIMILARITY_LIMIT = 0.75  # >= ini: ERROR (salinan slide)
TWEET_SIMILARITY_WARN = 0.60  # antara WARN dan LIMIT: hanya catatan

# Batas caption Telegram (sendMediaGroup) = 1024; sisakan margin.
CAPTION_MAX_CHARS = 1000

# ==========================================
# TAGLINE & HASHTAG DASAR (EDIT DI SINI KALAU BRAND BERUBAH)
# ==========================================
BRAND_TAGLINES: List[str] = [
    "Jangan follow, nanti ikutan gaptek.",
    "Bukan admin pinter, cuma bapak yang baru ngerti.",
]

# Hashtag tetap per kategori (ditulis tanpa '#'). Hashtag topik dibuat dari kata yang
# benar-benar muncul di konten (lihat _build_hashtags).
BASE_HASHTAGS: Dict[str, List[str]] = {
    "tips_hp": ["tipsHP", "bapakgaptek"],
    "info_teknologi": ["wawasanteknologi", "bapakgaptek"],
    "info_terkini": ["wawasanteknologi", "bapakgaptek"],
}

# ==========================================
# VISUAL: NARATOR & GAYA (DITEMPEL OLEH PYTHON)
# ==========================================
NARRATOR_DESC = (
    "a flat vector cartoon avatar of an Indonesian man in his 40s-50s, gray hair, "
    "round black-framed glasses, thick gray mustache, wearing a brown striped "
    "collared polo shirt"
)
STYLE_ANCHOR = (
    ", flat vector cartoon illustration, bold clean outlines, simple flat-to-semi-flat "
    "shading, semi-realistic proportions, soft pastel color palette, clean uncluttered "
    "background, main subject clearly in focus, generous empty negative space in the "
    "lower third of frame for text overlay, no text in image"
)
_STYLE_HEAD = ", flat vector cartoon illustration"

# Latar generik yang dulu membuat gambar monoton (meja kayu, laptop, sofa...).
_GENERIC_SCENE_KEYWORDS = (
    "desk",
    "laptop",
    "sofa",
    "living room",
    "coffee",
    "notebook",
    "wooden table",
)
MAX_GENERIC_SCENES_PER_DAY = 1
MAX_GENERIC_SCENES_PER_BATCH = 3
MAX_NARRATOR_SLIDES_PER_DAY = 2
SCENE_DUP_THRESHOLD = 0.50  # vs histori & batch
SCENE_SAME_DAY_THRESHOLD = 0.45

# ==========================================
# ARC CERITA (hanya 3 slide pertama yang beda antar-arc)
# ==========================================
TIPS_ARC_TEMPLATES: List[Dict[str, str]] = [
    {
        "name": "penasaran_dulu",
        "hook": "rasa penasaran/kebingungan awal narator",
        "awal": "apa yang tadinya dia kira atau salah pahami",
        "reveal": "apa yang ternyata terjadi, dijelaskan langsung dengan bahasa awam",
    },
    {
        "name": "kejadian_dulu",
        "hook": "momen kejadian/kesalahan konyol yang baru terjadi",
        "awal": "akibat dari 'belum tahu' itu, diceritakan lebih detail",
        "reveal": "ternyata ada fitur/cara yang bisa mencegah atau mengatasinya",
    },
    {
        "name": "fakta_mengejutkan",
        "hook": "satu fakta/pernyataan mengejutkan yang bikin lanjut baca",
        "awal": "reaksi awal narator saat menemukan fakta itu",
        "reveal": "kenapa itu bisa terjadi, dijelaskan dengan bahasa awam",
    },
    {
        "name": "dulu_vs_sekarang",
        "hook": "cara lama yang ribet yang selama ini dia lakukan",
        "awal": "ribetnya cara lama atau masalah yang sering muncul karenanya",
        "reveal": "ternyata ada cara yang lebih simpel, dijelaskan langsung",
    },
]

INFO_ARC_TEMPLATES: List[Dict[str, str]] = [
    {
        "name": "fakta_mengejutkan_info",
        "hook": "satu fakta/angka yang bikin kaget soal topik ini",
        "awal": "reaksi awal narator saat pertama membaca fakta itu",
        "reveal": "kenapa/bagaimana itu bisa terjadi, dijelaskan dengan bahasa awam",
    },
    {
        "name": "dulu_vs_sekarang_info",
        "hook": "gambaran teknologi/cara lama sebelum perkembangan ini",
        "awal": "keterbatasan cara lama itu, dari sudut pandang narator yang baru ngeh",
        "reveal": "sekarang sudah berubah jadi apa, dijelaskan dengan bahasa awam",
    },
    {
        "name": "kok_bisa_info",
        "hook": "pertanyaan 'kok bisa...' yang memancing penasaran",
        "awal": "momen narator mulai cari tahu jawabannya (baca berita/buku/browsing)",
        "reveal": "jawaban intinya, dijelaskan dengan bahasa awam",
    },
    {
        "name": "perbandingan_info",
        "hook": "dua hal yang sering dibandingkan orang terkait topik ini",
        "awal": "narator awalnya mengira salah satu jauh lebih unggul",
        "reveal": "ternyata perbandingannya lebih rumit, bedanya dijelaskan awam",
    },
]

# Jenis penutup (DESKRIPSI abstrak, tanpa kalimat contoh -- supaya tidak disalin).
CLOSING_TYPES: List[str] = [
    "takjub polos karena baru sadar skalanya/kerumitannya",
    "penasaran lanjut yang mengarah ke hal di sekitar pembaca",
    "refleksi kecil yang jujur tentang diri narator",
    "mengakui masih belum paham sebagian, sambil menyilakan pembaca mengoreksi",
    "rasa syukur sederhana yang spesifik pada topik hari ini",
    "satu pertanyaan ringan yang mudah dijawab pembaca",
]

# Frasa penutup yang sudah terlalu sering muncul (hasil audit) -- DILARANG.
CLOSING_BANNED_PHRASES: List[str] = [
    "kemajuan atau malah bikin was-was",
    "lompatan yang lumayan jauh",
    "baru ngeh, secanggih itu",
    "sebesar itu skalanya",
    "negara kita sendiri gimana",
    "yang lain juga baru tahu",
    "untung ada yang ngasih tahu",
    "kadang suka lupa, teknologi secanggih ini",
    "syukurlah sekarang sudah tahu caranya",
    "mungkin cuma saya yang telat tahu",
    "bikin was-was",
]

AI_CLICHES: List[str] = [
    "di era digital",
    "yuk simak",
    "jangan sampai ketinggalan",
    "menariknya",
    "tak hanya itu",
    "hal ini tentu",
    "perkembangan pesat",
    "penasaran? simak",
    "pernahkah kamu",
    "pernahkah anda",
]

# ==========================================
# PERSONA
# ==========================================
PERSONA_VARIANTS: List[Dict[str, str]] = [
    {
        "label": "bapak",
        "descriptor": (
            "bapak-bapak usia 40-an di Indonesia yang gaptek (gagap teknologi), "
            "bicara sebagai 'saya', BUKAN ahli/tech influencer; sering belajar hal baru "
            "dari istri, anak remajanya, atau anak magang di kantor"
        ),
    },
]

# ==========================================
# BANK TOPIK (dipertahankan dari v9; di-SAMPLE & diacak tiap generate)
# ==========================================
SHARED_TOPIC_DOMAIN_BANK: List[str] = [
    "grup WhatsApp keluarga/RT (misinformasi yang diteruskan, fitur mute/pin grup)",
    "belanja online (kode promo, checkout, lacak paket, chat dengan penjual, retur barang)",
    "anak sekolah (Zoom/Google Classroom, kuota internet, rapor digital, grup wali murid)",
    "pembayaran digital (QRIS, transfer, cicilan online, dompet digital, autodebet)",
    "media sosial (story, reels, filter, screen time, algoritma FYP)",
    "ojek online (estimasi harga, rating, chat driver, promo, GPS meleset)",
    "layanan pemerintah online (perpanjang SIM/STNK online, cek NIK, antrean rumah sakit online)",
    "streaming & hiburan (subscription bulanan lupa dibatalkan, rekomendasi tontonan, subtitle)",
    "keamanan akun (OTP, autentikasi 2 langkah, phishing, password manager)",
    "email & pekerjaan (rapat online, dokumen bersama/Google Docs, tanda tangan digital)",
    "smart home sederhana (lampu pintar, colokan wifi, CCTV rumah murah)",
    "kesehatan digital (booking dokter online, aplikasi BPJS, pengingat minum obat)",
    "kamera & foto HP (mode malam, cloud backup foto, scan dokumen pakai kamera HP)",
    "transportasi & jalan (e-toll, parkir digital, aplikasi peta, isi bensin non-tunai)",
    "hiburan anak/cucu (kontrol orang tua di YouTube Kids, screen time anak, game edukasi)",
    "keuangan pribadi (cek mutasi rekening online, investasi reksadana app, budgeting app)",
    "fitur HP yang jarang disadari (split screen, scan QR bawaan kamera, mode fokus)",
]

TECH_INFO_TOPIC_BANK: List[str] = [
    "superkomputer tercepat dunia (dipakai buat apa, seberapa gila kecepatannya dibanding HP biasa)",
    "PLTA vs PLTS (beda cara kerja, kapan yang satu lebih unggul dari yang lain)",
    "negara dengan pembangkit listrik tenaga nuklir (PLTN) terbesar/terbanyak di dunia",
    "negara dengan jaringan internet tercepat & paling stabil di dunia",
    "kabel internet bawah laut yang menghubungkan benua-benua",
    "perkembangan roket yang bisa dipakai berkali-kali (reusable rocket)",
    "satelit internet mengorbit rendah (internet dari langit, bukan dari kabel/tower)",
    "misi eksplorasi planet lain / bulan (wahana tanpa awak, rover, dsb)",
    "baterai raksasa penyimpan listrik untuk jaringan listrik kota (grid-scale battery)",
    "mobil listrik & teknologi pengisian daya cepat",
    "pusat data raksasa (data center) dan cara mereka didinginkan supaya tidak kepanasan",
    "chip/prosesor tercanggih dan kenapa ukurannya makin kecil tapi makin kuat",
    "robot industri di pabrik-pabrik otomotif/elektronik",
    "kereta cepat/kereta peluru di berbagai negara",
    "jaringan 5G/6G dan bedanya dengan generasi sebelumnya",
    "teknologi desalinasi air laut jadi air minum di negara kering",
    "gedung pencakar langit tertinggi dan tantangan tekniknya",
    "terowongan bawah laut/bawah tanah terpanjang di dunia",
    "perkembangan panel surya rumahan yang makin murah",
    "teknologi daur ulang sampah jadi listrik/bahan bakar",
]

# Tema tips yang sudah dibahas di mana-mana. Validator membatasi MAKSIMAL 1 hari per batch.
OVERUSED_TIPS_KEYWORDS = (
    "memori",
    "penyimpanan penuh",
    "cache",
    "baterai",
    "lemot",
    "notifikasi",
)


def _sample_bank(bank: List[str], k: int) -> str:
    sampled = random.sample(bank, k=min(k, len(bank)))
    return "\n".join(f"  - {d}" for d in sampled)


CATEGORY_META: Dict[str, Dict[str, Any]] = {
    "tips_hp": {
        "arcs": TIPS_ARC_TEMPLATES,
        "bank": SHARED_TOPIC_DOMAIN_BANK,
        "source": (
            "narator tahu ini dari ngoprek sendiri atau dikasih tahu istri/anak "
            "remajanya/anak magang di kantor"
        ),
        "bagian_role": (
            "LANGKAH yang narator lakukan sendiri, sudut pandang orang pertama "
            "('Saya buka...', 'Lalu saya pilih...'), BUKAN perintah ke pembaca. Wajib "
            "menyebut NAMA menu/tombol/letak persis seperti tampil di HP. Satu slide = "
            "satu atau dua langkah; kalau tips butuh lebih dari 2 layar/menu berbeda, "
            "pecah jadi beberapa bagian (jangan dipadatkan jadi kalimat generik)."
        ),
    },
    "info_teknologi": {
        "arcs": INFO_ARC_TEMPLATES,
        "bank": TECH_INFO_TOPIC_BANK,
        "source": "narator tahu ini dari iseng baca berita/buku/browsing santai (bukan ngoprek HP)",
        "bagian_role": (
            "DETAIL KONKRET / tahapan / dampak ke orang biasa: nama negara, perusahaan, "
            "teknologi, atau angka yang dihedge ('sekitar', 'kisaran'). Satu slide = satu "
            "fakta/tahap yang butuh kalimatnya sendiri; jangan menambah bagian yang cuma "
            "mengulang slide sebelumnya."
        ),
    },
    "info_terkini": {
        "arcs": INFO_ARC_TEMPLATES,
        "bank": TECH_INFO_TOPIC_BANK,
        "source": "narator baru baca berita minggu ini",
        "bagian_role": (
            "DETAIL KONKRET dari berita (nama pihak, angka, lokasi) yang ADA di blok hasil "
            "pencarian, dan dampaknya ke orang biasa. Satu slide = satu fakta/tahap."
        ),
    },
}
CONTENT_CATEGORIES = CATEGORY_META  # alias kompatibilitas v9


# ==========================================
# SKEMA OUTPUT (Structured Output)
# ==========================================
class CarouselDay(BaseModel):
    tanggal: str = Field(description="YYYY-MM-DD sesuai instruksi hari.")
    kategori: str = Field(
        description="Salinan PERSIS kategori hari ini: tips_hp / info_teknologi / info_terkini."
    )
    topik: str = Field(
        description="Judul singkat maksimal 10 kata dari sudut pandang 'baru nemu/baru ngerti'."
    )
    fakta_inti: List[str] = Field(
        description=(
            "4-7 fakta/langkah KONKRET yang menjadi dasar SEMUA konten hari ini (slide, caption, "
            "thread). Untuk tips_hp: urutan langkah lengkap dengan nama menu/tombol. Untuk info: "
            "mekanisme, nama pihak, angka (dihedge kalau tidak pasti), dampak, dan batasannya. "
            "Kalimat spesifik, bukan abstrak seperti 'berdampak besar'."
        )
    )
    bagian_slide: List[str] = Field(
        description=(
            "1-4 item; tiap item label singkat isi SATU slide di antara slide penjelasan inti dan "
            "penutup. Jumlah slide_texts HARUS = 4 + jumlah item ini."
        )
    )
    slide_texts: List[str] = Field(
        description=(
            "Urutan: hook, awal, penjelasan inti, satu slide per item bagian_slide, penutup. "
            "Tanpa emoji. Penutup selalu paling akhir."
        )
    )
    caption_isi: str = Field(
        description=(
            "Isi caption gaya jurnal pribadi narator, maksimal 650 karakter, memuat 1-2 kata kunci "
            "SEO alami. HANYA fakta dari fakta_inti/slide. Tanpa hashtag dan tanpa tagline "
            "(ditambah sistem). Emoji 0-2 saja, sesuai isi."
        )
    )
    hashtag_topik: List[str] = Field(
        description=(
            "2-3 hashtag spesifik topik, TANPA '#', tiap item 1-3 kata biasa (mis. 'kabel bawah "
            "laut'). Kata-katanya harus benar-benar muncul di teks konten."
        )
    )
    sumber_urls: List[str] = Field(
        description="Khusus info_terkini: URL persis dari blok hasil pencarian yang dipakai. Selain itu: []"
    )


class CarouselBatch(BaseModel):
    hari: List[CarouselDay]


class ThreadResult(BaseModel):
    istilah_dijelaskan: List[str] = Field(
        description=(
            "Isi DULU sebelum menulis tweets. Daftar istilah teknis/angka/klaim yang akan Anda "
            "perkenalkan, ditulis persis seperti muncul di tweet. Semuanya WAJIB dijelaskan maknanya."
        )
    )
    tweets: List[str] = Field(
        description="5-10 tweet, tanpa penomoran/penanda, tiap tweet maksimal 270 karakter."
    )


class SceneItem(BaseModel):
    frasa_slide: str = Field(
        description="Kutip 3-8 kata PERSIS dari teks slide yang digambarkan (bahasa Indonesia)."
    )
    narrator_tampil: bool = Field(
        description="true hanya jika slide memuat reaksi/tindakan narator."
    )
    ekspresi_narator: str = Field(
        description="English: gestur+ekspresi spesifik narator. String kosong jika narator_tampil=false."
    )
    adegan: str = Field(
        description="English, 12-30 kata: satu subjek utama yang jelas + latar sederhana. Tanpa teks/huruf di gambar."
    )


class SceneResult(BaseModel):
    slides: List[SceneItem]


# ==========================================
# UTIL TEKS
# ==========================================
_WORD_RE = re.compile(r"[a-z0-9]+")
_HASHTAG_LEAK_RE = re.compile(r"\s*#\w*")
_EMOJI_PATTERN = re.compile(
    "["
    "\U0001f300-\U0001faff"
    "\U00002600-\U000027bf"
    "\U0001f1e6-\U0001f1ff"
    "\U00002190-\U000021ff"
    "\U0000fe0f"
    "]+",
    flags=re.UNICODE,
)


def _words(text: str) -> List[str]:
    return _WORD_RE.findall((text or "").lower())


def _word_count(text: str) -> int:
    return len((text or "").split())


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def _strip_emoji(text: str) -> str:
    return _EMOJI_PATTERN.sub("", text or "").strip()


def _limit_emoji(texts: List[str], max_total: int = 1) -> List[str]:
    """Sisakan paling banyak `max_total` emoji di seluruh daftar teks (yang pertama)."""
    left = max_total
    out = []
    for t in texts:

        def _sub(m):
            nonlocal left
            if left > 0:
                left -= 1
                return m.group(0)
            return ""

        out.append(_EMOJI_PATTERN.sub(_sub, t).strip())
    return out


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


_TOPIC_STOP = {
    "baru",
    "tahu",
    "ternyata",
    "ada",
    "cara",
    "bisa",
    "yang",
    "dan",
    "untuk",
    "jadi",
    "tanpa",
    "ribet",
    "segini",
    "gini",
    "itu",
    "ini",
    "kok",
    "sih",
    "mau",
    "dari",
    "pada",
    "dengan",
    "saya",
    "kalau",
    "bikin",
}


def _topic_tokens(topic: str) -> set:
    return {w for w in _words(topic) if w not in _TOPIC_STOP and len(w) > 2}


def _find_similar_topic(topic: str, others: List[str]) -> Optional[str]:
    tk = _topic_tokens(topic)
    for o in others:
        ok = _topic_tokens(o)
        if (tk and ok and _jaccard(tk, ok) >= 0.5) or _ratio(topic, o) >= 0.78:
            return o
    return None


def _domain_of(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


# ==========================================
# ADEGAN GAMBAR: KOMPOSISI, PARSING HISTORI, DEDUPE
# ==========================================
_SCENE_STOP = set(
    "a an the of on in at with and to for its his their from next by is are as into over under "
    "one small large big soft simple clear showing shown near".split()
)
_INDO_MARKERS = {
    "dengan",
    "yang",
    "sebelah",
    "cahaya",
    "terbuka",
    "tulisan",
    "untuk",
    "dari",
    "pada",
    "sedang",
    "ada",
    "itu",
    "ini",
    "dan",
    "di",
    "ke",
    "atau",
    "tangan",
    "meja",
    "rumah",
}
_STYLE_WORDS = ("flat vector", "cartoon", "pastel", "outline", "illustration style")
_NARRATOR_LOOKS = ("gray hair", "glasses", "mustache", "polo", "indonesian man")


def _scene_tokens(text: str) -> set:
    return {w for w in _words(text) if w not in _SCENE_STOP and len(w) > 2}


def _prompt_to_scene(prompt: str) -> str:
    """Kembalikan 'adegan murni' dari image_prompt lama/baru (tanpa gaya & deskripsi narator)."""
    p = (prompt or "").split(_STYLE_HEAD)[0].strip()
    if p.startswith(NARRATOR_DESC):
        p = "narrator " + p[len(NARRATOR_DESC) :].lstrip(", ").strip()
    return p.strip(" ,")


def _compose_image_prompt(scene: SceneItem) -> str:
    adegan = scene.adegan.strip().rstrip(".,; ")
    if scene.narrator_tampil:
        expr = scene.ekspresi_narator.strip().rstrip(".,; ")
        body = f"{NARRATOR_DESC}, {expr}, {adegan}"
    else:
        body = adegan
    return body + STYLE_ANCHOR


def _scene_signature(scene: SceneItem) -> str:
    if scene.narrator_tampil:
        return f"narrator {scene.ekspresi_narator.strip()}, {scene.adegan.strip()}"
    return scene.adegan.strip()


def _is_generic_scene(sig: str) -> bool:
    low = sig.lower()
    return any(k in low for k in _GENERIC_SCENE_KEYWORDS)


def _history_scene_signatures(
    previous_visual_objects: Optional[List[str]],
) -> List[str]:
    sigs: List[str] = []
    for p in previous_visual_objects or []:
        if (
            not isinstance(p, str) or len(p) < 20
        ):  # buang serpihan (mis. karakter tunggal)
            continue
        s = _prompt_to_scene(p)
        if s:
            sigs.append(s)
    return sigs


def _find_similar_scene(sig: str, others: List[str], threshold: float) -> Optional[str]:
    tk = _scene_tokens(sig)
    for o in others:
        if _jaccard(tk, _scene_tokens(o)) >= threshold:
            return o
    return None


# ==========================================
# CONTEXT BATCH (histori + apa yang sudah diterima di batch ini)
# ==========================================
class _Ctx:
    def __init__(
        self,
        previous_topics: Optional[List[str]],
        previous_closings: Optional[List[str]],
        previous_visual_objects: Optional[List[str]],
        search_urls: Optional[List[str]] = None,
        enforce_topic_dedupe: bool = True,
    ):
        self.history_topics = [
            t for t in (previous_topics or []) if isinstance(t, str) and t
        ]
        self.history_closings = [
            c for c in (previous_closings or []) if isinstance(c, str) and c
        ]
        self.search_urls = set(search_urls or [])
        self.enforce_topic_dedupe = enforce_topic_dedupe
        self.topics_seen: List[str] = list(self.history_topics)
        self.closings_seen: List[str] = list(self.history_closings)
        self.overused_hits = 0
        self.scenes_taken: List[str] = _history_scene_signatures(
            previous_visual_objects
        )
        self.generic_scene_hits = 0
        self.accepted_dates: set = set()

    def accept_day(self, day: CarouselDay) -> None:
        self.topics_seen.append(day.topik)
        if day.slide_texts:
            self.closings_seen.append(day.slide_texts[-1])
        if _is_overused_tip(day):
            self.overused_hits += 1


def _is_overused_tip(day: CarouselDay) -> bool:
    if day.kategori != "tips_hp":
        return False
    blob = f"{day.topik} {day.slide_texts[0] if day.slide_texts else ''}".lower()
    return any(k in blob for k in OVERUSED_TIPS_KEYWORDS)


# ==========================================
# VALIDATOR: CAROUSEL + CAPTION
# ==========================================
_MENU_WORDS = (
    "menu",
    "tombol",
    "opsi",
    "pengaturan",
    "setelan",
    "ikon",
    "tab",
    "pilih",
    "ketuk",
    "masuk ke",
)
_IMPERATIVE_START = re.compile(
    r"^(coba|lakukan|buka|pilih|tekan|klik|ketuk|silakan)\b", re.IGNORECASE
)
_CONCRETE_MARKERS = (
    "persen",
    "%",
    "kali lipat",
    " kali ",
    "juta",
    "miliar",
    "triliun",
    "ribu",
    " km",
    "kilometer",
    "meter",
    "detik",
    "jam",
    "tahun",
    "watt",
    "derajat",
    "ton",
    "dibanding",
    "negara",
    "jepang",
    "china",
    "amerika",
    "eropa",
    "korea",
    "india",
    "indonesia",
    "rp",
    "dolar",
    "dollar",
)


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


def _build_hashtags(day: CarouselDay, category: str) -> Tuple[List[str], List[str]]:
    corpus = set(
        _words(
            " ".join(
                [
                    day.topik,
                    day.caption_isi,
                    " ".join(day.slide_texts),
                    " ".join(day.fakta_inti),
                ]
            )
        )
    )
    tags = [f"#{t}" for t in BASE_HASHTAGS.get(category, [])]
    valid_topical, dropped = [], []
    for raw in day.hashtag_topik:
        ws = _words(raw)
        if not ws or len(ws) > 3 or not all(w in corpus for w in ws):
            dropped.append(raw)
            continue
        tag = "#" + "".join(ws)
        if tag.lower() not in [t.lower() for t in tags + valid_topical]:
            valid_topical.append(tag)
    if len(valid_topical) < 2:
        seen = {t.lower() for t in tags + valid_topical}
        for w in _words(day.topik):
            if w in _TOPIC_STOP or len(w) < 4:
                continue
            tag = "#" + w
            if tag.lower() not in seen:
                valid_topical.append(tag)
                seen.add(tag.lower())
            if len(valid_topical) >= 2:
                break
    return tags + valid_topical[:3], dropped


def _compose_caption(day: CarouselDay, category: str, rotation_index: int) -> str:
    body = day.caption_isi.strip()
    for tg in BRAND_TAGLINES:
        body = body.replace(tg, "")
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    tagline = BRAND_TAGLINES[rotation_index % len(BRAND_TAGLINES)]
    tags, _ = _build_hashtags(day, category)
    return f"{body}\n\n{tagline}\n\n{' '.join(tags)}"


def _validate_carousel_day(
    day: CarouselDay, spec: Dict[str, Any], ctx: _Ctx
) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    cat = spec["category"]
    slides = [s.strip() for s in day.slide_texts]
    n = len(slides)

    if day.kategori != cat:
        errors.append(f'field kategori harus "{cat}", bukan "{day.kategori}".')

    if not (4 + MIN_BAGIAN <= n <= 4 + MAX_BAGIAN):
        errors.append(
            f"slide_texts harus {4 + MIN_BAGIAN}-{4 + MAX_BAGIAN} slide (sekarang {n})."
        )

    if not day.topik.strip() or _word_count(day.topik) > 12:
        errors.append("topik kosong atau lebih dari 12 kata.")
    if len(day.fakta_inti) < 3 or any(len(f.split()) < 3 for f in day.fakta_inti):
        errors.append(
            "fakta_inti minimal 3 item dan tiap item berupa kalimat spesifik (>=3 kata)."
        )

    # panjang kata per peran slide
    bad_len = []
    for i, s in enumerate(slides):
        role = _slide_role(i, n)
        lo, hi = SLIDE_LIMITS[role]
        wc = _word_count(s)
        if not (lo - SLIDE_TOLERANCE <= wc <= hi + SLIDE_TOLERANCE):
            bad_len.append(f"slide {i + 1} ({role}) {wc} kata, harus {lo}-{hi}")
    if bad_len:
        errors.append("panjang slide tidak sesuai: " + "; ".join(bad_len) + ".")

    joined_all = " ".join(slides + [day.caption_isi]).lower()
    for c in AI_CLICHES:
        if c in joined_all:
            errors.append(f'klise AI terlarang muncul: "{c}".')

    # penutup: tidak boleh frasa terlarang / mirip penutup lama
    if slides:
        closing = slides[-1].lower()
        for ph in CLOSING_BANNED_PHRASES:
            if ph in closing:
                errors.append(
                    f'penutup memakai frasa yang sudah terlalu sering dipakai: "{ph}". Tulis kalimat baru.'
                )
                break
        for old in ctx.closings_seen:
            if _ratio(slides[-1], old) >= 0.72:
                errors.append(
                    f'penutup terlalu mirip penutup sebelumnya: "{old[:70]}". Tulis kalimat baru.'
                )
                break

    # topik: tidak boleh mirip histori/batch; tema tips terlalu umum maksimal 1 per batch
    if ctx.enforce_topic_dedupe:
        dup = _find_similar_topic(day.topik, ctx.topics_seen)
        if dup:
            errors.append(
                f'topik terlalu mirip dengan topik yang sudah ada: "{dup}". Pilih topik lain.'
            )
    if _is_overused_tip(day) and ctx.overused_hits >= 1:
        errors.append(
            "tema tips (memori/cache/baterai/lemot/notifikasi) sudah dipakai hari lain di batch ini. "
            "Pilih tema tips yang berbeda."
        )

    # kategori-spesifik
    bagian_slides = slides[3:-1] if n >= 5 else []
    if cat == "tips_hp":
        if bagian_slides:
            if not any(w in " ".join(bagian_slides).lower() for w in _MENU_WORDS):
                errors.append(
                    "slide langkah tips belum menyebut nama menu/tombol yang konkret."
                )
            if not any(re.search(r"\bsaya\b", s.lower()) for s in bagian_slides):
                errors.append(
                    "slide langkah tips harus sudut pandang orang pertama ('Saya ...')."
                )
            for s in bagian_slides:
                if _IMPERATIVE_START.match(s):
                    errors.append(
                        f'slide langkah berupa perintah ke pembaca: "{s[:50]}...". Ubah jadi orang pertama.'
                    )
                    break
    else:
        blob = " ".join(day.fakta_inti).lower()
        if not (
            any(ch.isdigit() for ch in blob)
            or any(m in blob for m in _CONCRETE_MARKERS)
        ):
            warnings.append(
                "fakta_inti masih terlalu abstrak; tambahkan angka (dihedge)/nama negara/perusahaan/teknologi."
            )
        if (
            re.search(r"(berdasarkan|menurut) laporan|berita terkini", joined_all)
            and cat != "info_terkini"
        ):
            errors.append(
                'jangan menulis "berdasarkan laporan/berita terkini" -- hari ini bukan kategori info_terkini.'
            )

    if cat == "info_terkini":
        if not day.sumber_urls:
            errors.append("sumber_urls wajib diisi (URL dari blok hasil pencarian).")
        else:
            bad = [u for u in day.sumber_urls if u not in ctx.search_urls]
            if bad:
                errors.append(
                    f"sumber_urls berisi URL yang tidak ada di hasil pencarian: {bad[:2]}."
                )
        outlets = {
            _domain_of(u).split(".")[0] for u in day.sumber_urls if u in ctx.search_urls
        }
        if outlets and not any(o and o in joined_all for o in outlets):
            warnings.append(
                "sebut nama media sumber (mis. nama situsnya) di salah satu slide atau caption."
            )
    elif day.sumber_urls:
        warnings.append("sumber_urls seharusnya kosong untuk kategori ini.")

    # caption
    cap = day.caption_isi
    if "#" in cap:
        errors.append("caption_isi tidak boleh berisi hashtag (ditambah sistem).")
    tags, dropped = _build_hashtags(day, cat)
    n_topical = len(tags) - len(BASE_HASHTAGS.get(cat, []))
    if n_topical < 2:
        errors.append(
            f"hashtag_topik yang valid kurang dari 2 (dibuang: {dropped}); pakai kata yang benar-benar ada di konten."
        )
    tagline = max(BRAND_TAGLINES, key=len)
    total_len = len(cap.strip()) + 2 + len(tagline) + 2 + len(" ".join(tags))
    if total_len > CAPTION_MAX_CHARS:
        errors.append(
            f"caption terlalu panjang ({total_len} > {CAPTION_MAX_CHARS} karakter dengan tagline+hashtag). Ringkas caption_isi."
        )
    facts_blob = " ".join(slides + day.fakta_inti).lower()
    for m in re.finditer(r"sebesar ([a-z ]{3,30})", cap.lower()):
        head = " ".join(m.group(1).split()[:2])
        if head and head not in facts_blob:
            errors.append(
                f'perbandingan ukuran di caption ("sebesar {head}...") tidak ada di slide/fakta_inti.'
            )
    if "🤯👍📱" in cap:
        errors.append(
            "kombinasi emoji 🤯👍📱 sudah terlalu sering dipakai; pilih emoji lain (atau tanpa emoji)."
        )

    return errors, warnings


# ==========================================
# VALIDATOR: THREAD
# ==========================================
_TWEET_END = re.compile(r"[.?!…][\"')”’]?$")
_CLIFFHANGER = re.compile(
    r"bersambung|nanti saya (lanjut|cerita|bahas)|akan saya bahas|thread (berikut|selanjut)",
    re.IGNORECASE,
)
_HUMBLE_MARKERS = (
    "mohon dikoreksi",
    "kalau saya keliru",
    "kalau saya salah",
    "setahu saya",
    "seingat saya",
    "kalau tidak salah",
    "yang saya baca",
    "yang saya tangkap",
    "kalau saya tidak salah",
    "koreksi",
    "belum paham",
    "belum sepenuhnya paham",
)
_ANALOGY_MARKERS = ("ibarat", "bagaikan", "layaknya", "kayak", "seperti halnya")


def _clean_tweets(raw: List[str]) -> List[str]:
    tweets = []
    for t in raw:
        t = re.sub(
            r"^\s*\[?TWEET\s*\d+\]?\s*[:.\-]?\s*", "", t.strip(), flags=re.IGNORECASE
        )
        t = re.sub(r"^\s*\d+\s*/\s*\d*\s*", "", t)
        t = t.strip()
        if t:
            tweets.append(t)
    return _limit_emoji(tweets, 1)


def _validate_thread(
    res: ThreadResult, day: CarouselDay, category: str
) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    tweets = _clean_tweets(res.tweets)
    n = len(tweets)

    if n < MIN_TWEETS:
        errors.append(
            f"thread hanya {n} tweet; MINIMAL {MIN_TWEETS} (disarankan 6-8) supaya tidak ada penjelasan yang menggantung."
        )
    if n > MAX_TWEETS_HARD:
        errors.append(f"thread {n} tweet; maksimal {MAX_TWEETS}.")
    elif n > MAX_TWEETS:
        warnings.append(f"thread {n} tweet; idealnya maksimal {MAX_TWEETS}.")
    if len(day.fakta_inti) >= 5 and n == MIN_TWEETS:
        warnings.append(
            "fakta_inti banyak; 5 tweet biasanya terlalu padat. Pertimbangkan 6-8 tweet."
        )

    problems = []
    for i, t in enumerate(tweets, 1):
        last = i == n
        lo = TWEET_LAST_MIN_CHARS if last else TWEET_HARD_MIN_CHARS
        if len(t) > TWEET_HARD_MAX_CHARS:
            problems.append(
                f"tweet {i} {len(t)} karakter (maks {TWEET_HARD_MAX_CHARS})"
            )
        elif len(t) < lo:
            problems.append(
                f"tweet {i} hanya {len(t)} karakter (min {lo}); tambahkan penjelasan, bukan basa-basi"
            )
        if not _TWEET_END.search(_strip_emoji(t)):
            problems.append(
                f"tweet {i} tidak diakhiri tanda baca akhir kalimat (terpotong?)"
            )
        if "#" in t:
            problems.append(f"tweet {i} berisi hashtag")
    if problems:
        errors.append("; ".join(problems) + ".")

    if tweets and "?" not in tweets[-1]:
        errors.append(
            "tweet terakhir wajib memuat satu pertanyaan ringan untuk pembaca."
        )

    blob = " ".join(tweets).lower()
    for c in AI_CLICHES:
        if c in blob:
            errors.append(f'klise AI terlarang muncul di thread: "{c}".')
    if _CLIFFHANGER.search(blob):
        errors.append(
            "thread berisi janji lanjutan/cliffhanger; semua penjelasan harus selesai di thread ini."
        )
    if tweets:
        for ph in CLOSING_BANNED_PHRASES:
            if ph in tweets[-1].lower():
                errors.append(f'tweet penutup memakai frasa terlarang: "{ph}".')
                break

    # WAJIB berbeda dari carousel
    copies = []
    near = []
    for i, t in enumerate(tweets, 1):
        best = max((_ratio(t, s) for s in day.slide_texts), default=0.0)
        if best >= TWEET_SIMILARITY_LIMIT:
            copies.append(f"tweet {i} (kemiripan {best:.2f})")
        elif best >= TWEET_SIMILARITY_WARN:
            near.append(f"tweet {i} ({best:.2f})")
    if near:
        warnings.append("tweet cukup mirip slide: " + ", ".join(near) + ".")
    if copies:
        errors.append(
            "tweet terlalu mirip teks slide carousel: "
            + ", ".join(copies)
            + ". Tulis ulang dengan penjelasan yang LEBIH detail dan teknis, bukan salinan slide."
        )

    if category == "tips_hp":
        if not any(w in blob for w in _MENU_WORDS):
            errors.append("thread tips harus menyebut nama menu/tombol yang konkret.")

    avg = sum(len(t) for t in tweets) / n if n else 0
    if n and avg < TWEET_SOFT_MIN_AVG:
        warnings.append(
            f"rata-rata panjang tweet {avg:.0f} karakter; tambahkan detail teknis (target ~{TWEET_SOFT_MIN_AVG}-260)."
        )
    missing = [
        t for t in res.istilah_dijelaskan if t.strip() and t.strip().lower() not in blob
    ]
    if missing:
        warnings.append(
            f"istilah yang dijanjikan tidak muncul di tweet: {missing[:4]}."
        )
    if not any(m in blob for m in _HUMBLE_MARKERS):
        warnings.append(
            "belum ada penanda merendah (mis. 'kalau saya tidak salah tangkap', 'mohon dikoreksi'); tambahkan secara natural."
        )
    if sum(blob.count(m) for m in _ANALOGY_MARKERS) > 2:
        warnings.append(
            "terlalu banyak analogi; pakai maksimal satu dan hanya bila benar-benar memperjelas."
        )
    return errors, warnings


# ==========================================
# VALIDATOR: ADEGAN GAMBAR
# ==========================================
def _validate_scenes(
    res: SceneResult, slides: List[str], ctx: _Ctx
) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    items = res.slides
    if len(items) != len(slides):
        return [
            f"jumlah item slides harus {len(slides)} (sekarang {len(items)})."
        ], warnings

    day_sigs: List[str] = []
    generic_today = 0
    narrator_today = 0
    for i, (it, text) in enumerate(zip(items, slides), 1):
        ad = it.adegan.strip()
        low = ad.lower()
        wc = _word_count(ad)
        if not (8 <= wc <= 40):
            errors.append(f"slide {i}: adegan {wc} kata (harus 12-30, toleransi 8-40).")
        if set(_words(ad)) & _INDO_MARKERS:
            errors.append(
                f"slide {i}: adegan harus 100% bahasa Inggris (ada kata Indonesia)."
            )
        if any(w in low for w in _STYLE_WORDS):
            errors.append(
                f"slide {i}: jangan tulis kata gaya (flat vector/cartoon/pastel); sistem menambahkan sendiri."
            )
        both = f"{low} {it.ekspresi_narator.lower()}"
        if any(w in both for w in _NARRATOR_LOOKS):
            errors.append(
                f"slide {i}: jangan mendeskripsikan wajah/pakaian narator; sistem menambahkan sendiri."
            )
        if it.narrator_tampil:
            narrator_today += 1
            if not it.ekspresi_narator.strip():
                errors.append(
                    f"slide {i}: narrator_tampil=true tapi ekspresi_narator kosong."
                )
        # grounding ke teks slide
        fw = [w for w in _words(it.frasa_slide) if len(w) > 3]
        sw = set(_words(text))
        if not fw or sum(w in sw for w in fw) / len(fw) < 0.6:
            errors.append(
                f"slide {i}: frasa_slide harus dikutip dari teks slide itu, lalu adegan menggambarkan hal tersebut."
            )

        sig = _scene_signature(it)
        if _is_generic_scene(sig):
            generic_today += 1
        d1 = _find_similar_scene(sig, ctx.scenes_taken, SCENE_DUP_THRESHOLD)
        if d1:
            errors.append(
                f'slide {i}: adegan terlalu mirip adegan yang sudah pernah dipakai: "{d1[:80]}". Ganti objek utamanya.'
            )
        d2 = _find_similar_scene(sig, day_sigs, SCENE_SAME_DAY_THRESHOLD)
        if d2:
            errors.append(
                f'slide {i}: adegan terlalu mirip slide lain hari ini: "{d2[:80]}".'
            )
        day_sigs.append(sig)

    if narrator_today > MAX_NARRATOR_SLIDES_PER_DAY:
        errors.append(
            f"narator tampil di {narrator_today} slide; maksimal {MAX_NARRATOR_SLIDES_PER_DAY}."
        )
    if generic_today > MAX_GENERIC_SCENES_PER_DAY:
        errors.append(
            "terlalu banyak adegan meja/laptop/sofa/ruang tamu/kopi hari ini (maks 1); pakai objek nyata dari topik."
        )
    if ctx.generic_scene_hits + generic_today > MAX_GENERIC_SCENES_PER_BATCH:
        errors.append(
            "kuota adegan latar generik (meja/laptop/sofa/kopi) untuk batch ini habis; gambarkan objek/lokasi nyata dari topik."
        )
    return errors, warnings


# ==========================================
# PROMPT BUILDER
# ==========================================
def _persona_rules(brand_name: str, persona_prompt: str) -> str:
    return f"""Anda penulis konten untuk akun edukasi teknologi "{brand_name}".
Karakter brand: {persona_prompt}

NARATOR: bapak-bapak Indonesia usia 40-an yang gaptek, bicara sebagai "saya". Dia BUKAN ahli dan BUKAN tech influencer;
dia jujur baru mengerti sesuatu lalu menceritakannya apa adanya. Dia selalu memposisikan diri LEBIH RENDAH dari pembaca
(anggap pembaca lebih pintar dan lebih update), tidak menggurui, tidak sok tahu, dan tidak pernah menyiratkan pembaca ikut gaptek.

GAYA BAHASA: bahasa Indonesia sehari-hari yang biasa saja, seperti bapak-bapak cerita ke tetangga. Teknis boleh, asal setiap
istilah langsung dijelaskan dengan kata awam. Kalimat lengkap, tidak menggantung. Variasikan pembuka dan panjang kalimat.
ANALOGI: hanya kalau langsung "klik" tanpa perlu dijelaskan lagi, maksimal SATU per konten. Kalau ragu, jelaskan langsung.
DILARANG: {", ".join(f'"{c}"' for c in AI_CLICHES)}, kalimat perintah ke pembaca ("Coba lakukan...", "Anda harus..."),
dan kalimat yang menyiratkan pembaca gaptek ("Yang lain juga baru tahu?").
AKURASI: jangan mengarang. Kalau ragu soal angka/tanggal/rekor, pakai "sekitar", "kisaran", "katanya", atau buang angkanya;
jangan menyebut "yang tercepat/terbesar saat ini" sebagai fakta pasti."""


def _category_rules(category: str) -> str:
    if category == "tips_hp":
        return (
            "TIPS HP: pilih tips yang AMAN dan benar-benar ada di Android/iPhone/aplikasi populer. Sebut nama menu persis. "
            "Bedakan tegas 'Hapus Cache' (aman) dari 'Hapus Data' (mereset aplikasi/logout) dan sebut risikonya bila relevan. "
            "Jangan sarankan reset pabrik/root. Kalau tidak yakin nama menunya, pilih tips lain."
        )
    if category == "info_terkini":
        return (
            "INFO TERKINI: topik dan SEMUA fakta HANYA dari blok 'HASIL PENCARIAN' di prompt user. Isi sumber_urls dengan URL persis "
            "dari blok itu, sebut nama medianya di slide/caption, dan jangan menulis 'berdasarkan laporan berita terkini' yang generik. "
            "Kalau tidak ada item yang bisa dijelaskan awam, pilih SATU yang paling jelas."
        )
    return (
        "INFO TEKNOLOGI: wawasan teknologi/sains/infrastruktur dari bacaan narator (bukan tips HP, bukan berita hari ini). "
        "Pakai nama negara/perusahaan/teknologi dan angka yang dihedge; jangan menulis seolah-olah dari berita terbaru."
    )


def _day_block(spec: Dict[str, Any]) -> str:
    cat = spec["category"]
    meta = CATEGORY_META[cat]
    arc = spec["arc"]
    ct = " / ".join(spec["closing_types"])
    lim = SLIDE_LIMITS
    return f"""### Hari ke-{spec['index'] + 1} (item array index {spec['index']}) -- tanggal {spec['date'].isoformat()}
- kategori: "{cat}" (isi field kategori PERSIS ini)
- {_category_rules(cat)}
- Sumber tahu narator: {meta['source']}.
- Struktur cerita "{arc['name']}":
  slide 1 hook ({lim['hook'][0]}-{lim['hook'][1]} kata): {arc['hook']}.
  slide 2 awal ({lim['awal'][0]}-{lim['awal'][1]} kata): {arc['awal']}.
  slide 3 penjelasan inti ({lim['reveal'][0]}-{lim['reveal'][1]} kata): {arc['reveal']}.
  slide 4 dst = satu slide per item bagian_slide ({lim['bagian'][0]}-{lim['bagian'][1]} kata per slide): {meta['bagian_role']}
  slide terakhir penutup ({lim['penutup'][0]}-{lim['penutup'][1]} kata): refleksi/fakta kecil + ajakan ringan; jenis hari ini: {ct}.
  Penutup WAJIB kalimat baru, bukan frasa yang sering dipakai.
- Pemantik ide (urutan acak, bukan prioritas, boleh di luar daftar):
{_sample_bank(meta['bank'], 5)}"""


def _carousel_system(
    brand_name: str, persona_prompt: str, specs: List[Dict[str, Any]], ctx: _Ctx
) -> str:
    history = ""
    if ctx.history_topics:
        recent = ctx.history_topics[:40]
        history += (
            "\nTOPIK YANG SUDAH PERNAH DIBAHAS (jangan diulang atau dimiripkan):\n"
            + "\n".join(f"- {t}" for t in recent)
            + "\n"
        )
    if ctx.history_closings:
        history += (
            "\nPENUTUP YANG SUDAH PERNAH DIPAKAI (jangan mirip):\n"
            + "\n".join(f"- {c}" for c in ctx.history_closings[:12])
            + "\n"
        )
    banned = "\n".join(f'- "{p}"' for p in CLOSING_BANNED_PHRASES)
    blocks = "\n\n".join(_day_block(s) for s in specs)
    return f"""{_persona_rules(brand_name, persona_prompt)}

=== TUGAS: CAROUSEL + CAPTION (thread ditulis di tahap terpisah) ===
Keluarkan objek JSON {{"hari": [...]}} dengan {len(specs)} item, urut sesuai hari di bawah.

LANGKAH KERJA PER HARI (ikuti urutan field): 1) pilih topik, 2) tulis fakta_inti (dasar SEMUA konten, termasuk thread nanti),
3) tentukan bagian_slide, 4) tulis slide_texts, 5) tulis caption_isi, 6) hashtag_topik.

ATURAN SLIDE:
- Jumlah slide_texts = 4 + jumlah bagian_slide (1-4 item -> 5-8 slide). Tentukan bagian_slide dari kebutuhan isi yang konkret, bukan kebiasaan.
- URUTAN WAKTU: susun dulu kronologi kejadian nyata dari awal ke akhir, baru petakan ke slide. Jangan membocorkan resolusi di slide 1-2.
- Tiap slide kalimat utuh yang mengalir dan tidak menggantung; patuhi rentang kata per peran di atas.
- Tanpa emoji di slide_texts (font gambar tidak bisa merender emoji).
- Slide penutup selalu paling akhir dan tidak berisi langkah/penjelasan baru.
FRASA PENUTUP YANG DILARANG (sudah terlalu sering muncul):
{banned}

ATURAN CAPTION: gaya jurnal pribadi narator, jujur dan personal, maksimal 650 karakter. Isinya menjabarkan ulang inti konten dengan detail
yang KONSISTEN dengan slide dan fakta_inti (jangan menambah perbandingan ukuran/angka yang tidak ada di sana). Untuk tips_hp tulis langkah
berurutan bernama menu. Pakai sudut pandang orang pertama; jangan memerintah pembaca. Selipkan 1-2 kata kunci SEO secara alami. JANGAN menulis hashtag ('#') atau tagline di caption_isi; hashtag hanya di field hashtag_topik (tanpa '#', 2-3 item, kata yang benar-benar ada di slide/caption).

=== INSTRUKSI PER HARI (IKUTI PERSIS, SESUAI URUTAN ARRAY) ===
{blocks}
{history}"""


def _carousel_user(
    specs: List[Dict[str, Any]],
    feedback: Dict[int, List[str]],
    search_block: str,
    specific_topic: Optional[str],
) -> str:
    dates = ", ".join(s["date"].isoformat() for s in specs)
    out = (
        f"Buat konten untuk {len(specs)} hari dengan tanggal berurutan persis: {dates}."
    )
    if specific_topic:
        out += f"\nGunakan topik spesifik ini: '{specific_topic}'."
    if feedback:
        out += "\n\nPERBAIKAN WAJIB (percobaan sebelumnya melanggar aturan; perbaiki semuanya):"
        for s in specs:
            errs = feedback.get(s["index"])
            if errs:
                out += f"\n- Hari ke-{s['index'] + 1} ({s['date'].isoformat()}):"
                out += "".join(f"\n    * {e}" for e in errs)
    if search_block:
        out += f"\n\n{search_block}"
    return out


def _thread_system(brand_name: str, persona_prompt: str, category: str) -> str:
    if category == "tips_hp":
        cat_rules = (
            "Jelaskan dulu KENAPA masalahnya terjadi (mekanisme singkat), lalu langkah bernomor dengan nama menu/tombol persis seperti tampil "
            "di HP (sebut 'di HP Android saya' atau 'di iPhone', dan akui menu di HP lain bisa sedikit beda), apa yang terjadi setelah tiap "
            "langkah, serta apa yang TIDAK terhapus dan risikonya. Bedakan 'Hapus Cache' dan 'Hapus Data'."
        )
    else:
        cat_rules = (
            "Jelaskan cara kerja/latarnya bertahap. Sebut istilah teknis aslinya lalu langsung jelaskan maknanya dengan kata awam. "
            "Pakai angka/nama negara/perusahaan yang ada di fakta_inti (dihedge bila perlu). Tambahkan dampak untuk orang biasa dan "
            "batasannya (tidak selalu berlaku di semua kasus)."
        )
        if category == "info_terkini":
            cat_rules += " Sebut nama media sumbernya. Hanya fakta dari fakta_inti/blok pencarian."
    return f"""{_persona_rules(brand_name, persona_prompt)}

=== TUGAS: THREAD X/THREADS (miniblog yang berdiri sendiri, TANPA gambar) ===
Thread ini menjelaskan topik yang SAMA dengan carousel, tetapi LEBIH DETAIL dan LEBIH TEKNIS. Carousel hanya ringkasan visual;
thread adalah penjelasan lengkapnya. DILARANG menyalin atau memparafrase tipis kalimat slide carousel.

JUMLAH: minimal {MIN_TWEETS} tweet, disarankan 6-8, maksimal {MAX_TWEETS}. Tentukan dari fakta_inti: kira-kira 2 tweet pembuka/konteks +
satu tweet per fakta yang butuh penjelasan sendiri + 1 tweet dampak/batasan + 1 penutup. Tidak boleh ada penjelasan yang menggantung:
setiap istilah/angka/klaim yang muncul HARUS dijelaskan di tweet yang sama atau sebelumnya, dan thread tidak boleh berjanji "nanti dilanjut".
BATAS: tiap tweet {TWEET_TARGET_MIN}-270 karakter (maks {TWEET_HARD_MAX_CHARS}), diakhiri tanda baca akhir kalimat, satu gagasan per tweet,
tanpa hashtag, tanpa penomoran/penanda, emoji maksimal satu di seluruh thread.

ALUR:
1. Tweet 1 (hook): kenapa narator menemukan/memikirkan hal ini, dengan kalimat BERBEDA dari hook carousel.
2. Tweet 2: apa yang tadinya narator kira/masalah konkretnya.
3. Tweet tengah: penjelasan bertahap sesuai fakta_inti. {cat_rules}
4. Tweet sebelum penutup: dampak untuk orang biasa ATAU batasan/koreksi, dengan sikap merendah (mis. mengakui bagian yang belum sepenuhnya narator
   pahami dan mempersilakan pembaca mengoreksi). Narator tidak mau terlihat lebih pintar dari pembaca.
5. Tweet terakhir: penutup singkat + SATU pertanyaan ringan yang mudah dijawab. Kalimatnya harus baru; hindari frasa terlarang:
   {"; ".join(f'"{p}"' for p in CLOSING_BANNED_PHRASES)}.

Isi field istilah_dijelaskan DULU, baru tweets.
Bentuk tweet tengah (placeholder, bukan kalimat untuk disalin): "<istilah teknis> itu maksudnya <penjelasan awam>. Di <contoh nyata>, <fakta/angka>.\""""


def _thread_user(day: CarouselDay, feedback: List[str], search_block: str) -> str:
    facts = "\n".join(f"- {f}" for f in day.fakta_inti)
    used = []
    if day.slide_texts:
        used.append(f"- hook carousel: {day.slide_texts[0]}")
        if len(day.slide_texts) > 1:
            used.append(f"- penutup carousel: {day.slide_texts[-1]}")
    slides = "\n".join(used)
    out = f"""Kategori: {day.kategori}
Topik: {day.topik}

FAKTA INTI (basis semua konten; jangan bertentangan, boleh diperdalam):
{facts}

KALIMAT CAROUSEL YANG SUDAH DIPAKAI (hanya untuk dihindari -- tulis hook dan penutup thread dengan kalimat yang BERBEDA; penjelasan tengah ditulis sendiri dari FAKTA INTI):
{slides}"""
    if feedback:
        out += (
            "\n\nPERBAIKAN WAJIB (percobaan sebelumnya melanggar aturan; perbaiki semuanya):"
            + "".join(f"\n* {e}" for e in feedback)
        )
    if search_block and day.kategori == "info_terkini":
        out += f"\n\n{search_block}"
    return out


def _scene_system() -> str:
    return f"""Anda art director untuk carousel edukasi teknologi bergaya flat vector cartoon. Tugas: tentukan ADEGAN GAMBAR untuk tiap slide.
Sistem menambahkan sendiri gaya visual dan deskripsi wajah/pakaian narator, jadi JANGAN menuliskannya.

ATURAN:
1. Isi frasa_slide dulu (kutipan dari teks slide), lalu gambarkan HAL KONKRET yang disebut/terjadi di kalimat itu -- bukan objek generik dari kategori topik.
2. Untuk kalimat abstrak (algoritma, enkripsi, dll) pilih objek nyata dari topik yang disebut di fakta_inti (perangkat, infrastruktur, lokasi), bukan ikon generik.
3. Slide penutup: gambarkan objek/lokasi utama TOPIK dari sudut berbeda dari slide sebelumnya, ATAU reaksi narator. DILARANG perabot/suasana generik yang tidak
   terkait topik (sofa, ruang tamu, meja kopi).
4. Analogi/kiasan di teks slide JANGAN digambar harfiah sebagai tempat/orang baru; tetap gambar objek asli skenarionya.
5. Tiap adegan harus berbeda jauh (objek utama berbeda, bukan cuma beda satu kata) dari adegan lain hari ini DAN dari daftar "SUDAH DIPAKAI".
6. Narator BOLEH tampil di MAKSIMAL {MAX_NARRATOR_SLIDES_PER_DAY} slide, hanya jika slide memuat reaksi/tindakan dia sendiri. Jika tampil, isi ekspresi_narator dengan gestur
   dan ekspresi yang spesifik, berbeda tiap slide dan berbeda dari daftar "SUDAH DIPAKAI". Jangan menampilkannya hanya sebagai pajangan.
7. Semua field berbahasa Inggris kecuali frasa_slide. Adegan 12-30 kata: satu subjek utama yang jelas, latar sederhana, tanpa teks/huruf/angka/logo di gambar.
   Tangan boleh tapi pose sederhana (satu jari mengetuk layar, satu tangan memegang HP); hindari pose jari rumit.
8. Maksimal {MAX_GENERIC_SCENES_PER_DAY} slide per hari yang berlatar meja/laptop/sofa/ruang tamu/cangkir kopi. Jangan default ke "HP di atas meja kayu".
Jumlah item slides HARUS sama dengan jumlah slide dan berurutan."""


def _scene_user(
    day: CarouselDay, slides: List[str], ctx: _Ctx, feedback: List[str]
) -> str:
    listing = "\n".join(f"{i}. {s}" for i, s in enumerate(slides, 1))
    facts = "\n".join(f"- {f}" for f in day.fakta_inti)
    taken = []
    seen = set()
    for s in reversed(ctx.scenes_taken):
        key = s[:60].lower()
        if key not in seen:
            seen.add(key)
            taken.append(s[:110])
        if len(taken) >= 40:
            break
    taken_block = "\n".join(f"- {t}" for t in taken) or "- (belum ada)"
    out = f"""Topik: {day.topik} (kategori {day.kategori})

Fakta inti (untuk mengetahui objek yang tepat):
{facts}

Slide ({len(slides)} slide):
{listing}

SUDAH DIPAKAI (adegan/ekspresi lama dan hari lain di batch ini -- JANGAN diulang atau dimiripkan):
{taken_block}"""
    if feedback:
        out += (
            "\n\nPERBAIKAN WAJIB (percobaan sebelumnya melanggar aturan; perbaiki semuanya):"
            + "".join(f"\n* {e}" for e in feedback)
        )
    return out


# ==========================================
# PEMANGGILAN GEMINI
# ==========================================
_last_call_ts = 0.0


def _throttle() -> None:
    global _last_call_ts
    wait = GEMINI_MIN_INTERVAL_SEC - (time.time() - _last_call_ts)
    if wait > 0:
        time.sleep(wait)
    _last_call_ts = time.time()


def _call_gemini(
    system_instruction: str, prompt_user: str, schema, temperature: float = 0.9
):
    """
    Memanggil Gemini dengan structured output dan mengembalikan instance Pydantic `schema`.
    Retry otomatis untuk 429/5xx/timeout dan JSON yang tidak lolos skema.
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
                    "Timeout",
                )
            )
            print(
                f"   ⚠️ Error Gemini (percobaan {attempt}/{API_MAX_RETRIES}): {msg[:160]}"
            )
            if not transient:
                raise
        if attempt < API_MAX_RETRIES:
            time.sleep(API_RETRY_BASE_SEC * attempt)
    raise RuntimeError(
        f"❌ Gemini gagal setelah {API_MAX_RETRIES} percobaan: {last_exc}"
    )


# ==========================================
# TAVILY (info_terkini)
# ==========================================
def _fetch_tavily_context(target_date: date) -> Tuple[str, List[str]]:
    """Kembalikan (blok teks untuk prompt, daftar URL sah). Raise kalau tidak tersedia."""
    if tavily_client is None:
        raise ValueError("TAVILY_API_KEY belum diset.")
    result = tavily_client.search(
        query="berita teknologi terbaru dan viral minggu ini",
        topic="news",
        time_range="week",
        max_results=6,
        search_depth="basic",
    )
    items = result.get("results", []) if isinstance(result, dict) else []
    items = [
        i
        for i in items
        if (i.get("url") or "").strip() and (i.get("content") or "").strip()
    ]
    if not items:
        raise RuntimeError("Tavily tidak mengembalikan hasil yang layak.")
    lines = [
        f"=== HASIL PENCARIAN BERITA TEKNOLOGI TERKINI (via Tavily, sekitar {target_date.isoformat()}) ==="
    ]
    urls: List[str] = []
    for idx, it in enumerate(items, 1):
        url = it["url"].strip()
        urls.append(url)
        pub = (it.get("published_date") or "").strip()
        entry = f"{idx}. {(it.get('title') or '').strip()}"
        if pub:
            entry += f" ({pub})"
        entry += f"\n   Media: {_domain_of(url)}\n   Ringkasan: {it['content'].strip()[:500]}\n   URL: {url}"
        lines.append(entry)
    return "\n".join(lines), urls


# ==========================================
# PENENTUAN KATEGORI / ARC / PERSONA (di Python, bukan diserahkan ke Gemini)
# ==========================================
def _assign_categories_for_days(
    num_days: int, enable_latest_info_day: bool = True
) -> List[str]:
    if num_days <= 0:
        return []
    if num_days == 1:
        return random.choices(["tips_hp", "info_teknologi"], weights=[0.2, 0.8], k=1)

    remaining = list(range(num_days))
    assignments = ["info_teknologi"] * num_days

    # info_terkini ditaruh di 3 hari PERTAMA batch: paling dekat dengan waktu pencarian berita,
    # jadi narasi "baru baca berita minggu ini" tidak basi.
    if enable_latest_info_day and num_days >= 5:
        idx = random.choice(remaining[:3])
        assignments[idx] = "info_terkini"
        remaining.remove(idx)

    tips_count = min(1 if num_days <= 4 else random.choice([1, 2]), len(remaining))

    def _adjacent(ix: List[int]) -> bool:
        s = sorted(ix)
        return any(b - a == 1 for a, b in zip(s, s[1:]))

    chosen = random.sample(remaining, k=tips_count)
    for _ in range(30):
        if tips_count < 2 or not _adjacent(chosen):
            break
        chosen = random.sample(remaining, k=tips_count)
    for i in chosen:
        assignments[i] = "tips_hp"
    return assignments


def _assign_arcs_for_days(categories: List[str]) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    last = None
    for cat in categories:
        arcs = CATEGORY_META[cat]["arcs"]
        cands = [a for a in arcs if a["name"] != last]
        chosen = random.choice(cands or arcs)
        out.append(chosen)
        last = chosen["name"]
    return out


def _assign_personas_for_days(
    num_days: int, enable_rotation: bool
) -> List[Dict[str, str]]:
    if not enable_rotation or len(PERSONA_VARIANTS) == 1:
        return [PERSONA_VARIANTS[0]] * num_days
    out, last = [], None
    for _ in range(num_days):
        cands = [p for p in PERSONA_VARIANTS if p["label"] != last]
        c = random.choice(cands or PERSONA_VARIANTS)
        out.append(c)
        last = c["label"]
    return out


def _build_day_specs(
    start_date: date,
    num_days: int,
    enable_persona_rotation: bool,
    category: Optional[str] = None,
    arc_name: Optional[str] = None,
) -> List[Dict[str, Any]]:
    if category:
        if category not in CATEGORY_META:
            raise ValueError(
                f"❌ Kategori '{category}' tidak dikenal. Pilihan: {list(CATEGORY_META)}"
            )
        categories = [category] * num_days
    else:
        categories = _assign_categories_for_days(num_days)

    if arc_name:
        arcs = []
        for cat in categories:
            m = [a for a in CATEGORY_META[cat]["arcs"] if a["name"] == arc_name]
            if not m:
                raise ValueError(
                    f"❌ Arc '{arc_name}' tidak ada untuk kategori '{cat}'. "
                    f"Pilihan: {[a['name'] for a in CATEGORY_META[cat]['arcs']]}"
                )
            arcs.append(m[0])
    else:
        arcs = _assign_arcs_for_days(categories)

    personas = _assign_personas_for_days(num_days, enable_persona_rotation)
    return [
        {
            "index": i,
            "date": start_date + timedelta(days=i),
            "category": categories[i],
            "arc": arcs[i],
            "persona": personas[i],
            "closing_types": random.sample(CLOSING_TYPES, k=2),
        }
        for i in range(num_days)
    ]


# ==========================================
# TAHAP 1: CAROUSEL + CAPTION (batch, dengan retry per hari)
# ==========================================
def _generate_carousels(
    brand_name: str,
    persona_prompt: str,
    specs: List[Dict[str, Any]],
    ctx: _Ctx,
    search_block: str,
    specific_topic: Optional[str],
) -> List[CarouselDay]:
    results: Dict[int, CarouselDay] = {}  # kandidat terbaik per hari
    clean: set = set()  # hari yang lolos tanpa error/warning
    last_candidate: Dict[int, CarouselDay] = {}  # kandidat terakhir yang 'layak pakai'
    feedback: Dict[int, List[str]] = {}
    pending = [s["index"] for s in specs]
    by_index = {s["index"]: s for s in specs}

    for attempt in range(1, MAX_ATTEMPTS + 1):
        sub = [by_index[i] for i in pending]
        # index di dalam sub-batch dipetakan ulang agar prompt tetap berurutan
        remapped = [dict(s, index=k) for k, s in enumerate(sub)]
        fb_remap = {
            k: feedback.get(s["index"], [])
            for k, s in enumerate(sub)
            if feedback.get(s["index"])
        }
        print(
            f"   ✍️  Tahap 1 (carousel+caption), percobaan {attempt}/{MAX_ATTEMPTS}, {len(sub)} hari..."
        )
        batch = _call_gemini(
            _carousel_system(brand_name, persona_prompt, remapped, ctx),
            _carousel_user(remapped, fb_remap, search_block, specific_topic),
            CarouselBatch,
            temperature=1.0,
        )
        days = batch.hari
        next_pending: List[int] = []
        if len(days) != len(sub):
            for i in pending:
                feedback[i] = [f"jumlah item hari harus {len(sub)}, bukan {len(days)}."]
            continue

        for orig_idx, day in zip(pending, days):
            spec = by_index[orig_idx]
            day.tanggal = spec["date"].isoformat()
            day.slide_texts = [_strip_emoji(t) for t in day.slide_texts]
            day.caption_isi = _HASHTAG_LEAK_RE.sub("", day.caption_isi or "").strip()
            errors, warnings = _validate_carousel_day(day, spec, ctx)
            last_attempt = attempt == MAX_ATTEMPTS
            # Simpan kandidat untuk best-effort HANYA bila struktur dasarnya aman:
            # kategori benar, jumlah slide 5-8, dan (info_terkini) sumber sah.
            if (
                day.kategori == spec["category"]
                and 5 <= len(day.slide_texts) <= 8
                and (
                    spec["category"] != "info_terkini"
                    or (
                        day.sumber_urls
                        and all(u in ctx.search_urls for u in day.sumber_urls)
                    )
                )
            ):
                last_candidate[orig_idx] = day
            if not errors:
                results[orig_idx] = day
            if errors or (warnings and not last_attempt):
                feedback[orig_idx] = errors + warnings
                next_pending.append(orig_idx)
                print(
                    f"      ↻ {spec['date']} perlu diperbaiki: {(errors + warnings)[0][:110]}"
                )
            else:
                if warnings:
                    print(
                        f"      ⚠️ {spec['date']} diterima dengan catatan: {warnings}"
                    )
                ctx.accept_day(day)
                clean.add(orig_idx)
        pending = next_pending
        if not pending:
            break

    for i in pending:  # sisa setelah percobaan terakhir
        if i in results and i not in clean:  # kandidat tanpa error (hanya warning)
            ctx.accept_day(results[i])
            clean.add(i)
        elif i in last_candidate and 5 <= len(last_candidate[i].slide_texts) <= 8:
            print(
                f"   ⚠️ {by_index[i]['date']} diterima best-effort: {feedback.get(i)}"
            )
            results[i] = last_candidate[i]
            ctx.accept_day(results[i])
        else:
            raise GenerationError(
                f"Carousel {by_index[i]['date']} gagal memenuhi aturan setelah {MAX_ATTEMPTS} percobaan: "
                f"{feedback.get(i)}"
            )
    return [results[s["index"]] for s in specs]


# ==========================================
# TAHAP 2: THREAD
# ==========================================
def _generate_thread(
    brand_name: str, persona_prompt: str, day: CarouselDay, search_block: str
) -> Tuple[List[str], List[str]]:
    feedback: List[str] = []
    # kandidat paling "tidak buruk" (error paling sedikit) yang masih aman dipublikasikan
    least_bad: Optional[Tuple[int, List[str], List[str]]] = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(
            f"   🧵 Tahap 2 (thread) {day.tanggal}, percobaan {attempt}/{MAX_ATTEMPTS}..."
        )
        res = _call_gemini(
            _thread_system(brand_name, persona_prompt, day.kategori),
            _thread_user(day, feedback, search_block),
            ThreadResult,
            temperature=0.85,
        )
        errors, warnings = _validate_thread(res, day, day.kategori)
        tweets = _clean_tweets(res.tweets)
        if not errors:
            # Warning hanya catatan: TIDAK memicu regenerasi (percobaan ulang sering
            # justru memperburuk hasil dan menghabiskan kuota API).
            if warnings:
                print(
                    f"      ⚠️ thread {day.tanggal} diterima dengan catatan: {warnings}"
                )
            return tweets, warnings
        # kandidat cadangan: jumlah & panjang tweet aman untuk X/Threads
        safe = MIN_TWEETS <= len(tweets) <= MAX_TWEETS_HARD and all(
            len(t) <= TWEET_HARD_MAX_CHARS for t in tweets
        )
        if safe and (least_bad is None or len(errors) < least_bad[0]):
            least_bad = (len(errors), tweets, errors)
        feedback = errors + warnings
        print(f"      ↻ thread perlu diperbaiki: {feedback[0][:110]}")
    if least_bad is not None:
        print(f"      ⚠️ thread {day.tanggal} diterima best-effort: {least_bad[2]}")
        return least_bad[1], [
            "best-effort setelah percobaan terakhir: " + "; ".join(least_bad[2])
        ]
    raise GenerationError(
        f"Thread {day.tanggal} gagal memenuhi aturan setelah {MAX_ATTEMPTS} percobaan: {feedback}"
    )


# ==========================================
# TAHAP 3: ADEGAN GAMBAR
# ==========================================
def _generate_scenes(day: CarouselDay, slides: List[str], ctx: _Ctx) -> SceneResult:
    feedback: List[str] = []
    last_errors: List[str] = []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(
            f"   🎨 Tahap 3 (adegan gambar) {day.tanggal}, percobaan {attempt}/{MAX_ATTEMPTS}..."
        )
        res = _call_gemini(
            _scene_system(),
            _scene_user(day, slides, ctx, feedback),
            SceneResult,
            temperature=0.9,
        )
        errors, _ = _validate_scenes(res, slides, ctx)
        if not errors:
            return res
        last_errors = errors
        feedback = errors
        print(f"      ↻ adegan perlu diperbaiki: {errors[0][:110]}")
    raise GenerationError(
        f"Adegan gambar {day.tanggal} gagal memenuhi aturan setelah {MAX_ATTEMPTS} percobaan: {last_errors}"
    )


# ==========================================
# ORKESTRASI
# ==========================================
def _run_pipeline(
    brand_name: str,
    persona_prompt: str,
    specs: List[Dict[str, Any]],
    ctx: _Ctx,
    specific_topic: Optional[str] = None,
) -> List[Dict[str, Any]]:
    # Konteks pencarian (hanya bila ada hari info_terkini). Gagal -> turun ke info_teknologi.
    search_block = ""
    if any(s["category"] == "info_terkini" for s in specs):
        try:
            search_block, urls = _fetch_tavily_context(specs[0]["date"])
            ctx.search_urls = set(urls)
        except Exception as e:  # noqa: BLE001
            print(
                f"   ⚠️ Pencarian Tavily tidak tersedia ({e}). Hari 'info_terkini' diturunkan jadi 'info_teknologi'."
            )
            for s in specs:
                if s["category"] == "info_terkini":
                    s["category"] = "info_teknologi"

    days = _generate_carousels(
        brand_name, persona_prompt, specs, ctx, search_block, specific_topic
    )

    plans: List[Dict[str, Any]] = []
    for spec, day in zip(specs, days):
        cat = spec["category"]
        tweets, thread_notes = _generate_thread(
            brand_name, persona_prompt, day, search_block
        )
        slides = [s.strip() for s in day.slide_texts]
        scenes = _generate_scenes(day, slides, ctx)

        prompts = [_compose_image_prompt(s) for s in scenes.slides]
        sigs = [_scene_signature(s) for s in scenes.slides]
        ctx.scenes_taken.extend(sigs)
        ctx.generic_scene_hits += sum(1 for s in sigs if _is_generic_scene(s))

        plans.append(
            {
                "tanggal": spec["date"].isoformat(),
                "topik": day.topik.strip(),
                "caption": _compose_caption(day, cat, spec["date"].toordinal()),
                "slide_texts": slides,
                "image_prompts": prompts,
                "thread_script": "\n\n".join(
                    f"[TWEET {i}] {t}" for i, t in enumerate(tweets, 1)
                ),
                # metadata tambahan (tidak wajib disimpan; dipakai Telegraph/log)
                "kategori": cat,
                "arc_name": spec["arc"]["name"],
                "sumber_urls": list(day.sumber_urls),
                "thread_tweets": tweets,
                "image_scenes": sigs,
                "catatan": thread_notes,
            }
        )
        print(
            f"   ✅ {spec['date']} [{cat}/{spec['arc']['name']}] {len(slides)} slide, {len(tweets)} tweet: {day.topik}"
        )
    return plans


def _log_slide_count_distribution(items: List[Dict[str, Any]]) -> None:
    counts = Counter(len(i.get("slide_texts", [])) for i in items)
    dist = ", ".join(f"{k} slide: {v} hari" for k, v in sorted(counts.items()))
    tw = Counter(len(i.get("thread_tweets", [])) for i in items)
    tdist = ", ".join(f"{k} tweet: {v} hari" for k, v in sorted(tw.items()))
    print(f"   📊 Distribusi slide -> {dist} | thread -> {tdist}")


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
    enable_persona_rotation: bool = False,
    previous_closings: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Membuat rencana konten `num_days` hari mulai `start_date`.
    Tiap item berisi: tanggal, topik, caption, slide_texts, image_prompts, thread_script,
    plus metadata (kategori, arc_name, sumber_urls, thread_tweets, image_scenes).
    Raise GenerationError kalau ada hari yang gagal memenuhi aturan keras.
    """
    specs = _build_day_specs(start_date, num_days, enable_persona_rotation)
    ctx = _Ctx(previous_topics, previous_closings, previous_visual_objects)
    plans = _run_pipeline(brand_name, persona_prompt, specs, ctx)
    _log_slide_count_distribution(plans)
    return plans


def regenerate_single_day(
    brand_name: str,
    persona_prompt: str,
    target_date: date,
    specific_topic: Optional[str] = None,
    previous_topics: Optional[List[str]] = None,
    previous_visual_objects: Optional[List[str]] = None,
    enable_persona_rotation: bool = False,
    arc_name: Optional[str] = None,
    category: Optional[str] = None,
    previous_closings: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Membuat ulang SATU hari. Mengembalikan dict dengan kunci yang sama seperti generate_weekly_plan."""
    specs = _build_day_specs(
        target_date, 1, enable_persona_rotation, category, arc_name
    )
    ctx = _Ctx(
        previous_topics,
        previous_closings,
        previous_visual_objects,
        enforce_topic_dedupe=not specific_topic,  # topik yang diminta admin tidak di-dedupe
    )
    return _run_pipeline(brand_name, persona_prompt, specs, ctx, specific_topic)[0]
