# src/llm.py  (v11)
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

# RINGKASAN PERUBAHAN v11 (suara lebih manusiawi, tidak templated)
# ----------------------------------------------------------------
# 1. AKAR "Loh, kok ...": (a) arc "kok_bisa_info" & "penasaran_dulu" memang menyuruh hook berbentuk
#    keheranan; (b) histori yang dikirim ke model hanya topik & penutup, BUKAN hook, jadi model tidak
#    tahu kemarin sudah membuka dengan kata yang sama; (c) "iseng baca berita" tertulis sebagai
#    sumber tetap narator untuk semua topik info.
# 2. Python sekarang memilih per hari: PEMICU cerita (kejadian kecil yang selalu berbeda) dan GAYA
#    PEMBUKA hook (deskripsi abstrak, tanpa kalimat contoh). Model menulis field baru "momen_narator"
#    lebih dulu, jadi slide berangkat dari kejadian spesifik, bukan dari ringkasan umum.
# 3. Histori hook disimpan otomatis di hook_history.json (run_planner.py tidak perlu diubah) dan
#    dikirim ke prompt. Validator menolak hook berseru klise, kata pembuka yang baru dipakai,
#    slide dengan kata pembuka kembar, dan "ternyata" berulang.
# 4. Aturan persona ditulis ulang: lebih sedikit larangan, lebih banyak arahan "tulis seperti bicara",
#    spesifik mengalahkan umum, kerendahan hati lewat kejadian (bukan kalimat "sebagai orang awam").
# 5. Penutup berbentuk pertanyaan jadi jatah acak (~25% hari), bukan default.
# 6. Em dash & markdown tebal dibuang otomatis dari slide/caption.
# 7. (v11.1) Kata/ungkapan TERKEJUT (waduh, wah, ternyata, takjub, dst) dan tanda seru dilarang di
#    SLIDE, CAPTION, dan TWEET -- dicek validator + dibersihkan otomatis (!). Deskripsi arc yang
#    mendorong nada kaget ditulis ulang. Nada diganti "storytelling soft".
# 9. (v11.2) BAHASA TERLALU TEKNIS: akar masalah ada di prompt thread ("LEBIH DETAIL dan LEBIH TEKNIS",
#    "sebut istilah teknis aslinya", field istilah_dijelaskan yang menyuruh daftar istilah teknis, batas
#    minimal 100 karakter/tweet yang memaksa "mengisi" dengan jargon). Semuanya diganti: thread = lebih
#    LENGKAP dan BERCERITA, bukan lebih teknis. Validator baru: daftar jargon (HARD=error, SOFT=maks 2),
#    rasio kata panjang, istilah_dijelaskan maks 2. Batas panjang tweet dilonggarkan.
# 8. (v11.1) SEO: field baru kata_kunci_seo (frasa yang diketik orang). Kata kunci utama wajib ada di
#    kalimat pertama caption dan di tweet 1-2; frasa lain tersebar natural; ada batas anti-stuffing.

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

from . import trends
from . import seo
from . import dedup
from . import openers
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
# Model untuk tahap MENULIS (carousel/caption/thread/shortlist). Gemini 3.8 Flash di
# free tier dibatasi 5 RPM / 20 RPD, jadi ada pacing + pagu harian run + fallback.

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
TWEET_HARD_MIN_CHARS = 70
TWEET_LAST_MIN_CHARS = 60
TWEET_SOFT_MIN_AVG = 100
TWEET_TARGET_MIN = 110  # hanya untuk teks prompt (target panjang per tweet)
TWEET_SIMILARITY_LIMIT = 0.75  # >= ini: ERROR (salinan slide)
TWEET_SIMILARITY_WARN = 0.60  # antara WARN dan LIMIT: hanya catatan

# Batas caption Telegram (sendMediaGroup) = 1024; sisakan margin.
CAPTION_MAX_CHARS = 1000

# ==========================================
# TAGLINE & HASHTAG DASAR (EDIT DI SINI KALAU BRAND BERUBAH)
# ==========================================
# Pool tagline: dirotasi per tanggal (date.toordinal() % len) di _compose_caption.
# >= 7 isi supaya 7 hari beruntun tidak mengulang tagline yang sama.
# STATUS: FINAL — dikurasi user 2026-10-24 (dua lama diganti; lainnya disetujui).
BRAND_TAGLINES: List[str] = [
    "Jangan follow, nanti ikutan gaptek.",
    "Biar yang kelihatan canggih jadi masuk akal.",
    "Yang penting paham, bukan kelihatan pintar.",
    "Teknologi ribet cuma butuh penjelasan yang sabar.",
    "Nggak perlu jadi ahli buat paham cara kerjanya.",
    "Saya yang cari tahu, Anda tinggal baca.",
    "Sedikit-sedikit paham, lama-lama nggak gaptek.",
    "Versi teman ngopi, bukan versi salesman.",
    "Gaptek itu sementara, penasaran itu selamanya.",
]

# Hashtag tetap per kategori (ditulis tanpa '#'). Hashtag topik dibuat dari kata yang
# benar-benar muncul di konten (lihat _build_hashtags).
BASE_HASHTAGS: Dict[str, List[str]] = {
    "tips_hp": ["tipsHP", "bapakgaptek"],
    "info_teknologi": ["wawasanteknologi", "bapakgaptek"],
    "info_terkini": ["wawasanteknologi", "bapakgaptek"],
    "tekno_baru": ["wawasanteknologi", "bapakgaptek", "tekno_baru"],
}

# ==========================================
# VISUAL: NARATOR & GAYA (DITEMPEL OLEH PYTHON)
# ==========================================
NARRATOR_DESC = (
    "a realistic photo of an Indonesian man in his 40s-50s, gray hair, "
    "round black-framed glasses, thick gray mustache, wearing a brown striped "
    "collared polo shirt"
)
STYLE_ANCHOR = (
    ", realistic editorial photograph, natural lighting, true-to-life colors and textures, "
    "shallow depth of field, documentary feel, no text, no watermarks, no logos, "
    "generous empty space in the lower third of the frame for text overlay"
)
_STYLE_HEAD = ", realistic editorial photograph"

# Gaya untuk gambar THREAD (X/Threads): sama dengan STYLE_ANCHOR, tapi lanskap 16:9 dan TANPA
# ruang kosong untuk overlay teks (gambar thread polos, tanpa teks).
THREAD_STYLE_ANCHOR = (
    ", realistic editorial photograph, natural lighting, true-to-life colors, landscape 16:9, "
    "no text, no watermarks, no logos"
)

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
        "hook": "satu hal kecil yang bikin narator mengernyit (detail aneh, bunyi, tampilan layar), belum berupa kesimpulan",
        "awal": "apa yang tadinya dia kira atau salah pahami",
        "reveal": "apa yang sebenarnya terjadi, dijelaskan langsung dengan bahasa awam",
    },
    {
        "name": "kejadian_dulu",
        "hook": "momen kejadian/kesalahan konyol yang baru terjadi",
        "awal": "akibat dari 'belum tahu' itu, diceritakan lebih detail",
        "reveal": "ada fitur/cara yang bisa mencegah atau mengatasinya",
    },
    {
        "name": "fakta_mengejutkan",
        "hook": "satu fakta/pernyataan spesifik yang disebut datar dan bikin ingin lanjut baca",
        "awal": "apa yang narator lakukan atau pikirkan setelah menemukan fakta itu",
        "reveal": "kenapa itu bisa terjadi, dijelaskan dengan bahasa awam",
    },
    {
        "name": "dulu_vs_sekarang",
        "hook": "cara lama yang ribet yang selama ini dia lakukan",
        "awal": "ribetnya cara lama atau masalah yang sering muncul karenanya",
        "reveal": "ada cara yang lebih simpel, dijelaskan langsung",
    },
    {
        "name": "ditegur_orang_rumah",
        "hook": "momen kecil ketika istri/anak menegur atau menertawakan cara narator memakai HP",
        "awal": "narator awalnya membela diri dan merasa caranya sudah benar",
        "reveal": "ada cara yang lebih pas, dijelaskan langsung",
    },
]

INFO_ARC_TEMPLATES: List[Dict[str, str]] = [
    {
        "name": "fakta_mengejutkan_info",
        "hook": "satu fakta atau angka spesifik soal topik ini, disebut datar",
        "awal": "narator mencatat fakta itu dan mencoba memahaminya pelan-pelan",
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
        "hook": "pertanyaan polos soal satu benda/kejadian konkret di sekitar narator, tanpa seruan di depan",
        "awal": "momen narator mulai cari tahu jawabannya (baca berita/buku/browsing)",
        "reveal": "jawaban intinya, dijelaskan dengan bahasa awam",
    },
    {
        "name": "perbandingan_info",
        "hook": "dua hal yang sering dibandingkan orang terkait topik ini",
        "awal": "narator awalnya mengira salah satu jauh lebih unggul",
        "reveal": "perbandingannya lebih rumit dari dugaan, bedanya dijelaskan awam",
    },
    {
        "name": "tebakan_meleset_info",
        "hook": "narator menebak sebuah angka/ukuran/urutan soal topik ini",
        "awal": "jawaban sebenarnya berbeda dari tebakannya",
        "reveal": "kenapa angkanya segitu, dijelaskan dengan bahasa awam",
    },
    {
        "name": "momen_kecil_info",
        "hook": "satu kejadian kecil sehari-hari yang memantik rasa ingin tahu pada topik ini",
        "awal": "narator mulai membayangkan apa yang ada di balik kejadian itu",
        "reveal": "penjelasan intinya, dengan bahasa awam",
    },
]

# Jenis penutup (DESKRIPSI abstrak, tanpa kalimat contoh -- supaya tidak disalin).
CLOSING_TYPES: List[str] = [
    "perenungan tenang tentang skala/kerumitannya",
    "penasaran lanjut yang mengarah ke hal di sekitar pembaca",
    "refleksi kecil yang jujur tentang diri narator",
    "mengakui masih belum paham sebagian, sambil menyilakan pembaca mengoreksi",
    "rasa syukur sederhana yang spesifik pada topik hari ini",
]

CLOSING_QUESTION_TYPE = "satu pertanyaan ringan yang mudah dijawab pembaca"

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
    # v11: kebiasaan yang muncul di hasil nyata
    "sebagai orang awam",
    "orang awam",
    "manggut-manggut",
    "iseng baca berita",
    "makin canggih",
    "semakin canggih",
    "bukan sekadar",
    "di balik layar",
    "mengubah cara kita",
    "tidak bisa dipungkiri",
    "lompatan besar",
    "teknologi zaman sekarang",
    "bikin takjub",
]

# ==========================================
# SUARA MANUSIA (v11): PEMBUKA, PEMICU, PENUTUP
# ==========================================
# Kata pembuka hook yang sudah jadi "tanda tangan AI" di akun ini. Dicek validator.
HOOK_BANNED_OPENERS = {
    "loh",
    "lho",
    "kok",
    "ternyata",
    "wah",
    "waduh",
    "eh",
    "astaga",
    "ya ampun",
    "tahukah",
    "pernahkah",
    "mengapa",
    "kenapa",
}

# GAYA PEMBUKA hook. Sengaja deskripsi abstrak, BUKAN kalimat contoh (model kecil menyalin
# contoh mentah-mentah). Python memilih satu per hari, tanpa pengulangan dalam satu batch.
HOOK_MODES: List[str] = [
    "mulai dengan angka atau fakta spesifik yang disebut datar, tanpa kata seru (angka boleh dihedge)",
    "mulai dengan meluruskan salah kaprah umum: banyak orang kira X, padahal Y",
    "mulai dari benda yang sering dilihat tapi jarang dipikirkan (antena, kabel, boks di pinggir jalan, truk yang lewat), lalu ungkap perannya",
    "mulai dengan anggapan narator sendiri yang ternyata keliru ('Dulu saya kira X, ternyata Y') — bumbu pribadi tipis, satu kalimat",
    "mulai dengan menyandingkan dua hal yang mirip tapi ternyata beda cara kerja",
    "mulai dengan pertanyaan polos yang sangat spesifik pada satu benda ('kenapa X nggak pakai Y?')",
    "mulai dengan pernyataan datar yang agak nyeleneh tapi benar, seperti orang bergumam pelan",
    "mulai dari bagian paling menarik dari sebuah mekanisme (komponen yang menentukan semuanya), baru jelaskan keseluruhannya",
    "mulai dari dampaknya buat orang biasa, baru jelaskan penyebabnya",
]

