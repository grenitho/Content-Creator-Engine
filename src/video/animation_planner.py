# src/video/animation_planner.py
import json
import os
import re
from typing import Any, Dict, List, Tuple
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

VALID_PATTERNS = (
    "penampang_mesin",
    "perbandingan_netral",
    "perbandingan_normal_vs_gagal",
    "pipeline",
    "counter",
    "gauge_sensor",
    "gerbang_bercabang",
    "before_after",
    "zoom_dalam",
    "timer",
    "cta_question",
)
VALID_BG_THEMES = ("api", "air", "emas", "hijau", "merah", "netral")

_NEG_KEYWORDS = (
    "salah", "gagal", "dobel", "rusak", "bahaya", "batal", "macet",
    "bocor", "terpotong", "error", "masalah", "tidak", "cegah", "menempel",
)

_RESOLVED_MODELS_CACHE: Dict[str, List[str]] = {}


class FactConflictBrief(BaseModel):
    fakta_inti: List[str] = Field(description="4 sampai 6 fakta teknis terverifikasi dari naskah/sumber")
    konflik_utama: str = Field(description="Satu kontradiksi atau pertanyaan mengejutkan yang memicu rasa penasaran")
    objek_hero: str = Field(description="Objek fisik utama yang dibahas")


class StoryboardSceneSpec(BaseModel):
    id: int = Field(description="Nomor urut adegan mulai dari 1")
    big_text: str = Field(description="Judul layar besar maksimal 5 kata KAPITAL")
    pola_visual: str = Field(
        description="Salah satu: penampang_mesin | perbandingan_netral | perbandingan_normal_vs_gagal | pipeline | counter | gauge_sensor | gerbang_bercabang | before_after | zoom_dalam | timer | cta_question"
    )
    objek_utama: str = Field(description="Satu ide/objek visual besar (>= 60% lebar layar)")
    tes_tanpa_suara: str = Field(description="Aksi fisik/interaksi benda bergerak yang langsung dipahami penonton meski suara dimatikan")
    momen_aha: str = Field(description="Satu momen perubahan visual tegas (warna merah/hijau, angka naik, jarum melonjak, gerbang berayun)")
    kata_pemicu: str = Field(description="1 kata persis yang ada di teks VO adegan ini saat momen_aha terjadi")
    warna_aksen: str = Field(description="Kode warna hex kontras, misal #FFD600, #4AD676, #F2524A, #48DCF5, #FF9434")
    bg_theme: str = Field(description="Suasana latar: api | air | emas | hijau | merah | netral")
    labels: List[str] = Field(description="Maksimal 3 label komponen, tiap label maksimal 3 kata KAPITAL")


class StoryboardCandidate(BaseModel):
    hook_check: str = Field(description="1 kalimat alasan kenapa hook dan alur visual ini mudah dipahami penonton awam")
    scenes: List[StoryboardSceneSpec]


class StoryboardVariations(BaseModel):
    candidates: List[StoryboardCandidate] = Field(description="Tepat 3 variasi storyboard dengan urutan pola berbeda")


class SceneTemplateParams(BaseModel):
    id: int
    step1: str = Field(default="", description="Untuk pipeline: label tahap 1 (maks 2 kata)")
    step2: str = Field(default="", description="Untuk pipeline: label tahap 2 (maks 2 kata)")
    step3: str = Field(default="", description="Untuk pipeline: label tahap 3 (maks 2 kata)")
    left_title: str = Field(default="", description="Untuk perbandingan: judul kiri (maks 2 kata)")
    left_sub: str = Field(default="", description="Untuk perbandingan: keterangan kiri (maks 3 kata)")
    right_title: str = Field(default="", description="Untuk perbandingan: judul kanan (maks 2 kata)")
    right_sub: str = Field(default="", description="Untuk perbandingan: keterangan kanan (maks 3 kata)")
    target: int = Field(default=5, description="Untuk counter: angka target")
    unit: str = Field(default="LEMBAR", description="Untuk counter: satuan singkat (maks 2 kata)")
    counter_label: str = Field(default="", description="Untuk counter: judul penghitung (maks 3 kata)")
    done_text: str = Field(default="", description="Teks badge hasil akhir singkat (maks 3 kata)")
    scan_text: str = Field(default="", description="Untuk gauge_sensor: teks awal (maks 2 kata)")
    alert_text: str = Field(default="", description="Untuk gauge_sensor: teks peringatan (maks 3 kata)")
    alert_state: str = Field(default="danger", description="Untuk gauge_sensor: danger atau safe")
    top_branch: str = Field(default="", description="Untuk gerbang_bercabang: jalur atas/lolos (maks 2 kata)")
    bottom_branch: str = Field(default="", description="Untuk gerbang_bercabang: jalur bawah/tolak (maks 2 kata)")
    before_label: str = Field(default="KONDISI AWAL", description="Untuk before_after: label atas")
    before_text: str = Field(default="", description="Untuk before_after/cta_question: baris utama (maks 4 kata)")
    after_label: str = Field(default="HASIL SISTEM", description="Untuk before_after: label bawah")
    after_text: str = Field(default="", description="Untuk before_after/cta_question: baris kedua (maks 4 kata)")
    outer_label: str = Field(default="", description="Untuk penampang_mesin/zoom_dalam: objek luar (maks 3 kata)")
    inner_label: str = Field(default="", description="Untuk penampang_mesin/zoom_dalam: bagian dalam (maks 3 kata)")
    timer_label: str = Field(default="", description="Untuk timer: judul waktu (maks 2 kata)")
    seconds: int = Field(default=5, description="Untuk timer: angka detik")


