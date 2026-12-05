# src/video_style.py
import os
import json
import subprocess
import sys


def pick_style(topic_type: str, engine_dir: str = "video_engine") -> dict:
    """
    Memanggil pick_style.py dari mesin v3 untuk mengundi gaya.
    Menyimpan riwayat ke video_engine/style_history.json.
    """
    history_file = os.path.join(engine_dir, "style_history.json")
    script_path = os.path.join(engine_dir, "pick_style.py")

    if not os.path.exists(script_path):
        raise FileNotFoundError(f"Tidak menemukan {script_path}")

    # Siapkan argumen
    cmd = [sys.executable, script_path, "--topic", topic_type, "--save", history_file]

    # Jika riwayat sudah ada, gunakan sebagai history-file
    if os.path.exists(history_file):
        cmd.extend(["--history-file", history_file])

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        output = result.stdout

        # Ekstrak baris JSON dari output
        # pick_style.py mencetak "BLOK config.json ->  "style": {...}"
        style_json_str = None
        for line in output.splitlines():
            if "BLOK config.json" in line:
                # Ambil bagian setelah "->", lalu hapus prefix '"style": '
                raw = line.split("->", 1)[1].strip()
                style_json_str = raw.replace('"style": ', "")
                break

        if not style_json_str:
            raise ValueError("Gagal mengekstrak JSON style dari output pick_style.py")

        style_dict = json.loads(style_json_str)
        return style_dict

    except subprocess.CalledProcessError as e:
        print(f"Error output: {e.stdout}\n{e.stderr}")
        raise RuntimeError(f"pick_style.py gagal: {e}")
