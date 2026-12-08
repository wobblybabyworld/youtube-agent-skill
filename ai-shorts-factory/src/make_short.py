#!/usr/bin/env python3
"""Make one finished Short from an original skit script — $0, fully local.

script (scripts/*.json)
  -> synthesised music + SFX            (audio_synth.py)
  -> animated 1080x1920 skit + audio    (skit.py)
  -> ASS captions + final 9:16 encode   (Stage 3: captions.py, render.py)
  -> metadata JSON (title, description, hashtags), status: pending_review
  -> automatic verification of the MP4

Nothing is published. The human approval step happens on the finished file.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import audio_synth
import captions
import render
import skit

QUALITY = {"video_crf": 10, "video_preset": "slow"}

CAPTION_STYLE = {
    "font": "Inter",
    "font_size": 88,
    "outline_width": 6,
    "shadow_depth": 2,
    "alignment": 8,
    "margin_v": 170,
    "max_chars_per_line": 20,
    "words_per_subtitle": 30,
}


def _ffprobe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
        capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def verify(mp4_path):
    """Check the finished MP4. Returns a dict of results; raises if a hard check fails."""
    info = _ffprobe(mp4_path)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    dur = float(info["format"]["duration"])
    vol = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(mp4_path), "-af", "volumedetect", "-vn", "-f", "null", "-"],
        capture_output=True, text=True).stderr
    mean = next((float(l.split("mean_volume:")[1].split()[0]) for l in vol.splitlines()
                 if "mean_volume:" in l), None)
    ebur = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(mp4_path), "-af", "ebur128=peak=true", "-vn", "-f", "null", "-"],
        capture_output=True, text=True).stderr
    tail = ebur[ebur.rfind("Summary:"):]
    lufs = next((float(l.split("I:")[1].split()[0]) for l in tail.splitlines() if l.strip().startswith("I:")), None)
    tp = next((float(l.split("Peak:")[1].split()[0]) for l in tail.splitlines() if l.strip().startswith("Peak:")), None)
    res = {
        "resolution": f"{v['width']}x{v['height']}",
        "video_codec": v["codec_name"],
        "audio_codec": a["codec_name"] if a else None,
        "duration_seconds": round(dur, 2),
        "audio_mean_volume_db": mean,
        "integrated_lufs": lufs,
        "true_peak_dbtp": tp,
        "video_bitrate_kbps": round(int(v.get("bit_rate", 0)) / 1000),
        "size_mb": round(Path(mp4_path).stat().st_size / 1048576, 2),
    }
    problems = []
    if (v["width"], v["height"]) != (1080, 1920):
        problems.append(f"resolution {res['resolution']} != 1080x1920")
    if v["codec_name"] != "h264":
        problems.append(f"video codec {v['codec_name']} != h264")
    if not a or a["codec_name"] != "aac":
        problems.append("missing/non-AAC audio")
    if mean is None or mean < -40:
        problems.append("audio is silent or missing")
    if not 15 <= dur <= 40:
        problems.append(f"duration {dur:.1f}s outside 15-40s")
    if tp is None or tp > -1.0:
        problems.append(f"true peak {tp} dBTP is above -1.0 dBTP")
    if problems:
        raise RuntimeError("verification failed: " + "; ".join(problems))
    return res


def make(script_path, out_dir=None, fps=None):
    script = skit.load_script(script_path)
    if fps:
        script["fps"] = fps
    sid = script["id"]
    out_dir = Path(out_dir) if out_dir else PROJECT_ROOT / "renders"
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=f"{sid}_") as tmp:
        tmp = Path(tmp)
        print(f"[1/4] Synthesising music + sound effects ...")
        wav = audio_synth.build(script, tmp / "audio.wav")

        print(f"[2/4] Rendering animation ({script['duration']}s @ {script.get('fps', 30)}fps) ...")
        base = skit.render_video(script, tmp / "skit.mp4", audio_path=wav, crf=QUALITY["video_crf"])

        print("[3/4] Adding captions and final 9:16 encode (Stage 3) ...")
        ass = captions.generate_ass(
            script["captions"], output_path=tmp / "captions.ass",
            config_overrides=CAPTION_STYLE)
        final = out_dir / f"{sid}_short.mp4"
        if not render.render_short(base, ass_path=ass, output_path=final, config_overrides=QUALITY):
            raise RuntimeError("Stage 3 render failed")

    print("[4/4] Verifying and writing metadata ...")
    checks = verify(final)
    meta = script.get("metadata", {})
    record = {
        "id": sid,
        "file": str(final),
        "lane": script.get("lane"),
        "title": meta.get("title"),
        "description": meta.get("description"),
        "hashtags": meta.get("hashtags", []),
        "verification": checks,
        "provenance": {
            "visuals": "Original animation drawn in code (Pillow); no third-party footage or images",
            "music_and_sfx": "Synthesised from scratch with numpy; no samples or licensed audio",
            "font": "Inter (SIL Open Font License)",
            "rights_category": "original_generated",
            "cost_usd": 0,
        },
        "youtube_disclosure_note": (
            "Clearly stylised animation with no realistic people; synthetic-content "
            "disclosure is likely not required, but confirm in YouTube Studio when uploading."),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "publish_status": "pending_review",
        "approved_by_human": False,
    }
    meta_path = out_dir / f"{sid}_metadata.json"
    meta_path.write_text(json.dumps(record, indent=2, ensure_ascii=False))
    return final, meta_path, checks


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Make one original Short from a skit script")
    ap.add_argument("script")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--fps", type=int, default=None)
    args = ap.parse_args()
    final, meta, checks = make(args.script, args.out_dir, args.fps)
    print("\nFinished Short:", final)
    print("Metadata:      ", meta)
    print("Checks:        ", json.dumps(checks))
    print("Status: pending_review — nothing has been published.")
