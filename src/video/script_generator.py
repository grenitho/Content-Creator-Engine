# src/video_script_generator.py
import os
import re
import time
import difflib
from typing import Optional
from google import genai
from google.genai import types
from . import schema as video_schema

api_key = os.environ.get("GEMINI_API_KEY")
api_key_2 = os.environ.get("GEMINI_API_KEY_2")
api_key_3 = os.environ.get("GEMINI_API_KEY_3")
api_key_4 = os.environ.get("GEMINI_API_KEY_4")
_api_keys = [k for k in (api_key, api_key_2, api_key_3, api_key_4) if k]
_current_key_idx = 0

if not _api_keys:
    raise ValueError("GEMINI_API_KEY tidak diset!")


def _get_client():
    global _current_key_idx
    return genai.Client(api_key=_api_keys[_current_key_idx])


MODEL_NAME = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"

SYSTEM_PROMPT = """Kamu adalah penulis naskah video pendek 9:16 berdaya retensi tinggi untuk akun "{brand_name}".
KARAKTER BRAND (WAJIB DIPATUHI):
{persona_prompt}

Tugasmu: Ubah DATA FAKTA menjadi naskah video vertikal 9:16 berdurasi 45-65 detik yang membuat penonton betah menonton sampai detik terakhir.

STRUKTUR ALUR CERITA & RETENSI (WAJIB):
1. Total 7-10 adegan, total seluruh kata VO MAKSIMAL 155 kata (agar durasi video tidak melewati batas render).
2. Adegan 1 (Thumb-Stopper Hook, 0-4 detik):
   - Tulis 2 kalimat pendek yang langsung melempar paradoks, kejadian nyata spesifik, atau kontradiksi yang memicu rasa penasaran (curiosity gap).
   - DILARANG membuka dengan basa-basi ("Halo guys", "Tahukah kamu", "Pernahkah kalian", "Di video kali ini").
   - Field `hook.line1` (2-4 kata KAPITAL) dan `hook.line2` (2-5 kata KAPITAL) harus kontras & memancing mata berhenti scroll.
3. Adegan 2-3 (Setup & Konflik/Kronologi):
   - Bangun konteks secara cepat dan konkret agar penonton merasa topik ini dekat atau menegangkan.
4. Adegan 4 atau 5 (Mid-Video Re-Hook â€” Titik Balik):
   - Sisipkan kalimat pembalik arah / pengungkit rasa penasaran baru di tengah video (misal: "Tapi keanehannya justru baru mulai di titik ini." atau "Namun ada satu bagian tersembunyi yang jarang disadari.") sebelum masuk ke penjelasan inti.
5. Adegan 6 s.d. Sebelum Akhir (Klimaks / Aha! Moment):
   - Ungkap inti mekanisme atau puncak misteri dari DATA FAKTA dengan ritme kalimat pendek yang mudah dicerna telinga.
6. Adegan Terakhir (Penutup Tajam + CTA):
   - 1 kalimat kesimpulan/pertanyaan pemicu komentar + 1 kalimat ajakan "Follow" yang natural.

ATURAN KERAS:
1. Satu adegan maksimal 2-3 kalimat pendek (maks 15 kata per kalimat). Tiap kalimat WAJIB diakhiri titik (.), tanya (?), atau seru (!).
2. DILARANG mengarang fakta/angka baru. Gunakan HANYA yang ada di DATA FAKTA.
3. Prompt gambar dalam bahasa Inggris. DILARANG menyuruh AI menggambar teks/angka/logo.
4. DILARANG MENGGUNAKAN EMOJI dalam bentuk apapun.
5. Sisipkan minimal 1 kata kunci SEO utama di dalam teks adegan 1 atau 2.

ATURAN VISUAL (SANGAT PENTING):
- JANGAN PERNAH menyuruh AI menggambar orang, karakter, wajah, pria tua, atau sosok apapun di `prompt_gambar`.
- Fokuskan gambar pada OBJEK, LINGKUNGAN, atau SIMBOL. Contoh: "a close-up of a glowing microwave", "a dark alleyway with a single streetlight", "a vintage compass on a wooden table".
- Gunakan sudut pandang sinematik. Kosongkan area bawah untuk teks (subtitle).

ATURAN EFEK KAMERA (FX):
- Adegan 1 WAJIB diisi field `fx`: "hook" (kamera bergetar keras untuk memancing perhatian).
- Jika adegan berisi cerita horor, kejadian menegangkan, atau fakta mengejutkan, isi field `fx`: "vib" (kamera bergetar halus).
- Untuk adegan penjelasan biasa, BIARKAN field `fx` kosong (null).

GAYA HARI INI: {style_name} (Format: {format_name})
"""


def _validate_numbers(script: video_schema.VideoScript, fakta_inti: list) -> list:
    def extract_numbers(text):
        text = re.sub(r"\.(?=\d{3})", "", text)
        results = set()
        for m in re.finditer(
            r"(\d+(?:,\d+)?)\s*(juta|miliar|triliun|ribu|persen)?", text.lower()
        ):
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

    errors = []
    fakta_blob = " ".join(fakta_inti)
    angka_sah = extract_numbers(fakta_blob)

    for i, sc in enumerate(script.scenes, 1):
        angka_asing = extract_numbers(sc.text) - angka_sah
        if angka_asing:
            errors.append(f"Adegan {i} memuat angka asing: {angka_asing}")
    return errors


