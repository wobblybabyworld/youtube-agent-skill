#!/usr/bin/env python3
"""Stage 2 tests for the AI Shorts Factory — Content Discovery Engine.

Tests detection, scoring, candidate extraction, allocation and review
using synthetic transcript data (no real video or model download needed).
"""

import json
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIR))

import detect
import score as scoring
import candidates
import allocate
import review

passed = 0
failed = 0


def run_test(name, fn):
    global passed, failed
    print(f"\n[TEST] {name}")
    try:
        ok = fn()
    except Exception as e:
        print(f"  FAIL (exception): {e}")
        import traceback; traceback.print_exc()
        failed += 1
        return
    if ok:
        passed += 1
    else:
        failed += 1


# ── Synthetic data ─────────────────────────────────────────────────────

RELATABLE_SEGMENTS = [
    {"start": 0.0, "end": 2.0, "text": "POV when you wake up and your alarm didn't go off"},
    {"start": 2.0, "end": 5.0, "text": "so you're running late for work again"},
    {"start": 5.0, "end": 9.0, "text": "and your boss sends you that email about the meeting in five minutes"},
    {"start": 9.0, "end": 13.0, "text": "but then you remember it's actually Saturday"},
    {"start": 13.0, "end": 17.0, "text": "and that feeling when you can go back to sleep"},
    {"start": 17.0, "end": 20.0, "text": "wait what your phone says Monday oh no"},
    {"start": 20.0, "end": 23.0, "text": "bro I'm dead this is so relatable"},
    {"start": 23.0, "end": 26.0, "text": "no way this is actually my life every single morning"},
    {"start": 26.0, "end": 30.0, "text": "tell me I'm not the only one who does this"},
]

GTA_SEGMENTS = [
    {"start": 0.0, "end": 2.0, "text": "okay so I just stole this helicopter right"},
    {"start": 2.0, "end": 5.0, "text": "and the cops are chasing me five star wanted level"},
    {"start": 5.0, "end": 9.0, "text": "this NPC just walked right into the helicopter blades"},
    {"start": 9.0, "end": 13.0, "text": "and then the physics glitched and launched me into the sky"},
    {"start": 13.0, "end": 17.0, "text": "bro my helicopter just ragdolled across the entire map"},
    {"start": 17.0, "end": 20.0, "text": "wait what the tank just crashed into a police car"},
    {"start": 20.0, "end": 23.0, "text": "this is insane only in GTA bro"},
    {"start": 23.0, "end": 26.0, "text": "no way mission failed wasted again"},
    {"start": 26.0, "end": 30.0, "text": "clip it this is the craziest thing I've ever seen"},
]

WEAK_SEGMENTS = [
    {"start": 0.0, "end": 5.0, "text": "and so the thing is basically just normal"},
    {"start": 5.0, "end": 10.0, "text": "nothing really happens here at all"},
    {"start": 10.0, "end": 20.0, "text": "this is just a regular day nothing special"},
    {"start": 20.0, "end": 30.0, "text": "okay that was a thing I suppose"},
]

SOURCE_ENTRY_VERIFIED = {
    "sha256": "abc123test",
    "filename": "test_relatable.mp4",
    "rights": {
        "category": "own_recording",
        "description": "My own recording — full rights",
        "notes": "",
        "verified": True,
    },
}

SOURCE_ENTRY_UNVERIFIED = {
    "sha256": "xyz789test",
    "filename": "test_unknown.mp4",
    "rights": {
        "category": "unknown",
        "description": "Rights not verified — do not use in production",
        "notes": "",
        "verified": False,
    },
}


def _make_transcript_meta(segments, tmpdir):
    """Write a fake transcript meta JSON that detect.detect_from_files can read."""
    meta = {
        "segments": segments,
        "language": "en",
        "segment_count": len(segments),
    }
    path = Path(tmpdir) / "test_transcript.meta.json"
    path.write_text(json.dumps(meta))
    return path


# ── Detection tests ────────────────────────────────────────────────────

