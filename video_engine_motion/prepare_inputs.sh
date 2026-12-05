#!/bin/bash
# Ekstrak semua zip upload user (voice/gambar) ke /home/claude/inputs lalu tampilkan daftar file + durasi mp3.
# Zip template ini sendiri (bapak_gaptek*) dilewati.
mkdir -p /home/claude/inputs
for z in /mnt/user-data/uploads/*.zip; do
  [ -e "$z" ] || continue
  case "$(basename "$z")" in bapak_gaptek*) continue;; esac
  unzip -o -q "$z" -d /home/claude/inputs/ && echo "extracted: $z"
done
echo "--- uploads:";  ls -1 /mnt/user-data/uploads
echo "--- inputs:";   find /home/claude/inputs -type f | sort
echo "--- riwayat gaya (jika ada):"; find /mnt/user-data/uploads /home/claude/inputs -name 'style_history.json' 2>/dev/null
echo "--- durasi audio:"
for f in $(find /mnt/user-data/uploads /home/claude/inputs -iname '*.mp3' | sort -V); do
  printf "%s  " "$(basename $f)"; ffprobe -v error -show_entries format=duration -of csv=p=0 "$f"
done