class ParameterBatch(BaseModel):
    items: List[SceneTemplateParams]


def _get_api_keys() -> List[str]:
    keys = [
        os.environ.get("GEMINI_API_KEY"),
        os.environ.get("GEMINI_API_KEY_2"),
        os.environ.get("GEMINI_API_KEY_3"),
        os.environ.get("GEMINI_API_KEY_4"),
    ]
    return [k for k in keys if k]


def _discover_models(client: genai.Client, api_key: str) -> List[str]:
    if api_key in _RESOLVED_MODELS_CACHE:
        return _RESOLVED_MODELS_CACHE[api_key]
    found: List[str] = []
    try:
        for m in client.models.list():
            name = (getattr(m, "name", "") or "").replace("models/", "")
            if name and "2.5" not in name:
                found.append(name)
    except Exception:
        pass
    _RESOLVED_MODELS_CACHE[api_key] = found
    return found


def _director_models(client: genai.Client, api_key: str) -> List[str]:
    """Urutan model Sutradara (Tahap 2): utamakan Gemini 4 Hydrogen -> Gemini 3.8 Flash."""
    avail = _discover_models(client, api_key)
    out: List[str] = []
    env_dir = os.environ.get("GEMINI_DIRECTOR_MODEL")
    if env_dir and "2.5" not in env_dir:
        out.append(env_dir)

    for kw, default_id in (
        ("hydrogen", "gemini-4-hydrogen"),
        ("3.8-flash", "gemini-3.8-flash"),
        ("3.6-flash", "gemini-3.6-flash"),
        ("3.5-flash-lite", "gemini-3.5-flash-lite"),
    ):
        matched = [n for n in avail if kw in n.lower() and "tts" not in n.lower() and "image" not in n.lower()]
        if matched:
            for m in matched:
                if m not in out:
                    out.append(m)
        elif default_id not in out:
            out.append(default_id)
    return out


def _fast_models(client: genai.Client, api_key: str) -> List[str]:
    """Urutan model cepat (Tahap 1 & 3): utamakan Gemini 3.8 Flash -> Gemini 3.5 Flash-Lite."""
    avail = _discover_models(client, api_key)
    out: List[str] = []
    for kw, default_id in (
        ("3.6-flash", "gemini-3.6-flash"),
        ("3.8-flash", "gemini-3.8-flash"),
        ("3.5-flash-lite", "gemini-3.5-flash-lite"),
    ):
        matched = [n for n in avail if kw in n.lower() and "tts" not in n.lower() and "image" not in n.lower()]
        if matched:
            for m in matched:
                if m not in out:
                    out.append(m)
        elif default_id not in out:
            out.append(default_id)
    return out


def _cfg(temp: float, schema=None) -> types.GenerateContentConfig:
    kw: Dict[str, Any] = {
        "temperature": temp,
        "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
    }
    if schema is not None:
        kw["response_mime_type"] = "application/json"
        kw["response_schema"] = schema
    return types.GenerateContentConfig(**kw)


def _has_negative_conflict(text: str) -> bool:
    low = (text or "").lower()
    return any(w in low for w in _NEG_KEYWORDS)