# SUDUT MASUK (v13, gaya info-first): bukan kejadian rumah tangga. Dipilih Python per hari;
# model merincinya jadi momen_narator = satu kalimat kenapa topik ini menarik dijelaskan sekarang.
PEMICU_POOL: Dict[str, List[str]] = {
    "tips_hp": [
        "masalah yang sering kejadian di HP banyak orang, dan satu setelan yang membereskannya",
        "fitur yang diam-diam boros kuota, baterai, atau memori, dan cara mematikannya",
        "salah kaprah umum soal satu menu HP, diluruskan",
        "fitur tersembunyi yang berguna banget buat pemula atau orang tua",
        "kebiasaan kecil di HP yang ternyata berisiko buat privasi atau keamanan, dan gantinya",
        "satu setelan HP yang bikin hidup sehari-hari lebih gampang tapi jarang diketahui",
    ],
    "info_teknologi": [
        "benda yang sering dilihat tapi jarang dipikirkan (menara, kabel, boks di pinggir jalan, antena, truk yang lewat)",
        "angka yang mengejutkan tapi benar (dihedge), dan artinya buat orang biasa",
        "miskonsepsi umum yang dikoreksi: banyak orang kira X, padahal Y",
        "cara kerja sesuatu dari awal sampai akhir, dijelaskan runtut",
        "perbandingan dua hal yang mirip tapi ternyata beda cara kerja",
        "pertanyaan sederhana yang jawabannya tidak terduga (kenapa X nggak Y?)",
        "komponen paling menarik dari sebuah sistem besar, dan kenapa komponen itu yang menentukan",
    ],
    "tekno_baru": [
        "mesin atau raksasa teknik (bor, bendungan, jembatan, kapal) dijelaskan dari bagian paling menariknya",
        "riset atau temuan baru: apa yang diuji, hasilnya apa, artinya apa buat 5-10 tahun lagi (hedge sumber)",
        "teknologi lama yang sampai sekarang masih dipakai: kenapa belum tergantikan",
        "satu komponen kecil yang menentukan cara kerja sistem yang besar",
        "proyek atau pembangunan yang kelihatan sederhana tapi ternyata rekayasanya rumit",
    ],
    "info_terkini": [
        "klaim atau judul berita yang viral, diluruskan dengan fakta yang bisa dicek",
        "kebijakan atau layanan baru: apa yang berubah buat orang biasa, dijelaskan sederhana",
        "kejadian teknologi yang sedang dibicarakan: kronologi singkat lalu cara kerjanya",
        "angka yang ramai dikutip orang tapi ternyata butuh konteks",
    ],
}

# Penutup berbentuk pertanyaan jadi JATAH ACAK (bukan default) -- tanda tangan AI lainnya.
CLOSING_QUESTION_CHANCE = 0.25

# Histori hook disimpan otomatis ke file ini supaya hari/batch berikutnya tahu pembuka yang
# sudah dipakai (run_planner.py tidak perlu diubah). Override lewat env HOOK_HISTORY_PATH.
HOOK_HISTORY_MAX = 40
HOOK_HISTORY_PATH = os.environ.get("HOOK_HISTORY_PATH") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "hook_history.json"
)

