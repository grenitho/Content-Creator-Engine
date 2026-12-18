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

NUM_DAYS = int(os.environ.get("NUM_DAYS", "7"))  # jumlah hari/topik per brand
POOL_TARGET = 25  # ukuran pool kandidat sebelum seleksi Gemini
SEARCH_MAX_RESULTS = 10  # hasil per query discovery
MIN_SCORE = float(os.environ.get("RESEARCH_MIN_SCORE", "0.35"))  # skor Tavily minimum
DUP_THRESHOLD = 0.6  # ambang kemiripan token (Jaccard)
DRY_RUN = "--dry-run" in sys.argv or os.environ.get("DRY_RUN", "").strip().lower() in (
    "1",
    "true",
    "yes",
)
RESERVE = 2  # topik cadangan jika pendalaman fakta suatu topik gagal

# --- Memori & ideasi (baru) ---
MEMORY_DAYS = int(os.environ.get("MEMORY_DAYS", "365"))  # lama ingatan topik
FAMILY_COOLDOWN_DAYS = int(
    os.environ.get("FAMILY_COOLDOWN_DAYS", "21")
)  # jeda "keluarga" topik
IDEATE_N = 24  # jumlah subjek yang diusulkan Gemini per percobaan
IDEATE_ATTEMPTS = 2  # percobaan ideasi sebelum jatuh ke pencarian web
MEMORY_PROMPT_MAX = 700  # maks. item riwayat yang dikirim ke Gemini
MIN_FACT_CHARS = 600  # total teks fakta minimum agar topik layak
RELAX_FACTOR = 0.6  # pelonggaran ambang skor pada putaran 'longgar'
USE_EMERGENCY_BANK = (
    "ide video Reels akun Bapak Gaptek, niche 'Teknologi Yang Terlihat Mustahil' untuk orang awam Indonesia.\n"
    "SYARAT WAJIB SETIAP IDE:\n"
    "- Objek: MESIN / KENDARAAN / ALAT BERAT / teknologi fisik nyata.\n"
    "- WAJIB mengandung salah satu dari 2 unsur ini (tidak boleh tidak ada):\n"
    "  A. PARADOKS: cara kerjanya melawan logika awam (contoh: kereta tanpa rel, mesin tanpa busi, kapal selam ribuan ton naik-turun hanya pakai air).\n"
    "  B. BAHAYA / BIAYA: salah pakai bikin rugi uang / rusak / celaka (contoh: ngecas HP di mobil bikin aki soak, rem blong karena panas).\n"
    "- Harus bikin orang awam berpikir 'Kok bisa?' dalam 3 detik.\n"
    "WAJIB DITOLAK / DILARANG KERAS:\n"
    "- Trivia rumah tangga (kenapa saklar bunyi klik, kenapa panci mendidih, kenapa router lemot, kenapa struk kosong).\n"
    "- Tips HP / WhatsApp / Android / iPhone / aplikasi yang butuh screenshot UI.\n"
    "- Berita kriminal, berita lalu lintas, berita viral, bencana massal/tragedi dengan korban, bisnis/saham, politik.\n"
    "- Benda yang jawabannya sudah bisa ditebak orang awam dalam 1 detik (AC, ATM, lift, saklar).\n"
    "- Judul seperti buku kuliah teknik atau penuh istilah rumit (piezolistrik, strain gauge, interferensi, pseudorange).\n"
    "TAHAP VALIDASI WAJIB (10 -> 7 IDE TERKUAT):\n"
    "- Susun 10 kandidat dulu, lalu buang yang gampang ditebak dalam 1 detik, klise, atau tidak memicu 'kok bisa?' / 'bahaya ya?'.\n"
    "- Jika ada ide lemah tapi bisa diselamatkan dengan mengubah sudut pandangnya menjadi PARADOKS atau BAHAYA, perbaiki judulnya (jangan dibuang mentah-mentah).\n"
    "- Sisakan dan urutkan hanya 7 ide terkuat dari potensi views tertinggi ke terendah.\n"
    "- Format judul: PARADOKS + BENDA, maksimal 7 kata."
)
# Kata yang hampir pasti menandakan topik bencana/tragedi (bukan nada akun teknologi).
_TECH_OFFTOPIC = re.compile(
    r"\b(?:bencana|tragedi|korban|banjir|tsunami|kebocoran nuklir|kebocoran gas massal|"
    r"ledakan pabrik|ledakan nuklir|kebakaran hutan|"
    r"bhopal|chernobyl|fukushima|titanic|pembunuhan|perang)\b",
    re.IGNORECASE,
)

URBAN_KIND = (
    "subjek misteri Urban Stories yang WAJIB masuk 3 pilar ini saja:\n"
    "1. PILAR UTAMA (70% - Teror Tempat Angker, Indonesia & Dunia): pasar setan, rumah sakit terbengkalai, "
    "kapal berhantu, kota bawah tanah, jembatan angker, sekolah/gedung tua dengan teror terdokumentasi.\n"
    "2. PILAR KEDUA (20% - Misteri Hilang Tanpa Jejak): kasus orang/kapal/pesawat/rombongan hilang misterius "
    "yang terikat lokasi atau rute spesifik (contoh: Penerbangan 19).\n"
    "3. PILAR KETIGA (10% - Mitos Lokal Indonesia): legenda/makhluk mitos lokal Indonesia yang melekat pada "
    "lokasi/daerah (contoh: Jengger Ketayang, Siluman Ular Jembatan Ampera).\n"
    "STOP / DILARANG KERAS: tragedi/kecelakaan tanpa unsur misteri/anomali, wisata/sejarah biasa, "
    "berita kriminal/pembunuhan biasa, serta topik musiman/hari raya (seperti Natal, Tahun Baru, Lebaran)."
)

# Pola 7 hari Urban Stories (Senin=0 .. Minggu=6): 4 Asia Tenggara + 3 Global
DEFAULT_STORY_REGION_PATTERN = [
    "asia_tenggara",  # Senin
    "global",         # Selasa
    "asia_tenggara",  # Rabu
    "global",         # Kamis
    "asia_tenggara",  # Jumat (malam Jumat -> pas untuk kisah regional Asia Tenggara)
    "global",         # Sabtu
    "asia_tenggara",  # Minggu
]

REGION_LABELS = {
    "asia_tenggara": "Asia Tenggara",
    "global": "Global",
}

SEA_COUNTRIES = [
    "Indonesia",
    "Malaysia",
    "Singapura",
    "Thailand",
    "Vietnam",
    "Filipina",
    "Kamboja",
    "Myanmar",
    "Laos",
    "Brunei",
    "Timor-Leste",
]

HARI_ID = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]

_SEA_KEYWORDS_RE = re.compile(
    r"\b(?:"
    r"indonesia|jakarta|surabaya|bandung|yogyakarta|jogja|bali|kalimantan|sulawesi|sumatra|sumatera|papua|maluku|aceh|banten|borobudur|merapi|selat makassar|cianjur|"
    r"malaysia|kuala lumpur|penang|sabah|sarawak|genting|ipoh|johor|melaka|malacca|selat malaka|cameron highlands|"
    r"singapura|singapore|changi|sentosa|bukit timah|"
    r"thailand|bangkok|chiang mai|phuket|ayutthaya|pattaya|isan|kanchanaburi|"
    r"vietnam|hanoi|ho chi minh|saigon|da nang|hue|ha long|"
    r"filipina|philippines|manila|cebu|luzon|mindanao|baguio|palawan|corregidor|"
    r"kamboja|cambodia|phnom penh|angkor|siem reap|"
    r"myanmar|burma|yangon|rangoon|mandalay|bagan|"
    r"laos|vientiane|luang prabang|"
    r"brunei|bandar seri begawan|"
    r"timor[- ]?leste|dili|"
    r"asia tenggara|southeast asia|asean"
    r")\b",
    re.IGNORECASE,
)


