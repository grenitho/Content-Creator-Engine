# src/db.py
import os
from datetime import date
from typing import List, Dict, Any, Optional
from supabase import create_client, Client
from dotenv import load_dotenv

# Memuat variabel dari file .env (Hanya berfungsi saat testing di laptop/lokal).
# Saat berjalan di GitHub Actions, ini akan diabaikan dan membaca dari GitHub Secrets.
load_dotenv()


def get_supabase_client() -> Client:
    """
    Menginisialisasi dan mengembalikan client Supabase.
    Menggunakan SERVICE_ROLE_KEY untuk hak akses penuh (bypass RLS)
    karena ini adalah backend automation.
    """
    url: str = os.environ.get("SUPABASE_URL")
    key: str = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")

    if not url or not key:
        raise ValueError(
            "❌ Error: SUPABASE_URL dan SUPABASE_SERVICE_ROLE_KEY wajib diset di environment variables!"
        )

    return create_client(url, key)


# Inisialisasi client secara global agar koneksi dibuat hanya sekali saat script dimulai
supabase: Client = get_supabase_client()


# ==========================================
# FUNGSI UNTUK WORKFLOW A: WEEKLY PLANNER
# ==========================================


def get_active_brands() -> List[Dict[str, Any]]:
    """
    Mengambil semua brand yang aktif (is_active = true).
    Digunakan oleh Planner untuk melakukan looping pembuatan konten.
    """
    response = supabase.table("brands").select("*").eq("is_active", True).execute()
    return response.data


def get_recent_content_history(
    brand_id: str, topic_limit: int = 365, visual_object_limit: int = 25
) -> Dict[str, List[str]]:
    """
    Mengambil topik & image_prompts dari konten-konten terakhir suatu brand
    (diurutkan dari yang paling baru), untuk dikirim ke Gemini sebagai konteks
    "jangan ulangi ini" saat membuat rencana baru.

    'topic_limit' (default 365, ~1 tahun kalau posting harian) SENGAJA jauh lebih
    besar dari 'visual_object_limit' (default 25, ~beberapa minggu terakhir):
    - topik itu teks PENDEK (beberapa kata), jadi aman diambil sampai 1 tahun
      tanpa bikin prompt ke Gemini membengkak.
    - image_prompts itu teks PANJANG (kalimat deskripsi visual bahasa Inggris x
      5-7 slide), kalau ikut diambil sampai 1 tahun, prompt ke Gemini bisa jadi
      sangat panjang dan justru menurunkan kepatuhan terhadap instruksi lain
      (lihat catatan soal "instruction overload" di llm.py). Jadi utuk objek
      visual, cukup histori yang beneran masih relevan/baru saja.
    """
    fetch_limit = max(topic_limit, visual_object_limit)
    response = (
        supabase.table("content_plans")
        .select("topik, image_prompts")
        .eq("brand_id", brand_id)
        .order("tanggal_rencana", desc=True)
        .limit(fetch_limit)
        .execute()
    )

    rows = response.data or []
    topics = [r["topik"] for r in rows[:topic_limit] if r.get("topik")]

    # image_prompts adalah list per row; ratakan jadi satu list string, HANYA dari
    # baris-baris terbaru (visual_object_limit), bukan dari semua 'rows'.
    visual_objects: List[str] = []
    for r in rows[:visual_object_limit]:
        prompts = r.get("image_prompts") or []
        visual_objects.extend(prompts)

    return {"topics": topics, "visual_objects": visual_objects}


def insert_content_plans(brand_id: str, plans: List[Dict[str, Any]]) -> None:
    """
    Menyimpan daftar rencana konten (biasanya 7 hari) ke database.
    Input 'plans' adalah list of dictionary berisi: tanggal_rencana, topik, caption, image_prompts.
    """
    # Menambahkan brand_id ke setiap dictionary di dalam list
    for plan in plans:
        plan["brand_id"] = brand_id
        plan["status"] = "draft"  # Default status saat pertama kali dibuat

    # Insert data ke Supabase
    response = supabase.table("content_plans").insert(plans).execute()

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
) -> None:
    """
    Menimpa (overwrite) rencana konten untuk satu hari spesifik dari brand tertentu.
    Digunakan saat admin melakukan regenerate manual via GitHub Actions.

    'new_slide_texts' opsional (default None -> kolom slide_texts TIDAK disentuh)
    supaya pemanggilan lama yang belum mengirim parameter ini tetap jalan tanpa
    error. Tapi run_regenerate.py SEHARUSNYA selalu mengirim slide_texts baru
    juga -- kalau tidak, teks yang ditempel di gambar akan tetap teks LAMA yang
    sudah tidak nyambung dengan topik/caption yang baru saja di-regenerate.
    """
    update_fields = {
        "topik": new_topik,
        "caption": new_caption,
        "image_prompts": new_prompts,
        "status": "draft",  # Reset ke draft agar bisa direview ulang
        "updated_at": "now()",
    }
    if new_slide_texts is not None:
        update_fields["slide_texts"] = new_slide_texts

    response = (
        supabase.table("content_plans")
        .update(update_fields)
        .eq("brand_id", brand_id)
        .eq("tanggal_rencana", target_date.isoformat())
        .execute()
    )

    if response.count == 0:
        print(
            f"⚠️ Peringatan: Tidak ada data yang diupdate. Pastikan tanggal {target_date} sudah ada di database untuk brand ini."
        )


# ==========================================
# FUNGSI UNTUK WORKFLOW C: DAILY EXECUTOR
# ==========================================


def get_today_plans() -> List[Dict[str, Any]]:
    """
    Mengambil rencana konten untuk HARI INI yang berstatus 'draft' atau 'approved'.
    Digunakan oleh Executor untuk diproses dan diposting.
    """
    today_str = date.today().isoformat()

    # Kita gunakan filter .in_ untuk mengambil status draft atau approved
    response = (
        supabase.table("content_plans")
        .select("*, brands(brand_name, tg_bot_token, tg_chat_id)")
        .eq("tanggal_rencana", today_str)
        .in_("status", ["draft", "approved"])
        .execute()
    )

    return response.data


def mark_plan_as_done(plan_id: str) -> None:
    """
    Mengubah status rencana konten menjadi 'done' setelah berhasil diposting ke Telegram.
    """
    supabase.table("content_plans").update(
        {"status": "done", "updated_at": "now()"}
    ).eq("id", plan_id).execute()