def validate_storyboard(candidate: StoryboardCandidate, vo_scenes: List[Dict[str, Any]]) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    if len(candidate.scenes) != len(vo_scenes):
        errors.append(f"Jumlah scene ({len(candidate.scenes)}) harus sama dengan jumlah adegan VO ({len(vo_scenes)}).")
        return False, errors

    prev_pat = None
    for idx, (sc_spec, vo_sc) in enumerate(zip(candidate.scenes, vo_scenes), 1):
        pat = (sc_spec.pola_visual or "").strip()
        vo_txt = vo_sc.get("text") or ""

        if pat not in VALID_PATTERNS:
            errors.append(f"Scene {idx}: pola_visual '{pat}' tidak valid.")
        if prev_pat and pat == prev_pat:
            errors.append(f"Scene {idx}: pola_visual '{pat}' sama dengan Scene {idx - 1}. Wajib berbeda!")
        prev_pat = pat

        if pat == "perbandingan_normal_vs_gagal" and not _has_negative_conflict(vo_txt):
            errors.append(
                f"Scene {idx}: narasi VO bersifat netral/positif ('{vo_txt}'), JANGAN pakai 'perbandingan_normal_vs_gagal' (ada tanda silang merah). Gunakan 'perbandingan_netral' atau 'penampang_mesin'."
            )

        if not (sc_spec.tes_tanpa_suara or "").strip() or len(sc_spec.tes_tanpa_suara.split()) < 4:
            errors.append(f"Scene {idx}: tes_tanpa_suara wajib menjelaskan aksi benda bergerak secara konkret.")

        if not (sc_spec.momen_aha or "").strip():
            errors.append(f"Scene {idx}: momen_aha kosong.")

        big_words = (sc_spec.big_text or "").strip().split()
        if not big_words or len(big_words) > 6:
            errors.append(f"Scene {idx}: big_text '{sc_spec.big_text}' harus 1-5 kata.")

        if len(sc_spec.labels or []) > 3:
            errors.append(f"Scene {idx}: jumlah labels melebihi 3.")
        for lb in (sc_spec.labels or []):
            if len(lb.strip().split()) > 3:
                errors.append(f"Scene {idx}: label '{lb}' lebih dari 3 kata.")

        vo_words = set(re.findall(r"[\w]+", vo_txt.lower()))
        trig = re.sub(r"[^\w]", "", (sc_spec.kata_pemicu or "").lower())
        if trig and vo_words and trig not in vo_words:
            if not any(w.startswith(trig[:4]) for w in vo_words if len(trig) >= 4):
                errors.append(f"Scene {idx}: kata_pemicu '{sc_spec.kata_pemicu}' tidak ada di narasi VO.")

    return len(errors) == 0, errors


def _score_candidate(cand: StoryboardCandidate, vo_scenes: List[Dict[str, Any]]) -> int:
    ok, errs = validate_storyboard(cand, vo_scenes)
    unique_pats = len({s.pola_visual for s in cand.scenes if s.pola_visual in VALID_PATTERNS})
    return (100 if ok else 0) + unique_pats * 12 - len(errs) * 20


def _call_stage1_facts(client: genai.Client, models: List[str], judul: str, topik: str, scenes: List[Dict[str, Any]]) -> FactConflictBrief:
    vo_blob = "\n".join(f"{i+1}. {s.get('text','')}" for i, s in enumerate(scenes))
    prompt = f"""Ekstrak fakta teknis inti dan konflik utama dari naskah video edukasi berikut.
TOPIK: {topik}
JUDUL: {judul}
NASKAH:
{vo_blob}

Aturan: gunakan HANYA fakta yang ada di naskah, jangan menambah angka baru."""
    last_e = None
    for m in models:
        try:
            resp = client.models.generate_content(model=m, contents=prompt, config=_cfg(0.2, FactConflictBrief))
            if resp.parsed:
                print(f"[PLANNER 1/3] Fakta diekstrak dengan {m}")
                return resp.parsed
        except Exception as e:
            last_e = e
    raise RuntimeError(f"Stage 1 gagal: {last_e}")


