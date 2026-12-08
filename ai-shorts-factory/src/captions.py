#!/usr/bin/env python3
"""ASS caption generation from SRT transcript segments.

Reads styling from config/render.json and produces .ass files sized for
9:16 vertical Shorts (1080x1920). Segments are rebased to clip time and
split into lines of max_chars_per_line characters.
"""

import json
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_render_path = PROJECT_ROOT / "config" / "render.json"
RENDER_CONFIG = json.loads(_render_path.read_text()) if _render_path.exists() else {}
CAPTION_DEFAULTS = {
    "font": "Arial",
    "font_size": 48,
    "primary_color": "&H00FFFFFF",
    "outline_color": "&H00000000",
    "outline_width": 3,
    "shadow_depth": 1,
    "alignment": 2,
    "margin_v": 120,
    "max_chars_per_line": 30,
    "words_per_subtitle": 6,
}


def _cfg():
    """Merged caption config: render.json overrides defaults."""
    merged = dict(CAPTION_DEFAULTS)
    merged.update(RENDER_CONFIG.get("captions", {}))
    return merged


def _format_ass_time(seconds):
    """Format seconds as ASS timestamp: H:MM:SS.cc (centiseconds)."""
    if seconds < 0:
        seconds = 0.0
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int(round((seconds % 1) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _wrap_text(text, max_chars):
    """Wrap text to max_chars per line, breaking on word boundaries."""
    words = text.split()
    lines = []
    current = []
    length = 0
    for word in words:
        new_length = length + len(word) + (1 if current else 0)
        if new_length > max_chars and current:
            lines.append(" ".join(current))
            current = [word]
            length = len(word)
        else:
            current.append(word)
            length = new_length
    if current:
        lines.append(" ".join(current))
    return "\\N".join(lines)


def _chunk_segments(segments, words_per_sub):
    """Re-chunk segments into subtitle events of roughly words_per_sub words.

    Each input segment may contain many words. This splits them into
    smaller display groups so captions are readable at Shorts pace.
    """
    chunks = []
    buffer_words = []
    buf_start = None
    buf_end = None

    for seg in segments:
        words = seg["text"].strip().split()
        if not words:
            continue

        seg_start = seg["start"]
        seg_end = seg["end"]
        seg_duration = seg_end - seg_start

        if len(words) <= words_per_sub and not buffer_words:
            chunks.append({
                "start": seg_start,
                "end": seg_end,
                "text": seg["text"].strip(),
            })
            continue

        time_per_word = seg_duration / len(words) if words else 0
        for i, word in enumerate(words):
            if buf_start is None:
                buf_start = seg_start + i * time_per_word

            buffer_words.append(word)
            buf_end = seg_start + (i + 1) * time_per_word

            if len(buffer_words) >= words_per_sub:
                chunks.append({
                    "start": buf_start,
                    "end": buf_end,
                    "text": " ".join(buffer_words),
                })
                buffer_words = []
                buf_start = None
                buf_end = None

    if buffer_words and buf_start is not None:
        chunks.append({
            "start": buf_start,
            "end": buf_end,
            "text": " ".join(buffer_words),
        })

    return chunks


def segments_for_range(segments, start, end):
    """Filter and rebase segments to a clip's time range.

    Returns segments with times relative to clip start (0-based).
    Segments that partially overlap are trimmed.
    """
    result = []
    for seg in segments:
        seg_start = seg["start"]
        seg_end = seg["end"]

        if seg_end <= start or seg_start >= end:
            continue

        clipped_start = max(seg_start, start) - start
        clipped_end = min(seg_end, end) - start
        if clipped_end - clipped_start < 0.05:
            continue

        result.append({
            "start": clipped_start,
            "end": clipped_end,
            "text": seg["text"].strip(),
        })
    return result


def generate_ass(segments, clip_start=0.0, clip_end=None, output_path=None,
                 width=1080, height=1920, config_overrides=None):
    """Generate an ASS subtitle file from transcript segments.

    Args:
        segments: List of {"start", "end", "text"} dicts. If clip_start
                  and clip_end are given, times are rebased to the clip.
        clip_start: Original video start time for the clip.
        clip_end: Original video end time for the clip.
        output_path: Where to write the .ass file. Required.
        width: Video width (default 1080).
        height: Video height (default 1920).
        config_overrides: Dict of caption config overrides.

    Returns:
        Path to the generated .ass file.
    """
    cfg = _cfg()
    if config_overrides:
        cfg.update(config_overrides)

    if clip_end is not None:
        clipped = segments_for_range(segments, clip_start, clip_end)
    else:
        clipped = [{"start": s["start"], "end": s["end"], "text": s["text"].strip()}
                    for s in segments]

    chunked = _chunk_segments(clipped, cfg["words_per_subtitle"])

    header = _build_header(cfg, width, height)
    events = _build_events(chunked, cfg)

    ass_text = header + events
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(ass_text, encoding="utf-8-sig")

    print(f"  ASS captions: {output_path.name} ({len(chunked)} events)")
    return output_path


def _build_header(cfg, width, height):
    """Build ASS file header with script info and style."""
    return (
        "[Script Info]\n"
        "Title: Unhinged Planet Short\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {width}\n"
        f"PlayResY: {height}\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{cfg['font']},{cfg['font_size']},"
        f"{cfg['primary_color']},&H000000FF,"
        f"{cfg['outline_color']},&H80000000,"
        f"-1,0,0,0,"
        f"100,100,0,0,"
        f"1,{cfg['outline_width']},{cfg['shadow_depth']},"
        f"{cfg['alignment']},40,40,{cfg['margin_v']},1\n"
        "\n"
    )


def _build_events(chunks, cfg):
    """Build ASS dialogue events from chunked segments."""
    max_chars = cfg["max_chars_per_line"]
    lines = [
        "[Events]\n",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n",
    ]

    for chunk in chunks:
        start = _format_ass_time(chunk["start"])
        end = _format_ass_time(chunk["end"])
        text = _wrap_text(chunk["text"], max_chars)
        lines.append(
            f"Dialogue: 0,{start},{end},Default,,0,0,0,,{text}\n"
        )

    return "".join(lines)


def parse_srt(srt_path):
    """Parse an SRT file into segment dicts."""
    text = Path(srt_path).read_text(encoding="utf-8")
    segments = []
    blocks = re.split(r"\n\n+", text.strip())

    for block in blocks:
        lines = block.strip().split("\n")
        if len(lines) < 3:
            continue

        time_match = re.match(
            r"(\d{2}):(\d{2}):(\d{2}),(\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2}),(\d{3})",
            lines[1],
        )
        if not time_match:
            continue

        g = time_match.groups()
        start = int(g[0]) * 3600 + int(g[1]) * 60 + int(g[2]) + int(g[3]) / 1000
        end = int(g[4]) * 3600 + int(g[5]) * 60 + int(g[6]) + int(g[7]) / 1000
        text = " ".join(lines[2:])

        segments.append({"start": start, "end": end, "text": text})

    return segments


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate ASS captions from SRT")
    parser.add_argument("srt", help="Path to SRT file")
    parser.add_argument("--output", required=True, help="Output .ass file path")
    parser.add_argument("--clip-start", type=float, default=0.0)
    parser.add_argument("--clip-end", type=float, default=None)
    args = parser.parse_args()

    segs = parse_srt(args.srt)
    generate_ass(segs, clip_start=args.clip_start, clip_end=args.clip_end,
                 output_path=args.output)