# ==========================================
# PERSONA
# ==========================================
PERSONA_VARIANTS: List[Dict[str, str]] = [
    {
        "label": "bapak",
        "descriptor": (
            "bapak-bapak usia 40-an di Indonesia yang hobi mencari tahu cara kerja sesuatu, "
            "bicara sebagai 'saya', BUKAN ahli/tech influencer; perannya PENJELAS: sudah "
            "membaca dan bertanya-tanya, lalu menceritakan ulang dengan bahasa obrolan warung — "
            "informasi dulu, bumbu pribadi tipis kemudian"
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


EVERGREEN_TECH_BANK: List[str] = [
    "terowongan bawah laut yang menghubungkan dua negara",
    "jembatan sangat panjang yang membelah laut",
    "kereta cepat dan cara dia tetap menempel di rel",
    "bendungan raksasa penghasil listrik",
    "mesin bor raksasa penggali terowongan",
    "satelit orbit rendah dan cara internet sampai ke desa",
    "pembangkit listrik tenaga pasang surut",
    "kapal pengeruk yang memperdalam pelabuhan",
    "menara pendingin pembangkit dan cara kerjanya",
    "teleskop raksasa di padang gurun",
    "terowongan angin untuk menguji pesawat",
    "kilang yang mengubah air laut jadi air minum",
    "penemuan material baru yang membuat baterai lebih awet",
    "riset panel surya yang bisa dicetak seperti kertas",
    "temuan cara mendaur ulang plastik jadi bahan bakar",
    "uji coba kereta maglev tanpa rel konvensional",
    "riset beton yang bisa memperbaiki retakannya sendiri",
]

CATEGORY_META: Dict[str, Dict[str, Any]] = {
    "tekno_baru": {
        "arcs": INFO_ARC_TEMPLATES,
        "bank": EVERGREEN_TECH_BANK,
        "source": (
            "narator baru tahu ada teknologi/rekayasa sebesar ini dari bacaan santai, "
            "lalu mencari tahu cara kerjanya"
        ),
        "bagian_role": (
            "CARA KERJA / CARA DIBANGUN: tahapan atau teknik rekayasa yang dijelaskan dengan "
            "kata sehari-hari dan perbandingan (seberapa panjang/dalam/berat dibanding hal yang "
            "pembaca kenal). Untuk rasa TEMUAN BARU: hedge sumber (menurut peneliti/laporan riset). "
            "Untuk rasa EVERGREEN: tanpa penanda waktu relatif sama sekali."
        ),
    },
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
    judul_cover: str = Field(
        description=(
            "Headline besar untuk slide sampul (cover) (slide 1 gambar). 3-8 kata, HURUF KAPITAL "
            "SEMUA, tanpa tanda baca, tanpa emoji. Wajib MEMANCING PENASARAN (menyiratkan pertanyaan "
            "atau ketegangan), BUKAN label datar seperti 'nama tempat + kota'. "
            "Contoh kuat: MISTERI KOLONI ROANOKE, ADA APA DI BAWAH SELAT TSUGARU. "
            "Field ini TERPISAH dari slide_texts dan tidak boleh muncul di dalamnya."
        )
    )
    topik: str = Field(
        description="Judul singkat maksimal 10 kata dari sudut pandang 'baru nemu/baru ngerti'."
    )
    kata_kunci_seo: List[str] = Field(
        description=(
            "Isi SETELAH topik. 2-4 frasa bahasa Indonesia (2-4 kata per frasa) yang benar-benar diketik orang di "
            "Google/Instagram/YouTube saat mencari topik ini. Frasa pertama = kata kunci utama. Semuanya harus muncul "
            "PERSIS seperti tertulis di caption_isi (frasa pertama di kalimat pertama), dan kata kunci utama juga di "
            "thread. Tanpa tanda baca."
        )
    )
    momen_narator: str = Field(
        description=(
            "Isi SETELAH topik dan SEBELUM fakta_inti. SATU kalimat sudut masuk: kenapa topik ini menarik "
            "dijelaskan sekarang, dirinci dari 'sudut masuk' di instruksi hari itu. Bukan kejadian rumah tangga, "
            "bukan ringkasan topik. Slide 1 berangkat dari subjeknya; field ini jadi pijakan tweet 1 thread."
        )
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
            "Caption penjelasan santai sudut pandang orang pertama (info-first, bukan jurnal), maksimal 650 karakter. Kalimat pertama memuat "
            "kata_kunci_seo[0] persis; minimal satu frasa kata_kunci_seo lain muncul natural di tengah. Tanpa kata "
            "terkejut dan tanpa tanda seru. HANYA fakta dari fakta_inti/slide. Tanpa hashtag dan tanpa tagline "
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


class TopicCandidate(BaseModel):
    topik: str = Field(
        description="Judul topik singkat 3-12 kata, sudut pandang 'baru nemu/baru ngerti', spesifik (ada objek/pihak/angka)."
    )
    alasan: str = Field(description="1 kalimat: kenapa topik ini kuat minggu ini.")
    kategori: str = Field(
        description="Salah satu: tips_hp / info_teknologi / info_terkini / tekno_baru."
    )
    manfaat_persona: str = Field(
        description="1 kalimat: apa yang dibawa pulang pembaca persona ini dari topik ini "
        "(ilmu/cara kerja/langkah yang bisa dipakai), bukan keuntungan bagi brand mana pun."
    )


class WeeklyShortlist(BaseModel):
    kandidat: List[TopicCandidate] = Field(
        description="8-10 kandidat topik untuk minggu ini, urut dari yang terkuat."
    )


class ThreadResult(BaseModel):
    istilah_dijelaskan: List[str] = Field(
        description=(
            "Isi DULU sebelum menulis tweets. MAKSIMAL 2 istilah, hanya yang benar-benar tidak punya padanan "
            "kata sehari-hari; boleh kosong (lebih baik kosong). Tulis persis seperti muncul di tweet; "
            "tiap istilah wajib dijelaskan dengan kata biasa di tweet yang sama."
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
    photo_query: str = Field(
        description=(
            "English, 3-6 kata benda KONKRET untuk mencari FOTO NYATA subjek slide ini di "
            "bank foto: objek utamanya + tempat/jenisnya (mis. 'hydroelectric dam reservoir "
            "spillway', 'undersea fiber optic cable reel ship'). DILARANG kata gaya "
            "(photo, realistic, illustration) dan dilarang mengganti subjek dengan benda lain."
        )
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


_HOOK_BANNED_RE = re.compile(r"\b(loh|lho|kok bisa)\b", re.IGNORECASE)
_GENERIC_START_RE = re.compile(
    r"^(banyak|semakin|makin|zaman sekarang|sekarang ini|di zaman)\b", re.IGNORECASE
)
_DASH_RE = re.compile(r"\s*[—–]\s*")

# Ungkapan terkejut/seruan: dilarang di slide, caption, dan tweet.
SURPRISE_DISPLAY = (
    "Waduh, Wah, Loh, Lho, Astaga, Ya ampun, Wow, Ternyata, kok bisa, takjub, kagum, kaget, "
    "terkejut, mengejutkan, mencengangkan, tak disangka, nggak nyangka, heran, gila"
)
# Bahasa terlalu teknis untuk narator bapak-bapak (v11.2).
# HARD = satuan & istilah yang tidak mungkin keluar dari mulut bapak biasa -> error.
# SOFT = istilah semi-teknis yang masih mungkin muncul sesekali -> maksimal 2 per konten.
# Kata yang ikut ada di kata_kunci_seo dikecualikan (SEO kadang butuh istilah itu).
JARGON_HARD = (
    "megawatt",
    "gigawatt",
    "kilowatt",
    "terabyte",
    "gigabyte",
    "megabyte",
    "mbps",
    "gbps",
    "gigahertz",
    "teraflop",
    "petaflop",
    "exaflop",
    "nanometer",
    "voltase",
    "litium",
    "lithium",
    "grid",
    "algoritma",
    "enkripsi",
    "latensi",
    "bandwidth",
    "protokol",
    "semikonduktor",
    "transistor",
    "komputasi",
    "inferensi",
    "firmware",
    "kriptografi",
    "topologi",
    "redundansi",
    "elektrolit",
    "throughput",
    "frekuensi",
    "skalabilitas",
    "arsitektur",
    "paralel",
    "dataset",
    "parameter",
    "konduktor",
    "serat optik",
    "fiber optik",
    "machine learning",
    "neural",
)
JARGON_SOFT = (
    "server",
    "cloud",
    "sensor",
    "prosesor",
    "infrastruktur",
    "kapasitas",
    "efisiensi",
    "optimal",
    "implementasi",
    "integrasi",
    "otomatisasi",
    "platform",
    "ekosistem",
    "modul",
    "konfigurasi",
    "autentikasi",
    "orbit",
    "gelombang",
    "kinerja",
    "sistem terpadu",
)
LONG_WORD_MAX = (
    0.10  # porsi kata >= 11 huruf; di atas ini terdengar seperti buku/artikel
)


def _term_re(terms) -> "re.Pattern":
    ordered = sorted(terms, key=len, reverse=True)
    return re.compile(
        r"\b(" + "|".join(re.escape(t) for t in ordered) + r")\b", re.IGNORECASE
    )


_JARGON_HARD_RE = _term_re(JARGON_HARD)
_JARGON_SOFT_RE = _term_re(JARGON_SOFT)


def _jargon_hits(
    texts: List[str], seo_keywords: List[str]
) -> Tuple[List[str], List[str]]:
    blob = " ".join(texts)
    allow = " ".join(seo_keywords or []).lower()
    hard = sorted(
        {m.group(0).lower() for m in _JARGON_HARD_RE.finditer(blob)}
        - {t for t in JARGON_HARD if t in allow}
    )
    soft = sorted(
        {m.group(0).lower() for m in _JARGON_SOFT_RE.finditer(blob)}
        - {t for t in JARGON_SOFT if t in allow}
    )
    return hard, soft


def _long_word_ratio(text: str) -> float:
    ws = re.findall(r"[A-Za-z]+", text or "")
    return (sum(1 for w in ws if len(w) >= 11) / len(ws)) if ws else 0.0


_SURPRISE_RE = re.compile(
    r"\b(waduh|wah|loh|lho|astaga|astagfirullah|ya ampun|ya allah|wow|woah|ternyata|kok bisa|"
    r"takjub|kagum|kaget|terkejut|mengejutkan|mencengangkan|terperangah|melongo|geleng-geleng|"
    r"tak disangka|tidak disangka|nggak nyangka|gak nyangka|tidak menyangka|heran|gila|edan|buset|busyet)\b",
    re.IGNORECASE,
)


def _surprise_hits(text: str) -> List[str]:
    return sorted({m.group(0).lower() for m in _SURPRISE_RE.finditer(text or "")})


def _clean_prose(text: str) -> str:
    """Buang kebiasaan ketik mesin: em/en dash dan markdown tebal."""
    t = _DASH_RE.sub(", ", text or "")
    t = t.replace("**", "").replace("*", "")
    t = re.sub(r"\?!+", "?", t)
    t = re.sub(r"!+(?:[ \t]*\.)?", ".", t)  # tanpa tanda seru
    return re.sub(r"[ \t]{2,}", " ", t).strip()


def _opener(text: str, n: int = 1) -> str:
    return " ".join(_words(text)[:n])


def _load_hook_history() -> List[str]:
    try:
        with open(HOOK_HISTORY_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [h for h in data if isinstance(h, str) and h.strip()][-HOOK_HISTORY_MAX:]
    except (OSError, ValueError):
        return []


def _save_hook_history(hooks: List[str]) -> None:
    try:
        with open(HOOK_HISTORY_PATH, "w", encoding="utf-8") as f:
            json.dump(hooks[-HOOK_HISTORY_MAX:], f, ensure_ascii=False, indent=2)
    except OSError as e:
        print(f"   ⚠️ Gagal menyimpan histori hook: {e}")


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


def _compose_thread_image_prompt(scene: SceneItem) -> str:
    """Prompt gambar pembuka thread: adegan slide 1 (hook) + gaya lanskap tanpa teks."""
    adegan = scene.adegan.strip().rstrip(".,; ")
    if scene.narrator_tampil:
        expr = scene.ekspresi_narator.strip().rstrip(".,; ")
        body = f"{NARRATOR_DESC}, {expr}, {adegan}"
    else:
        body = adegan
    return body + THREAD_STYLE_ANCHOR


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
        previous_hooks: Optional[List[str]] = None,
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
        hist_hooks = _load_hook_history()
        for h in previous_hooks or []:
            if isinstance(h, str) and h and h not in hist_hooks:
                hist_hooks.append(h)
        self.history_hooks = hist_hooks
        self.hooks_seen: List[str] = list(hist_hooks)
        self.overused_hits = 0
        self.scenes_taken: List[str] = _history_scene_signatures(
            previous_visual_objects
        )
        self.generic_scene_hits = 0
        self.accepted_dates: set = set()
        # Blok teks "sedang ramai minggu ini" (src/trends.py). Kosong = perilaku lama.
        self.trends_block: str = ""
        # Tahap B: kandidat topik mingguan + yang sudah terpakai di batch ini.
        self.weekly_candidates: List[str] = []
        self.weekly_used: set = set()
        # Tahap C: blok frasa pencarian nyata (Google Suggest). Kosong = perilaku lama.
        self.keyword_hints_block: str = ""
        # Tahap D: topik spesifik yang WAJIB dipakai (regenerate), None = bebas.
        self.specific_topic: Optional[str] = None
        # Topik yang sudah ditolak validator fatal di batch ini; jangan dipakai ulang.
        self.banned_topics: List[str] = []
        # Pengaman: kode server versi lain mungkin merujuk atribut ini.
        self.hp_week_count = 0

    def accept_day(self, day: CarouselDay) -> None:
        self.topics_seen.append(day.topik)
        if day.slide_texts:
            self.closings_seen.append(day.slide_texts[-1])
            self.hooks_seen.append(day.slide_texts[0])
            _save_hook_history(self.hooks_seen)
            openers.record(day.tanggal, day.slide_texts[0], day.momen_narator)
        # Tahap B: tandai kandidat mingguan yang dipakai hari ini supaya hari lain
        # di batch yang sama tidak memakai kandidat yang sama.
        if self.weekly_candidates:
            c, r = _match_candidate(day.topik, self.weekly_candidates)
            if c and r >= 0.45:
                self.weekly_used.add(c)
        if HP_SUBJECT_RE.search(day.topik):
            self.hp_week_count += 1
        if _is_overused_tip(day):
            self.overused_hits += 1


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
    True bila >= `threshold` kata inti `target` muncul di `topik`.

    Dipakai untuk menegaskan specific_topic: tahan terhadap parafrase (urutan dan
    kata sambung boleh beda) tapi tetap menolak topik yang sesungguhnya berbeda.
    """
    if not target:
        return True
    tw = set(_words(topik))
    sig = [w for w in _words(target) if len(w) >= 4 and w not in _TOPIC_STOP]
    if not sig:
        return _ratio(topik, target) >= 0.5
    hit = sum(1 for w in sig if w in tw)
    return hit / len(sig) >= threshold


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

    # info_terkini gampang jadi dangkal kalau sumbernya tipis: paksa minimal dua
    # fakta_inti yang konkret (angka / nama pihak / mekanisme spesifik).
    if cat == "info_terkini":
        konkret = [f for f in day.fakta_inti if _has_concrete_marker(f)]
        if len(konkret) < 2:
            errors.append(
                "info_terkini wajib memuat >= 2 fakta_inti konkret (angka, nama pihak, atau "
                "mekanisme spesifik). Bila sumber terlalu tipis, pilih sudut lain yang lebih berisi."
            )

    # ---- pembatasan tema HP: maks 2/minggu, Senin dilarang (kebijakan owner) ----
    _is_hp = bool(HP_SUBJECT_RE.search(day.topik + " " + " ".join(slides[:3])))
    if _is_hp:
        if spec["date"].weekday() == 0:
            errors.append(
                "hari Senin tidak boleh bertema HP/aplikasi; pilih subjek teknologi lain."
            )
        elif ctx.hp_week_count >= 2:
            errors.append(
                "kuota topik bertema HP minggu ini sudah 2; pilih subjek teknologi lain."
            )

    # ---- duplikat SEMANTIK vs riwayat (embedding, bukan ejaan) ----
    # strict=True: embedding mati = kandidat DITOLAK (fail-closed).
    # Hanya cek 30 topik terakhir agar AI tidak terlalu terbebani.
    try:
        _dup_sem = dedup.find_duplicate(day.topik, ctx.topics_seen[-30:], strict=True)
    except dedup.EmbedUnavailableError:
        _dup_sem = None
        errors.append(
            "verifikasi semantik topik GAGAL (embedding Gemini tidak tersedia/rate-limit); "
            "kandidat ditolak demi keamanan -- coba lagi."
        )
    if _dup_sem:
        errors.append(
            f'topik mirip makna dengan yang sudah ada: "{_dup_sem[:60]}". '
            "Pilih subjek yang benar-benar berbeda."
        )

    # ---- topik yang sudah ditolak fatal di batch ini ----
    for b in ctx.banned_topics:
        if _ratio(day.topik, b) >= 0.7:
            errors.append(
                f'topik ini sudah ditolak sebelumnya karena melanggar aturan fatal: "{b[:60]}". Pilih kandidat lain.'
            )
            break

    # ---- anti-promosi: konten ilmu, bukan advertorial ----
    suspects = _brand_suspects(day.topik)
    body = " ".join(slides + [day.caption_isi])
    for sus in suspects:
        n = len(re.findall(re.escape(sus), body, re.I))
        if n > 2:
            # Peringatan saja: nama bisa jadi SUBJEK cerita (kapal, terowongan, legenda),
            # bukan brand komersial. Yang fatal adalah bahasa brosur & tidak adanya prinsip.
            warnings.append(
                f"nama '{sus}' disebut {n}x; pastikan ia subjek ilmu, bukan promosi satu tempat."
            )
    if _PROMO_RE.search(body):
        errors.append(
            "konten memakai bahasa brosur/endorser (figur publik, promo, peresmian layanan); "
            "fokus pada prinsip teknologi yang bisa dipindahkan, bukan promosi satu tempat/brand."
        )
    if suspects:
        prinsip = [
            f
            for f in day.fakta_inti
            if not any(su.lower() in f.lower() for su in suspects)
        ]
        if len(prinsip) < 2:
            errors.append(
                "fakta_inti terlalu terpusat pada satu brand; minimal 2 butir harus menjelaskan "
                "prinsip/mekanisme yang tetap benar tanpa menyebut nama brand."
            )

    # ---- gerbang suara persona (bapak-bapak, bukan pembaca berita) ----
    tubuh = slides + [day.caption_isi]
    fp = [
        t for t in slides if re.search(r"\b(saya|aku|istri|anak|keponakan)\b", t, re.I)
    ]
    if len(fp) < 2:
        errors.append(
            f"hanya {len(fp)} slide memakai sudut pandang pertama (saya/aku/keluarga); minimal 2 "
            "supaya suara bapak-bapaknya tidak hilang jadi bahasa berita."
        )
    if not re.search(r"\b(saya|aku)\b", day.caption_isi or "", re.I):
        errors.append(
            "caption harus bersuara orang pertama (saya/aku), bukan ringkasan berita."
        )
    for i, t in enumerate(slides, 1):
        if re.match(
            r"^(pihak |perbincangan|pemerintah|para ahli|menurut laporan|perdebatan)",
            t,
            re.I,
        ):
            errors.append(
                f"slide {i} dibuka seperti berita/laporan ('{t[:24]}...'); buka dari apa yang narator "
                "lihat, dengar, atau salah sangka."
            )
    if not any(
        w in " ".join(tubuh).lower()
        for w in ("nggak", "udah", "cuma", "kayak", "lumayan", "bikin", "bareng")
    ):
        errors.append(
            "tidak ada kosakata obrolan (nggak/udah/cuma/kayak/lumayan/bikin); tulisan terdengar "
            "seperti artikel, bukan bapak bercerita."
        )

    # ---- evergreen untuk tekno_baru ----
    if cat == "tekno_baru":
        _teks_evergreen = (
            " ".join(tubuh) + " " + day.topik + " " + " ".join(day.fakta_inti)
        )
        # Rasa (A) temuan baru boleh menyebut kebaruan asal dihedge sumbernya;
        # rasa (B) evergreen ketat. Penanda waktu SESAAT dilarang untuk keduanya.
        _rasa_baru = bool(
            re.search(
                r"(peneliti|riset|studi|ilmuwan|temuan|penemuan|uji coba|prototipe)",
                _teks_evergreen,
                re.I,
            )
        )
        # Yang dilarang adalah penanda PELUNCURAN/kebaruan teknologi, bukan momen pribadi
        # narator ("kemarin sore saya membaca..." justru sesuai persona).
        if re.search(
            r"(pekan lalu|minggu lalu|bulan lalu|baru diluncurkan|diluncurkan minggu|"
            r"meluncur minggu|grand opening|baru saja diluncurkan)",
            _teks_evergreen,
            re.I,
        ):
            errors.append(
                "tekno_baru tidak boleh memakai penanda peluncuran ('pekan lalu', 'bulan lalu', "
                "'baru diluncurkan'); fokus pada cara kerja, bukan momen peluncuran."
            )
        elif _rasa_baru and re.search(
            r"(tahun ini|baru-baru ini|2026|saat ini)", _teks_evergreen, re.I
        ):
            if not re.search(
                r"(menurut (peneliti|ilmuwan|laporan|riset|studi)|laporan riset|kata peneliti|"
                r"dalam (jurnal|studi|riset)|dipublikasikan di|hasil riset)",
                _teks_evergreen,
                re.I,
            ):
                errors.append(
                    "temuan baru wajib dihedge sumbernya (menurut peneliti/laporan riset/jurnal), "
                    "jangan dinyatakan sebagai fakta pasti."
                )
        elif not _rasa_baru and re.search(
            r"(tahun ini|baru-baru ini|saat ini|terbaru)", _teks_evergreen, re.I
        ):
            warnings.append(
                "konten evergreen sebaiknya tanpa 'terbaru/saat ini/tahun ini' agar tidak cepat basi."
            )
        angka = re.findall(r"\d", " ".join(slides))
        if len(angka) < 2:
            errors.append(
                "tekno_baru wajib memuat minimal 2 angka/ukuran yang membuat skala terasa nyata."
            )

    # ---- POV Indonesia: jangan bikin pembaca mengira kondisi luar = kondisi sini ----
    if cat in ("info_teknologi", "tekno_baru", "info_terkini"):
        _body_pov = " ".join(slides + [day.caption_isi])
        if _LUAR_RE.search(_body_pov) and not _LOKAL_RE.search(_body_pov):
            errors.append(
                "POV Indonesia hilang: subjek berada di luar negeri tapi tidak ada satu pun slide "
                "yang menyebut posisi Indonesia (sudah ada/belum/masih rencana). Tambahkan slide "
                "perbandingan lokal supaya pembaca tidak salah paham."
            )
        if _MANFAAT_LOKAL_RE.search(_body_pov) and not _LOKAL_RE.search(_body_pov):
            errors.append(
                "manfaat lokal tanpa dasar: tulisan menyiratkan rumah/warga kita sudah menikmati "
                "fasilitas asing tersebut. Nyatakan sebagai harapan/perbandingan, atau sebutkan "
                "contoh lokal yang benar-benar ada (dihedge)."
            )

    # ---- cover harus hook, bukan label datar ----
    _cover_txt = (day.judul_cover or "").strip()
    if _cover_txt and _ratio(_cover_txt, day.topik.upper()) > 0.85:
        warnings.append(
            "judul_cover hampir sama dengan topik; buat lebih memancing penasaran "
            "(ketegangan atau pertanyaan tersirat), bukan label datar nama tempat/kota."
        )

    # ---- keselarasan dengan kandidat mingguan (tahap B) ----
    # Soft untuk penyimpangan (topik luar kandidat tetap boleh bila lebih kuat),
    # hard untuk kandidat yang sudah dipakai hari lain di batch yang sama.
    if ctx.weekly_candidates:
        cand, skor = _match_candidate(day.topik, ctx.weekly_candidates)
        if cand and cand in ctx.weekly_used:
            errors.append(
                f'topik memakai kandidat mingguan yang sudah dipakai hari lain: "{cand[:60]}". Pilih kandidat lain.'
            )
        elif skor < 0.45:
            warnings.append(
                "topik tidak berasal dari KANDIDAT TOPIK MINGGU INI; pastikan memang lebih kuat daripada semua kandidat."
            )

    # ---- topik spesifik wajib (tahap D, jalur regenerate) ----
    if ctx.specific_topic and not _topic_covers(day.topik, ctx.specific_topic):
        errors.append(
            f'topik harus sesuai topik spesifik yang diminta: "{ctx.specific_topic[:60]}". '
            "Boleh diparafrase, tapi kata-kata intinya harus masuk."
        )

    # ---- judul cover (slide sampul) ----
    # slide_texts tetap naratif (hook di index 0); judul_cover field terpisah yang
    # nanti disisipkan pipeline sebagai slide gambar ke-1. Lihat _run_pipeline.
    cover = (day.judul_cover or "").strip()
    if not cover:
        errors.append("judul_cover kosong; wajib diisi sebagai headline slide sampul.")
    else:
        cw = len(cover.split())
        if not (3 <= cw <= 8):
            errors.append(f"judul_cover {cw} kata; harus 3-8 kata.")
        if re.search(r"[.!?,;:]", cover):
            errors.append("judul_cover tidak boleh memakai tanda baca.")
        if cover != cover.upper():
            warnings.append("judul_cover sebaiknya HURUF KAPITAL semua.")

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
    for _m in _AI_TELLS_TECH_HARD_RE.finditer(joined_all):
        errors.append(
            f'klise penceramah AI muncul: "{_m.group(0)}". Ganti dengan kalimat biasa yang langsung ke inti.'
        )
    for _m in _AI_TELLS_HARD_RE.finditer(joined_all):
        errors.append(
            f'frasa khas AI muncul: "{_m.group(0)}". Tulis dengan bahasa obrolan sehari-hari.'
        )
    for _m in _AI_TELLS_SOFT_RE.finditer(joined_all):
        warnings.append(f'frasa khas AI (soft): "{_m.group(0)}".')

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

    # ---- pembuka anti-template (v12) ----
    if slides:
        _hook0 = slides[0]
        _cap_first = (day.caption_isi or "").split(".")[0]
        if openers.FORMULA_OPENERS.search(_hook0) or openers.FORMULA_OPENERS.search(
            _cap_first
        ):
            errors.append(
                'rumus pembuka template terdeteksi (waktu+saya / "kalau saya tidak salah" / '
                '"saya tadi ngira"); buka dari benda, orang, atau kejadian spesifik yang bisa dilihat.'
            )
        # Pengulangan situasi = peringatan (dunia persona memang rumah/keluarga);
        # yang fatal adalah RUMUS kalimat dan kemiripan makna pembuka.
        for _cf in openers.conflicts(_hook0, day.momen_narator, day.tanggal):
            warnings.append("situasi pembuka terpakai ulang: " + _cf)
        try:
            _e0 = dedup.embed(_hook0)
            if _e0 is None:
                raise dedup.EmbedUnavailableError("embedding pembuka gagal")
            _dup_hook = None
            for _h in ctx.hooks_seen[-30:]:
                _eh = dedup.embed(_h)
                if _eh is None:
                    raise dedup.EmbedUnavailableError("embedding riwayat pembuka gagal")
                if dedup.cosine(_e0, _eh) >= 0.82:
                    _dup_hook = _h
                    break
        except dedup.EmbedUnavailableError:
            _dup_hook = None
            errors.append(
                "verifikasi kemiripan pembuka GAGAL (embedding Gemini tidak tersedia/rate-limit); "
                "kandidat ditolak demi keamanan -- coba lagi."
            )
        if _dup_hook:
            errors.append(
                f'pembuka terlalu mirip dengan pembuka sebelumnya: "{_dup_hook[:60]}". '
                "Cari pintu masuk yang benar-benar berbeda."
            )

    # ---- suara manusia (v11) ----
    if slides:
        hook = slides[0]
        hw = _words(hook)
        first = hw[0] if hw else ""
        first2 = " ".join(hw[:2])
        mode_hint = (spec.get("hook_mode") or "")[:70]
        if first in HOOK_BANNED_OPENERS or first2 in HOOK_BANNED_OPENERS:
            errors.append(
                f'hook diawali kata seru/klise "{first}". Buka sesuai gaya pembuka hari ini: {mode_hint}...'
            )
        if _HOOK_BANNED_RE.search(hook):
            errors.append(
                'hook memakai pola "Loh/Lho/kok bisa" yang sudah terlalu sering dipakai; ganti cara membukanya.'
            )
        if first and any(_opener(h) == first for h in ctx.hooks_seen[-6:]):
            errors.append(
                f'hook diawali kata "{first}" yang baru saja dipakai hook sebelumnya; pilih kata pembuka lain.'
            )
        elif first2 and any(_opener(h, 2) == first2 for h in ctx.hooks_seen[-14:]):
            errors.append(
                f'hook diawali "{first2}" yang sudah pernah dipakai; pilih pembuka lain.'
            )
        firsts = [(_words(s) or [""])[0] for s in slides]
        same = [w for w, c in Counter(firsts).items() if w and c > 1]
        if same:
            errors.append(
                f"beberapa slide dibuka dengan kata yang sama {same}; variasikan pembuka tiap slide."
            )
        q_idx = [i for i, s in enumerate(slides) if s.rstrip().endswith("?")]
        if len(q_idx) > 2 or (0 in q_idx and (n - 1) in q_idx):
            errors.append(
                "terlalu banyak slide berupa pertanyaan (hook dan penutup tidak boleh sama-sama pertanyaan)."
            )
        if (n - 1) in q_idx and not spec.get("allow_q_closing", False):
            errors.append(
                "penutup hari ini tidak boleh pertanyaan; tulis sebagai pernyataan."
            )
        generic = [s[:40] for s in slides if _GENERIC_START_RE.match(s)]
        if generic:
            warnings.append(
                f'slide dibuka dengan generalisasi kosong ("Banyak...", "Semakin...", dst): {generic[:2]}. Ganti dengan hal konkret.'
            )
    if _word_count(day.momen_narator) < 6:
        errors.append(
            "momen_narator terlalu singkat/generik; tulis satu kalimat sudut masuk (kenapa topik ini menarik sekarang)."
        )

    # ---- bahasa terlalu teknis (v11.2) ----
    _txts = slides + [day.caption_isi]
    j_hard, j_soft = _jargon_hits(_txts, day.kata_kunci_seo)
    if j_hard:
        errors.append(
            f"istilah/satuan terlalu teknis untuk narator bapak-bapak: {j_hard}. Ganti dengan kata sehari-hari atau perbandingan biasa (setara berapa rumah, berapa lama dicas), atau buang angkanya."
        )
    if len(j_soft) > 2:
        errors.append(
            f"terlalu banyak istilah semi-teknis {j_soft}; maksimal 2 per konten, selebihnya pakai kata biasa."
        )
    _lw = _long_word_ratio(" ".join(_txts))
    if _lw > LONG_WORD_MAX:
        errors.append(
            f"bahasa terlalu formal ({_lw:.0%} kata panjang); pakai kata pendek yang biasa diucapkan di obrolan."
        )
    # ---- kata terkejut & SEO (v11.1) ----
    hits = sorted({h for t in slides + [day.caption_isi] for h in _surprise_hits(t)})
    if hits:
        errors.append(
            f"kata/ungkapan terkejut dilarang di slide dan caption: {hits}. Tulis tenang dan natural, tanpa seruan; tunjukkan hal menarik lewat faktanya."
        )
    kws = [k.strip().lower() for k in day.kata_kunci_seo if k.strip()]
    if not (2 <= len(kws) <= 4):
        errors.append("kata_kunci_seo harus 2-4 frasa pencarian.")
    else:
        cap_l = day.caption_isi.lower()
        if kws[0] not in cap_l[:200]:
            errors.append(
                f'kata kunci utama "{kws[0]}" harus muncul persis di kalimat pertama caption (200 karakter pertama).'
            )
        if sum(1 for k in kws if k in cap_l) < 2:
            errors.append(
                "caption harus memuat minimal 2 frasa kata_kunci_seo (persis seperti tertulis) secara natural."
            )
        if any(cap_l.count(k) > 2 for k in kws):
            errors.append(
                "kata kunci SEO diulang lebih dari 2 kali di caption (terkesan ditempel)."
            )
        if kws[0] not in " ".join(slides).lower():
            warnings.append(
                "kata kunci utama sebaiknya muncul juga di salah satu slide (mis. slide 2-3)."
            )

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
        t = _clean_prose(t)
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

    if tweets:
        tw = _words(tweets[0])
        if (tw[:1] and tw[0] in HOOK_BANNED_OPENERS) or _HOOK_BANNED_RE.search(
            tweets[0]
        ):
            errors.append(
                'tweet 1 dibuka dengan seruan klise ("Loh/Lho/Kok/Wah/Ternyata"); buka dengan cara lain.'
            )
    blob = " ".join(tweets).lower()
    for c in AI_CLICHES:
        if c in blob:
            errors.append(f'klise AI terlarang muncul di thread: "{c}".')
    for _m in _AI_TELLS_TECH_HARD_RE.finditer(blob):
        errors.append(
            f'klise penceramah AI muncul di thread: "{_m.group(0)}". Ganti dengan kalimat biasa.'
        )
    for _m in _AI_TELLS_HARD_RE.finditer(blob):
        errors.append(
            f'frasa khas AI muncul di thread: "{_m.group(0)}". Tulis dengan bahasa obrolan.'
        )
    for _m in _AI_TELLS_SOFT_RE.finditer(blob):
        warnings.append(f'frasa khas AI (soft) di thread: "{_m.group(0)}".')
    j_hard, j_soft = _jargon_hits(tweets, day.kata_kunci_seo)
    if j_hard:
        errors.append(
            f"istilah/satuan terlalu teknis untuk narator bapak-bapak: {j_hard}. Ganti dengan kata sehari-hari atau perbandingan biasa, atau buang angkanya."
        )
    if len(j_soft) > 3:
        errors.append(
            f"terlalu banyak istilah semi-teknis di thread {j_soft}; maksimal 3, selebihnya pakai kata biasa."
        )
    _lw = _long_word_ratio(" ".join(tweets))
    if _lw > LONG_WORD_MAX:
        errors.append(
            f"bahasa thread terlalu formal ({_lw:.0%} kata panjang); pakai kata pendek yang biasa diucapkan di obrolan."
        )
    if len([t for t in res.istilah_dijelaskan if t.strip()]) > 2:
        errors.append(
            "istilah_dijelaskan maksimal 2 (hanya yang benar-benar tak punya padanan sehari-hari)."
        )
    t_hits = sorted({h for t in tweets for h in _surprise_hits(t)})
    if t_hits:
        errors.append(
            f"kata/ungkapan terkejut dilarang di thread: {t_hits}. Tulis tenang dan natural, tanpa seruan."
        )
    # v13.1: rumus pembuka template DILARANG di SEMUA tweet (dulu hanya tweet 1,
    # sehingga "Kalau saya tidak salah tangkap..." bocor 6x di tweet tengah pekan 25-31 Okt).
    for _i, _t in enumerate(tweets, 1):
        if openers.FORMULA_OPENERS.search(_t):
            errors.append(
                f"tweet {_i} memakai rumus pembuka template ('{_t[:36]}...'); "
                "buka dari benda/kejadian/informasi spesifik."
            )
    fp_t = [
        t for t in tweets if re.search(r"\b(saya|aku|istri|anak|keponakan)\b", t, re.I)
    ]
    if len(fp_t) < 2:
        problems.append(
            f"thread hanya {len(fp_t)} tweet bersuara orang pertama; minimal 2 supaya tetap bapak bercerita."
        )
    if not any(
        w in blob for w in ("nggak", "udah", "cuma", "kayak", "lumayan", "bikin")
    ):
        problems.append(
            "thread tanpa kosakata obrolan; terdengar seperti artikel, bukan bapak bercerita."
        )
    kws = [k.strip().lower() for k in day.kata_kunci_seo if k.strip()]
    if len(kws) > 1 and kws[1] not in blob:
        problems.append(
            f'kata kunci kedua "{kws[1]}" sebaiknya muncul natural di salah satu tweet tengah.'
        )
    if day.kategori != "tips_hp":
        _MECH = (
            "cara kerja",
            "mesin",
            "sensor",
            "proses",
            "listrik",
            "algoritma",
            "sistem",
            "membran",
            "pipa",
            "sinyal",
            "energi",
            "jaringan",
            "protokol",
        )
        if not any(m in blob for m in _MECH):
            problems.append(
                "thread tidak memuat satu pun tweet yang menjelaskan mekanisme/cara kerja; "
                "pembaca harus pulang membawa ilmu, bukan hanya cerita."
            )
    if kws:
        # Tahap D: diperketat dari "tweet 1 atau 2" menjadi WAJIB di tweet 1,
        # karena tweet pertama yang paling sering tampil di preview/penelusuran.
        if kws[0] not in (tweets[0].lower() if tweets else ""):
            errors.append(
                f'kata kunci utama "{kws[0]}" harus muncul persis di TWEET 1, sebagai bagian kalimat yang mengalir.'
            )
        if sum(1 for k in kws[1:] if k in blob) < 1 and len(kws) > 1:
            warnings.append(
                "tambahkan minimal satu frasa kata_kunci_seo lain di tweet tengah."
            )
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
            + ". Tulis ulang dengan sudut cerita dan contoh sehari-hari yang berbeda, bukan salinan slide."
        )

    if category == "tips_hp":
        if not any(w in blob for w in _MENU_WORDS):
            errors.append("thread tips harus menyebut nama menu/tombol yang konkret.")

    avg = sum(len(t) for t in tweets) / n if n else 0
    if n and avg < TWEET_SOFT_MIN_AVG:
        warnings.append(
            f"rata-rata panjang tweet {avg:.0f} karakter; tambahkan cerita atau contoh sehari-hari (target ~{TWEET_SOFT_MIN_AVG}-260), bukan istilah teknis."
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
            "belum ada penanda merendah (mis. 'sepanjang yang saya paham', 'mohon dikoreksi kalau keliru'); tambahkan secara natural, jangan di awal kalimat."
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
    res: SceneResult,
    slides: List[str],
    ctx: _Ctx,
    cover_first: bool = False,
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
        # Slide 1 (bila cover_first) adalah SAMPEL: teksnya headline pendek, jadi
        # aturan panjang adegan & grounding frasa_slide tidak berlaku di situ.
        is_cover_scene = cover_first and i == 1
        if not is_cover_scene and not (8 <= wc <= 40):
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
        if not is_cover_scene and (not fw or sum(w in sw for w in fw) / len(fw) < 0.6):
            errors.append(
                f"slide {i}: frasa_slide harus dikutip dari teks slide itu, lalu adegan menggambarkan hal tersebut."
            )

        if (
            not (it.photo_query or "").strip()
            or len((it.photo_query or "").split()) < 2
        ):
            soft.append(
                f"slide {i}: photo_query wajib 2-6 kata benda konkret subjek slide."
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
    cliches = ", ".join(f'"{c}"' for c in AI_CLICHES)
    return f"""Kamu menulis untuk akun edukasi teknologi "{brand_name}". Karakter brand: {persona_prompt}

SIAPA YANG BICARA
Seorang bapak-bapak Indonesia usia 40-an, bicara sebagai "saya". Perannya di akun ini PENJELAS, bukan tokoh utama cerita: dia sudah membaca, menonton, dan bertanya-tanya, lalu menceritakan ulang ke teman ngopi dengan bahasa yang sederhana. Bintang kontennya adalah INFORMASI — benda, angka, cara kerja — sementara "saya" hadir tipis sebagai pemandu yang jujur (opini, reaksi, salah sangka yang dikoreksi). Dia bukan ahli dan bukan tech influencer, tapi JANGAN pernah mengumumkan itu lewat kalimat ("sebagai orang awam", "saya cuma orang biasa", "saya gaptek"). Kerendahan hatinya terlihat dari pilihan kata yang jujur ("saya baru paham", "kabarnya", "belum saya coba sendiri"), bukan dari drama rumah tangga. Pembaca dianggap lebih update darinya; dia tidak menggurui dan tidak pernah menyiratkan pembaca ikut gaptek.

NADA: PENJELAS YANG SANTAI
Menjelaskan seperti teman yang sudah riset dan pengin cerita: langsung ke inti, runtut, sabar, dengan bahasa obrolan warung kopi. Informasi dulu, kisah pribadi kemudian — maksimal 1-2 kalimat opini atau reaksi per konten. JANGAN jadikan kejadian rumah tangga (anak bertanya, istri minta tolong, kemarin sore di teras, tadi pagi di warung) sebagai pintu masuk konten; keluarga boleh muncul maksimal sebagai bumbu satu kalimat, tidak tiap hari. Tidak terkejut-kejut, tidak heboh, tanpa tanda seru, dan tidak memuji teknologi dengan kata besar. Rasa tertarik terlihat dari detail spesifik yang disebut datar, bukan dari seruan atau kata sifat berlebihan.

DILARANG KERAS di slide, caption, dan tweet: kata atau ungkapan terkejut/seruan ({SURPRISE_DISPLAY}), tanda seru, dan penutup pujian kosong. Kalau ada hal yang menarik, tunjukkan lewat fakta atau detailnya, bukan lewat reaksi.

CARA MENULIS
- Tulis seperti orang bicara, bukan seperti artikel. Pakai bahasa lisan sehari-hari ("nggak", "udah", "cuma", "kayak", "lumayan", "bikin"). Kalimat boleh pendek-pendek, boleh terpotong seperti orang ngomong. Tapi bukan bahasa gaul anak muda (tanpa "gaes", "bestie", "anjay").
- Spesifik mengalahkan umum. Tiap slide memuat sesuatu yang bisa dibayangkan: benda, nama orang atau tempat, angka, jam, atau ucapan seseorang. Kalimat yang bisa ditempel ke topik lain tanpa diubah ("Banyak perusahaan berlomba...", "Teknologi makin canggih...") berarti belum jadi. Ganti dengan hal yang benar-benar terjadi atau benar-benar ada.
- Narator boleh punya perasaan, tapi disampaikan tenang: lewat detail yang dia perhatikan atau candaan kecil pada dirinya sendiri. Tidak perlu netral seperti berita, tidak perlu heboh.
- Satu slide, satu hal. Jangan merangkum dan jangan menyimpulkan dengan nada menggurui.
- Pakai kata yang biasa diucapkan bapak-bapak di warung kopi atau grup WhatsApp. Kalau sebuah hal punya nama teknis, ceritakan dulu dengan kata biasa ("bagian yang menyimpan listrik"), nama aslinya boleh disebut SEKALI saja kalau memang perlu dan langsung diterangkan. Satuan teknis (megawatt, gigabyte, Mbps) diganti perbandingan sehari-hari (setara berapa rumah, berapa lama HP dicas) atau angkanya dibuang. Analogi hanya kalau langsung klik, maksimal SATU per konten.
- Tingkat bahasa: setara obrolan, bukan buku pelajaran. Kalimat rata-rata di bawah 18 kata, kata pendek lebih disukai daripada kata berimbuhan panjang.
- Variasi itu nyata: pembuka tiap slide, panjang kalimat, dan cara menutup tidak boleh seragam. Jangan membuka dua slide dengan kata yang sama.

SEO (caption dan thread)
Tiap hari ada field kata_kunci_seo: frasa yang benar-benar diketik orang saat mencari topik ini. Frasa pertama adalah kata kunci utama. Pakai sebagai bagian kalimat yang mengalir, bukan ditempel, dan jangan diulang berlebihan. Rinciannya ada di aturan caption dan thread.

UJI SEBELUM DISERAHKAN
Uji warung kopi: bayangkan menjelaskannya ke teman yang penasaran. Kata apa pun yang bikin dia bertanya "apaan tuh?" harus diganti dengan kata biasa. Lalu bacakan keras-keras dalam kepala. Kalau terdengar seperti pembaca berita, iklan, artikel blog, atau penceramah AI ("mari kita simak", "pernahkah Anda membayangkan"), tulis ulang. Kalau pembukanya bisa diganti "Kemarin sore saya..." tanpa isi berubah, berarti pembukanya masih gaya diary — ganti, berangkat dari subjeknya. Kalau ada kata seru atau reaksi terkejut, hapus. Kalau dua slide bisa ditukar tempatnya dan tidak ada yang sadar, salah satunya terlalu kosong.

HINDARI (kebiasaan mesin): {cliches}; kalimat perintah ke pembaca ("Coba lakukan...", "Anda harus..."); kalimat yang menyiratkan pembaca gaptek; pertanyaan retoris besar tentang masa depan di akhir.
AKURASI: jangan mengarang. Kalau ragu soal angka/tanggal/rekor, pakai "sekitar", "kisaran", "katanya", atau buang angkanya; jangan menyebut "yang tercepat/terbesar saat ini" sebagai fakta pasti."""


def _category_rules(category: str) -> str:
    if category == "tips_hp":
        return (
            "TIPS HP: pilih tips yang AMAN dan benar-benar ada di Android/iPhone/aplikasi populer. Sebut nama menu persis. "
            "Bedakan tegas 'Hapus Cache' (aman) dari 'Hapus Data' (mereset aplikasi/logout) dan sebut risikonya bila relevan. "
            "Jangan sarankan reset pabrik/root. Kalau tidak yakin nama menunya, pilih tips lain."
        )
    if category == "tekno_baru":
        return (
            "TEKNO BARU punya DUA RASA, pilih salah satu: "
            "(A) TEMUAN/TEKNOLOGI BARU: riset, penemuan, atau uji coba yang baru dipublikasikan; "
            "boleh menyebut kebaruan ('baru-baru ini', tahun) TAPI wajib hedge sumbernya "
            "(menurut peneliti/laporan riset/jurnal) dan inti tetap CARA KERJANYA, bukan momen peluncuran. "
            "(B) TEKNOLOGI LAMA YANG MASIH RELEVAN: rekayasa yang sudah terbukti (terowongan, jembatan "
            "laut, kereta cepat, satelit, mesin bor, desalinasi, bendungan) dijelaskan kenapa sampai "
            "sekarang masih dipakai dan bagaimana cara kerjanya; rasa ini EVERGREEN ketat tanpa penanda "
            "waktu relatif. Keduanya: bukan debat kebijakan, bukan promosi vendor, minimal 2 angka/ukuran "
            "yang dihedge, dan dijelaskan dengan perbandingan sehari-hari."
        )
    if category == "info_terkini":
        return (
            "INFO TERKINI: topik dan SEMUA fakta HANYA dari blok 'HASIL PENCARIAN' di prompt user. Isi sumber_urls dengan URL persis "
            "dari blok itu, sebut nama medianya di slide/caption, dan jangan menulis 'berdasarkan laporan berita terkini' yang generik. "
            "Kalau tidak ada item yang bisa dijelaskan awam, pilih SATU yang paling jelas."
        )
    if category in ("info_teknologi", "tekno_baru"):
        return (
            "INFO TEKNOLOGI: wawasan teknologi/sains/infrastruktur dari bacaan narator (bukan tips HP, bukan berita hari ini). "
            "Pakai nama negara/perusahaan/teknologi dan angka yang dihedge; jangan menulis seolah-olah dari berita terbaru. "
            "WAJIB POV INDONESIA: bila subjeknya ada di luar negeri, SATU slide khusus membandingkan dengan "
            "kondisi di Indonesia (sudah ada contoh/belum/masih rencana, sebut pihak lokal seperti PLN/BUMN/pemerintah "
            "bila relevan, semuanya dihedge). DILARANG menyiratkan pembaca di Indonesia sudah menikmati fasilitas itu "
            "bila faktanya belum; penutup boleh berharap atau membandingkan, bukan menyatakan sudah ada."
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
    if spec.get("allow_q_closing"):
        q_rule = "Penutup BOLEH berupa satu pertanyaan ringan, tapi hook slide 1 jangan pertanyaan."
    else:
        q_rule = "Penutup berupa pernyataan, BUKAN pertanyaan."
    return f"""### Hari ke-{spec['index'] + 1} (item array index {spec['index']}) -- tanggal {spec['date'].isoformat()}
- kategori: "{cat}" (isi field kategori PERSIS ini)
- {_category_rules(cat)}
- Sudut masuk hari ini: {spec['pemicu']}. Tulis di field momen_narator SATU kalimat: kenapa topik ini menarik dijelaskan sekarang — bukan kejadian rumah tangga. Slide 1 berangkat LANGSUNG dari subjeknya (benda, angka, fakta, atau miskonsepsi yang diluruskan); slide 2 menjelaskan kenapa itu menarik atau mengherankan. Lapisan orang pertama tipis tapi wajib: minimal 2 slide memuat 'saya' (opini atau reaksi tenang), tidak tiap slide.
- Gaya pembuka slide 1: {spec['hook_mode']}. Jangan membuka dengan seruan (Loh, Lho, Kok, Wah, Waduh, Eh) atau kata "Ternyata". Tidak ada kata terkejut di slide mana pun.
- Alur cerita "{arc['name']}":
  slide 1 hook ({lim['hook'][0]}-{lim['hook'][1]} kata): {arc['hook']}.
  slide 2 awal ({lim['awal'][0]}-{lim['awal'][1]} kata): {arc['awal']}.
  slide 3 penjelasan inti ({lim['reveal'][0]}-{lim['reveal'][1]} kata): {arc['reveal']}.
  slide 4 dst = satu slide per item bagian_slide ({lim['bagian'][0]}-{lim['bagian'][1]} kata per slide): {meta['bagian_role']}
  slide terakhir penutup ({lim['penutup'][0]}-{lim['penutup'][1]} kata): terasa seperti narator selesai bercerita, bukan kesimpulan yang menggurui; jenis hari ini: {ct}. {q_rule}
  Penutup WAJIB kalimat baru, bukan frasa yang sering dipakai.
- Pemantik ide topik (urutan acak, bukan prioritas, boleh di luar daftar):
{_sample_bank(meta['bank'], 5)}"""


def _carousel_system(
    brand_name: str, persona_prompt: str, specs: List[Dict[str, Any]], ctx: _Ctx
) -> str:
    history = ""
    if ctx.history_topics:
        recent = ctx.history_topics[:15]  # Dibatasi agar AI tidak kebingungan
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
    if ctx.hooks_seen:
        recent_hooks = list(reversed(ctx.hooks_seen))[:14]
        history += (
            "\nPEMBUKA (SLIDE 1) YANG SUDAH PERNAH DIPAKAI (jangan diulang atau dimiripkan, termasuk kata pertamanya):\n"
            + "\n".join(f"- {h}" for h in recent_hooks)
            + "\n"
        )
        firsts = Counter(_opener(h) for h in ctx.hooks_seen[-30:] if _opener(h))
        common = ", ".join(f'"{w}" ({c}x)' for w, c in firsts.most_common(6) if c >= 2)
        if common:
            history += f"Kata pembuka yang sudah terlalu sering: {common}. Hindari.\n"
    if ctx.trends_block:
        history += "\n" + ctx.trends_block + "\n"
    if ctx.weekly_candidates:
        history += (
            "\nKANDIDAT TOPIK MINGGU INI (KAMU WAJIB MEMILIH DARI DAFTAR INI. "
            "DILARANG KERAS mengarang topik baru di luar daftar ini, kecuali terpaksa. "
            "Gunakan satu topik untuk satu hari, jangan ada yang kembar):"
            "\n" + "\n".join(f"- {t}" for t in ctx.weekly_candidates) + "\n"
        )
    if ctx.keyword_hints_block:
        history += "\n" + ctx.keyword_hints_block + "\n"
    _situ = openers.recent_situations(7)
    if _situ:
        history += (
            "\nSITUASI PEMBUKA YANG SUDAH DIPAKAI PEKAN INI (jangan dipakai ulang, "
            "termasuk variasi katanya):\n" + "\n".join(f"- {t}" for t in _situ) + "\n"
        )
    _recent_tags = set()
    for _e in openers.load_history()[-6:]:
        _recent_tags.update(_e.get("tags") or [])
    _all_pool = PEMICU_POOL.get("tips_hp", []) + PEMICU_POOL.get("info_teknologi", [])
    _fresh = [x for x in _all_pool if not (openers.tags_of(x) & _recent_tags)]
    if _fresh:
        history += (
            "\nSUDUT MASUK YANG MASIH SEGAR (pilih salah satu, atau ciptakan sendiri — "
            "utamakan berangkat dari subjek/informasi, bukan kejadian rumah tangga):\n"
            + "\n".join(f"- {x}" for x in random.sample(_fresh, k=min(6, len(_fresh))))
            + "\n"
        )
    if ctx.banned_topics:
        history += (
            "\nTOPIK YANG DILARANG DIPAKAI/DIULANG DI BATCH INI (sudah ditolak atau sudah dipakai):\n"
            + "\n".join(f"- {t}" for t in ctx.banned_topics[:8])
            + "\n"
        )
    if ctx.trends_block or ctx.weekly_candidates or ctx.keyword_hints_block:
        history += (
            "\nPENGINGAT: blok tren/kandidat/kata kunci di atas HANYA membantu memilih topik "
            "dan frasa pencarian. ATURAN KEDALAMAN ISI (fakta konkret, angka, nama, mekanisme, "
            "bahasa obrolan) tetap prioritas tertinggi dan tidak boleh dikorbankan.\n"
        )
    banned = "\n".join(f'- "{p}"' for p in CLOSING_BANNED_PHRASES)
    blocks = "\n\n".join(_day_block(s) for s in specs)
    return f"""{_persona_rules(brand_name, persona_prompt)}

=== TUGAS: CAROUSEL + CAPTION (thread ditulis di tahap terpisah) ===
Keluarkan objek JSON {{"hari": [...]}} dengan {len(specs)} item, urut sesuai hari di bawah.

LANGKAH KERJA PER HARI (ikuti urutan field): 1) pilih topik, 2) kata_kunci_seo, 3) momen_narator (satu kalimat sudut masuk: kenapa topik ini menarik dijelaskan sekarang — bukan kejadian rumah tangga),
4) fakta_inti (dasar SEMUA konten, termasuk thread nanti), 5) bagian_slide, 6) judul_cover, 7) slide_texts, 8) caption_isi, 9) hashtag_topik.

