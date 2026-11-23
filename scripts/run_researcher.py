# scripts/run_researcher.py
"""
Researcher: Tavily (discovery + fakta) -> Gemini (seleksi + ringkasan) -> Supabase.

Jalankan biasa:      python scripts/run_researcher.py
Uji tanpa tulis DB:  python scripts/run_researcher.py --dry-run

Alur per brand:
  1. Kumpulkan POOL besar (~25) kandidat dari beberapa query Tavily.
     Setiap kandidat lolos filter Python (judul + isi + skor) dan dedup.
  2. Gemini memilih & menormalkan judul dari pool (melihat judul + domain + snippet),
     sekaligus memberi "entitas" kanonik untuk dedup lintas query.
  3. Untuk tiap topik terpilih: cari fakta mendalam (Tavily advanced), saring isi
     sampah, ringkas via Gemini.
  4. Simpan ke content_ideas (status pending).
Jika topik < 7: putaran 'longgar' -> bank cadangan -> notifikasi Telegram.
"""

import sys
import os
import random
import time
import json
import re
import unicodedata
from datetime import date, timedelta
from urllib.parse import urlparse

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import db, tg_bot
from tavily import TavilyClient
from linkup import LinkupClient
from google import genai
from google.genai import types

# ==========================================
# KONFIGURASI
# ==========================================
GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_MIN_INTERVAL_SEC = 7.0

NUM_DAYS = 7  # jumlah topik per brand (Senin-Minggu)
POOL_TARGET = 25  # ukuran pool kandidat sebelum seleksi Gemini
SEARCH_MAX_RESULTS = 10  # hasil per query discovery
MIN_SCORE = float(os.environ.get("RESEARCH_MIN_SCORE", "0.35"))  # skor Tavily minimum
DUP_THRESHOLD = 0.6  # ambang kemiripan token (Jaccard)
DRY_RUN = "--dry-run" in sys.argv
RESERVE = 2  # topik cadangan jika pendalaman fakta suatu topik gagal
RELAX_FACTOR = 0.6  # pelonggaran ambang skor pada putaran 'longgar'
USE_EMERGENCY_BANK = (
    os.environ.get("USE_EMERGENCY_BANK", "1") == "1"
)  # jaring pengaman terakhir

api_key = os.environ.get("GEMINI_API_KEY")
api_key_2 = os.environ.get("GEMINI_API_KEY_2")
api_key_3 = os.environ.get("GEMINI_API_KEY_3")
api_key_4 = os.environ.get("GEMINI_API_KEY_4")

_api_keys = [k for k in (api_key, api_key_2, api_key_3, api_key_4) if k]

_current_key_idx = 0
_last_call_ts = 0.0

# Inisialisasi Linkup (Prioritas 1)
_linkup_key = os.environ.get("LINKUP_API_KEY")
linkup_client = LinkupClient(api_key=_linkup_key) if _linkup_key else None


def _get_client():
    if not _api_keys:
        return None
    return genai.Client(api_key=_api_keys[_current_key_idx])


def _throttle():
    global _last_call_ts
    wait = GEMINI_MIN_INTERVAL_SEC - (time.time() - _last_call_ts)
    if wait > 0:
        time.sleep(wait)
    _last_call_ts = time.time()


# ==========================================
# DOMAIN & QUERY
# ==========================================
# YouTube sengaja DIKELUARKAN: sumber utama transkrip kuliah/sampah.
TECH_DOMAINS = [
    "id.wikipedia.org",
    "en.wikipedia.org",
    "warstek.com",
    "howstuffworks.com",
    "britannica.com",
    "kompas.com",
]

URBAN_DOMAINS = [
    "id.wikipedia.org",
    "en.wikipedia.org",
    "unsolvedindonesia.com",
    "murderpedia.org",
    "detik.com",
    # "reddit.com",  # aktifkan lagi hanya jika siap menyaring thread
]

# Query dibuat spesifik per kategori agar tidak menarik listicle/artikel bisnis.
TECH_QUERIES = [
    "cara kerja mesin industri dan teknologi",
    "sejarah penemuan alat transportasi",
    "proses pembuatan chip semikonduktor",
    "prinsip kerja jaringan internet dan satelit",
    "penjelasan teknologi AI dan robotika",
    "cara kerja pembangkit listrik modern",
]

URBAN_QUERIES = [
    "kasus hilang misterius belum terpecahkan",
    "legenda urban asal usul nyata",
    "tempat angker sejarah kejadian",
]

# Domain tambahan, hanya dipakai di putaran 'longgar' (verifikasi hasilnya di dry-run).
TECH_EXTRA_DOMAINS = [
    "livescience.com",
    "scientificamerican.com",
    "explainthatstuff.com",
]
URBAN_EXTRA_DOMAINS = [
    "history.com",
    "britannica.com",
    "bbc.com",
]