# ==========================================
# ART DIRECTOR: PROMPT GAMBAR YANG SESUAI NASKAH (tahap 2)
# ==========================================
VISUAL_MIN_WORDS = int(os.environ.get("VIDEO_SCENE_MIN_WORDS") or "45")
VISUAL_MAX_WORDS = int(os.environ.get("VIDEO_SCENE_MAX_WORDS") or "120")
VISUAL_SIMILARITY_LIMIT = 0.7
VISUAL_CORE_RATIO = 0.5
VISUAL_FIELD_MIN = {
    "subjek": 9,
    "detail": 7,
    "aksi": 6,
    "komposisi": 6,
    "latar": 5,
    "kamera": 4,
    "cahaya": 4,
}
_VAGUE_WORDS = re.compile(
    r"\b(?:beautiful|stunning|amazing|gorgeous|awesome|masterpiece|best quality|high quality|"
    r"ultra[- ]?detailed|highly detailed|4k|8k|hd|trending on artstation)\b",
    re.IGNORECASE,
)

VISUAL_PROFILES = {
    "story": {
        "label": "misteri / urban legend",
        "style": (
            "analog 35mm film photograph, found footage horror aesthetic, heavy film grain, "
            "desaturated muted color palette, low-key lighting, deep shadows, thick fog, "
            "slight vignette, shot from a distance"
        ),
    },
    "tech": {
        "label": "teknologi edukasi",
        "style": (
            "realistic editorial photograph, true-to-life colors and textures, "
            "shallow depth of field, documentary feel"
        ),
    },
}
VISUAL_KINDS_TECH = {
    "foto": "realistic editorial photograph, true-to-life colors and textures, shallow depth of field, documentary feel",
    "cutaway": "photorealistic 3D cutaway render, crisp technical detail",
    "skema": "clean flat technical schematic illustration, simple bold shapes, uncluttered",
    "proses": "clear isometric 3D process illustration, uncluttered",
}
VIDEO_TAIL = (
    ", vertical 9:16, subject in the upper two thirds, empty dark lower third for subtitles, "
    "no people, no text, no numbers, no signs, no logos, no watermarks"
)

_STORY_HINT = re.compile(
    r"misteri|horor|urban|legenda|storyteller|dokumenter|angker|kutukan", re.IGNORECASE
)
_PEOPLE_WORDS = re.compile(
    r"\b(?:person|people|man|men|woman|women|child|children|boy|girl|face|faces|hands?|silhouettes?|"
    r"figures?|crowd|villagers?|hikers?|tourists?|scientists?|researchers?|workers?|elderly|humans?|bapak)\b",
    re.IGNORECASE,
)
_TEXT_WORDS = re.compile(
    r"\b(?:text|words?|letters?|labels?|captions?|typography|written|inscriptions?|subtitles?|signs?|"
    r"logos?|watermarks?|numbers?|digits?|markings)\b",
    re.IGNORECASE,
)
_INTI_STOP = {
    "with",
    "from",
    "that",
    "this",
    "over",
    "into",
    "above",
    "below",
    "near",
    "light",
}


def resolve_visual_profile(
    engine_profile: Optional[str], persona_prompt: str = ""
) -> str:
    """Pakai engine_profile brand bila diberikan; bila tidak, tebak dari persona (cadangan)."""
    if engine_profile in VISUAL_PROFILES:
        return engine_profile
    return "story" if _STORY_HINT.search(persona_prompt or "") else "tech"


def _norm_words(s: str) -> list:
    return re.sub(r"[^\w\s]", " ", (s or "").lower()).split()


def _vcore(s) -> str:
    return " ".join(
        p.strip()
        for p in (s.subjek, s.detail, s.aksi, s.komposisi, s.latar, s.kamera, s.cahaya)
        if p and p.strip()
    )


def _stem(w: str) -> str:
    return w[:-1] if len(w) >= 4 and w.endswith("s") and not w.endswith("ss") else w


def _inti_tokens(subjek_inti: str) -> list:
    words = re.findall(r"[a-z]+", (subjek_inti or "").lower())
    keep = [w for w in words if len(w) >= 4 and w not in _INTI_STOP] or words
    return [_stem(w) for w in keep]


