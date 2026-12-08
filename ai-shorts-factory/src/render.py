#!/usr/bin/env python3
"""9:16 Short renderer — crop, caption and encode.

Takes an extracted clip and an ASS subtitle file and produces a final
1080x1920 MP4 ready for YouTube Shorts upload.

Crop strategy (from config/render.json):
  - center: centre-crop the source to 9:16 (default)
  - (future: face-track, pan)
"""

import json
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RENDERS_DIR = PROJECT_ROOT / "renders"
RENDERS_DIR.mkdir(exist_ok=True)

_render_path = PROJECT_ROOT / "config" / "render.json"
RENDER_CONFIG = json.loads(_render_path.read_text()) if _render_path.exists() else {}

OUTPUT_DEFAULTS = {
    "width": 1080,
    "height": 1920,
    "fps": 30,
    "video_codec": "libx264",
    "video_preset": "medium",
    "video_crf": 18,
    "audio_codec": "aac",
    "audio_bitrate": "192k",
    "pixel_format": "yuv420p",
}


def _out_cfg():
    merged = dict(OUTPUT_DEFAULTS)
    merged.update(RENDER_CONFIG.get("output", {}))
    return merged


def _probe_dimensions(path):
    """Return (width, height) of a video file."""
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_streams", "-select_streams", "v:0", str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        return None, None
    try:
        stream = json.loads(result.stdout)["streams"][0]
        return int(stream["width"]), int(stream["height"])
    except (KeyError, IndexError, ValueError):
        return None, None


def _build_crop_filter(src_w, src_h, out_w, out_h):
    """Build an FFmpeg crop+scale filter for centre-crop to target aspect.

    Strategy: scale so the smaller dimension fits, then centre-crop.
    """
    target_ratio = out_w / out_h
    source_ratio = src_w / src_h

    if source_ratio > target_ratio:
        # Source is wider — scale to match height, crop sides
        scale = f"scale=-2:{out_h}"
        crop = f"crop={out_w}:{out_h}"
    else:
        # Source is taller or same — scale to match width, crop top/bottom
        scale = f"scale={out_w}:-2"
        crop = f"crop={out_w}:{out_h}"

    return f"{scale},{crop}"


def render_short(clip_path, ass_path=None, output_path=None, candidate_id=None,
                 config_overrides=None):
    """Render a final 9:16 Short from a clip and optional ASS captions.

    Args:
        clip_path: Path to the extracted clip (any resolution).
        ass_path: Path to ASS subtitle file. None to render without captions.
        output_path: Where to write the final MP4. Auto-generated if None.
        candidate_id: Used for auto-generated filename.
        config_overrides: Dict of output config overrides.

    Returns:
        Path to the rendered Short, or None on failure.
    """
    clip = Path(clip_path)
    if not clip.exists():
        print(f"Error: Clip not found: {clip}", file=sys.stderr)
        return None

    cfg = _out_cfg()
    if config_overrides:
        cfg.update(config_overrides)

    out_w = cfg["width"]
    out_h = cfg["height"]

    src_w, src_h = _probe_dimensions(clip)
    if src_w is None:
        print(f"Error: Could not probe clip dimensions: {clip}", file=sys.stderr)
        return None

    crop_filter = _build_crop_filter(src_w, src_h, out_w, out_h)

    if ass_path and Path(ass_path).exists():
        ass_escaped = str(Path(ass_path)).replace("\\", "/").replace(":", "\\:")
        vf = f"{crop_filter},ass='{ass_escaped}'"
    else:
        vf = crop_filter

    if output_path is None:
        label = candidate_id or clip.stem
        output_path = RENDERS_DIR / f"{label}_short.mp4"
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        "ffmpeg", "-y",
        "-i", str(clip),
        "-vf", vf,
        "-c:v", cfg["video_codec"],
        "-preset", cfg["video_preset"],
        "-crf", str(cfg["video_crf"]),
        "-c:a", cfg["audio_codec"],
        "-b:a", cfg["audio_bitrate"],
        "-pix_fmt", cfg["pixel_format"],
        "-r", str(cfg["fps"]),
        str(output_path),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"Error: FFmpeg render failed:\n{result.stderr[-500:]}", file=sys.stderr)
        return None

    if not output_path.exists() or output_path.stat().st_size == 0:
        print(f"Error: Render output empty or missing: {output_path}", file=sys.stderr)
        return None

    file_mb = output_path.stat().st_size / (1024 * 1024)
    print(f"  Rendered: {output_path.name} ({file_mb:.1f} MB, {out_w}x{out_h})")
    return output_path