# Bank cadangan KECIL: hanya judul sebagai kata kunci. Fakta tetap diambil dari
# Tavily, dan topik tanpa fakta layak dibuang. Cek kecocokan dengan persona brand.
TECH_EMERGENCY_BANK = [
    "Cara Kerja Turbocharger",
    "Cara Kerja Mesin Diesel",
    "Cara Kerja Transformator Listrik",
    "Cara Kerja GPS",
    "Cara Kerja Radar",
    "Cara Kerja Mesin Jet Pesawat",
    "Cara Kerja Baterai Lithium-ion",
    "Cara Kerja Layar Sentuh Kapasitif",
    "Cara Kerja Mesin Cuci",
    "Cara Kerja Kulkas",
    "Cara Kerja Pemindai MRI",
    "Cara Kerja Serat Optik",
    "Cara Kerja Panel Surya",
    "Cara Kerja Rem ABS pada Kendaraan",
    "Cara Kerja Kamera Digital",
]
URBAN_EMERGENCY_BANK = [
    "Misteri Hilangnya Pesawat Malaysia Airlines MH370",
    "Misteri Kapal Mary Celeste",
    "Insiden Dyatlov Pass",
    "Misteri Zodiac Killer",
    "Misteri Hilangnya Koloni Roanoke",
    "Misteri Pria Somerton dan Kode Tamam Shud",
    "Misteri Hilangnya Penjaga Mercusuar Pulau Flannan",
    "Misteri Pembajak D. B. Cooper",
    "Misteri Kapal Hantu Ourang Medan",
    "Misteri Pembunuhan Black Dahlia",
    "Misteri Pembunuhan Keluarga Hinterkaifeck",
    "Misteri Hilangnya Amelia Earhart",
    "Misteri Jack the Ripper",
]


# ==========================================
# GEMINI HELPER
# ==========================================
def _strip_fences(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _call_gemini_json(prompt: str):
    """Panggil Gemini dengan rotasi key Round-Robin (merata)."""
    global _current_key_idx

    # Coba setiap key satu per satu (maksimal sesuai jumlah key yang ada)
    for attempt in range(len(_api_keys)):
        # Ambil key saat ini, lalu langsung siapkan key berikutnya untuk panggilan selanjutnya
        current_idx = _current_key_idx
        _current_key_idx = (_current_key_idx + 1) % len(_api_keys)

        client = genai.Client(api_key=_api_keys[current_idx])

        try:
            _throttle()
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json"
                ),
            )
            return json.loads(_strip_fences(response.text))
        except Exception as e:
            print(f"      ⚠️ Gemini (Key {current_idx+1}) gagal: {str(e)[:100]}")
            # Jika bukan 429, mungkin error jaringan/server. Tetap coba key berikutnya.
            time.sleep(2)

    return None


# ==========================================
# FILTER JUDUL (PYTHON MURNI)
# ==========================================
# Listicle di AWAL judul mentah ("15 Misteri...", "Top 10 ..."). Wajib dicek pada
# judul MENTAH, sebelum _clean_title membuang angka di awal.
_LISTICLE_START = re.compile(r"^\s*(top\s*)?\d+\s+\S+", re.IGNORECASE)
# Listicle di tengah judul ("Inilah 10 Misteri ...").
_LISTICLE_MID = re.compile(
    r"\b\d{1,3}\s+(fakta|misteri|cara|alasan|hal|kasus|film|tempat|legenda|"
    r"teknologi|penemuan|tips|rekomendasi|kisah|cerita|rahasia)\b",
    re.IGNORECASE,
)

_BAD_START = (
    "apa itu",
    "apa saja",
    "apa yang",
    "mengapa",
    "kenapa",
    "r/",
    "mengenal",
    "panduan",
    "tips",
    "daftar",
    "kumpulan",
    "berita",
    "tren",
    "peran",
    "pengaruh",
    "faktor",
    "psikologi",
    "pengertian",
    "definisi",
    "kategori:",
    "templat:",
    "berkas:",
    "pengguna:",
    "wikipedia:",
    "portal:",
    "bantuan:",
    "category:",
    "template:",
    "file:",
    "user:",
    "help:",
    # Tambahan baru untuk menolak listicle sampah
    "ini 5",
    "ini 7",
    "ini 10",
    "berawal dari",
    "kisah nyata di balik",
    "fakta unik tentang",
    "ilmuwan dan penemuannya",
    "teknologi zaman dulu",
)