def _validate_visuals(
    plan: "video_schema.VisualPlan", script: "video_schema.VideoScript"
) -> list:
    errors = []
    n = len(script.scenes)
    if len(plan.adegan) != n:
        return [
            f"Jumlah adegan {len(plan.adegan)}; harus TEPAT {n} (satu per adegan VO, urut)."
        ]

    for name, val, mx in (
        ("lokasi", plan.lokasi, 14),
        ("era_musim", plan.era_musim, 8),
        ("palet", plan.palet, 10),
    ):
        if not (val or "").strip():
            errors.append(f"{name} wajib diisi.")
        elif len(val.split()) > mx:
            errors.append(
                f"{name} terlalu panjang ({len(val.split())} kata); maksimal {mx}."
            )
    if not (plan.subjek_inti or "").strip():
        errors.append("subjek_inti wajib diisi.")

    tokens = _inti_tokens(plan.subjek_inti)
    cores, inti_count = [], 0
    allscenes = [
        (f"Adegan {i}", s, script.scenes[i - 1].text)
        for i, s in enumerate(plan.adegan, 1)
    ]
    allscenes.append(("Cover", plan.cover, None))
    for label, s, vo in allscenes:
        core = _vcore(s)
        w = len(core.split())
        thin = [
            f"{f} ({len((getattr(s, f) or '').split())}/{m})"
            for f, m in VISUAL_FIELD_MIN.items()
            if len((getattr(s, f) or "").split()) < m
        ]
        if thin:
            errors.append(
                f"{label} kurang detail pada bidang: {', '.join(thin)} (kata/minimal). Perkaya dengan bahan, warna, posisi, jumlah."
            )
        elif w < VISUAL_MIN_WORDS:
            errors.append(
                f"{label} terlalu singkat ({w} kata); minimal {VISUAL_MIN_WORDS} kata gabungan."
            )
        elif w > VISUAL_MAX_WORDS:
            errors.append(
                f"{label} terlalu panjang ({w} kata); maksimal {VISUAL_MAX_WORDS}."
            )
        if _VAGUE_WORDS.search(core):
            errors.append(
                f"{label} memuat kata pengisi ('beautiful', 'high quality', '4k', dst). Ganti dengan deskripsi visual konkret."
            )
        if _PEOPLE_WORDS.search(core):
            errors.append(
                f"{label} memuat manusia/tangan/siluet. Aturan akun: tanpa sosok apa pun; tampilkan objek/lingkungan."
            )
        if _TEXT_WORDS.search(core):
            errors.append(
                f"{label} meminta tulisan/angka/tanda/logo di gambar. Model gambar tidak bisa menulis; ganti visual murni."
            )
        kata = [k.strip() for k in s.kata_wajib if k and k.strip()]
        low = core.lower()
        if len(kata) < 2:
            errors.append(f"{label}: kata_wajib minimal 2 kata benda Inggris.")
        else:
            missing = [k for k in kata if k.lower().split()[0] not in low]
            if missing:
                errors.append(
                    f"{label}: kata_wajib {missing} harus benar-benar tertulis di subjek/aksi/latar."
                )
        if vo is not None:
            q = _norm_words(s.kutipan)
            vo_text = " ".join(_norm_words(vo))
            if len(q) < 2 or " ".join(q) not in vo_text:
                errors.append(
                    f"{label}: `kutipan` harus 2-5 kata berurutan yang DISALIN PERSIS dari teks VO adegan itu "
                    f'("{vo[:70]}..."), dan gambar harus menggambarkan bagian narasi tersebut.'
                )
        if s.tampilkan_inti or label == "Cover":
            if label != "Cover":
                inti_count += 1
            if tokens and not any(t in low for t in tokens):
                errors.append(
                    f"{label}: tampilkan_inti=true tetapi subjek_inti ({plan.subjek_inti}) tidak tertulis di gambar."
                )
        for j, prev in enumerate(cores, 1):
            if (
                difflib.SequenceMatcher(None, low, prev.lower()).ratio()
                > VISUAL_SIMILARITY_LIMIT
            ):
                errors.append(
                    f"{label} terlalu mirip adegan {j}; ubah subjek dan sudut kamera."
                )
                break
        cores.append(core)

    structural = []
    need = max(1, int(n * VISUAL_CORE_RATIO + 0.999))
    if inti_count < need:
        structural.append(
            f"subjek_inti hanya tampil di {inti_count}/{n} adegan; minimal {need} (set tampilkan_inti=true dan gambarkan)."
        )
    if n and not plan.adegan[0].tampilkan_inti:
        structural.append("Adegan 1 (hook) wajib menampilkan subjek_inti.")
    return (structural + errors)[:6]


def _build_visual_prompt(
    script, topik, fakta_inti, brand_name, profile_key, feedback=""
) -> str:
    prof = VISUAL_PROFILES[profile_key]
    vo = "\n".join(
        f"{i}. {sc.text}" + (" [HOOK]" if i == 1 else "")
        for i, sc in enumerate(script.scenes, 1)
    )
    fakta = "\n".join(f"- {f}" for f in fakta_inti[:12])
    kind_rule = (
        "9. jenis_visual pilih per adegan: foto = benda/situasi nyata; cutaway = potongan bagian dalam; skema = prinsip "
        "atau alur sederhana tanpa teks; proses = urutan langkah berbentuk ilustrasi isometrik. Konsep abstrak "
        "(sudut, aliran, perbandingan) paling jelas lewat skema/cutaway. Variasikan; jangan semuanya foto."
        if profile_key == "tech"
        else '9. jenis_visual selalu "foto" untuk akun ini.'
    )
    return f"""Kamu ART DIRECTOR video pendek vertikal 9:16 untuk akun "{brand_name}" ({prof['label']}).
Tiap adegan VO tampil sebagai SATU gambar layar penuh selama kalimatnya dibacakan. Tulis adegan gambar
(untuk model text-to-image) yang SESUAI HARFIAH dengan narasinya.

TOPIK: {topik}

FAKTA (sumber detail visual: lokasi, bentuk, warna, bahan, kejadian):
{fakta}

NARASI ({len(script.scenes)} adegan):
{vo}

GAYA RENDER AKUN (SUDAH ditambahkan otomatis oleh kode; JANGAN menulisnya ulang, dan palet harus selaras dengannya):
{prof['style']}

LANGKAH 1 - BIBLE VISUAL (satu untuk seluruh video, agar semua gambar berkesinambungan):
- subjek_inti: fenomena/objek/tempat inti cerita yang harus sering terlihat (spesifik, Inggris).
- lokasi: lokasi nyata + ciri lanskap/arsitektur dari FAKTA. era_musim. palet.

LANGKAH 2 - tiap adegan, TEPAT {len(script.scenes)} item urut, plus cover:
1. `kutipan` = 2-5 kata berurutan yang DISALIN PERSIS dari teks VO adegan itu; gambar HARUS menggambarkan bagian narasi itu.
2. Narasi berisi angka/tahun/statistik/nama lembaga -> pilih VISUAL PADANAN yang nyata dan terkait subjek_inti
   (kondisi pada era itu, alat ukur/lokasi yang disebut, jejak kejadian). DILARANG benda acak yang tidak disebut
   narasi (kontainer, pondok, jalan kosong, dan sebagainya).
3. subjek_inti tampil (tampilkan_inti=true, dan tertulis di gambar) di MINIMAL separuh adegan; WAJIB di adegan 1 dan cover.
4. Lokasi, era, dan palet konsisten di semua adegan (kontinuitas).
5. TANPA manusia, wajah, tangan, atau siluet. TANPA tulisan/angka/tanda/logo di gambar.
6. Tiap adegan beda sudut kamera dan komposisi. Subjek di sepertiga atas/tengah; sepertiga bawah gelap dan kosong untuk subtitle.
7. TINGKAT DETAIL. Isi TUJUH bidang, masing-masing sekurang-kurangnya sepanjang yang diminta:
   subjek (>=9 kata: objek utama + bentuk, bahan, warna), detail (>=7 kata: tekstur, keausan, kilap, warna spesifik, jumlah),
   aksi (>=6 kata), komposisi (>=6 kata: depan/tengah/belakang, kiri/kanan, ruang kosong), latar (>=5 kata),
   kamera (>=4 kata: sudut + lensa), cahaya (>=4 kata: arah + warna + kualitas). Total {VISUAL_MIN_WORDS}-{VISUAL_MAX_WORDS} kata Inggris.
   Pakai deskripsi yang bisa DILIHAT; DILARANG kata pengisi ("beautiful", "stunning", "high quality", "4k", "masterpiece").
8. kata_wajib: 2-4 kata benda Inggris dari subjek yang harus terlihat, dan harus tertulis di subjek/aksi/latar.
{kind_rule}

CONTOH FORMAT (topik lain, JANGAN disalin; hanya menunjukkan tingkat detail yang diharapkan):
subjek: "a cutaway turbocharger with a polished aluminum compressor wheel on the left and a dark cast-iron turbine housing on the right"
detail: "machined metal with fine concentric tooling marks, a faint blue-gold heat discoloration on the turbine side"
aksi: "a translucent stream of hot exhaust gas swirls into the turbine while cooler air spirals out of the compressor"
komposisi: "the shaft assembly centered in the upper two thirds with the compressor sharp and the turbine softly blurred behind it"
latar: "a clean dark engineering workshop bench with a blurred engine block far behind"
kamera: "three-quarter view, 85mm lens, shallow depth of field"
cahaya: "warm key light from the left, cool rim light from behind, soft specular highlights on the metal"
{feedback}
Kembalikan JSON VisualPlan."""