ATURAN SLIDE:
- ISI field 'judul_cover' DULU sebelum slide_texts: headline besar untuk slide sampul. 3-8 kata, HURUF KAPITAL SEMUA, tanpa tanda baca, tanpa emoji. Harus bikin orang penasaran untuk menggeser.
- slide_texts TETAP narasi murni dan DIMULAI DARI hook. JANGAN menaruh judul_cover di dalam slide_texts; sistem yang akan menempatkannya sebagai slide 1 gambar.
- Jumlah slide_texts = 4 + jumlah bagian_slide (1-4 item -> 5-8 slide). Tentukan bagian_slide dari kebutuhan isi yang konkret, bukan kebiasaan.
- URUTAN WAKTU: susun dulu kronologi kejadian nyata dari awal ke akhir, baru petakan ke slide. Jangan membocorkan resolusi di slide 1-2.
- Tiap slide enak dibaca keras-keras. Kalimat boleh pendek dan boleh berupa potongan seperti orang ngomong, asal maknanya tidak menggantung. Patuhi rentang kata per peran di atas.
- Hook berangkat langsung dari subjeknya (benda, angka, fakta, atau miskonsepsi yang diluruskan) dengan tenang dan bikin orang ingin tahu kelanjutannya; tidak perlu pura-pura kaget atau heboh, dan jangan mulai dari kegiatan narator.
- Bahasa slide setara obrolan warung kopi: kata pendek yang biasa diucapkan, satuan teknis diganti perbandingan sehari-hari. Sisipkan minimal dua kata obrolan (nggak/udah/cuma/kayak/lumayan/bikin) DI DALAM slide — jangan hanya di caption. Kalau teman ngopi akan bertanya "apaan tuh?", ganti katanya.
- Tanpa emoji di slide_texts (font gambar tidak bisa merender emoji).
- Slide penutup selalu paling akhir dan tidak berisi langkah/penjelasan baru.
FRASA PENUTUP YANG DILARANG (sudah terlalu sering muncul):
{banned}

