# src/video/motion_generator.py
import json
import os
import shutil
import subprocess
import sys
from typing import Any, Dict, Optional

from . import animation_planner


def prepare_motion_project(
    script_dict: Dict[str, Any],
    brand_cfg: Dict[str, Any],
    audio_src_dir: str,
    motion_slug_dir: str,
    motion_engine_dir: str = "video_engine_motion",
    motion_plan: Optional[Dict[str, Any]] = None,
) -> str:
    """Executor ringan: merakit proyek full-motion 1080x1920 dengan animasi kustom per topik."""
    inputs_dir = os.path.join(motion_slug_dir, "inputs")
    work_dir = os.path.join(motion_slug_dir, "work")
    out_dir = os.path.join(motion_slug_dir, "out")
    os.makedirs(inputs_dir, exist_ok=True)
    os.makedirs(work_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)

    old_frames = os.path.join(work_dir, "web", "frames")
    if os.path.exists(old_frames):
        shutil.rmtree(old_frames)

    if not motion_plan or not motion_plan.get("custom_anims_js") or not motion_plan.get("scenes"):
        print("[EXECUTOR INFO] Merencanakan animasi kustom sesuai topik...")
        motion_plan = animation_planner.plan_motion_for_script(
            script_dict=script_dict,
            topik=script_dict.get("topik", script_dict.get("judul", "")),
        )

    active_script = motion_plan.get("script") or script_dict
    scenes = active_script.get("scenes", [])
    num_scenes = len(scenes)
    scene_plans = motion_plan.get("scenes") or []
    anim_names = motion_plan.get("anim_names") or [f"sc_{i+1}" for i in range(num_scenes)]

    for i in range(1, num_scenes + 1):
        src_v = os.path.join(audio_src_dir, f"v{i}.mp3")
        dst_v = os.path.join(inputs_dir, f"v{i}.mp3")
        if not os.path.exists(src_v):
            raise FileNotFoundError(f"Audio tidak ditemukan untuk full-motion: {src_v}")
        shutil.copy2(src_v, dst_v)

    themes = []
    for idx in range(num_scenes):
        sp = scene_plans[idx] if idx < len(scene_plans) else {}
        themes.append(sp.get("bg_theme") or ("emas" if idx == 0 else "air"))

    make_bg_script = os.path.abspath(os.path.join(motion_engine_dir, "make_bg.py"))
    subprocess.run(
        [
            sys.executable,
            make_bg_script,
            "--themes",
            ",".join(themes),
            "--n",
            str(num_scenes),
            "--out",
            os.path.abspath(inputs_dir),
        ],
        check=True,
    )

    custom_js_path = os.path.abspath(os.path.join(motion_slug_dir, "custom_anims.js"))
    with open(custom_js_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(motion_plan["custom_anims_js"])

    slug = active_script.get("slug", "video")
    motion_scenes = []
    for idx, sc in enumerate(scenes):
        sp = scene_plans[idx] if idx < len(scene_plans) else {}
        fn_name = sp.get("custom_fn") or (anim_names[idx] if idx < len(anim_names) else f"sc_{idx+1}")
        sc_cfg = {
            "img": f"bg{idx + 1}.jpg",
            "v": f"v{idx + 1}.mp3",
            "text": sc["text"],
            "anim_at": 0.0,
            "fx2": "off",
            "tpl": {
                "custom_fn": fn_name,
                "pola_visual": sp.get("pola_visual", "neutral_flow"),
                "big_text": sp.get("big_text", ""),
                "kata_pemicu": sp.get("kata_pemicu", ""),
                "warna_aksen": sp.get("warna_aksen", "#48DCF5"),
                "labels": sp.get("labels", []),
            },
        }
        if sc.get("chips"):
            sc_cfg["chips"] = sc["chips"]
        if sc.get("pills"):
            sc_cfg["pills"] = sc["pills"]
        motion_scenes.append(sc_cfg)

    cfg = {
        "output": f"{slug}_fullmotion.mp4",
        "topic": active_script.get("judul", ""),
        "fx_level": "normal",
        "work_dir": os.path.abspath(work_dir),
        "out_dir": os.path.abspath(out_dir),
        "input_dirs": [os.path.abspath(inputs_dir)],
        "style": {
            "pack": "sinema",
            "format": "bebas",
            "hook_fx": "kilat",
            "hook_text": "naik",
        },
        "hook": active_script.get("hook", {}),
        "custom_anims_js": custom_js_path,
        "custom_anim_names": anim_names,
        "scenes": motion_scenes,
    }
    if brand_cfg:
        cfg["brand"] = brand_cfg

    cfg_path = os.path.abspath(os.path.join(motion_slug_dir, "config.json"))
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)

    return cfg_path
