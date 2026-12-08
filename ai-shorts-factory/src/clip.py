#!/usr/bin/env python3
"""Clip extraction — cut segments from source video by timestamp.

Uses FFmpeg stream copy where possible (fast, lossless) with an optional
re-encode fallback for frame-accurate cuts.
"""

import json
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CLIPS_DIR = PROJECT_ROOT / "clips"
SOURCES_DIR = PROJECT_ROOT / "sources"

CLIPS_DIR.mkdir(exist_ok=True)


def _probe_duration(path):
    """Return video duration in seconds via ffprobe."""
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        return None
    try:
        return float(json.loads(result.stdout)["format"]["duration"])
    except (KeyError, ValueError):
        return None


def extract_clip(source_path, start, end, output_path=None, candidate_id=None,
                 reencode=True, padding=0.1):
    """Extract a clip from a source video.

    Args:
        source_path: Path to the source video.
        start: Start time in seconds.
        end: End time in seconds.
        output_path: Where to write the clip. Auto-generated if None.
        candidate_id: Used for the auto-generated filename.
        reencode: If True, re-encode for frame-accurate cuts. If False,
                  use stream copy (fast but may start on a prior keyframe).
        padding: Seconds of extra padding before start (clamped to 0).

    Returns:
        Path to the extracted clip, or None on failure.
    """
    source = Path(source_path)
    if not source.exists():
        print(f"Error: Source not found: {source}", file=sys.stderr)
        return None

    duration = _probe_duration(source)
    padded_start = max(0.0, start - padding)
    padded_end = end + padding
    if duration is not None:
        padded_end = min(padded_end, duration)

    clip_duration = padded_end - padded_start
    if clip_duration <= 0:
        print(f"Error: Invalid clip range {padded_start:.2f}-{padded_end:.2f}s", file=sys.stderr)
        return None

    if output_path is None:
        label = candidate_id or f"{start:.0f}_{end:.0f}"
        output_path = CLIPS_DIR / f"{source.stem}_{label}.mp4"
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if reencode:
        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{padded_start:.3f}",
            "-i", str(source),
            "-t", f"{clip_duration:.3f}",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            "-pix_fmt", "yuv420p",
            str(output_path),
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{padded_start:.3f}",
            "-i", str(source),
            "-t", f"{clip_duration:.3f}",
            "-c", "copy",
            "-avoid_negative_ts", "make_zero",
            str(output_path),
        ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"Error: FFmpeg clip extraction failed:\n{result.stderr[-500:]}", file=sys.stderr)
        return None

    if not output_path.exists() or output_path.stat().st_size == 0:
        print(f"Error: Clip output empty or missing: {output_path}", file=sys.stderr)
        return None

    actual_dur = _probe_duration(output_path)
    print(f"  Clip extracted: {output_path.name} ({actual_dur or clip_duration:.1f}s)")
    return output_path


def check_renderable(candidate):
    """Production gate. Returns (ok, reason).

    A candidate may be clipped or rendered only if a human approved it AND
    its source rights are verified. Enforced here so no caller can bypass it.
    """
    cid = candidate.get("candidate_id", "unknown")
    status = candidate.get("review_status", "pending")
    if status != "approved":
        return False, f"candidate {cid} is '{status}', not approved by a human"
    if not candidate.get("rights", {}).get("verified", False):
        return False, f"candidate {cid} has unverified source rights"
    return True, ""


def extract_candidate_clip(candidate, source_dir=None):
    """Extract a clip for an approved, rights-verified candidate.

    Looks up the source file from candidate['source_filename'] in the
    sources directory.

    Returns:
        Path to clip, or None if refused or on failure.
    """
    ok, reason = check_renderable(candidate)
    if not ok:
        print(f"Refused: {reason}", file=sys.stderr)
        return None

    source_dir = Path(source_dir) if source_dir else SOURCES_DIR
    source_file = source_dir / candidate["source_filename"]

    if not source_file.exists():
        print(f"Error: Source file not found: {source_file}", file=sys.stderr)
        return None

    return extract_clip(
        source_file,
        start=candidate["start"],
        end=candidate["end"],
        candidate_id=candidate.get("candidate_id"),
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Extract a clip from a source video")
    parser.add_argument("source", help="Path to source video")
    parser.add_argument("--start", type=float, required=True, help="Start time (seconds)")
    parser.add_argument("--end", type=float, required=True, help="End time (seconds)")
    parser.add_argument("--output", default=None, help="Output path")
    parser.add_argument("--stream-copy", action="store_true",
                        help="Use stream copy instead of re-encode")
    args = parser.parse_args()

    clip = extract_clip(args.source, args.start, args.end,
                        output_path=args.output, reencode=not args.stream_copy)
    if not clip:
        sys.exit(1)