def _call_stage2_storyboard(
    client: genai.Client,
    models: List[str],
    judul: str,
    topik: str,
    brief: FactConflictBrief,
    scenes: List[Dict[str, Any]],
) -> Tuple[StoryboardCandidate, str]:
    scene_list = "\n".join(f"Scene {i+1}: \"{s.get('text','')}\"" for i, s in enumerate(scenes))
    prompt = f"""PERAN: Kamu Sutradara Visual senior untuk video edukasi vertikal 9:16 "Bapak Gaptek".
Tugasmu memilih pola visual yang PALING NYAMBUNG dengan makna kalimat VO sehingga penonton langsung paham bahkan saat suara video dimatikan (Mute Test).

INPUT:
- Topik: {topik} | Judul: {judul}
- Objek Hero: {brief.objek_hero}
- Konflik Utama: {brief.konflik_utama}
- Fakta Terverifikasi: {json.dumps(brief.fakta_inti, ensure_ascii=False)}

DAFTAR SCENE VO (WAJIB tepat {len(scenes)} scene):
{scene_list}

PANDUAN PEMILIHAN POLA VISUAL (COCOKKAN DENGAN MAKNA KALIMAT):
- `penampang_mesin`: saat memperkenalkan isi dalam mesin, kaset, roller, atau bagian tersembunyi.
- `perbandingan_netral`: saat membandingkan dua kondisi/wadah yang sama-sama normal (misal: Kaset A vs Kaset B, pecahan berbeda) -> TANPA tanda silang merah.
- `perbandingan_normal_vs_gagal`: HANYA saat membandingkan kondisi normal vs kesalahan/kerusakan (misal: 1 lembar normal vs 2 lembar menempel).
- `zoom_dalam`: saat memperbesar komponen mekanik kecil (roller karet, roda gigi, sensor).
- `gauge_sensor`: saat sensor mengukur ketebalan, tekanan, arus, suhu, atau cahaya.
- `counter`: saat mesin menghitung jumlah unit/lembar satu per satu sampai cocok.
- `gerbang_bercabang`: saat sistem memisahkan/membelokkan jalur (lolos vs ditolak/reject).
- `pipeline`: saat menjelaskan urutan aliran dari titik A ke B ke C.
- `before_after`: saat menjelaskan kondisi sebelum vs sesudah sistem bekerja.
- `timer`: saat menjelaskan batas waktu tunggu atau pembatalan otomatis.
- `cta_question`: WAJIB untuk scene terakhir bila berisi pertanyaan yang mengajak penonton berkomentar.

ATURAN KERAS:
1. Buat 3 kandidat storyboard berbeda (`candidates` berisi 3 item), masing-masing tepat {len(scenes)} scene.
2. DILARANG dua scene berurutan memakai `pola_visual` yang sama.
3. JANGAN gunakan `perbandingan_normal_vs_gagal` untuk kalimat yang tidak membahas kesalahan/bahaya.
4. Tiap scene punya maksimal 3 `labels` (masing-masing 1-3 kata KAPITAL) dan `kata_pemicu` 1 kata yang benar-benar ada di VO scene tersebut."""

    last_e = None
    for m in models:
        try:
            print(f"[PLANNER 2/3] Sutradara storyboard menggunakan {m}...")
            resp = client.models.generate_content(model=m, contents=prompt, config=_cfg(0.85, StoryboardVariations))
            variations: StoryboardVariations = resp.parsed
            if not variations or not variations.candidates:
                raise RuntimeError("Kandidat storyboard kosong")

            best = max(variations.candidates, key=lambda c: _score_candidate(c, scenes))

            for attempt in range(1, 3):
                ok, errs = validate_storyboard(best, scenes)
                if ok:
                    print(f"[PLANNER 2/3 OK] Lolos validator dengan {m} (skor={_score_candidate(best, scenes)}).")
                    break
                print(f"[PLANNER REPAIR {attempt}/2] Perbaiki: {errs[:2]}")
                fix_prompt = f"""Perbaiki JSON storyboard berikut agar lolos semua aturan validator.
ERROR: {json.dumps(errs, ensure_ascii=False)}
DAFTAR SCENE VO:
{scene_list}
STORYBOARD SAAT INI:
{best.model_dump_json(indent=2)}"""
                fix_resp = client.models.generate_content(model=m, contents=fix_prompt, config=_cfg(0.2, StoryboardCandidate))
                if fix_resp.parsed:
                    best = fix_resp.parsed

            # Sanitasi deterministik akhir
            prev = None
            for idx, (sc_spec, vo_sc) in enumerate(zip(best.scenes[:len(scenes)], scenes)):
                vo_txt = vo_sc.get("text") or ""
                if idx == len(scenes) - 1 and any(k in vo_txt.lower() for k in ("komentar", "tulis", "pernah")):
                    sc_spec.pola_visual = "cta_question"
                elif sc_spec.pola_visual == "perbandingan_normal_vs_gagal" and not _has_negative_conflict(vo_txt):
                    sc_spec.pola_visual = "perbandingan_netral" if prev != "perbandingan_netral" else "penampang_mesin"

                if sc_spec.pola_visual not in VALID_PATTERNS or sc_spec.pola_visual == prev:
                    sc_spec.pola_visual = next(p for p in VALID_PATTERNS if p != prev and p != "cta_question")
                prev = sc_spec.pola_visual
                sc_spec.labels = [" ".join(lb.split()[:3]).upper() for lb in (sc_spec.labels or [])[:3]]
                sc_spec.big_text = " ".join((sc_spec.big_text or f"TAHAP {idx+1}").split()[:5]).upper()

            return best, m
        except Exception as e:
            last_e = e
            print(f"[PLANNER 2/3 WARN] {m} gagal: {str(e)[:180]}")
    raise RuntimeError(f"Stage 2 gagal: {last_e}")