def _vsentence(p: str) -> str:
    p = (p or "").strip().rstrip(".,; ")
    return (p[0].upper() + p[1:] + ".") if p else ""


def _compose_visual_prompt(s, plan, profile_key) -> str:
    ctx = ", ".join(
        x.strip().rstrip(".,; ")
        for x in (plan.lokasi, plan.era_musim, plan.palet)
        if x and x.strip()
    )
    parts = [
        _vsentence(s.subjek),
        _vsentence(s.detail),
        _vsentence(s.aksi),
        _vsentence(s.komposisi),
        _vsentence("Setting: " + s.latar) if (s.latar or "").strip() else "",
        _vsentence("Camera: " + s.kamera) if (s.kamera or "").strip() else "",
        _vsentence("Lighting: " + s.cahaya) if (s.cahaya or "").strip() else "",
        _vsentence("Context: " + ctx) if ctx else "",
    ]
    style = VISUAL_PROFILES[profile_key]["style"]
    if profile_key == "tech":
        style = VISUAL_KINDS_TECH.get(
            getattr(s, "jenis_visual", "foto"), VISUAL_KINDS_TECH["foto"]
        )
    return (
        " ".join(p for p in parts if p)
        + f" {style[0].upper() + style[1:]}"
        + VIDEO_TAIL
    )


def _safe_fallback_prompt(draft: str, topik: str, profile_key: str) -> str:
    d = (draft or "").strip().rstrip(".,; ")
    if d and not (_PEOPLE_WORDS.search(d) or _TEXT_WORDS.search(d)):
        base = d
    else:
        base = f"A cinematic establishing shot of the location and phenomenon behind {topik}, wide framing"
    return f"{base}, {VISUAL_PROFILES[profile_key]['style']}{VIDEO_TAIL}"


def _call_json(prompt, schema, temperature=0.5, system_instruction=None):
    global _current_key_idx
    for _ in range(max(2, len(_api_keys) * 2)):
        try:
            client = _get_client()
            resp = client.models.generate_content(
                model=MODEL_NAME,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    response_schema=schema,
                    temperature=temperature,
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(
                        disable=True
                    ),
                ),
            )
            return resp.text
        except Exception as e:
            print(f"   Gemini (art director) gagal: {str(e)[:100]}")
            time.sleep(3)
            if len(_api_keys) > 1:
                _current_key_idx = (_current_key_idx + 1) % len(_api_keys)
    return None


def _apply_visual_direction(
    script, brand_name, persona_prompt, topik, fakta_inti, engine_profile=None
):
    profile_key = resolve_visual_profile(engine_profile, persona_prompt)
    print(f"   Art director visual (profil: {profile_key})...")

    feedback, valid, last = "", None, None
    for attempt in range(3):
        text = _call_json(
            _build_visual_prompt(
                script, topik, fakta_inti, brand_name, profile_key, feedback
            ),
            video_schema.VisualPlan,
        )
        if not text:
            continue
        try:
            plan = video_schema.VisualPlan.model_validate_json(text)
        except Exception as e:
            print(f"   Art director: JSON tidak valid ({str(e)[:80]}).")
            continue
        last = plan
        errors = _validate_visuals(plan, script)
        if errors:
            print(
                f"   Art director: validasi gagal (percobaan {attempt + 1}/3): {errors[0]}"
            )
            feedback = (
                "\nPERBAIKAN WAJIB (dari percobaan sebelumnya):\n"
                + "\n".join(f"- {e}" for e in errors)
                + "\n"
            )
            continue
        valid = plan
        break

    plan = valid or last
    n = len(script.scenes)
    if plan is None or len(plan.adegan) != n:
        print("   Art director gagal; memakai prompt draf yang dibersihkan.")
        for sc in script.scenes:
            sc.prompt_gambar = _safe_fallback_prompt(
                sc.prompt_gambar, topik, profile_key
            )
        script.prompt_cover = _safe_fallback_prompt(
            script.prompt_cover, topik, profile_key
        )
        return script

    def unsafe(s):
        c = _vcore(s)
        return bool(_PEOPLE_WORDS.search(c) or _TEXT_WORDS.search(c))

    for i, (sc, vs) in enumerate(zip(script.scenes, plan.adegan), 1):
        if unsafe(vs):
            print(f"   Adegan {i} diganti prompt aman (masih melanggar aturan).")
            sc.prompt_gambar = _safe_fallback_prompt(
                sc.prompt_gambar, topik, profile_key
            )
        else:
            sc.prompt_gambar = _compose_visual_prompt(vs, plan, profile_key)
    if unsafe(plan.cover):
        script.prompt_cover = _safe_fallback_prompt(
            script.prompt_cover, topik, profile_key
        )
    else:
        script.prompt_cover = _compose_visual_prompt(plan.cover, plan, profile_key)
    mode = "OK" if valid else "DENGAN PENGGANTIAN AMAN"
    print(
        f"   Art director selesai ({mode}); subjek inti: {plan.subjek_inti} | lokasi: {plan.lokasi}"
    )
    for i, sc in enumerate(script.scenes, 1):
        print(f"      [{i}] {sc.prompt_gambar[:105]}...")
    return script