def test_relatable_detection():
    """Relatable humour signals are detected."""
    cands = detect.find_candidates(RELATABLE_SEGMENTS)
    if not cands:
        print("  FAIL: No candidates detected from relatable segments")
        return False
    relatable = [c for c in cands if c["category"] == "relatable_humour"]
    if not relatable:
        print(f"  FAIL: Candidates found but none classified as relatable_humour: {[c['category'] for c in cands]}")
        return False
    # Check signal categories
    signals = relatable[0].get("signals", {}).get("relatable", {})
    if not signals:
        print("  FAIL: No relatable signal categories matched")
        return False
    print(f"  PASS: {len(relatable)} relatable candidates, signals: {list(signals.keys())}")
    return True


def test_gta_detection():
    """GTA entertainment signals are detected."""
    cands = detect.find_candidates(GTA_SEGMENTS)
    if not cands:
        print("  FAIL: No candidates detected from GTA segments")
        return False
    gta = [c for c in cands if c["category"] == "gta_entertainment"]
    if not gta:
        print(f"  FAIL: Candidates found but none classified as gta_entertainment: {[c['category'] for c in cands]}")
        return False
    signals = gta[0].get("signals", {}).get("gta", {})
    if not signals:
        print("  FAIL: No GTA signal categories matched")
        return False
    print(f"  PASS: {len(gta)} GTA candidates, signals: {list(signals.keys())}")
    return True


def test_weak_content_filtered():
    """Weak content with no signals produces no candidates."""
    cands = detect.find_candidates(WEAK_SEGMENTS)
    if cands:
        print(f"  FAIL: Expected no candidates from weak content, got {len(cands)}")
        return False
    print("  PASS: Weak content correctly filtered out")
    return True


def test_comedy_structure():
    """Setup/punchline structure is detected."""
    comedy = detect._has_comedy_structure(RELATABLE_SEGMENTS)
    if not comedy["has_setup"]:
        print("  FAIL: Setup not detected")
        return False
    if not comedy["has_punchline"]:
        print("  FAIL: Punchline not detected")
        return False
    print(f"  PASS: Setup ({comedy['setup_signals']} signals) + Punchline ({comedy['punchline_signals']} signals)")
    return True


def test_detect_from_files():
    """detect_from_files loads a transcript meta JSON and runs detection."""
    with tempfile.TemporaryDirectory() as tmpdir:
        meta_path = _make_transcript_meta(RELATABLE_SEGMENTS, tmpdir)
        cands = detect.detect_from_files(str(meta_path))
        if not cands:
            print("  FAIL: No candidates from detect_from_files")
            return False
        print(f"  PASS: detect_from_files returned {len(cands)} candidates")
        return True


# ── Scoring tests ──────────────────────────────────────────────────────

def test_scoring_range():
    """All scores are within their defined ranges."""
    cands = detect.find_candidates(RELATABLE_SEGMENTS)
    if not cands:
        print("  FAIL: No candidates to score")
        return False
    scored = scoring.score_candidate(cands[0])
    total = scored["total_score"]
    if not (0 <= total <= 100):
        print(f"  FAIL: Total score {total} outside 0-100")
        return False
    for name, detail in scored["scores"].items():
        if not (0 <= detail["score"] <= detail["max"]):
            print(f"  FAIL: {name} score {detail['score']} outside 0-{detail['max']}")
            return False
    print(f"  PASS: Total {total}/100, all dimension scores in range")
    return True


def test_scoring_priority():
    """Priority assignment matches thresholds."""
    cands = detect.find_candidates(RELATABLE_SEGMENTS)
    if not cands:
        print("  FAIL: No candidates to score")
        return False
    scored = scoring.score_candidate(cands[0])
    total = scored["total_score"]
    expected = "high" if total >= 80 else "possible" if total >= 65 else "low"
    if scored["priority"] != expected:
        print(f"  FAIL: Score {total} should be {expected}, got {scored['priority']}")
        return False
    print(f"  PASS: Score {total} -> priority '{scored['priority']}' correct")
    return True