def _get_story_region_pattern() -> list:
    raw = os.environ.get("STORY_REGION_PATTERN", "").strip()
    if raw:
        parts = [p.strip().lower() for p in raw.split(",") if p.strip()]
        if len(parts) == 7 and all(p in ("asia_tenggara", "global") for p in parts):
            return parts
    return list(DEFAULT_STORY_REGION_PATTERN)


def _story_region_for_date(d_iso: str) -> str:
    d_obj = date.fromisoformat(d_iso)
    return _get_story_region_pattern()[d_obj.weekday()]


def _story_region_targets(date_isos: list) -> tuple:
    sea = sum(1 for d in date_isos if _story_region_for_date(d) == "asia_tenggara")
    glob = len(date_isos) - sea
    return sea, glob


def _infer_story_region(
    judul: str, entitas: str = "", negara: str = "", declared: str = ""
) -> str:
    blob = f"{judul} {entitas} {negara}"
    if _SEA_KEYWORDS_RE.search(blob):
        return "asia_tenggara"
    d = (declared or "").strip().lower()
    if d in ("asia_tenggara", "global"):
        return d
    return "global"


def _area_query(area: str) -> str:
    return re.sub(r"\s*\(.*?\)", "", area).strip()


# ==========================================
# MEMORI TOPIK
# ==========================================
_COLS_OK = True  # kolom entitas/keluarga di content_ideas sudah dimigrasi?

# Kata terlalu umum untuk dianggap penanda "keluarga" topik.
_FAM_STOP = {
    "mesin",
    "sistem",
    "teknologi",
    "alat",
    "kasus",
    "misteri",
    "legenda",
    "urban",
    "kisah",
    "dunia",
    "indonesia",
    "modern",
    "dalam",
    "dengan",
    "tempat",
    "kota",
    "hantu",
    "sejarah",
    "penemuan",
    "perangkat",
    "komponen",
    "bagian",
}


def _fam_tokens(text: str) -> set:
    return {w for w in _tokens(text) if len(w) >= 4 and w not in _FAM_STOP}


def _entity_clash(entity: str, existing) -> bool:
    """True bila `entity` merujuk objek yang sudah ada di `existing`.

    Selain kemiripan token biasa, kata-kata entitas yang lebih pendek yang seluruhnya
    terkandung di entitas/judul lain dianggap sama ('dyatlov pass' vs judul panjang
    'Misteri hilangnya 5 pendaki di Dyatlov Pass ...').
    """
    a = _tokens(entity)
    if not a:
        return False
    existing = [e for e in existing if e]
    for old in existing:
        b = _tokens(old)
        if not b:
            continue
        if a == b:
            return True
        small, big = (a, b) if len(a) <= len(b) else (b, a)
        if small <= big and (len(small) >= 2 or any(len(w) >= 4 for w in small)):
            return True
    return _is_duplicate(entity, "", existing)


def _fetch_all(build, page: int = 1000, max_rows: int = 20000) -> list:
    """Ambil SEMUA baris (Supabase membatasi 1000 per request) lewat paginasi."""
    rows, lo = [], 0
    while lo < max_rows:
        data = build().range(lo, lo + page - 1).execute().data or []
        rows.extend(data)
        if len(data) < page:
            break
        lo += page
    return rows


def _load_memory(brand_id: str, replace_from: str) -> dict:
    """
    Susun ingatan topik brand dari SEMUA sumber riwayat:
      - content_ideas  : semua status (pending/written) -> judul riset + entitas + keluarga
      - content_plans  : judul akhir, hanya yang tidak tertaut ke ide di atas
      - content_history: daftar seed manual
    Ide 'pending' pada jendela yang akan digantikan run ini dikecualikan (akan dihapus).
    Gagal membaca = exception (lebih baik berhenti daripada meriset tanpa ingatan).
    """
    global _COLS_OK
    sb = db.supabase
    since = (db.today_local() - timedelta(days=MEMORY_DAYS)).isoformat()
    fam_since = (db.today_local() - timedelta(days=FAMILY_COOLDOWN_DAYS)).isoformat()

    def ideas_q(cols):
        return lambda: (
            sb.table("content_ideas")
            .select(cols)
            .eq("brand_id", brand_id)
            .gte("tanggal_rencana", since)
            .order("id")
        )

    try:
        ideas = _fetch_all(
            ideas_q("id, topik_kasar, entitas, keluarga, tanggal_rencana, status")
        )
        _COLS_OK = True
    except Exception as e:
        print(
            f"   ⚠️ Kolom entitas/keluarga belum ada ({str(e)[:70]}). "
            "Jalankan migrasi SQL; sementara memakai topik_kasar."
        )
        _COLS_OK = False
        ideas = _fetch_all(ideas_q("id, topik_kasar, tanggal_rencana, status"))

    plans = _fetch_all(
        lambda: sb.table("content_plans")
        .select("id, topik, tanggal_rencana, idea_id")
        .eq("brand_id", brand_id)
        .gte("tanggal_rencana", since)
        .order("id")
    )
    hist = _fetch_all(
        lambda: sb.table("content_history")
        .select("id, topik")
        .eq("brand_id", brand_id)
        .order("id")
    )

    entries, seen = [], set()

    def add(label, tgl, fam=""):
        label = (label or "").strip()
        if not label:
            return
        key = re.sub(r"\s+", " ", label.lower())
        if key in seen:
            return
        seen.add(key)
        entries.append({"label": label, "tgl": tgl or "", "fam": (fam or "").strip()})

    idea_ids = {r["id"] for r in ideas}
    for r in ideas:
        tgl = str(r.get("tanggal_rencana") or "")
        if r.get("status") == "pending" and tgl >= replace_from:
            continue  # akan digantikan run ini
        add(r.get("entitas") or r.get("topik_kasar"), tgl, r.get("keluarga"))
    for r in plans:
        if r.get("idea_id") in idea_ids:
            continue  # sudah terwakili oleh ide-nya
        add(r.get("topik"), str(r.get("tanggal_rencana") or ""))
    for r in hist:
        add(r.get("topik"), "")

    entries.sort(key=lambda e: e["tgl"], reverse=True)  # terbaru dulu, seed di akhir
    recent_fams = sorted(
        {e["fam"].lower() for e in entries if e["fam"] and e["tgl"] >= fam_since}
    )
    return {
        "entries": entries,
        "labels": [e["label"] for e in entries],
        "recent_families": recent_fams,
    }


