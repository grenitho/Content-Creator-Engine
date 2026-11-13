# src/video_script_generator.py
import os
import re
import time
import json
from google import genai
from google.genai import types
from . import video_schema

api_key = os.environ.get("GEMINI_API_KEY")
api_key_2 = os.environ.get("GEMINI_API_KEY_2")
_api_keys = [k for k in (api_key, api_key_2) if k]
_current_key_idx = 0

if not _api_keys:
    raise ValueError("❌ GEMINI_API_KEY tidak diset!")


def _get_client():
    global _current_key_idx
    return genai.Client(api_key=_api_keys[_current_key_idx])


MODEL_NAME = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"

# System prompt diadaptasi dari 00_BACA_DULU_CLAUDE.md
SYSTEM_PROMPT = """Kamu adalah penulis naskah video pendek untuk akun "{brand_name}" dengan karakter: "{persona}".
Tugasmu: Ubah DATA FAKTA menjadi naskah video 9:16 (TikTok/Reels) berdurasi 45-60 detik.

ATURAN KERAS:
1. Total 7-9 adegan. Adegan 1 (Hook) = 2 kalimat yang memancing rasa penasaran.
2. Satu adegan maksimal 3 kalimat pendek. Tiap kalimat WAJIB diakhiri titik (.), tanya (?), atau seru (!).
3. DILARANG mengarang fakta/angka baru. Gunakan HANYA yang ada di DATA FAKTA.
4. Prompt gambar dalam bahasa Inggris. DILARANG menyuruh AI menggambar teks/angka/logo.
5. DILARANG MENGGUNAKAN EMOJI dalam bentuk apapun.
6. Adegan terakhir WAJIB berisi ajakan "Follow".
7. Sisipkan minimal 1 kata kunci SEO utama di dalam teks adegan 1 dan 2.

GAYA HARI INI: {style_name} (Format: {format_name})
"""


def _validate_numbers(script: video_schema.VideoScript, fakta_inti: list) -> list:
    """Validasi anti-halusinasi: pastikan angka di script ada di fakta."""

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


def generate_script(
    brand_name: str,
    topik: str,
    fakta_inti: list,
    style_data: dict,
    max_retries: int = 3,
) -> video_schema.VideoScript:

    global _current_key_idx
    client = _get_client()

    style_name = style_data.get("pack", "sirene")
    format_name = style_data.get("format", "mitos_fakta")

    # Ambil persona dari brand config (di DB)
    persona = "Pria Indonesia berusia lanjut, ramah, edukatif, bahasa lisan sehari-hari"  # Default Bapak Gaptek
    if "Urban" in brand_name:
        persona = (
            "Pencerita misteri, suka cerita horor, atmosferik, seram tapi tidak gore"
        )

    sys_prompt = SYSTEM_PROMPT.format(
        brand_name=brand_name,
        persona=persona,
        style_name=style_name,
        format_name=format_name,
    )

    user_prompt = f"""Topik: {topik}

=== DATA FAKTA MUTLAK ===
{chr(10).join(f"- {f}" for f in fakta_inti)}

Buat naskah video sesuai skema JSON VideoScript. Ingat: 6-8 adegan, akhiri dengan CTA follow.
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

            # Validasi jumlah adegan & kata
            if not (6 <= len(script.scenes) <= 9):
                print(
                    f"   ⚠️ Jumlah adegan ({len(script.scenes)}) di luar batas 6-8. Retry..."
                )
                continue

            total_kata = sum(len(sc.text.split()) for sc in script.scenes)
            if total_kata > 140:  # ~60 detik
                print(f"   ⚠️ Terlalu panjang ({total_kata} kata). Retry...")
                continue

            # Validasi angka
            num_errors = _validate_numbers(script, fakta_inti)
            if num_errors:
                print(f"   ⚠️ Validasi angka gagal: {num_errors[0]}")
                user_prompt += (
                    f"\n\nPERBAIKAN: {num_errors[0]}. Gunakan HANYA angka dari fakta."
                )
                continue

            return script

        except Exception as e:
            print(
                f"   ⚠️ Gemini gagal (percobaan {attempt+1}/{max_retries}): {str(e)[:100]}"
            )
            time.sleep(3)
            # Rotasi key jika ada
            if len(_api_keys) > 1:
                _current_key_idx = (_current_key_idx + 1) % len(_api_keys)
                client = _get_client()

    raise RuntimeError("Gagal generate script video setelah beberapa percobaan.")
