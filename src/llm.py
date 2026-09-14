# src/llm.py
import os
import json
from datetime import date, timedelta
from typing import List, Dict, Any, Optional
import google.generativeai as genai
from dotenv import load_dotenv

# Memuat variabel dari file .env (untuk testing lokal)
load_dotenv()

# ==========================================
# INISIALISASI GEMINI API
# ==========================================
api_key = os.environ.get("GEMINI_API_KEY")
if not api_key:
    raise ValueError("❌ Error: GEMINI_API_KEY wajib diset di environment variables!")

genai.configure(api_key=api_key)

# Menggunakan Gemini 3.5 Flash Lite dengan JSON Mode
# JSON Mode memaksa AI untuk HANYA mengembalikan string JSON yang valid,
# sehingga kita tidak perlu pusing membersihkan teks tambahan (seperti "Tentu, ini JSONnya:...")
model = genai.GenerativeModel(
    model_name="gemini-3.5-flash-lite",
    generation_config={"response_mime_type": "application/json"},
)


# ==========================================
# HELPER FUNCTIONS
# ==========================================


def _build_system_instruction(
    brand_name: str, persona_prompt: str, num_days: int
) -> str:
    """
    Membangun instruksi sistem yang sangat ketat untuk Gemini.
    Menggabungkan aturan format JSON dengan persona spesifik brand.
    """
    return f"""
Anda adalah Social Media Manager untuk brand "{brand_name}".
Karakter dan gaya bahasa brand: {persona_prompt}

Tugas Anda: Membuat rencana konten untuk {num_days} hari ke depan.

ATURAN SANGAT KETAT:
1. Output HANYA dalam format JSON array yang valid. Jangan ada teks pembuka, penutup, atau markdown block.
2. Setiap item dalam array harus memiliki struktur persis seperti ini:
   {{
     "tanggal": "YYYY-MM-DD",
     "topik": "Judul singkat yang memancing rasa penasaran (maksimal 10 kata)",
     "caption": "Caption lengkap dengan gaya bahasa brand, gunakan emoji yang relevan, jangan menggurui, akhiri dengan 3-5 hashtag yang relevan.",
     "image_prompts": [
       "Prompt bahasa Inggris 1 untuk AI image generator (gaya fotorealistik, pencahayaan hangat, subjek relevan dengan topik)",
       "Prompt bahasa Inggris 2 (sudut pandang berbeda atau detail berbeda)",
       "Prompt bahasa Inggris 3 (suasana atau konteks berbeda)"
     ]
   }}
3. Pastikan prompt gambar TIDAK mengandung teks atau watermark. Fokus pada visual subjek dan suasana.
4. Variasikan topik agar tidak membosankan, tapi tetap relevan dengan target audiens brand ini.
"""


def _parse_json_response(text: str) -> Any:
    """
    Membersihkan respons JSON jika Gemini tetap menyisipkan markdown block
    (meskipun JSON mode seharusnya mencegah ini, ini adalah langkah keamanan ekstra).
    """
    text = text.strip()
    if text.startswith("```json"):
        text = text[7:]
    if text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]

    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(
            f"❌ Gemini mengembalikan JSON yang tidak valid: {e}\nRaw text: {text[:200]}..."
        )


# ==========================================
# FUNGSI UNTUK WORKFLOW A: WEEKLY PLANNER
# ==========================================


def generate_weekly_plan(
    brand_name: str, persona_prompt: str, start_date: date, num_days: int = 7
) -> List[Dict[str, Any]]:
    """
    Meminta Gemini membuat rencana konten untuk beberapa hari ke depan (default 7 hari).
    start_date: Tanggal hari pertama (biasanya Senin minggu depan).
    """
    end_date = start_date + timedelta(days=num_days - 1)

    prompt_user = f"""
    Buatlah rencana konten dari tanggal {start_date.isoformat()} sampai {end_date.isoformat()}.
    Pastikan field "tanggal" di setiap item JSON diisi dengan tanggal yang berurutan dan persis sesuai rentang tersebut.
    """

    system_instruction = _build_system_instruction(brand_name, persona_prompt, num_days)

    # Memanggil Gemini
    response = model.generate_content(
        [system_instruction, prompt_user],
        generation_config={"response_mime_type": "application/json"},
    )

    # Parse dan validasi hasil
    parsed_data = _parse_json_response(response.text)

    if not isinstance(parsed_data, list):
        raise ValueError("❌ Format JSON dari Gemini bukan berupa Array/List.")

    return parsed_data


# ==========================================
# FUNGSI UNTUK WORKFLOW B: REGENERATE DAY
# ==========================================


def regenerate_single_day(
    brand_name: str,
    persona_prompt: str,
    target_date: date,
    specific_topic: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Meminta Gemini membuat ulang rencana konten untuk SATU hari spesifik.
    Jika specific_topic diisi, Gemini akan menggunakan topik tersebut. Jika kosong, Gemini yang memilih.
    """
    topik_instruksi = (
        f"Gunakan topik spesifik ini: '{specific_topic}'."
        if specific_topic
        else "Pilihlah topik yang menarik dan relevan secara acak."
    )

    prompt_user = f"""
    Buatlah rencana konten untuk SATU hari saja, yaitu tanggal {target_date.isoformat()}.
    {topik_instruksi}
    Pastikan field "tanggal" di JSON diisi persis dengan {target_date.isoformat()}.
    """

    system_instruction = _build_system_instruction(brand_name, persona_prompt, 1)

    # Memanggil Gemini
    response = model.generate_content(
        [system_instruction, prompt_user],
        generation_config={"response_mime_type": "application/json"},
    )

    # Parse hasil
    parsed_data = _parse_json_response(response.text)

    # Karena kita minta 1 hari, pastikan hasilnya adalah list yang berisi 1 dictionary
    if isinstance(parsed_data, list) and len(parsed_data) > 0:
        return parsed_data[0]
    elif isinstance(parsed_data, dict):
        return parsed_data
    else:
        raise ValueError("❌ Format JSON dari Gemini untuk single day tidak valid.")
