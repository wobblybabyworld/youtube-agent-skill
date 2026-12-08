#!/usr/bin/env python3
"""Candidate extraction, storage and batch allocation.

Combines detection and scoring into final candidate records with unique IDs,
rights verification and content allocation targeting 70/30 relatable/GTA.
"""

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CANDIDATES_DIR = PROJECT_ROOT / "candidates"
CANDIDATES_DIR.mkdir(exist_ok=True)

sys.path.insert(0, str(PROJECT_ROOT / "src"))
import detect
import score as scoring

ALLOCATION_TARGET = {"relatable_humour": 0.70, "gta_entertainment": 0.30}


def _load_existing_candidates():
    """Load all previously saved candidates to check for duplicates."""
    existing = []
    for f in CANDIDATES_DIR.glob("*.json"):
        if f.name == "batch_latest.json":
            continue
        try:
            data = json.loads(f.read_text())
            if isinstance(data, list):
                existing.extend(data)
            elif isinstance(data, dict) and "candidates" in data:
                existing.extend(data["candidates"])
        except (json.JSONDecodeError, KeyError):
            pass
    return existing


def _is_duplicate(candidate, existing, overlap_threshold=0.5):
    """Check if a candidate overlaps significantly with an existing one."""
    for ex in existing:
        if ex.get("source_video") != candidate.get("source_video"):
            continue
        ex_start = ex.get("start", 0)
        ex_end = ex.get("end", 0)
        c_start = candidate.get("start", 0)
        c_end = candidate.get("end", 0)
        overlap_start = max(c_start, ex_start)
        overlap_end = min(c_end, ex_end)
        if overlap_end > overlap_start:
            overlap_dur = overlap_end - overlap_start
            min_dur = min(c_end - c_start, ex_end - ex_start)
            if min_dur > 0 and overlap_dur / min_dur > overlap_threshold:
                return True
    return False


def build_candidate(raw, source_entry, scored):
    """Build a complete candidate record."""
    segments = raw.get("segments", [])
    transcript = raw.get("transcript", "")

    # Suggested hook: first segment text
    hook = segments[0]["text"].strip() if segments else ""

    # Suggested ending: last segment text
    ending = segments[-1]["text"].strip() if segments else ""

    # Suggested caption storyline: condensed transcript
    words = transcript.split()
    if len(words) > 30:
        storyline = " ".join(words[:15]) + " ... " + " ".join(words[-10:])
    else:
        storyline = transcript

    return {
        "candidate_id": str(uuid.uuid4())[:12],
        "source_video": source_entry.get("sha256", "unknown"),
        "source_filename": source_entry.get("filename", "unknown"),
        "category": raw["category"],
        "start": raw["start"],
        "end": raw["end"],
        "duration": raw["duration"],
        "transcript_excerpt": transcript,
        "suggested_hook": hook,
        "suggested_caption_storyline": storyline,
        "suggested_ending": ending,
        "scores": scored["scores"],
        "total_score": scored["total_score"],
        "priority": scored["priority"],
        "reason": _build_reason(raw, scored),
        "rights": source_entry.get("rights", {}),
        "signals": raw.get("signals", {}),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "review_status": "pending",
    }


def _build_reason(raw, scored):
    """Generate a human-readable reason for why this candidate was selected."""
    parts = []
    cat = raw["category"]
    if cat == "relatable_humour":
        relatable_cats = list(raw.get("signals", {}).get("relatable", {}).keys())
        if relatable_cats:
            parts.append(f"Relatable: {', '.join(relatable_cats[:3])}")
    else:
        gta_cats = list(raw.get("signals", {}).get("gta", {}).keys())
        if gta_cats:
            parts.append(f"GTA: {', '.join(gta_cats[:3])}")

    comedy = raw.get("signals", {}).get("comedy_structure", {})
    if comedy.get("has_setup") and comedy.get("has_punchline"):
        parts.append("setup-punchline structure")
    elif comedy.get("has_reaction"):
        parts.append("strong reaction moment")

    parts.append(f"score {scored['total_score']}/100")
    return ". ".join(parts)


