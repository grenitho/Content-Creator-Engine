# src/db.py
import json
import os
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from supabase import Client, create_client

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9
    ZoneInfo = None

# Memuat variabel dari file .env (hanya berfungsi saat testing lokal).
# Di GitHub Actions ini diabaikan dan membaca dari GitHub Secrets.
load_dotenv()


# ==========================================
# HELPER: WAKTU LOKAL & PARSING LIST
# ==========================================
def _local_tz():
    """
    GitHub Actions berjalan di UTC. Tanpa ini, 'hari ini' dan 'Senin depan' bisa meleset
    sehari kalau cron jalan dini hari waktu Indonesia. Zona bisa diganti lewat APP_TIMEZONE.
    """
    name = os.environ.get("APP_TIMEZONE", "Asia/Jakarta")
    if ZoneInfo is not None:
        try:
            return ZoneInfo(name)
        except Exception:
            pass
    return timezone(timedelta(hours=7))  # fallback WIB


def today_local() -> date:
    return datetime.now(_local_tz()).date()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def as_list(value: Any) -> List[Any]:
    """
    Memastikan nilai kolom list (slide_texts / image_prompts) benar-benar berupa list.

    Kalau kolom di Supabase bertipe TEXT, nilainya kembali sebagai STRING JSON
    ('["a", "b"]'), bukan list. Tanpa konversi ini:
      - len(value) menghitung karakter, bukan elemen;
      - list.extend(value) menambahkan HURUF satu per satu (histori visual jadi sampah).
    """
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return parsed
        except json.JSONDecodeError:
            pass
        return [text]
    return list(value) if isinstance(value, (tuple, set)) else [value]


def get_supabase_client() -> Client:
    """
    Menginisialisasi client Supabase dengan SERVICE_ROLE_KEY (bypass RLS)
    karena ini adalah backend automation.
    """
    url: str = os.environ.get("SUPABASE_URL")
    key: str = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")

    if not url or not key:
        raise ValueError(
            "❌ Error: SUPABASE_URL dan SUPABASE_SERVICE_ROLE_KEY wajib diset di environment variables!"
        )

    return create_client(url, key)


# Client global agar koneksi dibuat sekali saat script dimulai
supabase: Client = get_supabase_client()


# ==========================================
# FUNGSI UNTUK WORKFLOW A: WEEKLY PLANNER
# ==========================================


def get_active_brands() -> List[Dict[str, Any]]:
    """Mengambil semua brand yang aktif (is_active = true)."""
    response = supabase.table("brands").select("*").eq("is_active", True).execute()
    return response.data


def get_recent_content_history(
    brand_id: str,
    topic_limit: int = 365,
    visual_object_limit: int = 25,
    closing_limit: int = 30,
) -> Dict[str, List[str]]:
    """
    Mengambil histori konten terakhir suatu brand (terbaru dulu) sebagai konteks
    "jangan ulangi ini":
      - topics:         topik (teks pendek, aman sampai ~1 tahun)
      - visual_objects: image_prompts dari `visual_object_limit` baris terbaru (sudah diratakan)
      - closings:       slide PENUTUP dari `closing_limit` baris terbaru, untuk mencegah
                        kalimat penutup yang sama berulang.
    """
    fetch_limit = max(topic_limit, visual_object_limit, closing_limit)
    response = (
        supabase.table("content_plans")
        .select("topik, image_prompts, slide_texts")
        .eq("brand_id", brand_id)
        .order("tanggal_rencana", desc=True)
        .limit(fetch_limit)
        .execute()
    )

    rows = response.data or []
    topics = [r["topik"] for r in rows[:topic_limit] if r.get("topik")]

    hist_rows = (
        supabase.table("content_history")
        .select("topik")
        .eq("brand_id", brand_id)
        .execute()
        .data
        or []
    )
    topics.extend([r["topik"] for r in hist_rows if r.get("topik")])

    visual_objects: List[str] = []
    for r in rows[:visual_object_limit]:
        visual_objects.extend(
            p for p in as_list(r.get("image_prompts")) if isinstance(p, str)
        )

    closings: List[str] = []
    for r in rows[:closing_limit]:
        slides = as_list(r.get("slide_texts"))
        if slides and isinstance(slides[-1], str):
            closings.append(slides[-1])

    return {"topics": topics, "visual_objects": visual_objects, "closings": closings}