_FIRST_PERSON = re.compile(r"\b(?:saya|aku|gue|gua|gw|kami)\b", re.IGNORECASE)
_FIRST_PERSON_OPENER = re.compile(
    r"(?:^|[.!?]\s+)(?:baru\s+(?:ngeh|tahu|tau|paham|sadar)|awalnya\s+(?:kira|mengira|sempat\s+mengira))\b",
    re.IGNORECASE,
)
_CLICHE_HOOK = re.compile(
    r"^(?:halo\s+guys|tahukah\s+kamu|pernahkah\s+(?:kamu|kalian|anda)|di\s+video\s+kali\s+ini|kali\s+ini\s+kita)\b",
    re.IGNORECASE,
)

TECH_VOICE_BLOCK = """
ATURAN NASKAH BAPAK GAPTEK - VERSI 1.0 (WAJIB DIPATUHI 100%)

1. IDENTITAS:
Kamu adalah Bapak Gaptek. Bukan guru, bukan dosen, bukan teknisi.
Kamu adalah bapak-bapak yang penasaran dan baru tahu fakta ini, lalu cerita ke tetangga di warung kopi.
Tujuan video: bikin orang awam berhenti scroll dan bilang "Kok bisa?" ? BUKAN bikin orang pintar.

2. DURASI & STRUKTUR WAJIB (30-45 DETIK, MAKSIMAL 120 KATA):
Urutan ini TIDAK BOLEH dibalik:
- [0-3 detik] HOOK - PARADOKS / BAHAYA: 1 kalimat saja, MAKSIMAL 12 kata. Format: [BENDA] + [HAL YANG TIDAK MASUK AKAL]. Dilarang mulai dengan "Pada tahun...", "Tahukah kamu...", "Halo guys...".
  Contoh BENAR: "Rem truk habis angin, truknya bukan blong, tapi mengunci."
- [3-10 detik] TEMPAT / BENDA: Sebutkan benda/mesin secara spesifik + WAJIB ada 1 angka (berat, kecepatan, tekanan, suhu, atau harga).
  Contoh: "Truk seberat 30 ton ini...", "Tekanannya sampai 5.000 psi..."
- [10-25 detik] KEJADIAN: Ceritakan 1 kejadian saja (siapa + apa yang terjadi). Jangan ceritakan 2-3 kejadian.
- [25-35 detik] KEJANGGALAN - "PADAHAL...": WAJIB ada 1 kalimat yang diawali kata "Padahal..." yang membalik logika awam. Tanpa kalimat ini, naskah dianggap GAGAL.
- [35-45 detik] PENUTUP - GANTUNG + LOOP: Jangan jelaskan sampai tuntas 100%. Sisakan 1 hal menggantung, tutup dengan 1 pertanyaan ("Menurutmu...?" / "Berani...?" / "Kamu pernah...?"), lalu diam 1 detik untuk efek loop.

3. ATURAN BAHASA:
- Bahasa Indonesia santai gaya ngobrol bapak-bapak, bukan bahasa buku.
- Jika ada istilah teknik, WAJIB dijelaskan dengan analogi dapur/jalanan/warung (maksimal 1 istilah teknik tanpa analogi).
- DILARANG KERAS memakai kata: "Bagaimana", "Alasan", "Sistem", "Fungsi", "Mekanisme" di dalam naskah.

4. ATURAN FAKTA:
- WAJIB memakai minimal 1 fakta inti dari riset. Jangan mengarang.
- Jika riset membantah mitos, judul dan naskah WAJIB mengikuti riset, bukan mitosnya.
- Dilarang melebih-lebihkan angka (jika riset bilang 1.500x, tulis 1.500x, bukan 10.000x).
- Dilarang menyimpulkan bahaya jika riset bilang aman.

5. LARANGAN KERAS:
- Benda kecil rumah tangga (saklar, router, pemantik kompor, gerigi kunci), tips HP/aplikasi/WA, berita kriminal/viral/lalu lintas.
- Menceritakan 2 topik dalam 1 video.
- Pembuka "Tahukah kamu..." / "Pada tahun..." dan penutup "Semoga bermanfaat" / "Jangan lupa follow".
- Penjelasan sampai tuntas tanpa sisa pertanyaan.

6. CHECKLIST QC INTERNAL (pastikan semua YA sebelum mengembalikan hasil):
- Apakah orang yang tidak peduli teknologi akan berhenti scroll di 3 detik pertama? (YA)
- Apakah ada kalimat "Padahal..." yang membalik logika? (YA)
- Apakah ada 1 pertanyaan menggantung di akhir yang bikin orang pengen komen? (YA)
"""