def _call_stage3_params(
    client: genai.Client,
    models: List[str],
    storyboard: StoryboardCandidate,
    scenes: List[Dict[str, Any]],
) -> Dict[int, Dict[str, Any]]:
    rows = []
    for idx, (sb, vo) in enumerate(zip(storyboard.scenes, scenes), 1):
        rows.append(
            f"Scene {idx} | pola={sb.pola_visual} | big_text={sb.big_text} | mute_test={sb.tes_tanpa_suara} | VO=\"{vo.get('text','')}\""
        )
    prompt = f"""Isi parameter tampilan singkat (maks 2-3 kata per field) untuk setiap pola visual berikut agar tepat menggambarkan makna VO.
{chr(10).join(rows)}

Aturan:
- Isi field sesuai `pola` masing-masing scene (`penampang_mesin` -> outer_label, inner_label, done_text; `perbandingan_netral` / `perbandingan_normal_vs_gagal` -> left_title, left_sub, right_title, right_sub; `pipeline` -> step1, step2, step3, done_text; `counter` -> target, unit, counter_label, done_text; `gauge_sensor` -> scan_text, alert_text, alert_state; `gerbang_bercabang` -> top_branch, bottom_branch; `before_after` -> before_text, after_text; `zoom_dalam` -> outer_label, inner_label; `timer` -> timer_label, seconds, done_text; `cta_question` -> before_text, after_text, done_text).
- Jangan gunakan angka yang tidak ada di VO."""
    for m in models:
        try:
            resp = client.models.generate_content(model=m, contents=prompt, config=_cfg(0.2, ParameterBatch))
            if resp.parsed and resp.parsed.items:
                print(f"[PLANNER 3/3] Parameter komponen diisi dengan {m}")
                return {item.id: item.model_dump() for item in resp.parsed.items}
        except Exception:
            continue
    return {}


def plan_motion_for_script(script_dict: Dict[str, Any], topik: str = "") -> Dict[str, Any]:
    """Planner 3-Tahap: Fakta (3.8 Flash) -> Sutradara Storyboard (Gemini 4 Hydrogen) -> Parameter (3.8 Flash)."""
    api_keys = _get_api_keys()
    if not api_keys:
        raise ValueError("GEMINI_API_KEY tidak tersedia untuk Animation Planner.")

    judul = script_dict.get("judul") or topik or "Video Teknologi"
    topik_clean = topik or judul
    scenes = script_dict.get("scenes") or []
    num_scenes = len(scenes)

    last_exc = None
    for key in api_keys:
        client = genai.Client(api_key=key)
        fast_m = _fast_models(client, key)
        dir_m = _director_models(client, key)
        try:
            brief = _call_stage1_facts(client, fast_m, judul, topik_clean, scenes)
            sb, used_director = _call_stage2_storyboard(client, dir_m, judul, topik_clean, brief, scenes)
            param_map = _call_stage3_params(client, fast_m, sb, scenes)

            scene_plans = []
            for idx, vo_sc in enumerate(scenes, 1):
                sp = sb.scenes[idx - 1]
                bg = (sp.bg_theme or "air").lower().strip()
                if bg not in VALID_BG_THEMES:
                    bg = "emas" if idx == 1 else ("netral" if idx == num_scenes else "air")
                scene_plans.append(
                    {
                        "scene_index": idx,
                        "pola_visual": sp.pola_visual,
                        "big_text": sp.big_text,
                        "objek_utama": sp.objek_utama,
                        "tes_tanpa_suara": sp.tes_tanpa_suara,
                        "momen_aha": sp.momen_aha,
                        "kata_pemicu": sp.kata_pemicu,
                        "warna_aksen": sp.warna_aksen or "#FFD600",
                        "bg_theme": bg,
                        "labels": sp.labels[:3],
                        "params": param_map.get(idx, {}),
                    }
                )

            return {
                "version": 4,
                "director_model": used_director,
                "topik": topik_clean,
                "hook_check": sb.hook_check,
                "script": script_dict,
                "scenes": scene_plans,
            }
        except Exception as e:
            last_exc = e
            print(f"[PLANNER KEY WARN] Beralih ke API key berikutnya: {str(e)[:180]}")

    raise RuntimeError(f"Animation Planner gagal di semua kunci API: {last_exc}")