def get_existing_plan_rows(brand_id: str, dates: List[str]) -> List[Dict[str, Any]]:
    """Baris content_plans yang sudah ada untuk tanggal-tanggal tertentu (id, tanggal, status)."""
    if not dates:
        return []
    response = (
        supabase.table("content_plans")
        .select("id, tanggal_rencana, status")
        .eq("brand_id", brand_id)
        .in_("tanggal_rencana", dates)
        .execute()
    )
    return response.data or []


def insert_content_plans(
    brand_id: str, plans: List[Dict[str, Any]], on_existing: str = "error"
) -> None:
    """
    Menyimpan daftar rencana konten ke database.

    on_existing menentukan perilaku kalau tanggal yang sama sudah ada untuk brand ini:
      - "error"   (default): berhenti dengan pesan jelas -- tidak ada duplikat diam-diam.
      - "replace": hapus baris lama (HANYA yang belum 'done') lalu insert yang baru.
    """
    rows = [
        dict(p, brand_id=brand_id, status="draft") for p in plans
    ]  # tidak memutasi input
    dates = [r["tanggal_rencana"] for r in rows]

    existing = get_existing_plan_rows(brand_id, dates)
    if existing:
        if on_existing != "replace":
            listed = ", ".join(sorted(e["tanggal_rencana"] for e in existing))
            raise Exception(
                f"❌ Sudah ada rencana untuk tanggal: {listed}. Hapus dulu barisnya, "
                f"atau jalankan dengan PLAN_ON_EXISTING=replace."
            )
        protected = [e for e in existing if e.get("status") in ("done", "approved")]
        if protected:
            listed = ", ".join(sorted(e["tanggal_rencana"] for e in protected))
            raise Exception(
                f"❌ Tanggal berikut berstatus 'done'/'approved' (termasuk suntingan manual) "
                f"dan tidak akan ditimpa: {listed}."
            )
        supabase.table("content_plans").delete().eq("brand_id", brand_id).in_(
            "tanggal_rencana", dates
        ).execute()

    response = supabase.table("content_plans").insert(rows).execute()
    if not response.data:
        raise Exception(
            f"❌ Gagal memasukkan rencana konten untuk brand_id: {brand_id}"
        )


# ==========================================
# FUNGSI UNTUK WORKFLOW B: REGENERATE DAY
# ==========================================