class _Accepter:
    """Satu-satunya pintu penerimaan topik (semua putaran lewat sini)."""

    def __init__(self, memory: dict, region_targets: tuple = (0, 0)):
        self.mem = list(memory["labels"])
        self.recent_fam_names = list(memory["recent_families"])
        self.recent_fams = [_fam_tokens(f) for f in self.recent_fam_names]
        self.target_sea, self.target_glob = region_targets
        self.chosen = []
        self.notes = []  # catatan diagnosis untuk log/Telegram
        self.last_rejects = {}

    def check(self, p: dict):
        judul, ent, fam = p["judul"], p["entitas"], p.get("keluarga", "")
        gate = _quality_gate(judul)
        if gate:
            return gate
        titles = [c["judul"] for c in self.chosen]
        ents = [c["entitas"] for c in self.chosen]
        if _entity_clash(ent, self.mem + ents):
            return "subjek sudah pernah dibahas / sudah terpilih"
        if _is_duplicate(judul, "", self.mem + titles):
            return "judul mirip riwayat/terpilih"
        fmt = p.get("format", "")
        if fmt and _TECH_OFFTOPIC.search(judul):
            return "di luar lingkup teknologi (bencana/tragedi)"
        if fmt:
            # Batasi topik seputar HP/smartphone agar tidak mendominasi pekan ini
            if _HP_TOPIC_RE.search(f"{judul} {ent}"):
                hp_count = sum(
                    1
                    for c in self.chosen
                    if _HP_TOPIC_RE.search(
                        f"{c.get('judul', '')} {c.get('entitas', '')}"
                    )
                )
                if hp_count >= MAX_HP_TOPICS:
                    return f"kuota topik HP sudah penuh ({MAX_HP_TOPICS}/pekan)"

            # Kunci komposisi: 1 slot wawasan_ekstra + sisanya teknologi keseharian (+1 cadangan)
            if fmt == "wawasan_ekstra":
                if (
                    sum(1 for c in self.chosen if c.get("format") == "wawasan_ekstra")
                    >= MAX_WAWASAN_EKSTRA
                ):
                    return "slot 'wawasan_ekstra' sudah penuh pekan ini"
            else:
                if NUM_DAYS >= 5:
                    harian_count = sum(
                        1 for c in self.chosen if c.get("format") != "wawasan_ekstra"
                    )
                    if harian_count >= (NUM_DAYS - MAX_WAWASAN_EKSTRA) + 1:
                        return "slot teknologi keseharian sudah penuh (sisakan 1 hari untuk wawasan_ekstra)"

                cap = MAX_CARA_KERJA if fmt == "cara_kerja" else MAX_PER_FORMAT
                if sum(1 for c in self.chosen if c.get("format") == fmt) >= cap:
                    return f"format '{fmt}' sudah penuh pekan ini"
        wilayah = p.get("wilayah", "")
        negara = (p.get("negara") or "").strip()
        if not wilayah and _TECH_STOP_RE.search(f"{judul} {ent}"):
            return "topik bapakgaptek terlarang (trivia/tips hp/kriminal/viral)"
        if wilayah:
            if _URBAN_STOP_RE.search(f"{judul} {ent}"):
                return "topik urban terlarang (musiman/wisata/kriminal)"
            sea_hit = bool(_SEA_KEYWORDS_RE.search(f"{judul} {ent} {negara}"))
            if wilayah == "global" and sea_hit:
                return "slot global memuat lokasi Asia Tenggara"
            if wilayah == "asia_tenggara" and negara and not sea_hit:
                return f"negara '{negara}' bukan Asia Tenggara"

            if self.target_sea or self.target_glob:
                reserve_per_reg = 1 if NUM_DAYS >= 5 else 0
                if wilayah == "asia_tenggara":
                    sea_count = sum(
                        1 for c in self.chosen if c.get("wilayah") == "asia_tenggara"
                    )
                    if sea_count >= self.target_sea + reserve_per_reg:
                        return "kuota Asia Tenggara sudah penuh pekan ini"
                    if negara and negara != "-":
                        same_country = sum(
                            1
                            for c in self.chosen
                            if c.get("wilayah") == "asia_tenggara"
                            and (c.get("negara") or "").strip().lower() == negara.lower()
                        )
                        if same_country >= 2:
                            return f"negara '{negara}' sudah muncul 2x pekan ini"
                elif wilayah == "global":
                    glob_count = sum(
                        1 for c in self.chosen if c.get("wilayah") == "global"
                    )
                    if glob_count >= self.target_glob + reserve_per_reg:
                        return "kuota Global sudah penuh pekan ini"

        ft = _fam_tokens(fam)
        if ft:
            if any(ft & r for r in self.recent_fams):
                return f"keluarga '{fam}' baru saja dibahas"
            if any(ft & _fam_tokens(c.get("keluarga", "")) for c in self.chosen):
                return f"keluarga '{fam}' sudah ada pekan ini"
        return None

    def accept(self, p: dict):
        reason = self.check(p)
        if reason:
            return reason
        self.chosen.append(p)
        return None


def _semantic_filter(items: list, memory_labels: list, notes: list = None) -> list:
    """Satu panggilan Gemini: gugurkan kandidat yang objeknya sama dengan riwayat
    meski kata-katanya berbeda (hal yang tidak bisa ditangkap pencocokan kata)."""
    if not items or not memory_labels:
        return items
    cand = "\n".join(
        f"{i + 1}. {it['entitas']} :: {it['judul']}" for i, it in enumerate(items)
    )
    mem = "\n".join(f"- {m}" for m in memory_labels[:MEMORY_PROMPT_MAX])
    prompt = f"""Kamu pemeriksa duplikasi topik konten.

RIWAYAT (sudah pernah dibahas):
{mem}

KANDIDAT BARU:
{cand}

TUGAS: sebutkan nomor kandidat yang membahas OBJEK/KASUS/MEKANISME YANG SAMA dengan salah satu item riwayat,
walau kata-katanya berbeda atau hanya sudut pandangnya yang lain
(contoh: "AC" dengan "pendingin ruangan"; "chip 2 nm" dengan "pembuatan chip semikonduktor";
"hilangnya pendaki Dyatlov" dengan "Insiden Dyatlov Pass").
Objek spesifik yang berbeda walau sekelompok (misal PLTU vs PLTD) JANGAN digugurkan di sini.

Kembalikan HANYA JSON array berisi nomor yang harus digugurkan, contoh: [2, 5]. Jika tidak ada: []"""
    res = _as_list(_call_gemini_json(prompt))
    if res is None:
        print(
            "   ⚠️ Pemeriksa duplikasi semantik gagal; hanya pagar Python yang dipakai."
        )
        if notes is not None:
            notes.append("pemeriksa semantik gagal (dilewati)")
        return items
    drop = set()
    for x in res:
        try:
            drop.add(int(x))
        except (TypeError, ValueError):
            continue
    # Pengaman: bila hampir semua kandidat digugurkan, pemeriksa dianggap tidak andal.
    if len(items) >= 5 and len(drop) > 0.7 * len(items):
        print(
            f"   ⚠️ Pemeriksa semantik menggugurkan {len(drop)}/{len(items)}; diabaikan."
        )
        if notes is not None:
            notes.append(
                f"pemeriksa semantik mengugurkan {len(drop)}/{len(items)} (diabaikan)"
            )
        return items
    kept = []
    for i, it in enumerate(items, 1):
        if i in drop:
            print(f"      ♻️ Digugurkan (sama dgn riwayat): {it['judul'][:55]}")
        else:
            kept.append(it)
    return kept