def test_hook_scoring():
    """Hook scoring rewards short, punchy openings."""
    short_hook = [{"start": 0.0, "end": 1.5, "text": "wait what just happened"}]
    long_hook = [{"start": 0.0, "end": 5.0, "text": "so today I wanted to talk about something"}]

    short_cand = {"segments": short_hook, "signals": {"comedy_structure": {"has_setup": True}}, "signal_count": 4}
    long_cand = {"segments": long_hook, "signals": {"comedy_structure": {"has_setup": False}}, "signal_count": 2}

    short_score, _ = scoring.score_hook(short_cand)
    long_score, _ = scoring.score_hook(long_cand)

    if short_score <= long_score:
        print(f"  FAIL: Short hook ({short_score}) should outscore long hook ({long_score})")
        return False
    print(f"  PASS: Short hook {short_score} > long hook {long_score}")
    return True


def test_gta_relatability_lower():
    """GTA content scores lower on relatability than relatable content."""
    rel_cands = detect.find_candidates(RELATABLE_SEGMENTS)
    gta_cands = detect.find_candidates(GTA_SEGMENTS)
    if not rel_cands or not gta_cands:
        print("  FAIL: Need candidates from both categories")
        return False
    rel_score, _ = scoring.score_relatability(rel_cands[0])
    gta_score, _ = scoring.score_relatability(gta_cands[0])
    if rel_score < gta_score:
        print(f"  FAIL: Relatable ({rel_score}) should score >= GTA ({gta_score}) on relatability")
        return False
    print(f"  PASS: Relatable relatability {rel_score} >= GTA {gta_score}")
    return True


# ── Candidate extraction tests ─────────────────────────────────────────

def test_candidate_fields():
    """Extracted candidates have all required fields."""
    required = [
        "candidate_id", "source_video", "category", "start", "end",
        "duration", "transcript_excerpt", "suggested_hook",
        "suggested_caption_storyline", "suggested_ending",
        "scores", "total_score", "priority", "reason",
        "rights", "review_status",
    ]
    with tempfile.TemporaryDirectory() as tmpdir:
        meta_path = _make_transcript_meta(RELATABLE_SEGMENTS, tmpdir)
        cands = candidates.extract_candidates(str(meta_path), SOURCE_ENTRY_VERIFIED)
        if not cands:
            print("  FAIL: No candidates extracted")
            return False
        missing = [f for f in required if f not in cands[0]]
        if missing:
            print(f"  FAIL: Missing fields: {missing}")
            return False
        print(f"  PASS: All {len(required)} required fields present")
        return True


def test_candidate_timestamps():
    """Candidate timestamps are within source duration."""
    with tempfile.TemporaryDirectory() as tmpdir:
        meta_path = _make_transcript_meta(RELATABLE_SEGMENTS, tmpdir)
        cands = candidates.extract_candidates(str(meta_path), SOURCE_ENTRY_VERIFIED)
        if not cands:
            print("  FAIL: No candidates")
            return False
        source_end = RELATABLE_SEGMENTS[-1]["end"]
        for c in cands:
            if c["start"] < 0:
                print(f"  FAIL: Negative start time: {c['start']}")
                return False
            if c["end"] > source_end + 5:
                print(f"  FAIL: End time {c['end']} exceeds source duration {source_end}")
                return False
        print(f"  PASS: All {len(cands)} candidates have valid timestamps")
        return True


def test_rights_enforcement():
    """Unverified rights are flagged on candidates."""
    with tempfile.TemporaryDirectory() as tmpdir:
        meta_path = _make_transcript_meta(RELATABLE_SEGMENTS, tmpdir)
        cands = candidates.extract_candidates(str(meta_path), SOURCE_ENTRY_UNVERIFIED)
        if not cands:
            print("  FAIL: No candidates extracted (even unverified should produce candidates)")
            return False
        for c in cands:
            if c["rights"].get("verified", True):
                print("  FAIL: Unverified rights should propagate to candidates")
                return False
        print(f"  PASS: All {len(cands)} candidates carry unverified rights flag")
        return True


def test_candidate_json_output():
    """Candidates can be saved to and loaded from JSON."""
    with tempfile.TemporaryDirectory() as tmpdir:
        meta_path = _make_transcript_meta(RELATABLE_SEGMENTS, tmpdir)
        cands = candidates.extract_candidates(str(meta_path), SOURCE_ENTRY_VERIFIED)
        if not cands:
            print("  FAIL: No candidates")
            return False
        # Save to temp location
        out_path = Path(tmpdir) / "test_candidates.json"
        with open(out_path, "w") as f:
            json.dump({"candidates": cands, "candidate_count": len(cands)}, f, indent=2)
        # Reload
        loaded = json.loads(out_path.read_text())
        if loaded["candidate_count"] != len(cands):
            print("  FAIL: Candidate count mismatch after reload")
            return False
        print(f"  PASS: {len(cands)} candidates serialized and reloaded")
        return True