ATURAN CAPTION: penjelasan santai sudut pandang orang pertama — BUKAN jurnal pribadi. Kalimat pertama langsung ke inti informasi,
lalu 2-4 kalimat menerangkan dengan bahasa obrolan, ditutup SATU kalimat opini/reaksi "saya" yang jujur dan spesifik (bukan pujian kosong).
Jangan memulai dari kegiatan narator atau kejadian rumah tangga. Maksimal 650 karakter. Detail harus KONSISTEN dengan slide dan fakta_inti (jangan menambah
perbandingan ukuran/angka yang tidak ada di sana), tapi jangan terdengar seperti ringkasan slide. Untuk tips_hp tulis langkah berurutan bernama menu. Jangan memerintah pembaca.
Tanpa kata terkejut, tanpa tanda seru.
SEO CAPTION: kata_kunci_seo[0] WAJIB ada persis di kalimat pertama; minimal satu frasa kata_kunci_seo lain muncul persis di tengah; semuanya sebagai bagian kalimat yang
mengalir dan tiap frasa maksimal 2 kali. JANGAN menulis hashtag ('#') atau tagline di caption_isi; hashtag hanya di field hashtag_topik (tanpa '#', 2-3 item, kata yang benar-benar ada di slide/caption).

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
            "Jelaskan cara kerja/latarnya bertahap. Jelaskan dengan kata sehari-hari lebih dulu; istilah aslinya hanya bila benar-benar perlu, maksimal sekali dan langsung diterangkan. "
            "Pakai angka/nama negara/perusahaan yang ada di fakta_inti (dihedge bila perlu). Tambahkan dampak untuk orang biasa dan "
            "batasannya (tidak selalu berlaku di semua kasus)."
        )
        if category == "info_terkini":
            cat_rules += (
                " Sebut nama media sumbernya HANYA sebagai atribusi di AKHIR caption "
                '(mis. "sumber: detik.com"); JANGAN menyebut media/sumber di dalam slide. '
                "Hanya fakta dari fakta_inti/blok pencarian."
            )
    return f"""{_persona_rules(brand_name, persona_prompt)}

=== TUGAS: THREAD X/THREADS (miniblog yang berdiri sendiri, TANPA gambar) ===
Thread ini menceritakan topik yang SAMA dengan carousel, tetapi LEBIH LENGKAP dan LEBIH BERCERITA, bukan lebih teknis. Carousel ringkasan visual;
thread menceritakan prosesnya: apa yang narator baca, tanyakan, dan pahami, dengan kata sehari-hari. Kalau satu penjelasan terasa butuh istilah rumit,
cari cara bicara yang lebih sederhana, bukan menambah istilah. DILARANG menyalin atau memparafrase tipis kalimat slide carousel.

JUMLAH: minimal {MIN_TWEETS} tweet, disarankan 6-8, maksimal {MAX_TWEETS}. Tentukan dari fakta_inti: kira-kira 2 tweet pembuka/konteks +
satu tweet per fakta yang butuh penjelasan sendiri + 1 tweet dampak/batasan + 1 penutup. Tidak boleh ada penjelasan yang menggantung:
setiap istilah/angka/klaim yang muncul HARUS dijelaskan di tweet yang sama atau sebelumnya, dan thread tidak boleh berjanji "nanti dilanjut".
BATAS: tiap tweet {TWEET_TARGET_MIN}-270 karakter (maks {TWEET_HARD_MAX_CHARS}), diakhiri tanda baca akhir kalimat, satu gagasan per tweet,
tanpa hashtag, tanpa penomoran/penanda, emoji maksimal satu di seluruh thread.

ALUR:
1. Tweet 1 (hook): langsung ke informasi/subjek dengan sudut yang BERBEDA dari hook carousel — benda, angka, atau miskonsepsi yang diluruskan; boleh setipis pengakuan "Dulu saya kira..., ternyata...". Jangan membuka dengan seruan (Loh, Lho, Kok, Wah, Waduh, Eh) atau "Ternyata". Tidak ada kata terkejut dan tanda seru di tweet mana pun.
2. Tweet 2: kenapa topik ini menarik atau apa yang biasanya disalahpahami orang soal ini.
3. Tweet tengah: penjelasan bertahap sesuai fakta_inti. Sisipkan kata_kunci_seo[1] (bila ada) secara
   natural di salah satu tweet tengah sebagai bagian kalimat, bukan ditempel. {cat_rules}
4. Tweet sebelum penutup: dampak untuk orang biasa ATAU batasan/koreksi, dengan sikap merendah (mis. mengakui bagian yang belum sepenuhnya narator
   pahami dan mempersilakan pembaca mengoreksi). Narator tidak mau terlihat lebih pintar dari pembaca.
5. Tweet terakhir: penutup singkat + SATU pertanyaan ringan yang mudah dijawab. Kalimatnya harus baru; hindari frasa terlarang:
   {"; ".join(f'"{p}"' for p in CLOSING_BANNED_PHRASES)}.

Isi field istilah_dijelaskan DULU (maksimal 2 istilah, hanya yang benar-benar tak punya padanan sehari-hari; boleh kosong), baru tweets.
Bentuk tweet tengah (placeholder, bukan kalimat untuk disalin): <kata sehari-hari untuk hal itu>. Di <contoh nyata dekat narator>, <fakta atau angka dalam perbandingan biasa>."""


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
KATA KUNCI SEO (kata kunci utama = yang pertama; WAJIB muncul persis di TWEET 1 sebagai bagian kalimat yang mengalir, frasa lain di tweet tengah): {', '.join(day.kata_kunci_seo)}
Sudut masuk (pijakan tweet 1; tulis ulang dengan kalimat lain): {day.momen_narator}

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
    day: CarouselDay,
    slides: List[str],
    ctx: _Ctx,
    feedback: List[str],
    cover_first: bool = False,
) -> str:
    listing = "\n".join(
        (
            f"{i}. [SAMPEL/COVER: buat adegan paling ikonik & dramatis dari topik ini, "
            f"wide shot sinematik seperti poster film] {s}"
            if (cover_first and i == 1)
            else f"{i}. {s}"
        )
        for i, s in enumerate(slides, 1)
    )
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
    # Kebijakan owner: Senin (slot pertama batch mingguan) tidak bertema HP.
    if num_days == 7 and 0 in chosen:
        alt = [i for i in remaining if i not in chosen and i != 0]
        if alt:
            chosen = [random.choice(alt) if i == 0 else i for i in chosen]
    for i in chosen:
        assignments[i] = "tips_hp"

    # TEKNO BARU: variasi 1-2 hari per minggu supaya akun tidak berputar di trik HP
    # dan tools gratis yang bisa basi. Evergreen, jadi aman ditaruh di hari mana pun.
    remaining = [i for i in remaining if i not in chosen]
    if remaining:
        tk = min(1 if num_days <= 5 else 2, len(remaining))
        pick = random.sample(remaining, k=tk)
        for _ in range(30):
            if tk < 2 or not _adjacent(pick):
                break
            pick = random.sample(remaining, k=tk)
        for i in pick:
            assignments[i] = "tekno_baru"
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

    modes = random.sample(HOOK_MODES, k=min(num_days, len(HOOK_MODES)))
    while len(modes) < num_days:
        modes.append(random.choice(HOOK_MODES))
    used_pemicu: set = set()

    specs: List[Dict[str, Any]] = []
    for i in range(num_days):
        pool = PEMICU_POOL[categories[i]]
        # rotasi lintas hari: buang pemicu yang tag situasinya baru saja terpakai
        recent_tags = set()
        for e in openers.load_history()[-6:]:
            recent_tags.update(e.get("tags") or [])
        if recent_tags:
            tagged = [p for p in pool if not (openers.tags_of(p) & recent_tags)]
            pool = tagged or pool
        fresh = [p for p in pool if p not in used_pemicu] or pool
        pemicu = random.choice(fresh)
        used_pemicu.add(pemicu)
        closing_types = random.sample(CLOSING_TYPES, k=2)
        allow_q = random.random() < CLOSING_QUESTION_CHANCE
        if allow_q:
            closing_types[1] = CLOSING_QUESTION_TYPE
        specs.append(
            {
                "index": i,
                "date": start_date + timedelta(days=i),
                "category": categories[i],
                "arc": arcs[i],
                "persona": personas[i],
                "closing_types": closing_types,
                "pemicu": pemicu,
                "hook_mode": modes[i],
                "allow_q_closing": allow_q,
            }
        )
    return specs