def _scope_filter(items: list, notes: list = None) -> list:
    """Satu panggilan Gemini: gugurkan kandidat yang di luar lingkup teknologi akun."""
    if not items:
        return items
    cand = "\n".join(
        f"{i + 1}. [{it.get('format') or '-'}] {it['entitas']} :: {it['judul']}"
        for i, it in enumerate(items)
    )
    prompt = f"""Kamu penjaga lingkup akun konten teknologi untuk orang awam ("Bapak Gaptek").

{TECH_SCOPE}

KANDIDAT:
{cand}

TUGAS: sebutkan nomor kandidat yang DI LUAR LINGKUP, BUTUH SCREENSHOT UI, PASIF, atau TERLALU AKADEMIS/TEKNIS.
Gugurkan kandidat jika:
1. Berformat selain 'wawasan_ekstra', tetapi membahas alat industri/kapal/pesawat/satelit/pabrik yang tidak ditemui orang awam sehari-hari.
2. Judulnya terdengar seperti buku kuliah teknik atau memakai istilah fisika/elektronika rumit tanpa hubungan dengan pengalaman orang awam.
3. Membahas bangunan, material biasa, bencana massal/tragedi dengan korban, kimia industri, pertanian, bisnis, atau budaya.
4. Membahas tutorial mengklik menu/pengaturan di dalam aplikasi HP (WhatsApp, Android, iPhone, Google Maps, dsb.) yang bergantung pada tampilan antarmuka layar/screenshot.
5. Benda pasif/ensiklopedia tanpa kejutan fenomena, tanpa risiko kerusakan/tagihan/keamanan, dan tanpa skala dramatis (contoh: plotter industri, lampu jalan standar, printer struk biasa).

Kandidat berformat 'wawasan_ekstra' BOLEH membahas teknologi di luar keseharian (pesawat, MRI, kereta cepat, kabel bawah laut, gempa) SELAMA bahasanya awam, menarik, dan tidak terlalu teknis.

Kembalikan HANYA JSON array berisi nomor yang digugurkan, contoh: [2, 5]. Jika semua sesuai: []"""
    res = _as_list(_call_gemini_json(prompt))
    if res is None:
        if notes is not None:
            notes.append("penjaga lingkup gagal (dilewati)")
        return items
    drop = set()
    for x in res:
        try:
            drop.add(int(x))
        except (TypeError, ValueError):
            continue
    if len(items) >= 6 and len(drop) >= 0.9 * len(items):
        print(
            f"   ⚠️ Penjaga lingkup menggugurkan {len(drop)}/{len(items)}; diabaikan."
        )
        if notes is not None:
            notes.append(
                f"penjaga lingkup menggugurkan {len(drop)}/{len(items)} (diabaikan)"
            )
        return items
    kept = []
    for i, it in enumerate(items, 1):
        if i in drop:
            print(f"      🧭 Di luar lingkup: {it['judul'][:55]}")
            if notes is not None:
                notes.append(f"di luar lingkup: {it['judul'][:40]}")
        else:
            kept.append(it)
    return kept


def _screen_and_accept(acc: _Accepter, proposals: list, limit: int) -> list:
    """Pagar Python -> pemeriksa semantik -> penerimaan berurutan (aturan keluarga)."""
    ok = []
    rejects = {}
    for p in proposals:
        reason = acc.check(p)
        if reason:
            print(f"      🚫 {p['judul'][:50]!r} -> {reason}")
            rejects[reason[:34]] = rejects.get(reason[:34], 0) + 1
            continue
        ok.append(p)
    ok = _semantic_filter(ok, acc.mem, acc.notes)
    if any(p.get("format") for p in ok):  # hanya akun teknologi
        ok = _scope_filter(ok, acc.notes)
    added = []
    for p in ok:
        if len(added) >= limit:
            break
        reason = acc.accept(p)
        if reason:
            print(f"      🚫 {p['judul'][:50]!r} -> {reason}")
            rejects[reason[:34]] = rejects.get(reason[:34], 0) + 1
            continue
        added.append(p)
        print(
            f"      ✅ Diterima: {p['judul'][:60]}  [{p.get('format') or '-'} | {p['keluarga'] or '-'}]"
        )
    acc.last_rejects = rejects
    return added