def update_specific_day_plan(
    brand_id: str,
    target_date: date,
    new_topik: str,
    new_caption: str,
    new_prompts: List[str],
    new_slide_texts: Optional[List[str]] = None,
    new_thread_script: Optional[str] = None,
    new_thread_image_prompt: Optional[str] = None,
    new_slide_schema_version: Optional[int] = None,
    new_photo_queries: Optional[List[Any]] = None,
    allow_approved: bool = False,
) -> None:
    """
    Menimpa rencana konten untuk satu hari spesifik.

    'new_slide_texts' dan 'new_thread_script' opsional (None -> kolom tidak disentuh),
    tapi run_regenerate.py SEHARUSNYA selalu mengirim keduanya -- kalau tidak, slide dan
    thread lama tidak akan nyambung dengan topik/caption baru.
    """
    # Kunci suntingan manual: baris 'approved' tidak ditimpa kecuali diminta tegas
    # (regenerate-day sengaja mengirim allow_approved=True karena itu aksi per-hari).
    existing = (
        supabase.table("content_plans")
        .select("status")
        .eq("brand_id", brand_id)
        .eq("tanggal_rencana", target_date.isoformat())
        .execute()
    ).data or []
    if existing and existing[0].get("status") == "approved" and not allow_approved:
        print(
            f"🔒 {target_date.isoformat()} berstatus 'approved' (suntingan manual) -> "
            "tidak ditimpa. Ubah status ke 'draft' bila memang ingin diregenerate."
        )
        return

    update_fields: Dict[str, Any] = {
        "topik": new_topik,
        "caption": new_caption,
        "image_prompts": new_prompts,
        "status": "draft",
        "updated_at": _now_iso(),
    }
    if new_slide_texts is not None:
        update_fields["slide_texts"] = new_slide_texts
    if new_thread_script is not None:
        update_fields["thread_script"] = new_thread_script
    if new_thread_image_prompt is not None:
        update_fields["thread_image_prompt"] = new_thread_image_prompt
    if new_slide_schema_version is not None:
        update_fields["slide_schema_version"] = int(new_slide_schema_version)
    if new_photo_queries is not None:
        update_fields["photo_queries"] = new_photo_queries

    response = (
        supabase.table("content_plans")
        .update(update_fields)
        .eq("brand_id", brand_id)
        .eq("tanggal_rencana", target_date.isoformat())
        .execute()
    )

    # supabase-py tidak mengisi response.count kecuali diminta; cek data yang dikembalikan.
    if not response.data:
        # Baris untuk tanggal ini BELUM ADA -> INSERT, bukan lolos diam-diam.
        # (Insiden 2026-10-24: reshuffle 3 hari bolong mencetak "tersimpan" padahal
        # UPDATE menulis 0 baris; konten hasil generasi hilang.)
        row = dict(
            update_fields, brand_id=brand_id, tanggal_rencana=target_date.isoformat()
        )
        inserted = supabase.table("content_plans").insert(row).execute()
        if not inserted.data:
            raise Exception(
                f"❌ {target_date}: baris tidak ada dan INSERT juga gagal untuk brand ini. "
                "Periksa skema/izin role."
            )
        print(f"➕ {target_date}: baris belum ada -- di-INSERT sebagai draft baru.")


# ==========================================
# FUNGSI UNTUK WORKFLOW C: DAILY EXECUTOR
# ==========================================


def get_today_plans() -> List[Dict[str, Any]]:
    """
    Mengambil rencana konten untuk HARI INI (zona waktu lokal, bukan UTC) yang berstatus
    'draft' atau 'approved'. slide_texts & image_prompts dijamin berupa list.

    Data brand diambil LENGKAP (brands(*)), termasuk kolom 'engine' dan 'image_provider'.
    Sebelumnya hanya brand_name/tg_bot_token/tg_chat_id sehingga image_provider selalu
    jatuh ke "auto" dan engine tidak pernah terbaca oleh executor.
    """
    today_str = today_local().isoformat()

    response = (
        supabase.table("content_plans")
        .select("*, brands(*)")
        .eq("tanggal_rencana", today_str)
        .in_("status", ["draft", "approved"])
        .execute()
    )

    plans = response.data or []
    for plan in plans:
        plan["slide_texts"] = as_list(plan.get("slide_texts"))
        plan["image_prompts"] = as_list(plan.get("image_prompts"))
    return plans


def get_plans_for_date(tanggal_iso: str) -> List[Dict[str, Any]]:
    """
    Mengambil rencana konten untuk TANGGAL TERTENTU (format YYYY-MM-DD),
    status 'draft'/'approved'. Dipakai untuk pratinjau/uji per tanggal
    (mis. DRY_RUN untuk besok tanpa menunggu tanggalnya tiba).
    """
    response = (
        supabase.table("content_plans")
        .select("*, brands(*)")
        .eq("tanggal_rencana", tanggal_iso)
        .in_("status", ["draft", "approved"])
        .execute()
    )
    plans = response.data or []
    for plan in plans:
        plan["slide_texts"] = as_list(plan.get("slide_texts"))
        plan["image_prompts"] = as_list(plan.get("image_prompts"))
    return plans


def mark_plan_as_done(plan_id: str) -> None:
    """Mengubah status rencana menjadi 'done' setelah carousel berhasil diposting ke Telegram."""
    supabase.table("content_plans").update(
        {"status": "done", "updated_at": _now_iso()}
    ).eq("id", plan_id).execute()


# ==========================================
# FUNGSI UNTUK KONFIGURASI BRAND (V2 - CORE VS EXTENSION)
# ==========================================