# ==========================================
# TAHAP 1: CAROUSEL + CAPTION (batch, dengan retry per hari)
# ==========================================
def _regen_one_day(
    brand_name: str,
    persona_prompt: str,
    spec: Dict[str, Any],
    ctx: "_Ctx",
    search_block: str,
) -> CarouselDay:
    """
    Generate ulang SATU hari setelah kandidat batch ditolak karena pelanggaran fatal.
    Topik lama sudah masuk ctx.banned_topics sehingga validator memaksa topik berbeda.
    """
    spec1 = dict(spec, index=0)
    last_errs: List[str] = []
    for attempt in range(1, 5):
        batch = _call_gemini(
            _carousel_system(brand_name, persona_prompt, [spec1], ctx),
            _carousel_user([spec1], {}, search_block, None),
            CarouselBatch,
            temperature=1.0,
        )
        if len(batch.hari) != 1:
            last_errs = ["jumlah item hari harus 1."]
            continue
        day = batch.hari[0]
        day.tanggal = spec["date"].isoformat()
        day.slide_texts = [_clean_prose(_strip_emoji(t)) for t in day.slide_texts]
        day.caption_isi = _clean_prose(_HASHTAG_LEAK_RE.sub("", day.caption_isi or ""))
        errs, _warns = _validate_carousel_day(day, spec1, ctx)
        if not _fatal_errors(errs):
            return day
        last_errs = errs
        ctx.banned_topics.append(day.topik)
    raise GenerationError(
        f"Carousel {spec['date']} tetap melanggar aturan fatal setelah percobaan ulang: {last_errs}"
    )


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
            day.slide_texts = [_clean_prose(_strip_emoji(t)) for t in day.slide_texts]
            day.caption_isi = _clean_prose(
                _HASHTAG_LEAK_RE.sub("", day.caption_isi or "")
            )
            errors, warnings = _validate_carousel_day(day, spec, ctx)
            last_attempt = attempt == MAX_ATTEMPTS
            # Simpan kandidat untuk best-effort HANYA bila struktur dasarnya aman:
            # kategori benar, jumlah slide 5-8, dan (info_terkini) sumber sah.
            if (
                day.kategori == spec["category"]
                and 5 <= len(day.slide_texts) <= 8
                and not any(
                    _surprise_hits(t) for t in day.slide_texts + [day.caption_isi]
                )
                and (
                    spec["category"] != "info_terkini"
                    or (
                        day.sumber_urls
                        and all(u in ctx.search_urls for u in day.sumber_urls)
                    )
                )
            ):
                last_candidate[orig_idx] = (day, bool(_fatal_errors(errors)))
            if not errors:
                results[orig_idx] = day
            if errors or (warnings and not last_attempt):
                feedback[orig_idx] = errors + warnings
                
                # PINTU DARURAT (Solusi Permanen): Jika sudah 2x gagal karena topik mirip,
                # cari topik BARU dari internet via Tavily, bukan dari bank statis.
                if attempt >= 2 and any("topik mirip" in e.lower() or "topik terlalu mirip" in e.lower() for e in errors):
                    if tavily_client:
                        try:
                            print("      🚑 Mencari topik darurat dari internet...")
                            # Cari berita teknologi terbaru
                            res = tavily_client.search(
                                query="penemuan teknologi terbaru atau cara kerja infrastruktur menarik minggu ini",
                                topic="news",
                                time_range="week",
                                max_results=5,
                                search_depth="basic"
                            )
                            items = res.get("results", [])
                            if items:
                                # Ambil judul sebagai topik paksa
                                forced_topic = items[0].get("title", "").strip()
                                if forced_topic:
                                    print(f"      🚑 Topik dipaksa dari internet: {forced_topic[:60]}...")
                                    ctx.specific_topic = forced_topic
                        except Exception as e_search:
                            print(f"      ⚠️ Gagal cari topik darurat: {e_search}")
                        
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
        elif i in last_candidate:
            day_c, fatal = last_candidate[i]
            if not fatal and 5 <= len(day_c.slide_texts) <= 8:
                print(
                    f"   ⚠️ {by_index[i]['date']} diterima best-effort: {feedback.get(i)}"
                )
                results[i] = day_c
                ctx.accept_day(day_c)
            elif specific_topic is None:
                # Pelanggaran FATAL (advertorial/dangkal): JANGAN ditayangkan.
                # Ban topiknya, lalu coba ulang hari ini sendirian dengan topik lain.
                print(
                    f"   🚫 {by_index[i]['date']} menolak kandidat best-effort "
                    f"(pelanggaran fatal): {_fatal_errors(feedback.get(i, [])) or feedback.get(i)}"
                )
                ctx.banned_topics.append(day_c.topik)
                if ctx.weekly_candidates:
                    m, r = _match_candidate(day_c.topik, ctx.weekly_candidates)
                    if m and r >= 0.45:
                        ctx.weekly_used.add(m)
                day2 = _regen_one_day(
                    brand_name, persona_prompt, by_index[i], ctx, search_block
                )
                results[i] = day2
                ctx.accept_day(day2)
            else:
                raise GenerationError(
                    f"Carousel {by_index[i]['date']} melanggar aturan fatal setelah "
                    f"{MAX_ATTEMPTS} percobaan: {feedback.get(i)}"
                )
        else:
            raise GenerationError(
                f"Carousel {by_index[i]['date']} gagal memenuhi aturan setelah {MAX_ATTEMPTS} percobaan: "
                f"{feedback.get(i)}"
            )
    # Jaring pengaman: tidak boleh ada dua hari dengan topik kembar di satu batch.
    #
    # PENTING (perbaikan bug "hilang 2 hari"):
    # - Regenerasi topik di sini HANYA boleh mengganti topik, bukan menjatuhkan batch.
    #   Kandidat yang sudah ada di `results` sudah lolos semua validator keras, jadi
    #   aman dipertahankan kalau regenerasi gagal.
    # - Semua panggilan embedding dibungkus try/except: saat rate-limit, fungsi ini
    #   tidak boleh crash dan tidak boleh memaksa _regen_one_day (yang strict=True).
    seen_topic: Dict[str, int] = {}
    for spec in specs:
        i = spec["index"]
        t = results[i].topik.strip()

        # Cek kemiripan string dulu (cepat, tanpa API).
        dup_of = next((k for k in seen_topic if _ratio(t, k) >= 0.75), None)

        # Cek kemiripan semantik hanya kalau cek string tidak menemukan duplikat.
        # Kalau embedding tidak tersedia (None / error), lewati saja -- jangan crash.
        if dup_of is None:
            try:
                v_t = dedup.embed(t)
                if v_t is not None:
                    for k in seen_topic:
                        v_k = dedup.embed(k)
                        if v_k is None:
                            continue
                        if dedup.cosine(v_t, v_k) >= dedup.DUP_COSINE:
                            dup_of = k
                            break
            except Exception as e:  # noqa: BLE001
                print(
                    f"   ⚠️ Cek kemiripan semantik dilewati untuk {spec['date']}: {str(e)[:100]}"
                )

        if dup_of is not None:
            print(
                f"   🔁 {spec['date']} mirip ({dup_of[:40]}); mencoba regenerate topik."
            )
            ctx.banned_topics.append(results[i].topik)
            try:
                results[i] = _regen_one_day(
                    brand_name, persona_prompt, spec, ctx, search_block
                )
                ctx.accept_day(results[i])
            except Exception as e:  # noqa: BLE001
                # Regenerasi gagal (mis. embedding rate-limit di akhir run).
                # JANGAN jatuhkan batch: pertahankan kandidat lama yang sudah valid,
                # catat untuk operator.
                print(
                    f"   ⚠️ {spec['date']} gagal regenerate topik ({str(e)[:120]}); "
                    f"mempertahankan kandidat lama."
                )
        else:
            seen_topic[t] = i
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
        safe = (
            MIN_TWEETS <= len(tweets) <= MAX_TWEETS_HARD
            and all(len(t) <= TWEET_HARD_MAX_CHARS for t in tweets)
            and not any(_surprise_hits(t) for t in tweets)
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
def _generate_scenes(
    day: CarouselDay, slides: List[str], ctx: _Ctx, cover_first: bool = False
) -> SceneResult:
    feedback: List[str] = []
    last_errors: List[str] = []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(
            f"   🎨 Tahap 3 (adegan gambar) {day.tanggal}, percobaan {attempt}/{MAX_ATTEMPTS}..."
        )
        res = _call_gemini(
            _scene_system(),
            _scene_user(day, slides, ctx, feedback, cover_first=cover_first),
            SceneResult,
            temperature=0.9,
        )
        errors, _ = _validate_scenes(res, slides, ctx, cover_first=cover_first)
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
# ==========================================
# TAHAP B: KANDIDAT TOPIK MINGGUAN
# ==========================================
def _shortlist_system(brand_name: str, persona_prompt: str) -> str:
    return f"""{_persona_rules(brand_name, persona_prompt)}

=== TUGAS: DAFTAR KANDIDAT TOPIK MINGGUAN ===
Anda menyusun KANDIDAT topik untuk satu minggu konten, bukan konten jadi.
Aturan:
- 8-10 kandidat, urut dari yang terkuat.
- Prioritaskan frasa yang sedang ramai (bila ada blok tren) selama masuk persona dan bisa dijelaskan faktual.
- Jangan mengulang atau memiripkan topik yang sudah pernah dibahas.
- Sebar kategori sesuai kebutuhan audiens minggu itu.
- Tiap kandidat spesifik: ada objek, pihak, atau angka nyata; bukan tema luas seperti "keamanan data".
- DILARANG memilih peluncuran produk/layanan satu perusahaan (siaran pers: peresmian, pengenalan
  layanan, kehadiran figur publik) sebagai inti topik, KECUALI prinsip teknologinya berlaku umum dan
  bisa dijelaskan tanpa menyebut brand lebih dari sekali. Nilai berita bukan nilai promosi.
- Untuk kategori tekno_baru pilih salah satu rasa: (A) temuan/riset yang baru dipublikasikan
  (wajib bisa dihedge sumbernya) atau (B) teknologi lama yang sampai sekarang masih relevan
  dan menarik dijelaskan cara kerjanya.
"""


def _shortlist_user(specs, ctx, search_block: str = "") -> str:
    cats = "\n".join(f"- {s['date'].isoformat()}: {s['category']}" for s in specs)
    hist = "\n".join(f"- {t}" for t in ctx.history_topics[:30]) or "- (belum ada)"
    return f"""Hari yang harus diisi minggu ini:
{cats}

{ctx.trends_block or "(tidak ada sinyal tren minggu ini)"}
{search_block or ""}
TOPIK YANG SUDAH PERNAH DIBAHAS (jangan diulang atau dimiripkan):
{hist}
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


# Subjek "tentang HP/aplikasi" untuk pembatasan mingguan (maks 2/minggu, Senin dilarang).
HP_SUBJECT_RE = re.compile(
    r"\b(hp|ponsel|smartphone|whatsapp|\bwa\b|android|iphone|aplikasi|layar kunci|"
    r"cache|memori internal|notifikasi|baterai hp|layar hp)\b",
    re.I,
)
NON_HP_ANCHORS = (
    "cara kerja lampu lalu lintas yang menyesuaikan panjang antrean kendaraan",
    "cara kerja mesin pemilah sampah otomatis di kota besar",
    "cara kerja palang pintu perlintasan kereta api mendeteksi kereta",
    "cara kerja mesin fotokopi kantor menggandakan dokumen",
    "cara kerja kompor induksi memanaskan panci tanpa api terbuka",
    "cara kerja mesin ATM menghitung dan mengeluarkan uang kertas",
    "cara kerja pembangkit listrik tenaga sampah kota",
    "cara kerja menara pendingin pembangkit listrik",
)

_META_SOURCE_RE = re.compile(
    r"(saya (membaca|baca|lihat) (ulasan|laporan|berita|artikel)|ulasan dari|menurut (laporan|media|portal))",
    re.I,
)
_DOMAIN_RE = re.compile(r"\b[\w-]+\.(com|id|co|net|org|io)\b", re.I)

# Error yang TIDAK BOLEH lolos lewat jalur best-effort (konten rusak lebih baik
# gagal terang daripada tayang sebagai promosi/dangkal).
FATAL_MARKERS = (
    "sumber/medianya",
    "fakta_inti konkret",
    "terpusat pada satu nama",
    "terpusat pada satu brand",
    "bahasa brosur",
    "sudah ditolak sebelumnya",
    # suara persona & evergreen: konten tanpa suara bapak-bapak bukan konten brand ini
    "orang pertama",
    "sudut pandang pertama",
    "penanda waktu sesaat",
    "rumus pembuka",
    "pembuka terlalu mirip",
    "jumlah slide_texts",
    "jumlah slide harus",
    "penanda peluncuran",
    "hedge sumber",
    "kosakata obrolan",
    "dibuka seperti berita",
    "EVERGREEN",
    "terlalu mirip dengan topik yang sudah ada",
    "mirip makna dengan yang sudah ada",
    "POV Indonesia",
    "manfaat lokal tanpa dasar",
)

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

# Tell tambahan untuk gaya PENJELAS (v13, engine tech saja; Urban pakai llm_urban.py).
# Risiko gaya info-first = klise penceramah AI dan nada marketing.
AI_TELLS_TECH_HARD = (
    r"pernahkah (?:anda|kamu|kalian|kita) (?:membayangkan|kepikiran|berpikir|terpikir)",
    r"mari kita (?:simak|bahas|lihat|telusuri|cari tahu)",
    r"tanpa (?:basa-basi|berlama-lama)",
    r"simak (?:baik-baik|penjelasan|ulasan|pembahasan)",
)
AI_TELLS_TECH_SOFT = (
    r"wajib (?:kamu |anda |kita )?tahu",
    r"(?:nggak|tidak|jarang) (?:banyak )?yang tahu",
    r"bikin penasaran",
    r"langsung saja",
)
_AI_TELLS_TECH_HARD_RE = re.compile("|".join(AI_TELLS_TECH_HARD), re.I)
_AI_TELLS_TECH_SOFT_RE = re.compile("|".join(AI_TELLS_TECH_SOFT), re.I)

_LUAR_RE = re.compile(
    r"(Australia|Amerika|United States|\bAS\b|Jepang|Jerman|China|Tiongkok|Korea|Inggris|"
    r"Eropa|Singapura|Belanda|Skandinavia|Denmark|Norwegia|Kanada|India|Vietnam|Thailand)",
    re.I,
)
_LOKAL_RE = re.compile(
    r"(Indonesia|\bPLN\b|Jakarta|Jawa|Sumatera|Sulawesi|Kalimantan|Bali|Surabaya|Bandung|"
    r"Medan|Makassar|negara kita|di kita|nusantara|pemerintah kita)",
    re.I,
)
_MANFAAT_LOKAL_RE = re.compile(
    r"(rumah kita|colokan (di )?rumah|listrik kita|di kota kita|jalan kita|warga kita)",
    re.I,
)

_PROMO_RE = re.compile(
    r"(miss\s|puteri\s|duta\s|brand\s+ambassador|figur\s+publik|harga|promo|diskon|"
    r"meresmikan|memperkenalkan\s+layanan|grand\s+opening|peresmian)",
    re.I,
)


def _fatal_errors(errors: List[str]) -> List[str]:
    return [e for e in errors if any(m in e for m in FATAL_MARKERS)]


def _brand_suspects(topik: str) -> List[str]:
    """
    Nama diri/brand yang mungkin jadi pusat topik: rangkaian token berhuruf kapital
    yang bukan kata pertama kalimat dan bukan kata umum.
    """
    toks = (topik or "").split()
    out: List[str] = []
    i = 0
    while i < len(toks):
        if (
            i > 0
            and len(toks[i]) > 2
            and toks[i][:1].isupper()
            and toks[i].lower() not in _TOPIC_STOP
        ):
            j = i
            while (
                j + 1 < len(toks)
                and len(toks[j + 1]) > 2
                and toks[j + 1][:1].isupper()
                and toks[j + 1].lower() not in _TOPIC_STOP
            ):
                j += 1
            out.append(" ".join(toks[i : j + 1]))
            i = j + 1
        else:
            i += 1
    return out


def _validate_shortlist(sl: WeeklyShortlist, specs, ctx) -> List[str]:
    errors: List[str] = []
    if len(sl.kandidat) < len(specs) + 1:
        errors.append(
            f"jumlah kandidat {len(sl.kandidat)} kurang dari {len(specs) + 1}."
        )
    seen: List[str] = []
    for k in sl.kandidat:
        t = k.topik.strip()
        wc = len(t.split())
        if not (3 <= wc <= 12):
            errors.append(f"kandidat '{t[:40]}' {wc} kata (harus 3-12).")
        if any(_ratio(t, h) >= 0.6 for h in ctx.history_topics[:60]):
            errors.append(f"kandidat '{t[:40]}' mirip topik yang sudah pernah dibahas.")
        if any(_ratio(t, s2) >= 0.6 for s2 in seen):
            errors.append(
                f"kandidat '{t[:40]}' mirip kandidat lain di daftar yang sama."
            )
        if not _has_concrete_marker(t):
            errors.append(
                f"kandidat '{t[:40]}' terlalu umum; wajib memuat angka, nama, atau tempat spesifik."
            )
        mp = (k.manfaat_persona or "").strip()
        if len(mp.split()) < 6:
            errors.append(
                f"kandidat '{t[:40]}' tidak menjelaskan manfaat ilmu bagi pembaca persona "
                "(manfaat_persona terlalu pendek/kosong)."
            )
        seen.append(t)
    return errors


def _generate_weekly_shortlist(
    brand_name, persona_prompt, specs, ctx, search_block: str = ""
) -> List[str]:
    feedback: List[str] = []
    last: List[str] = []
    for attempt in (1, 2):
        user = _shortlist_user(specs, ctx, search_block)
        if feedback:
            user += "\n\nPERBAIKAN WAJIB:\n" + "\n".join(f"- {e}" for e in feedback)
        res = _call_gemini(
            _shortlist_system(brand_name, persona_prompt),
            user,
            WeeklyShortlist,
            temperature=0.8,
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

    # Sinyal tren mingguan (src/trends.py). Gagal/tidak tersedia -> blok kosong,
    # sehingga pemilihan topik berjalan PERSIS seperti sebelum fitur ini.
    if not ctx.trends_block:
        try:
            ctx.trends_block = trends.build_trends_block("tech_bapak")
            if ctx.trends_block:
                print("   📈 Sinyal tren mingguan dimuat ke prompt pemilihan topik.")
        except Exception as e:  # noqa: BLE001
            print(f"   ⚠️ Deteksi tren dilewati ({e}).")

    # Tahap B: kandidat topik mingguan. Dilewati untuk regenerate 1 hari
    # (specific_topic) atau batch kecil, sehingga perilaku lama tetap utuh di sana.
    if not specific_topic and len(specs) >= 3 and not ctx.weekly_candidates:
        try:
            ctx.weekly_candidates = _generate_weekly_shortlist(
                brand_name, persona_prompt, specs, ctx, search_block
            )
            if ctx.weekly_candidates:
                print(
                    f"   🗂️ {len(ctx.weekly_candidates)} kandidat topik mingguan siap."
                )
        except Exception as e:  # noqa: BLE001
            print(f"   ⚠️ Shortlist mingguan dilewati ({e}).")

    # Tahap C: frasa pencarian nyata (Google Suggest) untuk grounding kata_kunci_seo.
    # Sumber = kandidat mingguan (batch >=3 hari) atau specific_topic (regenerate).
    if not ctx.keyword_hints_block:
        try:
            seed = ctx.weekly_candidates or ([specific_topic] if specific_topic else [])
            if seed:
                hints = seo.build_keyword_hints(seed[:6])
                ctx.keyword_hints_block = seo.build_hints_block(hints)
                if ctx.keyword_hints_block:
                    print(
                        f"   🔑 Frasa pencarian nyata termuat untuk {len(hints)} topik."
                    )
        except Exception as e:  # noqa: BLE001
            print(f"   ⚠️ Grounding kata kunci dilewati ({e}).")

    ctx.specific_topic = specific_topic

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
        # === SATU-SATUNYA titik penyisipan cover ===
        # slide_texts dari Gemini tetap naratif (hook di index 0) supaya seluruh
        # validator/_slide_role/hook-history tidak perlu berubah. Di sini judul_cover
        # disisipkan sebagai elemen pertama sehingga jumlah slide & prompt jadi n+1
        # dan image_gen merender slide 1 sebagai cover (lihat is_cover di image_gen).
        cover = (day.judul_cover or "").strip().upper()
        cover_first = bool(cover)
        if cover_first:
            slides = [cover] + slides
        scenes = _generate_scenes(day, slides, ctx, cover_first=cover_first)

        prompts = [_compose_image_prompt(s) for s in scenes.slides]
        photo_queries = [(s.photo_query or "").strip() for s in scenes.slides]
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
                "photo_queries": photo_queries,
                "thread_script": "\n\n".join(
                    f"[TWEET {i}] {t}" for i, t in enumerate(tweets, 1)
                ),
                # gambar pembuka thread (disimpan ke kolom thread_image_prompt)
                # Bila ada cover, scene[0] adalah scene sampul; pembuka thread tetap
                # memakai scene narasi pertama (index 1) seperti perilaku sebelumnya.
                "thread_image_prompt": (
                    _compose_thread_image_prompt(scenes.slides[1 if cover_first else 0])
                    if len(scenes.slides) > (1 if cover_first else 0)
                    else None
                ),
                # penanda struktur slide: 1 = lama (tanpa cover), 2 = cover di index 0
                "slide_schema_version": 2 if cover_first else 1,
                # metadata tambahan (tidak wajib disimpan; dipakai Telegraph/log)
                "kategori": cat,
                "arc_name": spec["arc"]["name"],
                "sumber_urls": list(day.sumber_urls),
                # tahap C: ikutkan kata kunci supaya grounding bisa diaudit & dipakai
                # ulang oleh tahap D (Telegraph) tanpa memanggil Gemini lagi.
                "kata_kunci_seo": [k.strip() for k in day.kata_kunci_seo],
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
    previous_hooks: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Membuat rencana konten `num_days` hari mulai `start_date`.
    Tiap item berisi: tanggal, topik, caption, slide_texts, image_prompts, thread_script,
    plus metadata (kategori, arc_name, sumber_urls, thread_tweets, image_scenes).
    Raise GenerationError kalau ada hari yang gagal memenuhi aturan keras.
    """
    specs = _build_day_specs(start_date, num_days, enable_persona_rotation)
    ctx = _Ctx(
        previous_topics,
        previous_closings,
        previous_visual_objects,
        previous_hooks=previous_hooks,
    )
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
    previous_hooks: Optional[List[str]] = None,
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
        previous_hooks=previous_hooks,
    )
    return _run_pipeline(brand_name, persona_prompt, specs, ctx, specific_topic)[0]