_BAD_WORDS = re.compile(
    r"\b(?:"
    # webinar / akademis / kelas
    r"webinar|seminar|workshop|pelatihan|orientasi|pertemuan|angkatan|pameran|expo|"
    r"kuliah|mahasiswa|fakultas|silabus|skripsi|jurnal|modul|nim|"
    # promosi / produk / toko
    r"promo|diskon|harga|beli|jual|rilis|meluncurkan|spesifikasi|review|"
    r"rekomendasi|terbaik|trailer|sinopsis|toko|klinik|apotek|wonosobo|"
    # bisnis / politik / personal
    r"saham|pendanaan|investasi|valuasi|ipo|startup|laba|anggaran|apbn|"
    r"presiden|menteri|gubernur|ceo|pemilu|pilkada|partai"
    r")\b|\bfilm horor\b|\bvs\b",
    re.IGNORECASE,
)

_QUESTION_BEKERJA = re.compile(
    r"^(?:bagaimana|gimana)\s+(.+?)\s+(?:bekerja|berfungsi)\??$", re.IGNORECASE
)
_QUESTION_CARA_KERJA = re.compile(
    r"^(?:bagaimana|gimana)\s+cara\s+kerja\s+(.+)$", re.IGNORECASE
)


def _clean_title(title: str) -> str:
    """Bersihkan penomoran, hashtag, nama situs/channel, dan sufiks thread."""
    title = re.sub(r"^\d+\s*[._:)]\s*", "", title).strip()  # "01. Judul"
    title = re.sub(r"#\w+", "", title).strip()
    title = re.sub(r"\s*:\s*r/\w+.*$", "", title).strip()  # sufiks Reddit
    title = re.sub(r"\|.*$", "", title).strip()
    title = re.sub(r"\s[-–—]\s.*$", "", title).strip()  # " - Wikipedia ..."
    title = re.sub(
        r"\.\s*(Kids Academy|Nat Geo|detik\.com|Kompas\.com|YouTube|Brilio).*$",
        "",
        title,
        flags=re.IGNORECASE,
    ).strip()
    title = re.sub(r"\s+", " ", title).strip()
    return title.rstrip("?").strip()


def _normalize_question(title: str) -> str:
    """'Bagaimana X bekerja?' / 'Bagaimana cara kerja X' -> 'Cara Kerja X' (bukan dibuang)."""
    m = _QUESTION_CARA_KERJA.match(title)
    if m:
        return f"Cara Kerja {m.group(1).strip()}"
    m = _QUESTION_BEKERJA.match(title)
    if m:
        return f"Cara Kerja {m.group(1).strip()}"
    return title


def _reject_reason(raw_title: str, title: str):
    """Kembalikan alasan penolakan (str) atau None jika judul layak."""
    t = title.lower()

    if _LISTICLE_START.match(raw_title) or _LISTICLE_MID.search(raw_title):
        return "listicle"
    if len(t) < 3:  # judul entitas Wikipedia bisa pendek (Radar, GPS)
        return "terlalu pendek"
    if t.endswith("..."):
        return "terpotong"
    if t.startswith(_BAD_START):
        return "awalan terlarang"
    m = _BAD_WORDS.search(t)
    if m:
        return f"kata terlarang '{m.group(0)}'"
    return None


# ==========================================
# FILTER ISI (TRANSKRIP KULIAH, DLL)
# ==========================================
_JUNK_MARKERS = (
    "fakultas",
    "mata kuliah",
    "dosen pengampu",
    "assalamualaikum",
    "halo teman",
    "subscribe",
    "[musik]",
    "[music]",
    "sks ",
    "pertemuan ke",
)
_JUNK_STRONG = ("mata kuliah", "dosen pengampu", "assalamualaikum")
_NIM = re.compile(r"\bnim\b", re.IGNORECASE)


def _is_junk_content(text: str) -> bool:
    t = (text or "").lower()
    if len(t) < 200:
        return True
    if any(m in t for m in _JUNK_STRONG):
        return True
    hits = sum(m in t for m in _JUNK_MARKERS) + (1 if _NIM.search(t) else 0)
    return hits >= 2


# ==========================================
# DEDUPLIKASI & TERJEMAHAN
# ==========================================
_GENERIC = {
    "cara",
    "kerja",
    "kerjanya",
    "bagaimana",
    "apa",
    "itu",
    "yang",
    "dan",
    "di",
    "ke",
    "dari",
    "untuk",
    "dengan",
    "pada",
    "sistem",
    "prinsip",
    "penjelasan",
    "lengkap",
    "sederhana",
    "mudah",
    "fungsi",
    "video",
    "animasi",
    "kasus",
    "misteri",
    "kisah",
    "cerita",
    "nyata",
    "belum",
    "terpecahkan",
    "terungkap",
}


def _is_indonesian(text: str) -> bool:
    """Deteksi kasar apakah teks berbahasa Indonesia."""
    id_words = {"dan", "yang", "untuk", "dengan", "dari", "ini", "itu", "cara"}
    t = text.lower()
    return any(f" {w} " in f" {t} " for w in id_words)