def get_brand_config(brand_row: dict) -> dict:
    """
    Mengambil konfigurasi dinamis dari baris tabel brands.
    Memberikan nilai default jika kolom di database kosong (backward compatibility).
    """
    import json

    def _parse_json(val, default):
        if not val:
            return default
        if isinstance(val, str):
            try:
                return json.loads(val)
            except Exception:
                return default
        return val

    # Konfigurasi default (jika database belum diisi)
    if brand_row.get("engine") == "urban_stories":
        default_taglines = ["Karena setiap tempat menyimpan kisah yang belum terpecahkan."]
        default_hashtags = {"true_mystery": ["misteri", "urbanlegend"]}
        default_trends = ["kasus misteri belum terpecahkan"]
        default_seeds = ["misteri hilangnya kapal atau pesawat", "legenda urban kisah nyata"]
    else:
        default_taglines = ["Tetap produktif dan bijak dalam menggunakan teknologi."]
        default_hashtags = {"tips_hp": ["tips"], "info_teknologi": ["teknologi"]}
        default_trends = ["berita teknologi terbaru"]
        default_seeds = ["penemuan teknologi baru"]

    return {
        "taglines": _parse_json(brand_row.get("brand_taglines"), default_taglines),
        "hashtags": _parse_json(brand_row.get("base_hashtags"), default_hashtags),
        "trend_queries": _parse_json(brand_row.get("trend_queries"), default_trends),
        "topic_seed_queries": _parse_json(
            brand_row.get("topic_seed_queries"), default_seeds
        ),
    }


# ==========================================
# FUNGSI UNTUK FASE 2: RESEARCHER & WRITER
# ==========================================


def get_pending_ideas(brand_id: str) -> List[Dict[str, Any]]:
    """Mengambil ide riset yang belum ditulis (status 'pending')."""
    response = (
        supabase.table("content_ideas")
        .select("*")
        .eq("brand_id", brand_id)
        .eq("status", "pending")
        .order("tanggal_rencana")
        .execute()
    )
    return response.data or []


def mark_idea_as_written(idea_id: str) -> None:
    """Mengubah status ide menjadi 'written' setelah dijadikan script."""
    supabase.table("content_ideas").update({"status": "written"}).eq(
        "id", idea_id
    ).execute()


def get_plans_for_video(limit: int = 6) -> list:
    """Mengambil plan yang siap dirender video (prioritas tanggal terlama/hari ini)."""
    from datetime import date

    today = date.today().isoformat()

    res = (
        supabase.table("content_plans")
        .select("*")
        .eq("status", "done")
        .eq("video_status", "pending")
        .lte("tanggal_rencana", today)  # Ambil hari ini atau yang tertinggal
        .order("tanggal_rencana", desc=False)
        .limit(limit)
        .execute()
    )
    return res.data


def get_idea_by_id(idea_id: str) -> dict:
    """Mengambil data riset dari content_ideas berdasarkan ID."""
    res = supabase.table("content_ideas").select("*").eq("id", idea_id).execute()
    return res.data[0] if res.data else None


def get_brand_by_id(brand_id: str) -> dict:
    """Mengambil data brand."""
    res = supabase.table("brands").select("*").eq("id", brand_id).execute()
    return res.data[0] if res.data else None


def update_video_status(plan_id: str, status: str) -> None:
    """Update status render video."""
    supabase.table("content_plans").update({"video_status": status}).eq(
        "id", plan_id
    ).execute()


def save_motion_plan(brand_id: str, target_date: date, motion_plan: Dict[str, Any]) -> bool:
    """Menyimpan motion_plan ke kolom content_plans.motion_plan (jika kolom tersedia di Supabase)."""
    try:
        supabase.table("content_plans").update(
            {"motion_plan": motion_plan, "updated_at": _now_iso()}
        ).eq("brand_id", brand_id).eq("tanggal_rencana", target_date.isoformat()).execute()
        return True
    except Exception as e:
        msg = str(e)
        if "motion_plan" in msg or "PGRST204" in msg:
            print("   ?? Kolom 'motion_plan' belum ada di Supabase content_plans. Jalankan SQL ALTER TABLE untuk menyimpannya.")
            return False
        print(f"   ?? Gagal menyimpan motion_plan: {msg[:160]}")
        return False