STORY_VOICE_BLOCK = """
GAYA NARASI KHUSUS URBAN STORIES / MISTERI - RUMUS H-T-K-J-P (WAJIB; mengalahkan instruksi umum durasi/jumlah adegan di atas):
- DURASI KETAT 30-45 DETIK (JANGAN LEBIH DARI 60 DETIK): tulis TEPAT 5 adegan (maksimal 6 adegan bila sangat perlu), total seluruh kata VO 70-100 kata (MAKSIMAL 115 kata).
- Sudut pandang narator dokumenter orang ketiga yang serius, atmosferik, dan mencekam.
- DILARANG kata ganti orang pertama (saya, aku, gue, kami) dan bahasa promosi wisata.

URUTAN 5 ADEGAN WAJIB (H - T - K - J - P):
1. H - HOOK (Adegan 1, detik 0-3):
   - Langsung hentikan scroll pakai salah satu dari 3 pola:
     * Pertanyaan Menakutkan + Tempat ("Kenapa tidak ada murid yang berani lewat koridor ini setelah magrib?")
     * Larangan ("Jangan pernah menjawab kalau kamu dipanggil di pasar ini.")
     * Fakta Mustahil ("Kapal ini sudah tenggelam lama, tapi penyelam masih mendengar ketukan dari dalam.")
   - DILARANG membuka dengan tahun ("Pada tahun 1970...", "Tahun 1960...").
2. T - TEMPAT (Adegan 2, detik 3-10):
   - Sebutkan lokasi spesifik dan detail nyata dari DATA FAKTA (nama tempat, kota/negara, atau bagian bangunan/jalur). Jangan umum seperti "di sebuah hutan".
   - Bila ada tahun penting, taruh di Adegan 2 atau 3, bukan di Adegan 1.
3. K - KEJADIAN (Adegan 3, detik 10-25):
   - Ceritakan SATU kejadian saja (Siapa + Ngapain + Apa yang terjadi). Jangan menambah cerita kedua.
4. J - KEJANGGALAN (Adegan 4, detik 25-35):
   - Bagian paling penting yang mengubah cerita biasa jadi misteri: gunakan kontras "Padahal...", "Tapi...", atau "Anehnya..." untuk menunjukkan kenapa kejadian itu tidak masuk akal.
5. P - PENUTUP + LOOP (Adegan 5, detik 35-40):
   - JANGAN beri kesimpulan dan JANGAN menjelaskan misterinya sampai tuntas.
   - Tutup dengan 1 pertanyaan terbuka yang memicu komentar (contoh: "Menurutmu, suara gamelan itu dari siapa?"). Biarkan 1 hal menggantung.

3 LARANGAN KERAS:
1. Jangan mulai video dengan tahun.
2. Jangan jelaskan semuanya (biarkan 1 misteri menggantung).
3. Jangan pakai 2 topik dalam 1 video (1 video = 1 tempat = 1 misteri).
"""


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


def _voice_and_hook_errors(script, is_tech: bool = False, is_story: bool = False, check_len: bool = False) -> list:
    errs = []
    if script.scenes and _CLICHE_HOOK.search(script.scenes[0].text.strip()):
        errs.append(
            f"Adegan 1 memakai pembuka klise ('{script.scenes[0].text[:45]}...'). Langsung lempar fakta/kejanggalan tajam."
        )
    for i, sc in enumerate(script.scenes, 1):
        txt = sc.text or ""
        m = None
        for _cand in list(_FIRST_PERSON.finditer(txt)) + list(_FIRST_PERSON_OPENER.finditer(txt)):
            if _cand.group(0).strip().lower() == "gua" and _is_cave_noun_gua(txt, _cand.start(), _cand.end()):
                continue
            m = _cand
            break
        if m:
            errs.append(
                f"Adegan {i} memuat orang pertama ('{m.group(0).strip()}'): \"{txt[:70]}...\""
            )
    if is_tech and check_len:
        hook_obj = getattr(script, "hook", None)
        if hook_obj is not None:
            for fld in ("line1", "line2"):
                hv = (getattr(hook_obj, fld, "") or "").strip()
                if re.match(r"^RAHASIA\b", hv, re.IGNORECASE):
                    errs.append(f"hook.{fld} dilarang diawali kata 'RAHASIA' ('{hv}'). Pakai kontras/peringatan spesifik.")
        total_words = sum(len((sc.text or "").split()) for sc in (script.scenes or []))
        if total_words > 135:
            errs.append(f"Total VO terlalu panjang ({total_words} kata). Padatkan ke 85-115 kata (maks 125) dan hapus selingan trivia.")
        if len(script.scenes or []) > 8:
            errs.append(f"Terlalu banyak adegan ({len(script.scenes)}). Khusus Bapak Gaptek gunakan 6-8 adegan.")
    if is_story and check_len:
        if script.scenes:
            first_txt = (script.scenes[0].text or "").strip()
            if re.match(r"^(?:pada\s+)?tahun\s+\d{3,4}\b", first_txt, re.IGNORECASE):
                errs.append(f"Adegan 1 (Hook) dilarang dimulai dengan tahun ('{first_txt[:45]}...'). Pindahkan tahun ke Adegan 2/3.")
        total_words = sum(len((sc.text or "").split()) for sc in (script.scenes or []))
        if total_words > 120:
            errs.append(f"Total VO Urban Stories terlalu panjang ({total_words} kata). Padatkan ke 70-100 kata (maks 115) agar durasi 30-45 detik.")
        if len(script.scenes or []) > 6:
            errs.append(f"Terlalu banyak adegan ({len(script.scenes)}). Gunakan rumus H-T-K-J-P (5 adegan, maks 6).")
    return errs[:4]