def _translate_to_id(text: str) -> str:
    """Terjemahkan judul ke Indonesia via Gemini."""
    client = _get_client()
    if not client:
        return text
    try:
        _throttle()
        res = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=f"Terjemahkan judul ini ke bahasa Indonesia yang natural, tanpa tanda kutip: {text}",
        )
        return res.text.strip().replace('"', "")
    except Exception:
        return text


def _tokens(title: str) -> set:
    t = unicodedata.normalize("NFKD", title or "").lower()
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    return {w for w in t.split() if w not in _GENERIC and (len(w) > 1 or w.isdigit())}


def _is_duplicate(
    title: str, url: str, existing: list, thr: float = DUP_THRESHOLD
) -> bool:
    """Cek duplikat berdasarkan URL dan kemiripan judul."""
    # 1. Cek URL
    if url:
        norm_url = _norm_url(url)
        for old in existing:
            if (
                isinstance(old, dict)
                and old.get("url")
                and _norm_url(old["url"]) == norm_url
            ):
                return True

    # 2. Cek kemiripan judul
    a = _tokens(title)
    if not a:
        return False
    for old in existing:
        old_title = old["topik"] if isinstance(old, dict) else old
        b = _tokens(old_title)
        if not b:
            continue
        inter = len(a & b)
        if not inter:
            continue
        if inter >= 3:
            return True
        jaccard = inter / len(a | b)
        containment = inter / min(len(a), len(b))
        if jaccard >= thr or (min(len(a), len(b)) >= 2 and containment >= 0.8):
            return True
    return False


def _norm_url(url: str) -> str:
    try:
        p = urlparse(url or "")
        return f"{p.netloc.lower()}{p.path.rstrip('/')}"
    except Exception:
        return url or ""


# ==========================================
# TAVILY
# ==========================================
def _get_tavily():
    key = os.environ.get("TAVILY_API_KEY")
    return TavilyClient(api_key=key) if key else None


def _search_linkup(
    query: str, domains: list, max_results: int, depth: str = "standard"
):
    """Membungkus Linkup agar format responsnya sama dengan Tavily."""
    if not linkup_client:
        raise ValueError("LINKUP_API_KEY tidak diset.")

    # Petakan parameter depth Tavily ('basic'/'advanced') ke Linkup ('standard'/'deep')
    linkup_depth = "deep" if depth in ("advanced", "deep") else "standard"

    kwargs = {
        "query": query,
        "depth": linkup_depth,
        "output_type": "searchResults",
    }

    response = linkup_client.search(**kwargs)

    # Konversi format Linkup ke format Tavily
    results = []
    for r in response.results:
        # Terjemahkan judul ke Indonesia (kasar saja, biar Gemini yang rapikan nanti)
        title_id = _translate_to_id(r.name) if not _is_indonesian(r.name) else r.name

        results.append(
            {
                "title": title_id,
                "url": r.url,
                "content": r.content,
                "score": 1.0,
            }
        )
    return {"results": results[:max_results]}


def _tavily_search(client, **kwargs):
    """Wrapper: jika versi SDK belum mendukung chunks_per_source, ulangi tanpa itu."""
    try:
        return client.search(**kwargs)
    except TypeError:
        kwargs.pop("chunks_per_source", None)
        return client.search(**kwargs)


def _collect_pool(
    tavily_client,
    queries: list,
    domains: list,
    blocked_titles: list,
    past_entities: list,
    seen_urls: set,
    min_score: float,
    depth: str,
    max_results: int,
    pool_target: int,
) -> list:
    """Kumpulkan pool kandidat yang lolos filter judul/isi/skor + dedup.

    seen_urls dibagi antar putaran: URL yang sudah masuk pool (dan diseleksi Gemini)
    tidak dievaluasi ulang. URL yang ditolak karena skor boleh dicoba lagi di
    putaran yang lebih longgar.
    """
    pool = []
    rejected = {}

    qs = queries[:]
    random.shuffle(qs)

    for q in qs:
        if len(pool) >= pool_target:
            break
        print(f"   📡 Query: '{q}' ({depth})")
        try:
            # PRIORITAS 1: LINKUP
            if linkup_client:
                try:
                    res = _search_linkup(q, domains, max_results, depth=depth)
                except Exception as e_linkup:
                    print(
                        f"      ⚠️ Linkup gagal, beralih ke Tavily: {str(e_linkup)[:80]}"
                    )
                    res = _tavily_search(
                        tavily_client,
                        query=q,
                        include_domains=domains,
                        max_results=max_results,
                        search_depth=depth,
                        topic="general",
                    )
            else:
                # FALLBACK: TAVILY (jika Linkup tidak diset)
                res = _tavily_search(
                    tavily_client,
                    query=q,
                    include_domains=domains,
                    max_results=max_results,
                    search_depth=depth,
                    topic="general",
                )
        except Exception as e:
            print(f"      ⚠️ Gagal query '{q}': {e}")
            continue

        for r in res.get("results", []):
            if len(pool) >= pool_target:
                break

            raw_title = (r.get("title") or "").strip()
            url = r.get("url", "")
            content = r.get("content", "") or ""
            score = r.get("score") or 0.0

            if _norm_url(url) in seen_urls:
                continue

            title = _normalize_question(_clean_title(raw_title))

            reason = _reject_reason(raw_title, title)
            if not reason and score < min_score:
                reason = f"skor rendah ({score:.2f})"
            if not reason and _is_junk_content(content):
                reason = "isi sampah/transkrip"
            if not reason and _is_duplicate(title, url, blocked_titles):
                reason = "mirip riwayat/terpilih"
            if not reason and _is_duplicate(title, url, pool):
                reason = "mirip kandidat lain"
            if not reason and _is_duplicate(title, url, past_entities):
                reason = "mirip entitas riwayat"

            if reason:
                rejected[reason] = rejected.get(reason, 0) + 1
                print(f"      🚫 {title[:45]!r} -> {reason}")
                continue

            seen_urls.add(_norm_url(url))
            pool.append(
                {
                    "topik": title,
                    "fakta_awal": content,
                    "sumber_awal": url,
                    "score": score,
                    "domain": urlparse(url).netloc.replace("www.", ""),
                }
            )
            print(f"      ✅ Pool [{len(pool)}]: {title[:55]}")

    if rejected:
        print(f"   📊 Ringkasan penolakan: {rejected}")
    return pool