def test_duplicate_candidate_prevention():
    """Overlapping candidates from same source are deduplicated."""
    with tempfile.TemporaryDirectory() as tmpdir:
        meta_path = _make_transcript_meta(RELATABLE_SEGMENTS, tmpdir)
        cands1 = candidates.extract_candidates(str(meta_path), SOURCE_ENTRY_VERIFIED)
        if not cands1:
            print("  FAIL: No candidates on first run")
            return False
        # Check that internal detection dedup works
        raw = detect.find_candidates(RELATABLE_SEGMENTS)
        starts = [c["start"] for c in raw]
        unique_enough = True
        for i in range(len(starts)):
            for j in range(i + 1, len(starts)):
                if abs(starts[i] - starts[j]) < 1.0:
                    overlap_i = raw[i]["end"]
                    overlap_j = raw[j]["end"]
                    if abs(overlap_i - overlap_j) < 2.0:
                        unique_enough = False
        if not unique_enough:
            print("  FAIL: Overlapping candidates not deduplicated")
            return False
        print(f"  PASS: {len(raw)} raw candidates, all sufficiently distinct")
        return True


# ── Allocation tests ───────────────────────────────────────────────────

def test_allocation_70_30():
    """Batch allocation targets ~70/30 split."""
    # Build mixed candidate pool
    all_cands = []
    with tempfile.TemporaryDirectory() as tmpdir:
        rel_meta = _make_transcript_meta(RELATABLE_SEGMENTS, tmpdir)
        rel_cands = candidates.extract_candidates(str(rel_meta), SOURCE_ENTRY_VERIFIED)

        gta_entry = {**SOURCE_ENTRY_VERIFIED, "sha256": "gta123test", "filename": "test_gta.mp4"}
        gta_meta = _make_transcript_meta(GTA_SEGMENTS, tmpdir)
        # Need a different filename to avoid dedup
        gta_meta2 = Path(tmpdir) / "test_gta_transcript.meta.json"
        gta_meta2.write_text(gta_meta.read_text())
        gta_cands = candidates.extract_candidates(str(gta_meta2), gta_entry)

        all_cands = rel_cands + gta_cands

    if len(all_cands) < 2:
        print(f"  FAIL: Need at least 2 candidates, got {len(all_cands)}")
        return False

    result = allocate.allocate_batch(all_cands, batch_size=10, min_priority="low")
    alloc = result["allocation"]

    # With a batch of 10, target is 7 relatable / 3 GTA
    if alloc["target"]["relatable_humour"] != 7:
        print(f"  FAIL: Expected target 7 relatable, got {alloc['target']['relatable_humour']}")
        return False

    print(f"  PASS: Batch {alloc['total']} — relatable {alloc['actual']['relatable_humour']}/{alloc['target']['relatable_humour']}, "
          f"GTA {alloc['actual']['gta_entertainment']}/{alloc['target']['gta_entertainment']}")
    return True


def test_allocation_no_weak_forcing():
    """Allocation does not include low-priority candidates when pool is thin."""
    thin_cands = [{
        "candidate_id": "test-thin",
        "category": "relatable_humour",
        "total_score": 40,
        "priority": "low",
    }]
    result = allocate.allocate_batch(thin_cands, batch_size=5, min_priority="possible")
    if result["allocation"]["total"] > 0:
        print(f"  FAIL: Low-priority candidate should not be included with min_priority='possible'")
        return False
    if not result["shortages"]:
        print("  FAIL: Should report shortages when pool is empty above threshold")
        return False
    print(f"  PASS: Empty batch, shortages reported: {list(result['shortages'].keys())}")
    return True


# ── Review tests ───────────────────────────────────────────────────────

