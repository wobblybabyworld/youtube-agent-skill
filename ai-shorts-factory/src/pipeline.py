#!/usr/bin/env python3
"""Stage 1 pipeline: ingest, transcribe, and detect scenes."""

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import ingest
import transcribe
import scenes


def process(source, rights="own_recording", rights_notes="",
            model_size="base", language=None, skip_scenes=False):
    """Full Stage 1 pipeline: ingest -> transcribe -> scene detect."""
    print("=" * 60)
    print("  Unhinged Planet — AI Shorts Factory — Stage 1")
    print("=" * 60)

    # Step 1: Ingest
    print("\n--- Step 1: Ingestion ---")
    if source.startswith(("http://", "https://", "www.")):
        entry = ingest.ingest_url(source, rights=rights, rights_notes=rights_notes)
    elif Path(source).exists():
        entry = ingest.ingest_local(source, rights=rights, rights_notes=rights_notes)
    else:
        print(f"Error: '{source}' is not a valid file or URL", file=sys.stderr)
        return None

    if not entry:
        print("Error: Ingestion failed", file=sys.stderr)
        return None

    if not entry["rights"]["verified"]:
        print("\nWarning: Rights not verified — this source cannot be used in production.")

    video_path = ingest.SOURCES_DIR / entry["filename"]
    if not video_path.exists():
        print(f"Error: Source file missing: {video_path}", file=sys.stderr)
        return None

    # Step 2: Transcribe
    print(f"\n--- Step 2: Transcription (model: {model_size}) ---")
    srt_path, trans_meta = transcribe.run(
        video_path, model_size=model_size, language=language
    )

    # Step 3: Scene detection
    scene_data = None
    if not skip_scenes:
        print("\n--- Step 3: Scene Detection ---")
        scene_data = scenes.run(video_path)
    else:
        print("\n--- Step 3: Scene Detection (skipped) ---")

    # Summary
    print("\n" + "=" * 60)
    print("  Pipeline Complete")
    print("=" * 60)
    print(f"  Source:      {entry['filename']}")
    print(f"  Duration:    {entry.get('duration_seconds', 0):.1f}s")
    print(f"  Rights:      {entry['rights']['description']}")
    print(f"  Transcript:  {srt_path.name} ({trans_meta['segment_count']} segments)")
    print(f"  Language:    {trans_meta.get('language', 'unknown')}")
    print(f"  Speed:       {trans_meta.get('speed_ratio', 0):.2f}x realtime")
    if scene_data:
        print(f"  Scenes:      {len(scene_data)}")
    print(f"\n  Ready for Stage 2 (candidate identification)")

    return {
        "ingestion": entry,
        "transcription": trans_meta,
        "srt_path": str(srt_path),
        "scenes": scene_data,
    }


def main():
    parser = argparse.ArgumentParser(
        description="AI Shorts Factory Stage 1 — ingest, transcribe, detect scenes"
    )
    parser.add_argument("source", help="Local file path or YouTube URL")
    parser.add_argument("--rights", default="own_recording",
                        choices=list(ingest.RIGHTS_CATEGORIES.keys()))
    parser.add_argument("--rights-notes", default="")
    parser.add_argument("--model", default="base",
                        choices=["tiny", "base", "small", "medium", "large-v3"])
    parser.add_argument("--language", default=None)
    parser.add_argument("--skip-scenes", action="store_true",
                        help="Skip scene detection step")
    args = parser.parse_args()

    result = process(
        args.source, rights=args.rights, rights_notes=args.rights_notes,
        model_size=args.model, language=args.language, skip_scenes=args.skip_scenes,
    )
    if not result:
        sys.exit(1)


if __name__ == "__main__":
    main()