# ==========================================
# SELEKSI TOPIK (GEMINI)
# ==========================================
def _clean_generated_title(title: str) -> str:
    title = re.sub(r"[\"“”]", "", title or "")
    title = re.sub(r"\s+", " ", title).strip().rstrip("?").strip()
    if not (8 <= len(title) <= 100):
        return ""
    if _reject_reason(title, title):
        return ""
    return title


def _select_topics(
    brand_name,
    persona,
    engine_name,
    pool,
    blocked_titles,
    blocked_entities,
    max_items,
    past_topics,
) -> list:
    """
    Pilih topik terbaik dari pool. Return list dict:
      {"cand": kandidat, "judul": judul final, "entitas": kunci kanonik}
    blocked_* = riwayat DB + topik yang sudah terpilih di putaran sebelumnya.
    TIDAK ada fallback 'pakai semua'. Bila Gemini gagal total, dipakai seleksi
    berbasis skor (tetap melewati filter Python & dedup).
    """
    if max_items <= 0 or not pool:
        return []

    if engine_name == "urban_stories":
        kriteria = (
            "KASUS/LEGENDA NYATA yang spesifik (ada nama tempat, kejadian, atau tahun) "
            "dan enak diceritakan sebagai cerita misteri."
        )
        gaya_judul = "judul cerita misteri yang menarik, menyebut kasus/tempat-nya"
    else:
        # UBAH BAGIAN INI
        kriteria = (
            "TOPIK TEKNOLOGI YANG MENARIK. Boleh berupa 'Cara Kerja [X]', "
            "PERBANDINGAN (misal: Teknologi A vs B), SEJARAH/PENEMUAN (misal: Asal-usul Chip), "
            "DEFINISI MENARIK (misal: Apa itu Dark Web), atau KEUNIKAN TEKNOLOGI. "
            "Yang penting bukan berita bisnis, bukan promosi, dan edukatif."
        )
        gaya_judul = "judul edukasi yang menarik (boleh 'Cara Kerja', 'Mengenal', 'Perbedaan', dll); maks 80 karakter; natural"

    lines = []
    for i, c in enumerate(pool):
        snip = re.sub(r"\s+", " ", c["fakta_awal"])[:160]
        lines.append(f"{i + 1}. [{c['domain']}] {c['topik']} :: {snip}")
    daftar = "\n".join(lines)

    max_pick = max_items + 3  # cadangan untuk dedup entitas
    past_topics_text = "\n".join(f"- {t}" for t in past_topics[-30:])

    prompt = f"""Kamu editor konten akun "{brand_name}".
Persona: {persona}

Daftar topik yang SUDAH PERNAH DIBUAT (JANGAN PILIH TOPIK YANG MIRIP DENGAN DAFTAR INI):
{past_topics_text}

Kandidat (format: nomor. [domain] judul :: cuplikan isi):
{daftar}

TUGAS: pilih sampai {max_pick} kandidat TERBAIK (urut dari terbaik) yang membahas {kriteria}

TOLAK:
- Topik yang mirip dengan daftar yang sudah pernah dibuat di atas.
- Listicle/kumpulan, definisi umum ("apa itu"), panduan, tips.
- Bisnis/keuangan/politik/tokoh/CEO/selebriti/karier.
- Opini atau bahasan akademis, materi kuliah/webinar/transkrip, review/promosi produk.
- Daftar film/serial, topik yang cuplikannya tidak jelas isinya.
- Dua kandidat yang membahas objek/kasus yang SAMA: pilih satu saja.

Untuk tiap kandidat terpilih, isi:
- "no": nomor kandidat
- "entitas": nama objek/kasus inti, 1-4 kata huruf kecil, tanpa kata "cara kerja"/"kasus" (contoh: "mesin 4 tak", "mh370")
- "judul": {gaya_judul}; Bahasa Indonesia; maks 80 karakter; tanpa tanda kutip, tanpa angka di awal, tanpa kata tanya; HANYA berdasarkan cuplikan, jangan menambah fakta.

Kembalikan HANYA JSON array. Contoh:
[{{"no": 3, "entitas": "mesin 4 tak", "judul": "Cara Kerja Mesin 4 Tak"}}]"""

    parsed = _call_gemini_json(prompt)

    chosen, used_idx = [], set()
    chosen_entities, chosen_titles = [], []

    def _try_add(cand, judul, entitas, tag=""):
        if _is_duplicate(
            entitas, "", chosen_entities + blocked_entities + blocked_titles
        ) or _is_duplicate(judul, "", chosen_titles + blocked_titles):
            print(f"      ♻️ Duplikat dilewati{tag}: {judul[:50]}")
            return False
        chosen.append({"cand": cand, "judul": judul, "entitas": entitas})
        chosen_entities.append(entitas)
        chosen_titles.append(judul)
        return True

    if isinstance(parsed, list):
        for item in parsed:
            if len(chosen) >= max_items:
                break
            if isinstance(item, int):
                no, entitas, judul = item, "", ""
            elif isinstance(item, dict):
                no = item.get("no")
                entitas = str(item.get("entitas") or "").strip()
                judul = str(item.get("judul") or "").strip()
            else:
                continue
            if not isinstance(no, int) or not (1 <= no <= len(pool)) or no in used_idx:
                continue
            used_idx.add(no)
            cand = pool[no - 1]
            judul = _clean_generated_title(judul) or cand["topik"]
            entitas = entitas or judul
            _try_add(cand, judul, entitas)
    else:
        print(
            "   ⚠️ Gemini gagal menyeleksi; memakai seleksi berbasis skor (tetap terfilter)."
        )
        for cand in sorted(pool, key=lambda c: c["score"], reverse=True):
            if len(chosen) >= max_items:
                break
            _try_add(cand, cand["topik"], cand["topik"], tag=" (fallback)")

    return chosen