def extract_candidates(transcript_meta_path, source_entry, scenes_path=None,
                       min_score=0, duration_range=(20, 40)):
    """Run detection + scoring on a processed video. Returns candidate list."""
    raw_candidates = detect.detect_from_files(
        transcript_meta_path, scenes_path=scenes_path, duration_range=duration_range
    )

    if not raw_candidates:
        print("  No candidate moments detected")
        return []

    # Check rights
    if not source_entry.get("rights", {}).get("verified", False):
        print("  Warning: Source rights not verified — candidates marked but not production-ready")

    existing = _load_existing_candidates()

    candidates = []
    for raw in raw_candidates:
        scored = scoring.score_candidate(raw)
        candidate = build_candidate(raw, source_entry, scored)

        if candidate["total_score"] < min_score:
            continue

        if _is_duplicate(candidate, existing + candidates):
            continue

        candidates.append(candidate)

    candidates.sort(key=lambda c: c["total_score"], reverse=True)
    print(f"  Extracted {len(candidates)} candidates")
    return candidates


def allocate_batch(candidates, batch_size=5):
    """Select a batch respecting the 70/30 allocation target.

    Does not force weak candidates to meet percentages. Reports shortages.
    """
    target_relatable = round(batch_size * ALLOCATION_TARGET["relatable_humour"])
    target_gta = batch_size - target_relatable

    relatable = [c for c in candidates if c["category"] == "relatable_humour" and c["priority"] in ("high", "possible")]
    gta = [c for c in candidates if c["category"] == "gta_entertainment" and c["priority"] in ("high", "possible")]

    relatable.sort(key=lambda c: c["total_score"], reverse=True)
    gta.sort(key=lambda c: c["total_score"], reverse=True)

    batch = []
    batch.extend(relatable[:target_relatable])
    batch.extend(gta[:target_gta])

    shortages = {}
    if len(relatable) < target_relatable:
        shortages["relatable_humour"] = {
            "needed": target_relatable,
            "available": len(relatable),
            "deficit": target_relatable - len(relatable),
        }
    if len(gta) < target_gta:
        shortages["gta_entertainment"] = {
            "needed": target_gta,
            "available": len(gta),
            "deficit": target_gta - len(gta),
        }

    # Fill remaining slots from either category
    remaining = batch_size - len(batch)
    if remaining > 0:
        all_unused = [c for c in candidates if c not in batch and c["priority"] in ("high", "possible")]
        all_unused.sort(key=lambda c: c["total_score"], reverse=True)
        batch.extend(all_unused[:remaining])

    batch.sort(key=lambda c: c["total_score"], reverse=True)

    return {
        "batch": batch,
        "allocation": {
            "relatable": len([c for c in batch if c["category"] == "relatable_humour"]),
            "gta": len([c for c in batch if c["category"] == "gta_entertainment"]),
            "total": len(batch),
        },
        "shortages": shortages,
    }


def save_candidates(candidates, source_filename):
    """Save candidates to JSON file."""
    stem = Path(source_filename).stem
    out_path = CANDIDATES_DIR / f"{stem}_candidates.json"
    with open(out_path, "w") as f:
        json.dump({
            "source": source_filename,
            "candidate_count": len(candidates),
            "candidates": candidates,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }, f, indent=2)
    print(f"  Saved: {out_path}")
    return out_path


def main():
    parser = argparse.ArgumentParser(description="Extract and score candidate moments")
    parser.add_argument("transcript_meta", help="Path to transcript .meta.json")
    parser.add_argument("--source-entry", required=True, help="Path to source metadata JSON")
    parser.add_argument("--scenes", default=None, help="Path to scenes JSON")
    parser.add_argument("--min-score", type=int, default=0)
    parser.add_argument("--batch-size", type=int, default=5)
    args = parser.parse_args()

    source_meta = json.loads(Path(args.source_entry).read_text())
    source_entry = source_meta.get("source", source_meta)

    candidates = extract_candidates(
        args.transcript_meta, source_entry,
        scenes_path=args.scenes, min_score=args.min_score,
    )

    if candidates:
        save_candidates(candidates, source_entry.get("filename", "unknown"))
        batch_result = allocate_batch(candidates, batch_size=args.batch_size)
        print(f"\n  Batch: {batch_result['allocation']}")
        if batch_result["shortages"]:
            for cat, info in batch_result["shortages"].items():
                print(f"  Shortage: {cat} — needed {info['needed']}, have {info['available']}")


if __name__ == "__main__":
    main()
