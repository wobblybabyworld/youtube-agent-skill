#!/usr/bin/env python3
"""AI Shorts Factory pipeline — Stage 1 + Stage 2 + Stage 3.

Stage 1: ingest, transcribe, detect scenes.
Stage 2: detect candidate moments, score, extract, allocate.
Stage 3: clip extraction, ASS captions, 9:16 rendering.
"""

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import ingest
import transcribe
import scenes
import candidates as cand_mod
import allocate
import clip
import captions
import render


def process(source, rights="own_recording", rights_notes="",
            model_size="base", language=None, skip_scenes=False,
            skip_stage2=False, skip_stage3=False, batch_size=5,
            render_approved_only=True):
    """Full pipeline: ingest -> transcribe -> scenes -> detect -> score -> allocate -> render."""
    print("=" * 60)
    print("  Unhinged Planet — AI Shorts Factory")
    print("=" * 60)

    # ── Stage 1 ────────────────────────────────────────────────────────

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
    scenes_path = None
    if not skip_scenes:
        print("\n--- Step 3: Scene Detection ---")
        scene_data = scenes.run(video_path)
        stem = video_path.stem
        possible_scenes = PROJECT_ROOT / "metadata" / f"{stem}.scenes.json"
        if possible_scenes.exists():
            scenes_path = str(possible_scenes)
    else:
        print("\n--- Step 3: Scene Detection (skipped) ---")

    # Stage 1 summary
    print("\n" + "-" * 40)
    print("  Stage 1 Complete")
    print("-" * 40)
    print(f"  Source:      {entry['filename']}")
    print(f"  Duration:    {entry.get('duration_seconds', 0):.1f}s")
    print(f"  Rights:      {entry['rights']['description']}")
    print(f"  Transcript:  {srt_path.name} ({trans_meta['segment_count']} segments)")
    print(f"  Language:    {trans_meta.get('language', 'unknown')}")
    print(f"  Speed:       {trans_meta.get('speed_ratio', 0):.2f}x realtime")
    if scene_data:
        print(f"  Scenes:      {len(scene_data)}")

    result = {
        "ingestion": entry,
        "transcription": trans_meta,
        "srt_path": str(srt_path),
        "scenes": scene_data,
    }

    if skip_stage2:
        print(f"\n  Stage 2 skipped — ready for manual candidate identification")
        return result

    # ── Stage 2 ────────────────────────────────────────────────────────

    print(f"\n--- Step 4: Candidate Detection & Scoring ---")
    transcript_meta_path = str(srt_path).replace(".srt", ".meta.json")
    if not Path(transcript_meta_path).exists():
        print("  Warning: No transcript metadata found — skipping Stage 2")
        return result

    extracted = cand_mod.extract_candidates(
        transcript_meta_path, entry, scenes_path=scenes_path,
    )

    if not extracted:
        print("  No candidate moments found in this source")
        result["candidates"] = []
        return result

    # Save candidates
    saved_path = cand_mod.save_candidates(extracted, entry["filename"])

    # Allocate batch
    print(f"\n--- Step 5: Batch Allocation ---")
    batch_result = allocate.allocate_batch(extracted, batch_size=batch_size)
    allocate.report(batch_result)

    result["candidates"] = extracted
    result["candidates_path"] = str(saved_path)
    result["batch"] = batch_result

    if skip_stage3:
        print("\n" + "=" * 60)
        print("  Stage 2 Complete — Stage 3 skipped")
        print("=" * 60)
        print(f"  Source:       {entry['filename']}")
        print(f"  Candidates:   {len(extracted)}")
        print(f"  Saved to:     {saved_path}")
        print(f"\n  Next: python3 src/review.py {saved_path}")
        return result

    # ── Stage 3 ────────────────────────────────────────────────────────

    to_render = extracted
    if render_approved_only:
        approved = [c for c in extracted if c.get("review_status") == "approved"]
        if approved:
            to_render = approved
            print(f"\n--- Stage 3: Rendering {len(approved)} approved candidates ---")
        else:
            print(f"\n--- Stage 3: No approved candidates — rendering top {min(batch_size, len(extracted))} by score ---")
            to_render = sorted(extracted, key=lambda c: c["total_score"], reverse=True)[:batch_size]

    transcript_segments = trans_meta.get("segments", [])
    renders = []

    for i, cand in enumerate(to_render):
        cid = cand.get("candidate_id", "unknown")
        print(f"\n  [{i+1}/{len(to_render)}] Rendering {cid} "
              f"({cand['start']:.1f}s-{cand['end']:.1f}s, score {cand['total_score']})")

        # Step 6: Extract clip
        clip_path = clip.extract_clip(
            video_path, start=cand["start"], end=cand["end"],
            candidate_id=cid,
        )
        if not clip_path:
            print(f"    Skipped: clip extraction failed")
            continue

        # Step 7: Generate ASS + render 9:16
        render_result = render.render_candidate(
            cand, clip_path, transcript_segments,
        )
        if render_result:
            renders.append(render_result)
        else:
            print(f"    Skipped: render failed")

    result["renders"] = renders

    # Final summary
    print("\n" + "=" * 60)
    print("  Pipeline Complete")
    print("=" * 60)
    print(f"  Source:       {entry['filename']}")
    print(f"  Candidates:   {len(extracted)}")
    high = sum(1 for c in extracted if c["priority"] == "high")
    poss = sum(1 for c in extracted if c["priority"] == "possible")
    low = sum(1 for c in extracted if c["priority"] == "low")
    print(f"  Priority:     {high} high, {poss} possible, {low} low")
    print(f"  Rendered:     {len(renders)} Shorts")
    for r in renders:
        print(f"    - {r['render_path']}")
    print(f"  Candidates:   {saved_path}")

    return result


def main():
    parser = argparse.ArgumentParser(
        description="AI Shorts Factory — ingest, transcribe, detect scenes, find candidates"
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
    parser.add_argument("--skip-stage2", action="store_true",
                        help="Run Stage 1 only (ingest, transcribe, scenes)")
    parser.add_argument("--skip-stage3", action="store_true",
                        help="Skip rendering (Stage 1 + Stage 2 only)")
    parser.add_argument("--render-all", action="store_true",
                        help="Render all candidates, not just approved ones")
    parser.add_argument("--batch-size", type=int, default=5,
                        help="Number of candidates per batch (default: 5)")
    args = parser.parse_args()

    result = process(
        args.source, rights=args.rights, rights_notes=args.rights_notes,
        model_size=args.model, language=args.language,
        skip_scenes=args.skip_scenes, skip_stage2=args.skip_stage2,
        skip_stage3=args.skip_stage3, batch_size=args.batch_size,
        render_approved_only=not args.render_all,
    )
    if not result:
        sys.exit(1)


if __name__ == "__main__":
    main()