# ==========================================
# FAKTA & RINGKASAN
# ==========================================
def _gather_facts(tavily_client, topik: str, cand: dict, domains: list):
    """Kumpulkan teks sumber: cuplikan kandidat + pencarian mendalam (tersaring)."""
    texts = [cand["fakta_awal"]] if cand.get("fakta_awal") else []
    urls = [cand["sumber_awal"]] if cand.get("sumber_awal") else []
    seen = {_norm_url(cand["sumber_awal"])} if cand.get("sumber_awal") else set()

    deep = {"results": []}  # Inisialisasi default

    try:
        if linkup_client:
            try:
                deep = _search_linkup(topik, domains, max_results=4, depth="deep")
            except Exception as e_linkup:
                print(
                    f"      ⚠️ Linkup deep gagal, beralih ke Tavily: {str(e_linkup)[:80]}"
                )
                deep = _tavily_search(
                    tavily_client,
                    query=topik,
                    include_domains=domains,
                    max_results=4,
                    search_depth="advanced",
                    chunks_per_source=3,
                    topic="general",
                )
        else:
            deep = _tavily_search(
                tavily_client,
                query=topik,
                include_domains=domains,
                max_results=4,
                search_depth="advanced",
                chunks_per_source=3,
                topic="general",
            )
    except Exception as e:
        print(f"      ⚠️ Pencarian mendalam gagal, pakai cuplikan awal: {e}")

    # PERBAIKAN FATAL: Masukkan hasil deep search ke dalam list texts dan urls
    for r in deep.get("results", []):
        content = r.get("content", "")
        url = r.get("url", "")
        if (
            content
            and (r.get("score") or 0) >= MIN_SCORE
            and not _is_junk_content(content)
        ):
            if _norm_url(url) not in seen:
                seen.add(_norm_url(url))
                texts.append(content)
                urls.append(url)

    return texts, urls


