#!/bin/bash
# Render penuh dilepas dari shell supaya tidak mati saat tool call selesai (WAJIB untuk render video).
# pakai: bash run_detached.sh config.json   -> cek: tail -2 <work_dir>/build.log
DIR="$(cd "$(dirname "$0")" && pwd)"
WORK=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('work_dir','/home/claude/work'))" "$1")
mkdir -p "$WORK"
(setsid nohup python3 "$DIR/build.py" "$1" all > "$WORK/build.log" 2>&1 < /dev/null &)
sleep 4; echo started; tail -2 "$WORK/build.log"