def generate_script(
    brand_name: str,
    persona_prompt: str,
    topik: str,
    fakta_inti: list,
    style_data: dict,
    max_retries: int = 4,
    engine_profile: Optional[str] = None,
) -> video_schema.VideoScript:

    global _current_key_idx
    client = _get_client()

    style_name = style_data.get("pack", "sirene")
    format_name = style_data.get("format", "mitos_fakta")

    sys_prompt = SYSTEM_PROMPT.format(
        brand_name=brand_name,
        persona_prompt=persona_prompt,
        style_name=style_name,
        format_name=format_name,
    )
    profile_key = resolve_visual_profile(engine_profile, persona_prompt)
    sys_prompt += STORY_VOICE_BLOCK if profile_key == "story" else TECH_VOICE_BLOCK

    user_prompt = f"""Topik: {topik}

=== DATA FAKTA MUTLAK ===
{chr(10).join(f"- {f}" for f in fakta_inti)}

Buat naskah video sesuai skema JSON VideoScript. {("Khusus Bapak Gaptek: tulis 6-8 adegan, total 85-115 kata VO (maks 125 kata, target 35-48 detik), tanpa segmen trivia selingan, hook Adegan 1 langsung akibat/kejutan tanpa kata RAHASIA, dan akhiri dengan CTA share/pengalaman spesifik ke topik." if profile_key != "story" else "Khusus Urban Stories: ikuti rumus H-T-K-J-P tepat 5 adegan (maks 6), total 70-100 kata VO (maks 115 kata, target 30-45 detik), JANGAN mulai dengan tahun, ceritakan 1 kejadian saja + kejanggalan (Padahal/Tapi/Anehnya), dan tutup dengan pertanyaan terbuka tanpa kesimpulan.")}
"""
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=MODEL_NAME,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=sys_prompt,
                    response_mime_type="application/json",
                    response_schema=video_schema.VideoScript,
                    temperature=0.7,
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(
                        disable=True
                    ),
                ),
            )

            script = video_schema.VideoScript.model_validate_json(response.text)

            if not (5 <= len(script.scenes) <= 10):
                print(
                    f"   Peringatan: Jumlah adegan ({len(script.scenes)}) di luar batas 5-10. Retry..."
                )
                continue

            total_kata = sum(len(sc.text.split()) for sc in script.scenes)
            if total_kata > 155:
                print(f"   Peringatan: Terlalu panjang ({total_kata} kata). Retry...")
                user_prompt += f"\n\nPERBAIKAN: Naskah terlalu panjang ({total_kata} kata). Padatkan jadi maksimal 150 kata."
                continue

            num_errors = _validate_numbers(script, fakta_inti)
            if num_errors:
                print(f"   Peringatan: Validasi angka gagal: {num_errors[0]}")
                user_prompt += (
                    f"\n\nPERBAIKAN: {num_errors[0]}. Gunakan HANYA angka dari fakta."
                )
                continue

            vh_errors = _voice_and_hook_errors(script, is_tech=(profile_key != 'story'), is_story=(profile_key == 'story'), check_len=(attempt < max_retries - 1))
            if vh_errors:
                print(f"   Peringatan: Validasi gaya/hook gagal: {vh_errors[0][:90]}")
                user_prompt += (
                    "\n\nPERBAIKAN WAJIB (hook tajam & tanpa kata ganti orang pertama):\n"
                    + "\n".join(f"- {e}" for e in vh_errors)
                )
                continue

            _pk = resolve_visual_profile(engine_profile, persona_prompt)
            _valid_anims = {"flow", "wave_filter", "compare_bar", "gauge_particles", "dual_state", "steps_meter"}
            _ensure_anim_plan(script, _pk)
            for _idx, _sc in enumerate(script.scenes):
                if _sc.text:
                    _sc.text = normalize_digits_in_text(_sc.text)
                if _pk == "story":
                    if _sc.fx == "vib":
                        _sc.fx = None
                    _sc.anim = None
                    _sc.anim_word = None
                    _sc.anim_spec = None
                else:
                    if _sc.fx == "vib":
                        _sc.fx = None
                    if _sc.anim and _sc.anim not in _valid_anims:
                        _sc.anim = None
                        _sc.anim_spec = None

            return _apply_visual_direction(
                script, brand_name, persona_prompt, topik, fakta_inti, engine_profile
            )

        except Exception as e:
            print(
                f"   Gemini gagal (percobaan {attempt+1}/{max_retries}): {str(e)[:100]}"
            )
            time.sleep(3)
            if len(_api_keys) > 1:
                _current_key_idx = (_current_key_idx + 1) % len(_api_keys)
                client = _get_client()

    raise RuntimeError("Gagal generate script video setelah beberapa percobaan.")



import re as _re_num

_UNIT_MAP = {
    "nol": 0, "kosong": 0, "satu": 1, "se": 1, "dua": 2, "tiga": 3,
    "empat": 4, "lima": 5, "enam": 6, "tujuh": 7, "delapan": 8, "sembilan": 9,
    "sepuluh": 10, "sebelas": 11,
}

def _words_to_number(tokens):
    total = 0
    current = 0
    used = 0
    for tok in tokens:
        t = tok.lower()
        if t in _UNIT_MAP:
            val = _UNIT_MAP[t]
            current = (current + val) if val < 10 else (current + val)
            used += 1
        elif t == "belas":
            current = (10 + (current if current > 0 else 1))
            used += 1
        elif t == "puluh":
            current = (current if current > 0 else 1) * 10
            used += 1
        elif t == "seratus":
            total += 100
            used += 1
        elif t == "ratus":
            total += (current if current > 0 else 1) * 100
            current = 0
            used += 1
        elif t == "seribu":
            total += 1000
            used += 1
        elif t == "ribu":
            total = (total + (current if current > 0 else 1)) * 1000
            current = 0
            used += 1
        else:
            break
    if used == 0:
        return None, 0
    val = total + current
    # Minimal ubah jika bukan kata tunggal ambigu ('satu', 'dua') kecuali konteks tahun/nomor
    return str(val), used