def _summarize_with_gemini(topik: str, raw_texts: list) -> list:
    """Ringkas jadi poin fakta + ringkasan naratif (JSONB list of str)."""
    combined = "\n\n---\n\n".join(t for t in raw_texts if t)[:8000]
    prompt = f"""Rangkum teks berikut jadi bahan konten.
Topik: {topik}

TEKS:
{combined}

OUTPUT: JSON array string. ["Poin 1", "Poin 2", "Poin 3", "Ringkasan naratif 2 paragraf..."]
- 3-5 poin fakta kunci (angka, nama, tempat).
- Item terakhir: ringkasan naratif (min 100 kata).
- Bahasa Indonesia.
- Gunakan HANYA informasi dari TEKS; jangan mengarang fakta."""

    for _ in range(2):
        facts = _call_gemini_json(prompt)
        if isinstance(facts, list) and len(facts) >= 2:
            return [str(f).strip() for f in facts if str(f).strip()]
    return [" ".join(raw_texts)[:2000]]


# ==========================================
# UTIL
# ==========================================
def get_start_date() -> date:
    """Menentukan tanggal mulai berdasarkan PLAN_MODE."""
    today = date.today()
    mode = os.environ.get("PLAN_MODE", "next_week").strip()
    if mode == "this_week":
        # Mulai dari hari ini
        return today
    # Default: Senin depan
    return today + timedelta(days=(7 - today.weekday()))


# ==========================================
# FUNGSI UTAMA
# ==========================================
def _discover_topics(
    tavily_client, engine_name, brand_name, persona, past_topics, past_entities
):
    """
    Cari topik secara berlapis sampai NUM_DAYS (+ RESERVE) terpenuhi:
      Putaran 1 'ketat'  : skor normal, discovery basic, domain inti.
      Putaran 2 'longgar': skor dilonggarkan, advanced, domain tambahan.
      Putaran 3 (opsional): bank cadangan kecil (USE_EMERGENCY_BANK), ditandai bank=True.
    Return (chosen, all_domains).
    """
    is_urban = engine_name == "urban_stories"
    domains = URBAN_DOMAINS if is_urban else TECH_DOMAINS
    extra = URBAN_EXTRA_DOMAINS if is_urban else TECH_EXTRA_DOMAINS
    queries = URBAN_QUERIES if is_urban else TECH_QUERIES
    all_domains = list(dict.fromkeys(domains + extra))

    rounds = [
        dict(
            name="ketat",
            domains=domains,
            min_score=MIN_SCORE,
            depth="basic",
            max_results=5,
            pool_target=15,
        ),
        dict(
            name="longgar",
            domains=all_domains,
            min_score=MIN_SCORE * RELAX_FACTOR,
            depth="advanced",
            max_results=15,
            pool_target=POOL_TARGET + 15,
        ),
    ]

    chosen, seen_urls = [], set()

    for rnd in rounds:
        if len(chosen) >= NUM_DAYS:
            break
        print(
            f"   🔁 Putaran '{rnd['name']}' (butuh {NUM_DAYS - len(chosen)} topik lagi)"
        )
        blocked_titles = past_topics + [c["judul"] for c in chosen]
        pool = _collect_pool(
            tavily_client,
            queries,
            rnd["domains"],
            blocked_titles,
            past_entities,
            seen_urls,
            rnd["min_score"],
            rnd["depth"],
            rnd["max_results"],
            rnd["pool_target"],
        )
        print(f"   📦 Pool putaran '{rnd['name']}': {len(pool)} kandidat.")
        new = _select_topics(
            brand_name,
            persona,
            engine_name,
            pool,
            blocked_titles,
            [c["entitas"] for c in chosen],
            NUM_DAYS + RESERVE - len(chosen),
            past_topics,
        )
        chosen.extend(new)

    # Putaran 3: bank cadangan (jaring pengaman terakhir)
    if len(chosen) < NUM_DAYS and USE_EMERGENCY_BANK:
        bank = list(URBAN_EMERGENCY_BANK if is_urban else TECH_EMERGENCY_BANK)
        random.shuffle(bank)
        print(f"   🛟 Masih kurang {NUM_DAYS - len(chosen)}; memakai bank cadangan.")
        for judul in bank:
            if len(chosen) >= NUM_DAYS:
                break
            if _is_duplicate(judul, "", past_topics + [c["judul"] for c in chosen]):
                continue
            chosen.append(
                {
                    "cand": {
                        "topik": judul,
                        "fakta_awal": "",
                        "sumber_awal": "",
                        "score": 0.0,
                        "domain": "",
                    },
                    "judul": judul,
                    "entitas": judul,
                    "bank": True,
                }
            )

    return chosen, all_domains