def test_review_load_save():
    """Review module can load and save candidates."""
    with tempfile.TemporaryDirectory() as tmpdir:
        test_data = {
            "candidates": [
                {"candidate_id": "r1", "category": "relatable_humour", "total_score": 85,
                 "priority": "high", "review_status": "pending"},
                {"candidate_id": "r2", "category": "gta_entertainment", "total_score": 70,
                 "priority": "possible", "review_status": "pending"},
            ],
            "candidate_count": 2,
        }
        path = Path(tmpdir) / "test_review.json"
        path.write_text(json.dumps(test_data))

        loaded, wrapper = review._load_candidates(str(path))
        if len(loaded) != 2:
            print(f"  FAIL: Expected 2 candidates, got {len(loaded)}")
            return False

        # Modify and save
        loaded[0]["review_status"] = "approved"
        review._save_candidates(loaded, wrapper, str(path))

        reloaded = json.loads(path.read_text())
        if reloaded["candidates"][0]["review_status"] != "approved":
            print("  FAIL: Status not persisted after save")
            return False

        print("  PASS: Load/save cycle works correctly")
        return True


def test_review_get_approved():
    """get_approved returns only approved candidates."""
    with tempfile.TemporaryDirectory() as tmpdir:
        test_data = {
            "candidates": [
                {"candidate_id": "a1", "review_status": "approved", "total_score": 85},
                {"candidate_id": "a2", "review_status": "rejected", "total_score": 70},
                {"candidate_id": "a3", "review_status": "pending", "total_score": 90},
                {"candidate_id": "a4", "review_status": "approved", "total_score": 75},
            ],
        }
        path = Path(tmpdir) / "test_approved.json"
        path.write_text(json.dumps(test_data))

        approved = review.get_approved(str(path))
        if len(approved) != 2:
            print(f"  FAIL: Expected 2 approved, got {len(approved)}")
            return False
        ids = {c["candidate_id"] for c in approved}
        if ids != {"a1", "a4"}:
            print(f"  FAIL: Wrong approved candidates: {ids}")
            return False
        print("  PASS: get_approved returns exactly the approved candidates")
        return True


def test_missing_transcript_handling():
    """Detection handles missing or empty transcript gracefully."""
    empty = detect.find_candidates([])
    if empty:
        print(f"  FAIL: Expected no candidates from empty segments, got {len(empty)}")
        return False

    with tempfile.TemporaryDirectory() as tmpdir:
        empty_meta = Path(tmpdir) / "empty.meta.json"
        empty_meta.write_text(json.dumps({"segments": [], "language": "en", "segment_count": 0}))
        from_files = detect.detect_from_files(str(empty_meta))
        if from_files:
            print(f"  FAIL: Expected no candidates from empty file, got {len(from_files)}")
            return False

    print("  PASS: Empty/missing transcript handled gracefully")
    return True


# ── Runner ─────────────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("  Unhinged Planet — AI Shorts Factory — Stage 2 Tests")
    print("=" * 60)

    # Detection
    run_test("Relatable humour detection", test_relatable_detection)
    run_test("GTA entertainment detection", test_gta_detection)
    run_test("Weak content filtered", test_weak_content_filtered)
    run_test("Comedy structure detection", test_comedy_structure)
    run_test("detect_from_files integration", test_detect_from_files)

    # Scoring
    run_test("Score range validation", test_scoring_range)
    run_test("Priority assignment", test_scoring_priority)
    run_test("Hook scoring rewards short openers", test_hook_scoring)
    run_test("GTA relatability lower than relatable", test_gta_relatability_lower)

    # Candidate extraction
    run_test("Candidate required fields", test_candidate_fields)
    run_test("Candidate timestamp accuracy", test_candidate_timestamps)
    run_test("Rights enforcement", test_rights_enforcement)
    run_test("Candidate JSON output", test_candidate_json_output)
    run_test("Duplicate candidate prevention", test_duplicate_candidate_prevention)

    # Allocation
    run_test("70/30 batch allocation", test_allocation_70_30)
    run_test("No weak candidate forcing", test_allocation_no_weak_forcing)

    # Review
    run_test("Review load/save cycle", test_review_load_save)
    run_test("get_approved filter", test_review_get_approved)

    # Edge cases
    run_test("Missing transcript handling", test_missing_transcript_handling)

    print("\n" + "=" * 60)
    print(f"  RESULTS: {passed} passed, {failed} failed, {passed + failed} total")
    print("=" * 60)
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