def render_candidate(candidate, clip_path, transcript_segments,
                     source_srt_path=None, config_overrides=None):
    """Full render pipeline for a single APPROVED, rights-verified candidate.

    Refuses (returns None) otherwise.

    1. Generate ASS captions from transcript segments for the clip range
    2. Render crop + captions into final 9:16 Short

    Args:
        candidate: Candidate dict with start, end, candidate_id.
        clip_path: Path to the already-extracted clip.
        transcript_segments: Full list of transcript segments.
        source_srt_path: Original SRT path (unused, kept for API compat).
        config_overrides: Render config overrides.

    Returns:
        Dict with render_path, ass_path and metadata, or None.
    """
    sys.path.insert(0, str(PROJECT_ROOT / "src"))
    import captions
    import clip as clip_mod

    ok, reason = clip_mod.check_renderable(candidate)
    if not ok:
        print(f"Refused: {reason}", file=sys.stderr)
        return None

    cid = candidate.get("candidate_id", "unknown")

    # Generate ASS for this candidate's time range
    ass_path = RENDERS_DIR / f"{cid}.ass"
    captions.generate_ass(
        transcript_segments,
        clip_start=candidate["start"],
        clip_end=candidate["end"],
        output_path=ass_path,
    )

    render_path = render_short(
        clip_path, ass_path=ass_path, candidate_id=cid,
        config_overrides=config_overrides,
    )

    if not render_path:
        return None

    return {
        "candidate_id": cid,
        "render_path": str(render_path),
        "ass_path": str(ass_path),
        "clip_path": str(clip_path),
        "resolution": f"{_out_cfg()['width']}x{_out_cfg()['height']}",
        "source_filename": candidate.get("source_filename", "unknown"),
    }


def render_approved(candidates_path, source_dir=None, transcripts_dir=None):
    """Render every human-approved candidate in a candidates JSON file.

    Reads review_status from disk (where review.py saves it), so only
    candidates a person approved are ever rendered. Returns list of results.
    """
    sys.path.insert(0, str(PROJECT_ROOT / "src"))
    import clip as clip_mod

    data = json.loads(Path(candidates_path).read_text())
    all_cands = data["candidates"] if isinstance(data, dict) else data
    approved = [c for c in all_cands if c.get("review_status") == "approved"]
    print(f"  {len(approved)} approved of {len(all_cands)} candidates "
          f"({len(all_cands) - len(approved)} not approved — skipped)")
    if not approved:
        print("  Nothing to render. Approve candidates first: python3 src/review.py "
              f"{candidates_path}")
        return []

    source_dir = Path(source_dir) if source_dir else clip_mod.SOURCES_DIR
    transcripts_dir = Path(transcripts_dir) if transcripts_dir else PROJECT_ROOT / "transcripts"

    results = []
    for i, cand in enumerate(approved, 1):
        cid = cand.get("candidate_id", "unknown")
        print(f"\n  [{i}/{len(approved)}] {cid} ({cand['start']:.1f}s-{cand['end']:.1f}s)")

        meta_path = transcripts_dir / f"{Path(cand['source_filename']).stem}.meta.json"
        if not meta_path.exists():
            print(f"    Skipped: transcript not found: {meta_path}", file=sys.stderr)
            continue
        segments = json.loads(meta_path.read_text())["segments"]

        clip_path = clip_mod.extract_candidate_clip(cand, source_dir=source_dir)
        if not clip_path:
            print("    Skipped: clip not extracted")
            continue

        res = render_candidate(cand, clip_path, segments)
        if res:
            results.append(res)
        else:
            print("    Skipped: render failed")
    return results


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Render 9:16 Shorts. Use --candidates to render APPROVED candidates only.")
    parser.add_argument("clip", nargs="?", help="Low-level: path to an extracted clip")
    parser.add_argument("--candidates", default=None,
                        help="Candidates JSON — renders only human-approved candidates")
    parser.add_argument("--ass", default=None, help="Low-level: ASS subtitle file")
    parser.add_argument("--output", default=None, help="Low-level: output path")
    args = parser.parse_args()

    if args.candidates:
        results = render_approved(args.candidates)
        print("\n  Rendered Shorts:")
        for r in results:
            print(f"    {r['render_path']}")
        if not results:
            sys.exit(1)
    elif args.clip:
        out = render_short(args.clip, ass_path=args.ass, output_path=args.output)
        if not out:
            sys.exit(1)
    else:
        parser.error("give --candidates <file> or a clip path")