def main():
    mode = " [DRY-RUN]" if DRY_RUN else ""
    print(f"🕵️ [RESEARCHER] Memulai riset (putaran berlapis){mode}...")
    start_date = get_start_date()
    print(f"📅 Target: {NUM_DAYS} hari mulai {start_date.isoformat()}.")

    brands = db.get_active_brands()
    if not brands:
        return

    tavily_client = _get_tavily()
    if not tavily_client:
        print("❌ TAVILY_API_KEY tidak ditemukan.")
        return

    target_brand = os.environ.get("TARGET_BRAND", "").strip()
    if target_brand:
        brands = [b for b in brands if b["brand_name"].lower() == target_brand.lower()]
    for brand in brands:
        brand_name = brand["brand_name"]
        brand_id = brand["id"]
        tg_token = brand["tg_bot_token"]
        tg_chat = brand["tg_chat_id"]
        engine_name = brand.get("engine", "tech_bapak")
        kategori = (
            "true_mystery" if engine_name == "urban_stories" else "info_teknologi"
        )

        print(f"\n--- Meriset untuk Brand: {brand_name} ({engine_name}) ---")

        history = db.get_recent_content_history(brand_id) or {}
        past_topics = list(history.get("topics", []))

        # 1-2. Discovery berlapis + seleksi
        chosen, all_domains = _discover_topics(
            tavily_client,
            engine_name,
            brand_name,
            brand.get("persona_prompt", ""),
            past_topics,
            past_topics,
        )
        if not chosen:
            print("   ❌ Tidak ada topik, brand dilewati.")
            if not DRY_RUN:
                try:
                    tg_bot.send_text_message(
                        tg_token,
                        tg_chat,
                        f"🚨 <b>Riset GAGAL ({brand_name})</b>\n"
                        "Tidak ada topik yang lolos. Konten 7 hari ke depan perlu diisi manual.",
                    )
                except Exception:
                    pass
            continue

        # 3. Fakta mendalam + ringkasan. Topik cadangan (reserve) dipakai
        #    otomatis jika pendalaman fakta suatu topik gagal.
        ideas, bank_used = [], []
        for item in chosen:
            if len(ideas) >= NUM_DAYS:
                break
            topik = item["judul"]
            print(
                f"   🔍 Mendalami: '{topik[:50]}'{' [BANK]' if item.get('bank') else ''}"
            )
            try:
                raw_texts, sumber_urls = _gather_facts(
                    tavily_client, topik, item["cand"], all_domains
                )
                if not raw_texts:
                    print(
                        "      ⏭️ Tidak ada fakta layak, topik dilewati (diganti cadangan)."
                    )
                    continue

                print("      🧠 Merangkum...")
                fakta_inti = _summarize_with_gemini(topik, raw_texts)
                ideas.append(
                    {
                        "brand_id": brand_id,
                        "tanggal_rencana": None,  # diisi setelah semua sukses
                        "kategori": kategori,
                        "topik_kasar": topik,
                        "fakta_inti": fakta_inti,
                        "sumber_urls": list(dict.fromkeys(u for u in sumber_urls if u)),
                        "status": "pending",
                    }
                )
                if item.get("bank"):
                    bank_used.append(topik)
                print("      ✅ Berhasil.")
            except Exception as e:
                print(f"      ❌ Gagal: {e}")

        if not ideas:
            print("   ❌ Semua pendalaman gagal, brand dilewati.")
            continue

        # Tanggal diberikan SETELAH sukses: hari kosong (jika ada) selalu di ujung minggu,
        # bukan bolong di tengah.
        random.shuffle(ideas)
        for i, idea in enumerate(ideas):
            idea["tanggal_rencana"] = (start_date + timedelta(days=i)).isoformat()

        missing = [
            (start_date + timedelta(days=i)).isoformat()
            for i in range(len(ideas), NUM_DAYS)
        ]
        if missing:
            print(f"   ⚠️ Hari belum terisi: {', '.join(missing)}")

        # 4. Simpan
        if DRY_RUN:
            print("   🧪 DRY-RUN: tidak menulis ke DB/Telegram. Hasil:")
            for idea in ideas:
                print(f"      {idea['tanggal_rencana']}  {idea['topik_kasar']}")
            if bank_used:
                print(f"      (dari bank cadangan: {bank_used})")
            continue

        try:
            dates = [idea["tanggal_rencana"] for idea in ideas]
            db.supabase.table("content_ideas").delete().eq("brand_id", brand_id).in_(
                "tanggal_rencana", dates
            ).execute()
            db.supabase.table("content_ideas").insert(ideas).execute()
            print(f"   ✅ {len(ideas)} ide disimpan.")

            msg = f"🕵️ <b>Riset Selesai ({brand_name})</b>\n{len(ideas)} topik siap."
            if bank_used:
                msg += f"\n🛟 {len(bank_used)} topik dari bank cadangan: " + "; ".join(
                    bank_used
                )
            if missing:
                msg += (
                    f"\n⚠️ <b>{len(missing)} hari BELUM terisi</b>: "
                    + ", ".join(missing)
                    + "\nIsi manual atau jalankan ulang researcher."
                )
            tg_bot.send_text_message(tg_token, tg_chat, msg)
        except Exception as e:
            print(f"   ❌ Gagal simpan DB: {e}")

    print("\n🎉 [RESEARCHER] Selesai!")


if __name__ == "__main__":
    main()
