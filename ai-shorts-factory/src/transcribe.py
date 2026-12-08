#!/usr/bin/env python3
"""Transcription using faster-whisper with accurate SRT timestamps.

Handles long gaming recordings and livestreams efficiently on CPU.
"""

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TRANSCRIPTS_DIR = PROJECT_ROOT / "transcripts"
TRANSCRIPTS_DIR.mkdir(exist_ok=True)


def format_srt_timestamp(seconds):
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def segments_to_srt(segments):
    lines = []
    for i, seg in enumerate(segments, 1):
        lines.append(str(i))
        lines.append(f"{format_srt_timestamp(seg['start'])} --> {format_srt_timestamp(seg['end'])}")
        lines.append(seg["text"].strip())
        lines.append("")
    return "\n".join(lines)


def transcribe(video_path, model_size="base", language=None, beam_size=5):
    """Transcribe a video file. Returns (segments_list, info_dict)."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("Error: faster-whisper not installed. Run: pip3 install faster-whisper", file=sys.stderr)
        sys.exit(1)

    video = Path(video_path).resolve()
    if not video.exists():
        print(f"Error: File not found: {video}", file=sys.stderr)
        sys.exit(1)

    print(f"Loading model: {model_size} (CPU, int8)")
    model = WhisperModel(model_size, device="cpu", compute_type="int8")

    file_size_mb = video.stat().st_size / (1024 * 1024)
    print(f"Transcribing: {video.name} ({file_size_mb:.1f} MB)")
    start_time = time.time()

    kwargs = {
        "beam_size": beam_size,
        "vad_filter": True,
        "vad_parameters": {"min_silence_duration_ms": 300},
    }
    if language:
        kwargs["language"] = language

    raw_segments, info = model.transcribe(str(video), **kwargs)

    segments = []
    for seg in raw_segments:
        segments.append({"start": seg.start, "end": seg.end, "text": seg.text})
        if len(segments) % 100 == 0:
            elapsed = time.time() - start_time
            print(f"  {len(segments)} segments ({seg.end:.0f}s into audio, {elapsed:.0f}s elapsed)")

    elapsed = time.time() - start_time
    duration = info.duration if info.duration else 0
    ratio = elapsed / duration if duration > 0 else 0

    print(f"  Complete: {len(segments)} segments in {elapsed:.1f}s")
    print(f"  Audio duration: {duration:.1f}s | Speed: {ratio:.2f}x realtime")
    if info.language:
        print(f"  Language: {info.language} ({info.language_probability:.0%})")

    return segments, {
        "language": info.language,
        "language_probability": info.language_probability,
        "duration": duration,
        "transcription_time_seconds": elapsed,
        "speed_ratio": round(ratio, 3),
        "model_size": model_size,
        "segment_count": len(segments),
    }


def run(video_path, model_size="base", language=None, output_name=None, beam_size=5):
    """Full transcription: transcribe, write SRT, write metadata."""
    video = Path(video_path).resolve()
    stem = output_name or video.stem

    segments, info = transcribe(video, model_size=model_size, language=language, beam_size=beam_size)

    srt_path = TRANSCRIPTS_DIR / f"{stem}.srt"
    srt_path.write_text(segments_to_srt(segments), encoding="utf-8")
    print(f"  SRT saved: {srt_path}")

    meta_path = TRANSCRIPTS_DIR / f"{stem}.meta.json"
    meta = {
        "source_file": str(video),
        "transcript_file": str(srt_path),
        **info,
        "segments": segments,
    }
    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=2)

    return srt_path, meta


def main():
    parser = argparse.ArgumentParser(description="Transcribe video to SRT using faster-whisper")
    parser.add_argument("video", help="Path to video file")
    parser.add_argument("--model", default="base",
                        choices=["tiny", "base", "small", "medium", "large-v3"],
                        help="Whisper model size (default: base)")
    parser.add_argument("--language", default=None, help="Language code (auto if omitted)")
    parser.add_argument("--output-name", default=None, help="Output filename stem")
    parser.add_argument("--beam-size", type=int, default=5)
    args = parser.parse_args()

    run(args.video, model_size=args.model, language=args.language,
        output_name=args.output_name, beam_size=args.beam_size)


if __name__ == "__main__":
    main()
