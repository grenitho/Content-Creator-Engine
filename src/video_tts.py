# src/video_tts.py
import os
import time
import asyncio
import edge_tts
from gtts import gTTS


class TTSError(RuntimeError):
    pass


def _check_file(path: str):
    """Pastikan file berhasil dibuat dan tidak kosong."""
    if not os.path.exists(path):
        raise TTSError(f"File TTS tidak ditemukan: {path}")
    size = os.path.getsize(path)
    if size < 1000:  # < 1KB biasanya file corrupt/kosong dari edge-tts
        raise TTSError(f"File TTS terlalu kecil ({size} bytes): {path}")


async def _edge_tts_async(text: str, path: str, voice: str, rate: str):
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    await communicate.save(path)


def tts(
    text: str, path: str, voice: str = "id-ID-ArdiNeural", rate: str = "+15%"
) -> str:
    """
    Generate suara dari teks.
    Primary: edge-tts (ArdiNeural)
    Fallback: gTTS (Google TTS)
    """
    text = text.strip()
    if not text:
        raise TTSError("Teks kosong, tidak bisa generate suara.")

    # 1. Coba edge-tts (maksimal 3 kali)
    for attempt in range(3):
        try:
            asyncio.run(_edge_tts_async(text, path, voice, rate))
            _check_file(path)
            return "edge-tts"
        except Exception as e:
            print(f"   ⚠️ edge-tts gagal (percobaan {attempt+1}/3): {str(e)[:100]}")
            time.sleep(2)

    # 2. Fallback ke gTTS
    print("   ⚠️ Beralih ke fallback gTTS...")
    try:
        # gTTS tidak butuh rate, melainkan slow=True/False
        tts_g = gTTS(text=text, lang="id", slow=False)
        tts_g.save(path)
        _check_file(path)
        return "gTTS"
    except Exception as e:
        # Hapus file rusak jika ada
        if os.path.exists(path):
            os.remove(path)
        raise TTSError(f"TTS total gagal (edge-tts & gTTS): {str(e)}")


if __name__ == "__main__":
    # Uji coba mandiri
    import subprocess

    out = "test_tts.mp3"
    print("Mengetes TTS...")
    engine = tts("Kereta ini tidak menyentuh rel sama sekali.", out)
    print(f"✅ Berhasil menggunakan {engine}. File tersimpan di {out}")

    # Coba putar otomatis (Windows)
    try:
        os.startfile(out)
    except Exception:
        pass