def normalize_digits_in_text(text: str) -> str:
    """Pastikan frasa angka ejaan (seperti 'dua puluh tiga', 'sembilan belas enam puluh sembilan') jadi angka digit."""
    if not text:
        return text
    # Tangani pola tahun 4 digit yang dieja per bagian, misal 'sembilan belas dua belas' -> '1912'
    parts = _re_num.split(r"(\W+)", text)
    out = []
    i = 0
    num_words = set(_UNIT_MAP.keys()) | {"belas", "puluh", "ratus", "seratus", "ribu", "seribu"}
    while i < len(parts):
        tok = parts[i]
        if tok.lower() in num_words:
            # Kumpulkan deretan kata angka & spasi di antaranya
            seq_tokens = []
            j = i
            while j < len(parts):
                p = parts[j]
                if p.lower() in num_words:
                    seq_tokens.append(p.lower())
                    j += 1
                elif p.isspace() and j + 1 < len(parts) and parts[j + 1].lower() in num_words:
                    j += 1
                else:
                    break
            # Cek pola 2 blok dua-digit untuk tahun 19xx/20xx, misal ['sembilan','belas','dua','belas'] -> '1912'
            if len(seq_tokens) >= 4 and seq_tokens[0] in ("sembilan", "dua") and "belas" in seq_tokens[:3]:
                b_idx = seq_tokens.index("belas")
                first_half, _ = _words_to_number(seq_tokens[: b_idx + 1])
                second_half, used2 = _words_to_number(seq_tokens[b_idx + 1 :])
                if first_half and second_half and used2 > 0:
                    out.append(first_half + second_half.zfill(2) if len(second_half) == 1 else first_half + second_half)
                    i = j
                    continue
            val_str, used = _words_to_number(seq_tokens)
            # Ubah jika >= 2 kata angka, ATAU kata bilangan 2..9 yang langsung diikuti kata benda jumlah/satuan/tahun
            _next_word = ""
            for _k in range(j, len(parts)):
                if parts[_k].strip():
                    _next_word = parts[_k].strip().lower()
                    break
            _count_nouns = {
                "tahun", "abad", "hari", "jam", "menit", "detik", "kali", "jenis",
                "mekanisme", "sistem", "bagian", "tahap", "langkah", "cara", "sisi",
                "roda", "tombol", "kabel", "motor", "sensor", "lampu", "orang", "saksi",
                "halaman", "bagian", "opsi", "mode", "level", "persen", "unit", "buah"
            }
            _single_num_ok = (used == 1 and tok.lower() in {"dua", "tiga", "empat", "lima", "enam", "tujuh", "delapan", "sembilan", "sepuluh"} and _next_word in _count_nouns)
            if val_str and (used >= 2 or _single_num_ok):
                out.append(val_str)
                i = j
                continue
        out.append(tok)
        i += 1
    return "".join(out)

_VALID_ANIMS = ("flow", "compare_bar", "dual_state", "wave_filter", "gauge_particles", "steps_meter")

def _build_animation_plan(script_obj) -> list:
    """Bangun daftar rencana animasi per adegan yang disimpan ke Supabase."""
    plan = []
    for idx, sc in enumerate(getattr(script_obj, "scenes", []) or []):
        spec_obj = getattr(sc, "anim_spec", None)
        if hasattr(spec_obj, "model_dump"):
            spec_dict = spec_obj.model_dump()
        elif isinstance(spec_obj, dict):
            spec_dict = dict(spec_obj)
        else:
            spec_dict = {}
        spec_dict.pop("_anim_at", None)
        plan.append({
            "scene_index": idx,
            "anim": getattr(sc, "anim", None),
            "anim_word": getattr(sc, "anim_word", None),
            "anim_spec": spec_dict,
        })
    return plan

def _ensure_anim_plan(script_obj, profile_key: str):
    """Pastikan rencana penegasan visual gambar matang sejak tahap naskah (tanpa potongan kata acak)."""
    if not getattr(script_obj, "scenes", None):
        return
    if profile_key == "story":
        setattr(script_obj, "animation_plan", _build_animation_plan(script_obj))
        return
    from src.video.schema import AnimSpec
    punct = '.,!?:;"()' + "'"
    stopw = {"yang", "dan", "atau", "dari", "pada", "untuk", "dengan", "saat", "ketika", "karena", "agar", "bisa", "akan", "tidak", "bukan", "namun", "tetapi", "juga", "lebih", "sangat", "satu", "setiap", "ini", "itu", "cara", "bagian", "seperti"}
    kinds_cycle = ("wave_filter", "flow", "gauge_particles", "dual_state")
    tech_indices = [idx for idx in range(1, max(1, len(script_obj.scenes) - 1))]
    target_indices = tech_indices[: min(4, len(tech_indices))]
    k_pos = 0
    for idx in target_indices:
        sc = script_obj.scenes[idx]
        if getattr(sc, "anim", None) not in _VALID_ANIMS:
            sc.anim = kinds_cycle[k_pos % len(kinds_cycle)]
        words = [w.strip(punct) for w in (getattr(sc, "text", "") or "").split()
                 if len(w.strip(punct)) >= 4 and w.strip(punct).lower() not in stopw]
        if not getattr(sc, "anim_word", None) and words:
            sc.anim_word = words[0]
        if getattr(sc, "anim_spec", None) is None:
            sc.anim_spec = AnimSpec()
        sp = sc.anim_spec
        if not getattr(sp, "title", None) or sp.title.upper() in {"FLOW", "COMPARE BAR", "DUAL STATE", "STEPS METER", "WAVE FILTER", "GAUGE PARTICLES", "DIAGRAM"}:
            kw = (getattr(sc, "anim_word", None) or (words[0] if words else "KOMPONEN")).upper()
            sp.title = f"SOROT: {kw[:18]}"
        if not getattr(sp, "note", None) or sp.note.upper() == "RINGKAS & JELAS":
            raw_txt = re.sub(r"\s+", " ", (getattr(sc, "text", "") or "").strip())
            first_sent = re.split(r"[.!?]", raw_txt)[0].strip()
            short_words = first_sent.split()[:6]
            sp.note = " ".join(short_words) + ("..." if len(first_sent.split()) > 6 else "")
        sp.items = None
        k_pos += 1
    setattr(script_obj, "animation_plan", _build_animation_plan(script_obj))