# ==========================================
# IDEASI (Gemini mengusulkan, riwayat jadi pagar, web hanya untuk fakta)
# ==========================================
def _ideate(
    brand_name, persona, engine_name, acc: _Accepter, areas: list, n: int
) -> list:
    is_urban = engine_name == "urban_stories"
    sudah = [
        c["entitas"] for c in acc.chosen
    ]  # terpilih di putaran ini: jangan diusulkan lagi
    riwayat = (
        "\n".join(f"- {m}" for m in (sudah + acc.mem)[:MEMORY_PROMPT_MAX])
        or "- (belum ada)"
    )
    fam_rest = ", ".join(acc.recent_fam_names)
    terpilih_fam = ", ".join(
        sorted({f for f in (c.get("keluarga") for c in acc.chosen) if f})
    )
    daftar_area = "\n".join(f"- {a}" for a in areas)

    if is_urban:
        sea_done = sum(1 for c in acc.chosen if c.get("wilayah") == "asia_tenggara")
        glob_done = sum(1 for c in acc.chosen if c.get("wilayah") == "global")
        need_sea = max(1, (acc.target_sea or 4) + 1 - sea_done)
        need_glob = max(1, (acc.target_glob or 3) + 1 - glob_done)
        tot_w = need_sea + need_glob
        n_sea = max(1, round(n * need_sea / tot_w))
        n_glob = max(1, n - n_sea)
        used_sea_countries = sorted(
            {
                c.get("negara")
                for c in acc.chosen
                if c.get("wilayah") == "asia_tenggara" and c.get("negara")
            }
        )

        jenis = URBAN_KIND
        blok_format = (
            "KOMPOSISI 3 PILAR WAJIB (70% Teror Tempat Angker : 20% Hilang Tanpa Jejak : 10% Mitos Lokal Indonesia) "
            "& PEMBAGIAN WILAYAH (4 Asia Tenggara : 3 Global per pekan):\n"
            "- Target kasar 7 hari: ~5 Teror Tempat Angker (Indonesia/dunia), ~1-2 Hilang Tanpa Jejak (berlokasi/rute), "
            "dan ~1 Mitos Lokal Indonesia.\n"
            f"- Usulkan sekitar {n_sea} subjek berwilayah 'asia_tenggara' dan {n_glob} subjek berwilayah 'global'.\n"
            f"- Untuk 'asia_tenggara': WAJIB kasus/legenda nyata dari negara Asia Tenggara ({', '.join(SEA_COUNTRIES)}). "
            "Sebarkan variasi negara (maksimal 2 topik per negara; JANGAN semuanya dari Indonesia).\n"
            "- Untuk 'global': WAJIB kasus/legenda nyata di LUAR Asia Tenggara (Jepang, Korea Selatan, Eropa, Amerika, Timur Tengah, Afrika, Oseania).\n"
            + (
                f"- Negara Asia Tenggara yang sudah terpilih di putaran ini: {', '.join(used_sea_countries)}\n"
                if used_sea_countries
                else ""
            )
            + "\n"
        )
        aturan_format = (
            "- Field 'wilayah' WAJIB diisi persis 'asia_tenggara' atau 'global' sesuai lokasi kejadian.\n"
            "- Field 'negara' WAJIB diisi nama negara spesifik asal kasus (contoh: 'Malaysia', 'Thailand', 'Filipina', 'Jepang', 'Skotlandia').\n"
            "- DILARANG memasukkan kasus Asia Tenggara ke wilayah 'global' atau sebaliknya.\n"
        )
        skema = (
            '{"entitas": "1-4 kata huruf kecil", "keluarga": "1-3 kata huruf kecil",\n'
            '  "wilayah": "asia_tenggara atau global",\n'
            '  "negara": "nama negara asal kasus",\n'
            '  "judul": "judul menarik Bahasa Indonesia, maks 80 karakter, tanpa tanda tanya/kutip",\n'
            '  "cari": "kata kunci pencarian fakta yang menyebut nama kasus/negara, 3-8 kata (boleh Inggris)"}'
        )
    else:
        wonder_sample = random.sample(
            TECH_WONDER_AREAS, k=min(4, len(TECH_WONDER_AREAS))
        )
        daftar_wonder = "\n".join(f"- {w}" for w in wonder_sample)
        jenis = "benda/mekanisme/penemuan teknologi yang spesifik\n\n" + TECH_SCOPE
        blok_format = (
            "FORMAT KONTEN (WAJIB divariasikan):\n"
            + "\n".join(
                f'- {k}: {desk} (contoh judul: "{contoh}")'
                for k, (desk, contoh) in TECH_FORMATS.items()
            )
            + "\n\nArea inspirasi khusus format 'wawasan_ekstra' (di luar keseharian, tetap awam):\n"
            + daftar_wonder
            + "\n\n"
        )
        n_wonder = max(1, min(3, n // 8))
        n_main = max(1, n - n_wonder)
        aturan_format = (
            f"- KOMPOSISI WAJIB dari {n} usulan (FULL FACELESS, NON-UI):\n"
            f"  * {n_main} usulan masuk 3-4 pilar utama: (1) fenomena/eksperimen benda fisik rumah tangga, "
            "(2) salah kaprah/risiko/tagihan/awet alat harian, (3) mekanisme tak terlihat benda akrab/fasilitas umum, "
            "dan (4) maksimal 1-2 usulan keamanan digital konseptual TANPA tutorial layar (skimming ATM, juice jacking USB umum, Wi-Fi publik). "
            "Topik seputar fisik HP/baterai/charger maksimal 2-3 usulan; DILARANG tutorial klik menu aplikasi HP.\n"
            f"  * {n_wonder} usulan menggunakan format 'wawasan_ekstra' (teknologi skala besar yang visual dan dramatis untuk orang awam, tanpa istilah kuliah teknik).\n"
            "- VARIASI FORMAT: PALING BANYAK 4 berformat cara_kerja; sisanya sebarkan merata ke format lain (minimal 6 format berbeda). JANGAN semua diawali 'Cara Kerja'.\n"
            "- GAYA JUDUL TAJAM & VARIATIF: boleh memakai pertanyaan langsung ('Kenapa...?'), peringatan ('Jangan...', 'Berhenti...'), perbandingan ('... vs ...'), atau pernyataan kontras yang memicu rasa penasaran. DILARANG mengawali judul dengan kata 'RAHASIA'.\n"
            "- HINDARI istilah fisika/teknik rumit di judul (seperti 'piezolistrik', 'strain gauge', 'interferensi', 'pseudorange', atau 'raster-scan').\n"
        )
        skema = (
            '{"entitas": "1-4 kata huruf kecil", "keluarga": "1-3 kata huruf kecil",\n'
            f'  "format": "salah satu dari: {", ".join(TECH_FORMATS)}",\n'
            '  "judul": "judul menarik bahasa awam sehari-hari, maks 85 karakter",\n'
            '  "cari": "kata kunci pencarian fakta teknis yang akurat, 3-8 kata (boleh Inggris)"}'
        )

    prompt = f"""Kamu editor konten akun "{brand_name}".
Persona: {persona}

TUGAS: usulkan {n} SUBJEK konten berbeda-beda, berupa {jenis}.

{blok_format}{"Area inspirasi misteri pekan ini (pilih kasus yang benar-benar mengandung unsur misteri/horor/hilang/anomali):" if is_urban else "Area inspirasi 4 pilar visual pekan ini (ambil yang beragam, non-UI, punya daya kejut atau risiko nyata):"}
{daftar_area}

RIWAYAT SUBJEK YANG SUDAH PERNAH DIBAHAS (jangan ulangi, jangan usulkan yang sama
ATAU sekeluarga/sangat mirip dengannya, walau sudut pandangnya berbeda):
{riwayat}

KELUARGA YANG SEDANG ISTIRAHAT (jangan usulkan dalam beberapa pekan ini): {fam_rest or '-'}
Keluarga yang sudah terpilih di putaran ini: {terpilih_fam or '-'}

ATURAN:
{'''- Wajib mengandung UNSUR MISTERI INTI: kasus belum terpecahkan (unsolved), orang/kapal/pesawat hilang tanpa jejak, fenomena anomali/supranatural terdokumentasi, atau legenda urban kelam.
- DILARANG KERAS mengusulkan sejarah pembangunan jembatan, stasiun, gedung tua, monumen, atau biografi tokoh yang tidak punya misteri/kejanggalan tak terjelaskan.
- DILARANG KERAS: tragedi/bencana tanpa unsur misteri, wisata/sejarah biasa, berita kriminal (pembunuhan/perampokan biasa), dan topik musiman/hari raya (Natal, Tahun Baru, Ramadan/Lebaran).
- Satu subjek = SATU kasus/legenda spesifik (bukan topik luas seperti "hantu Indonesia").''' if is_urban else '''- UJI VISUAL: Wajib bisa digambarkan lewat benda fisik, potongan diagram, atau analogi nyata (BUKAN screenshot menu/pengaturan aplikasi HP).
- UJI DAMPAK & KEJUT: Wajib punya kejutan fenomena ('hah, masa sih?'), dampak hemat/awet/keamanan nyata, atau skala dramatis. TOLAK benda pasif tanpa stakes (plotter industri, lampu PJU biasa, printer struk biasa).
- Untuk subjek 'wawasan_ekstra', pastikan orang awam langsung paham skalanya tanpa pusing istilah teknis.
- Satu subjek = SATU benda/fitur/mekanisme yang spesifik (bukan topik luas).
- Field 'entitas' WAJIB sama dengan objek utama yang dibahas di 'judul' (bukan aksesori sampingan).
- Bahasa judul harus luwes dan alami (hindari frasa kaku seperti 'Jangan Kebiasaan ...').'''}
- Setiap subjek harus dari "keluarga" yang BERBEDA satu sama lain.
- Hanya subjek yang kamu yakin benar-benar ada dan banyak sumbernya. Jangan mengarang.
- Bukan berita, bisnis, review produk/merek, listicle, atau definisi umum.
{aturan_format}
Kembalikan HANYA JSON array, tiap elemen:
{skema}"""

    raw = _call_gemini_json(prompt)
    parsed = _as_list(raw)
    if parsed is None:
        tipe = (
            "None (panggilan Gemini gagal: cek kuota/API key)"
            if raw is None
            else type(raw).__name__
        )
        print(f"      ⚠️ Gemini gagal mengusulkan subjek: {tipe}")
        acc.notes.append(f"ideasi: Gemini tidak mengembalikan daftar -> {tipe}")
        return []

    props = []
    for it in parsed:
        if not isinstance(it, dict):
            continue
        ent = str(it.get("entitas") or "").strip().lower()
        judul = _clean_generated_title(str(it.get("judul") or ""))
        fam = str(it.get("keluarga") or "").strip().lower()
        cari = str(it.get("cari") or "").strip() or judul
        negara = str(it.get("negara") or "").strip() if is_urban else ""
        wilayah = (
            _infer_story_region(judul, ent, negara, str(it.get("wilayah") or ""))
            if is_urban
            else ""
        )
        if not ent or not judul:
            continue
        props.append(
            {
                "cand": {
                    "topik": judul,
                    "fakta_awal": "",
                    "sumber_awal": "",
                    "score": 1.0,
                    "domain": "",
                },
                "judul": judul,
                "entitas": ent,
                "keluarga": fam,
                "wilayah": wilayah,
                "negara": negara,
                "format": (
                    ""
                    if is_urban
                    else _infer_format(judul, str(it.get("format") or ""))
                ),
                "query": cari,
                "restrict": False,
            }
        )
    if parsed and not props:
        acc.notes.append(
            f"ideasi: {len(parsed)} usulan Gemini semuanya gugur di filter judul "
            "(awalan/kata terlarang atau panjang)"
        )
    random.shuffle(props)
    return props


def _web_queries(is_urban: bool, areas_pool: list, brand_cfg: dict) -> list:
    """Query cadangan yang BERUBAH tiap run (area & sudut acak + seed brand)."""
    areas = random.sample(areas_pool, k=min(4, len(areas_pool)))
    if is_urban:
        qs = [f"{_area_query(a)} misteri belum terpecahkan" for a in areas]
    else:
        sudut = [
            "cara kerja",
            "sejarah penemuan",
            "kegagalan insiden teknik",
            "bagaimana dibuat proses produksi",
            "mitos dan fakta",
            "fakta menarik",
        ]
        random.shuffle(sudut)
        qs = [f"{_area_query(a)} {sudut[i % len(sudut)]}" for i, a in enumerate(areas)]
    seeds = list(brand_cfg.get("topic_seed_queries") or [])
    random.shuffle(seeds)
    return qs + seeds[:2]


def _bank_entity(judul: str) -> str:
    t = re.sub(
        r"^(cara kerja|misteri hilangnya|misteri pembunuhan|misteri|insiden|kisah)\s+",
        "",
        judul.strip(),
        flags=re.IGNORECASE,
    )
    return t.lower()


# ==========================================
# FUNGSI UTAMA
# ==========================================
def _discover_topics(
    tavily_client,
    engine_name,
    brand_name,
    persona,
    memory,
    brand_cfg,
    region_targets: tuple = (0, 0),
):
    """
    Cari topik berlapis sampai NUM_DAYS (+ RESERVE) terpenuhi:
      1. IDEASI : Gemini mengusulkan subjek spesifik dari area acak, dipagari riwayat 1 tahun.
      2. WEB    : (hanya bila kurang) pencarian web dengan query berputar + seleksi Gemini.
      3. BANK   : (hanya bila masih kurang) bank cadangan, tetap lewat pagar yang sama.
    Return (chosen, all_domains, notes).
    """
    is_urban = engine_name == "urban_stories"
    domains = URBAN_DOMAINS if is_urban else TECH_DOMAINS
    extra = URBAN_EXTRA_DOMAINS if is_urban else TECH_EXTRA_DOMAINS
    all_domains = list(dict.fromkeys(domains + extra))
    areas_pool = URBAN_AREAS if is_urban else TECH_AREAS

    acc = _Accepter(memory, region_targets=region_targets)
    need = NUM_DAYS + RESERVE

    # ---- Putaran 1: ideasi
    for attempt in range(1, IDEATE_ATTEMPTS + 1):
        if len(acc.chosen) >= need:
            break
        areas = random.sample(areas_pool, k=min(8, len(areas_pool)))
        print(f"   💡 Ideasi #{attempt} (butuh {need - len(acc.chosen)} subjek lagi)")
        props = _ideate(brand_name, persona, engine_name, acc, areas, IDEATE_N)
        print(f"      Gemini mengusulkan {len(props)} subjek valid.")
        added = _screen_and_accept(acc, props, need - len(acc.chosen))
        top = sorted(acc.last_rejects.items(), key=lambda kv: -kv[1])[:3]
        acc.notes.append(
            f"ideasi#{attempt}: {len(props)} usulan, {len(added)} diterima"
            + (
                f"; penolakan terbanyak: " + ", ".join(f"{k} x{v}" for k, v in top)
                if top
                else ""
            )
        )

    # ---- Putaran 2: pencarian web (cadangan)
    if len(acc.chosen) < NUM_DAYS:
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
        seen_urls = set()
        for rnd in rounds:
            if len(acc.chosen) >= NUM_DAYS:
                break
            print(
                f"   🔁 Web '{rnd['name']}' (butuh {NUM_DAYS - len(acc.chosen)} topik lagi)"
            )
            queries = _web_queries(is_urban, areas_pool, brand_cfg)
            blocked = acc.mem + [c["judul"] for c in acc.chosen]
            pool = _collect_pool(
                tavily_client,
                queries,
                rnd["domains"],
                blocked,
                acc.mem,
                seen_urls,
                rnd["min_score"],
                rnd["depth"],
                rnd["max_results"],
                rnd["pool_target"],
            )
            print(f"   📦 Pool '{rnd['name']}': {len(pool)} kandidat.")
            props = _select_topics(
                brand_name,
                persona,
                engine_name,
                pool,
                acc.mem,
                need - len(acc.chosen) + 3,
            )
            added = _screen_and_accept(acc, props, need - len(acc.chosen))
            acc.notes.append(
                f"web {rnd['name']}: pool {len(pool)}, {len(added)} diterima"
            )

    # ---- Putaran 3: bank cadangan
    if len(acc.chosen) < NUM_DAYS and USE_EMERGENCY_BANK:
        bank = list(URBAN_EMERGENCY_BANK if is_urban else TECH_EMERGENCY_BANK)
        random.shuffle(bank)
        print(
            f"   🛟 Masih kurang {NUM_DAYS - len(acc.chosen)}; memakai bank cadangan."
        )
        for judul in bank:
            if len(acc.chosen) >= NUM_DAYS:
                break
            ent_b = _bank_entity(judul)
            p = {
                "cand": {
                    "topik": judul,
                    "fakta_awal": "",
                    "sumber_awal": "",
                    "score": 0.0,
                    "domain": "",
                },
                "judul": judul,
                "entitas": ent_b,
                "keluarga": "",
                "wilayah": _infer_story_region(judul, ent_b) if is_urban else "",
                "negara": "",
                "format": "" if is_urban else _infer_format(judul),
                "query": judul,
                "restrict": False,
                "bank": True,
            }
            if acc.accept(p) is None:
                print(f"      🛟 Bank: {judul}")

    return acc.chosen, all_domains, acc.notes


def _alert(tg_token, tg_chat, text):
    if DRY_RUN:
        return
    try:
        tg_bot.send_text_message(tg_token, tg_chat, text)
    except Exception:
        pass


def _plan_dates(brand_id: str, start_date: date) -> tuple:
    """Daftar tanggal bebas dalam jendela NUM_DAYS (tanggal yang sudah punya ide
    non-pending, mis. 'written', tidak ditimpa)."""
    window = [(start_date + timedelta(days=i)).isoformat() for i in range(NUM_DAYS)]
    rows = (
        db.supabase.table("content_ideas")
        .select("tanggal_rencana, status")
        .eq("brand_id", brand_id)
        .in_("tanggal_rencana", window)
        .neq("status", "pending")
        .execute()
        .data
        or []
    )
    taken = {str(r["tanggal_rencana"]) for r in rows}
    return window, [d for d in window if d not in taken]


def main():
    global NUM_DAYS
    mode = " [DRY-RUN]" if DRY_RUN else ""
    print(f"🕵️ [RESEARCHER] Memulai riset (ideasi + memori){mode}...")

    # 'this_week' = dari HARI INI sampai MINGGU pekan ini (sesuai label di workflow).
    # Dilewati bila NUM_DAYS atau PLAN_START_DATE diatur eksplisit.
    if (
        os.environ.get("PLAN_MODE", "").strip() == "this_week"
        and not os.environ.get("NUM_DAYS")
        and not os.environ.get("PLAN_START_DATE")
    ):
        NUM_DAYS = 7 - db.today_local().weekday()  # Senin=7 ... Minggu=1

    start_date = get_start_date()
    print(f"📅 Target: {NUM_DAYS} hari mulai {start_date.isoformat()}.")

    brands = db.get_active_brands()
    if not brands:
        return

    tavily_client = _get_tavily()
    if not tavily_client:
        print("❌ TAVILY_API_KEY tidak ditemukan.")
        return

    # Tanpa Gemini, ideasi/seleksi/ringkasan mustahil jalan. Berhenti KERAS + beri tahu,
    # jangan diam-diam jatuh ke bank cadangan dengan fakta mentah.
    if not _api_keys:
        print(
            "❌ GEMINI_API_KEY tidak terbaca di environment. Tambahkan GEMINI_API_KEY "
            "(dan _2.._4) ke blok env langkah researcher di workflow. Riset dibatalkan."
        )
        for b in brands:
            _alert(
                b["tg_bot_token"],
                b["tg_chat_id"],
                f"🚨 <b>Riset DIBATALKAN ({b['brand_name']})</b>\n"
                "GEMINI_API_KEY tidak terbaca di workflow researcher. "
                "Tambahkan secret Gemini ke blok env langkah researcher.",
            )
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

        # 0. Memori: gagal baca = berhenti (jangan meriset tanpa ingatan)
        try:
            memory = _load_memory(brand_id, start_date.isoformat())
        except Exception as e:
            print(f"   ❌ Gagal memuat memori topik: {e}")
            _alert(
                tg_token,
                tg_chat,
                f"🚨 <b>Riset DIBATALKAN ({brand_name})</b>\n"
                f"Gagal membaca riwayat topik: {str(e)[:150]}",
            )
            continue
        print(
            f"   🧠 Memori: {len(memory['labels'])} subjek "
            f"({len(memory['recent_families'])} keluarga sedang istirahat)."
        )

        window, free_dates = _plan_dates(brand_id, start_date)
        region_targets = (
            _story_region_targets(free_dates or window)
            if engine_name == "urban_stories"
            else (0, 0)
        )
        if engine_name == "urban_stories":
            print(
                f"   \U0001f30f Kuota Wilayah Target: {region_targets[0]} hari Asia Tenggara + "
                f"{region_targets[1]} hari Global"
            )

        # 1-2. Ideasi + seleksi
        chosen, all_domains, notes = _discover_topics(
            tavily_client,
            engine_name,
            brand_name,
            brand.get("persona_prompt", ""),
            memory,
            db.get_brand_config(brand),
            region_targets=region_targets,
        )
        print("   🔎 Diagnosis: " + " | ".join(notes))
        if not chosen:
            print("   ❌ Tidak ada topik, brand dilewati.")
            _alert(
                tg_token,
                tg_chat,
                f"🚨 <b>Riset GAGAL ({brand_name})</b>\n"
                "Tidak ada topik yang lolos. Konten 7 hari ke depan perlu diisi manual.",
            )
            continue

        # 3. Fakta mendalam + ringkasan; kunci 1 slot wawasan_ekstra + sisanya keseharian
        ideas, bank_used, overflow = [], [], []
        ekstra_done, harian_done = 0, 0
        target_days = len(free_dates) if free_dates else NUM_DAYS
        max_harian = max(1, target_days - MAX_WAWASAN_EKSTRA) if (engine_name != "urban_stories" and target_days >= 5) else target_days
        ordered_chosen = (
            [it for it in chosen if it.get("format") == "wawasan_ekstra"]
            + [it for it in chosen if it.get("format") != "wawasan_ekstra"]
            if (engine_name != "urban_stories" and target_days >= 5)
            else list(chosen)
        )

        for fallback_mode in (False, True):
            if len(ideas) >= target_days:
                break
            pool = (
                ordered_chosen
                if not fallback_mode
                else [it for it in overflow if it.get("format") != "wawasan_ekstra"]
                + [it for it in overflow if it.get("format") == "wawasan_ekstra"]
            )
            if fallback_mode and pool:
                print(
                    f"   [FALLBACK] Slot kurang ({len(ideas)}/{target_days}); "
                    f"mengisi sisa dari {len(pool)} kandidat overflow."
                )
            for item in pool:
                if len(ideas) >= target_days:
                    break
                is_ekstra = item.get("format") == "wawasan_ekstra"
                if not fallback_mode and engine_name != "urban_stories" and target_days >= 5:
                    if is_ekstra and ekstra_done >= MAX_WAWASAN_EKSTRA:
                        overflow.append(item)
                        continue
                    if not is_ekstra and harian_done >= max_harian:
                        overflow.append(item)
                        continue

                topik = item["judul"]
                label_slot = " [WAWASAN EKSTRA]" if is_ekstra else ""
                print(f"   🔍 Mendalami: '{topik[:50]}'{label_slot}{' [BANK]' if item.get('bank') else ''}")
                try:
                    qy = item.get("query") or topik
                    # Sumber berkualitas dulu (whitelist); hanya bila kurang baru tanpa batas domain.
                    raw_texts, sumber_urls = _gather_facts(
                        tavily_client, qy, item["cand"], all_domains
                    )
                    if not item.get("restrict") and sum(len(t) for t in raw_texts) < MIN_FACT_CHARS:
                        print("      ↪️ Sumber whitelist kurang; mencoba tanpa batas domain.")
                        raw_texts, sumber_urls = _gather_facts(
                            tavily_client, qy, item["cand"], None
                        )
                    if not raw_texts or sum(len(t) for t in raw_texts) < MIN_FACT_CHARS:
                        print("      ⏭️ Fakta tidak cukup, topik dilewati (diganti cadangan).")
                        continue

                    print("      🧠 Merangkum...")
                    if engine_name == "urban_stories":
                        src_sample = f"{topik} {item.get('negara', '')} {' '.join(raw_texts)[:2500]}"
                        has_sea = bool(_SEA_KEYWORDS_RE.search(src_sample))
                        if item.get("wilayah") == "global" and has_sea:
                            print("      \u23ed\ufe0f Sumber mengarah ke Asia Tenggara padahal slot Global, dilewati.")
                            continue
                        if item.get("wilayah") == "asia_tenggara" and not has_sea:
                            print("      \u23ed\ufe0f Tidak ditemukan penanda lokasi Asia Tenggara pada sumber, dilewati.")
                            continue

                    fakta_inti = _summarize_with_gemini(topik, raw_texts)
                    idea = {
                        "brand_id": brand_id,
                        "tanggal_rencana": None,
                        "kategori": kategori,
                        "topik_kasar": topik,
                        "fakta_inti": fakta_inti,
                        "sumber_urls": list(dict.fromkeys(u for u in sumber_urls if u)),
                        "status": "pending",
                        "entitas": item["entitas"],
                        "keluarga": item.get("keluarga", ""),
                        "_wilayah": item.get("wilayah", ""),
                        "_negara": item.get("negara", ""),
                    }
                    ideas.append(idea)
                    if is_ekstra:
                        ekstra_done += 1
                    else:
                        harian_done += 1
                    if item.get("bank"):
                        bank_used.append(topik)
                    print("      ✅ Berhasil.")
                except Exception as e:
                    print(f"      ❌ Gagal: {e}")

        if not ideas:
            print("   ❌ Semua pendalaman gagal, brand dilewati.")
            _alert(
                tg_token,
                tg_chat,
                f"🚨 <b>Riset GAGAL ({brand_name})</b>\nSemua pendalaman fakta gagal.",
            )
            continue

        # Tanggal: hanya hari yang belum punya ide non-pending; hari kosong di ujung.
        if engine_name == "urban_stories":
            sea_pool = [i for i in ideas if i.get("_wilayah") == "asia_tenggara"]
            glob_pool = [i for i in ideas if i.get("_wilayah") != "asia_tenggara"]
            random.shuffle(sea_pool)
            random.shuffle(glob_pool)
            sea_cats = ["urban_legend", "mitos_lokal", "true_mystery", "kasus_hilang"]
            glob_cats = ["true_mystery", "kasus_hilang", "urban_legend", "fenomena_aneh"]
            sea_ci, glob_ci = 0, 0
            assigned = []
            unfilled_dates = []
            for d in free_dates:
                reg = _story_region_for_date(d)
                if reg == "asia_tenggara" and sea_pool:
                    picked = sea_pool.pop(0)
                    picked["tanggal_rencana"] = d
                    picked["kategori"] = sea_cats[sea_ci % len(sea_cats)]
                    sea_ci += 1
                    assigned.append(picked)
                elif reg == "global" and glob_pool:
                    picked = glob_pool.pop(0)
                    picked["tanggal_rencana"] = d
                    picked["kategori"] = glob_cats[glob_ci % len(glob_cats)]
                    glob_ci += 1
                    assigned.append(picked)
                else:
                    unfilled_dates.append(d)
            leftovers = sea_pool + glob_pool
            for d in unfilled_dates:
                if not leftovers:
                    break
                picked = leftovers.pop(0)
                picked["tanggal_rencana"] = d
                assigned.append(picked)
            ideas = assigned
            assigned_set = {i["tanggal_rencana"] for i in ideas}
            missing = [d for d in free_dates if d not in assigned_set]
        else:
            random.shuffle(ideas)
            ideas = ideas[: len(free_dates)]
            for idea, d in zip(ideas, free_dates):
                idea["tanggal_rencana"] = d
            missing = free_dates[len(ideas) :]
        if missing:
            print(f"   ⚠️ Hari belum terisi: {', '.join(missing)}")

        # 4. Simpan
        if DRY_RUN:
            print("   🧪 DRY-RUN: tidak menulis ke DB/Telegram. Hasil:")
            for idea in sorted(ideas, key=lambda i: i["tanggal_rencana"]):
                d_obj = date.fromisoformat(idea["tanggal_rencana"])
                hari_lbl = HARI_ID[d_obj.weekday()]
                reg_lbl = (
                    f"[{REGION_LABELS.get(idea.get('_wilayah'), '')}"
                    f"{' - ' + idea['_negara'] if idea.get('_negara') else ''}] "
                    if engine_name == "urban_stories" and idea.get("_wilayah")
                    else ""
                )
                print(
                    f"      {idea['tanggal_rencana']} ({hari_lbl}) {reg_lbl}{idea['topik_kasar']}"
                    f"   <{idea['entitas']} | {idea['keluarga'] or '-'} | {idea['kategori']}>"
                )
            if bank_used:
                print(f"      (dari bank cadangan: {bank_used})")
            continue

        try:
            dates = [i["tanggal_rencana"] for i in ideas]
            # HANYA hapus ide 'pending'; ide 'written' adalah riwayat dan tidak boleh hilang.
            db.supabase.table("content_ideas").delete().eq("brand_id", brand_id).eq(
                "status", "pending"
            ).in_("tanggal_rencana", window).execute()

            internal_keys = ("_wilayah", "_negara")
            if _COLS_OK:
                rows = [
                    {k: v for k, v in i.items() if k not in internal_keys}
                    for i in ideas
                ]
            else:
                rows = [
                    {
                        k: v
                        for k, v in i.items()
                        if k not in ("entitas", "keluarga") + internal_keys
                    }
                    for i in ideas
                ]
            try:
                db.supabase.table("content_ideas").insert(rows).execute()
            except Exception as e_ins:
                if _COLS_OK and ("entitas" in str(e_ins) or "keluarga" in str(e_ins)):
                    rows = [
                        {k: v for k, v in i.items() if k not in ("entitas", "keluarga")}
                        for i in ideas
                    ]
                    db.supabase.table("content_ideas").insert(rows).execute()
                else:
                    raise
            print(f"   ✅ {len(ideas)} ide disimpan untuk {', '.join(sorted(dates))}.")

            schedule_lines = []
            for idea in sorted(ideas, key=lambda i: i["tanggal_rencana"]):
                d_obj = date.fromisoformat(idea["tanggal_rencana"])
                hari_lbl = HARI_ID[d_obj.weekday()]
                reg_badge = (
                    f"<i>[{REGION_LABELS.get(idea.get('_wilayah'), '')}]</i> "
                    if engine_name == "urban_stories" and idea.get("_wilayah")
                    else ""
                )
                schedule_lines.append(
                    f"\u2022 <b>{hari_lbl}, {idea['tanggal_rencana']}</b>: {reg_badge}{idea['topik_kasar']}"
                )
            msg = (
                f"\U0001f575\ufe0f <b>Riset Selesai ({brand_name})</b>\n"
                f"{len(ideas)} topik siap:\n\n" + "\n".join(schedule_lines)
            )
            if not _COLS_OK:
                msg += "\n⚠️ Kolom entitas/keluarga belum dimigrasi (memori kurang akurat)."
            if bank_used:
                msg += f"\n🛟 {len(bank_used)} topik dari bank cadangan: " + "; ".join(
                    bank_used
                )
                msg += "\n🔎 " + " | ".join(notes)[:600]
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
