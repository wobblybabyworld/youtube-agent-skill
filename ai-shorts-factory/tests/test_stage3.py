#!/usr/bin/env python3
"""Stage 3 tests for the AI Shorts Factory — 9:16 Rendering Engine.

Tests clip extraction, ASS caption generation, and 9:16 rendering
using synthetic test videos generated with FFmpeg (no real footage needed).
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIR))

import captions
import clip
import render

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


# ── Test helpers ──────────────────────────────────────────────────────

def _generate_test_video(path, duration=10, width=1920, height=1080, fps=30):
    """Generate a synthetic test video with FFmpeg (colour bars + sine tone)."""
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"color=c=blue:s={width}x{height}:d={duration}:r={fps}",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
        "-c:a", "aac", "-b:a", "96k",
        "-pix_fmt", "yuv420p",
        "-shortest",
        str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    return result.returncode == 0


SYNTHETIC_SEGMENTS = [
    {"start": 0.0, "end": 2.0, "text": "POV when you realise it's Monday again"},
    {"start": 2.0, "end": 5.0, "text": "and your alarm didn't go off"},
    {"start": 5.0, "end": 8.0, "text": "so you're running to catch the bus"},
    {"start": 8.0, "end": 11.0, "text": "but then you see it drive away"},
    {"start": 11.0, "end": 14.0, "text": "and that feeling when you just stand there"},
    {"start": 14.0, "end": 17.0, "text": "wait no come back please"},
    {"start": 17.0, "end": 20.0, "text": "bro I'm dead this is my life every day"},
    {"start": 20.0, "end": 23.0, "text": "no way I'm not the only one who does this"},
    {"start": 23.0, "end": 26.0, "text": "tell me I'm not alone"},
    {"start": 26.0, "end": 30.0, "text": "this is actually so relatable it hurts"},
]


CANDIDATE_RECORD = {
    "candidate_id": "test_cand_01",
    "source_video": "abc123",
    "source_filename": "test_source.mp4",
    "category": "relatable_humour",
    "start": 2.0,
    "end": 20.0,
    "duration": 18.0,
    "transcript_excerpt": "and your alarm didn't go off so you're running...",
    "total_score": 82,
    "priority": "high",
    "rights": {"category": "own_recording", "verified": True},
    "review_status": "approved",
}


# ── Caption tests ─────────────────────────────────────────────────────

def test_ass_time_format():
    """ASS timestamp formatting."""
    assert captions._format_ass_time(0.0) == "0:00:00.00", "0s"
    assert captions._format_ass_time(61.5) == "0:01:01.50", "61.5s"
    assert captions._format_ass_time(3661.99) == "1:01:01.99", "1h1m1.99s"
    assert captions._format_ass_time(-1.0) == "0:00:00.00", "negative clamps to 0"
    print("  PASS")
    return True


def test_wrap_text():
    """Text wrapping for subtitle lines."""
    short = captions._wrap_text("hello world", 30)
    assert "\\N" not in short, f"Short text should not wrap: {short}"

    long_text = "this is a much longer piece of text that should wrap to multiple lines"
    wrapped = captions._wrap_text(long_text, 20)
    assert "\\N" in wrapped, "Long text should wrap"
    for line in wrapped.split("\\N"):
        assert len(line) <= 25, f"Line too long: '{line}' ({len(line)} chars)"

    print("  PASS")
    return True


def test_segments_for_range():
    """Filter and rebase segments to a clip range."""
    segs = captions.segments_for_range(SYNTHETIC_SEGMENTS, 5.0, 17.0)

    assert len(segs) > 0, "Should have segments in range"
    assert segs[0]["start"] == 0.0, f"First segment should start at 0, got {segs[0]['start']}"
    assert all(s["start"] >= 0 for s in segs), "All starts >= 0"
    assert all(s["end"] <= 12.1 for s in segs), "All ends within clip duration"

    # Segments outside range excluded
    before = [s for s in segs if s["text"] == SYNTHETIC_SEGMENTS[0]["text"]]
    assert len(before) == 0, "Segment before clip range should be excluded"

    print("  PASS")
    return True


def test_chunk_segments():
    """Segment chunking into subtitle-sized groups."""
    test_segs = [
        {"start": 0.0, "end": 5.0, "text": "this has many words and should be split into smaller pieces for display"},
    ]
    chunks = captions._chunk_segments(test_segs, words_per_sub=4)
    assert len(chunks) > 1, f"Should split into multiple chunks, got {len(chunks)}"
    for c in chunks:
        word_count = len(c["text"].split())
        assert word_count <= 5, f"Chunk too long: {word_count} words"
    assert chunks[0]["start"] == 0.0, "First chunk starts at 0"
    assert chunks[-1]["end"] <= 5.0, "Last chunk ends within segment"

    print("  PASS")
    return True


def test_generate_ass_file():
    """Full ASS file generation."""
    with tempfile.TemporaryDirectory() as tmpdir:
        out = Path(tmpdir) / "test.ass"
        result = captions.generate_ass(
            SYNTHETIC_SEGMENTS, clip_start=2.0, clip_end=20.0,
            output_path=out,
        )
        assert result == out, "Should return output path"
        assert out.exists(), "ASS file should exist"

        content = out.read_text(encoding="utf-8-sig")
        assert "[Script Info]" in content, "Missing Script Info section"
        assert "[V4+ Styles]" in content, "Missing Styles section"
        assert "[Events]" in content, "Missing Events section"
        assert "Dialogue:" in content, "Missing dialogue events"
        assert "PlayResX: 1080" in content, "Wrong PlayResX"
        assert "PlayResY: 1920" in content, "Wrong PlayResY"

    print("  PASS")
    return True


def test_parse_srt():
    """SRT parsing into segment dicts."""
    srt_text = (
        "1\n"
        "00:00:00,000 --> 00:00:02,500\n"
        "First subtitle line\n"
        "\n"
        "2\n"
        "00:00:03,000 --> 00:00:05,500\n"
        "Second subtitle line\n"
        "\n"
    )
    with tempfile.TemporaryDirectory() as tmpdir:
        srt_path = Path(tmpdir) / "test.srt"
        srt_path.write_text(srt_text, encoding="utf-8")
        segs = captions.parse_srt(srt_path)

    assert len(segs) == 2, f"Expected 2 segments, got {len(segs)}"
    assert segs[0]["start"] == 0.0, f"First start: {segs[0]['start']}"
    assert segs[0]["end"] == 2.5, f"First end: {segs[0]['end']}"
    assert "First subtitle" in segs[0]["text"], f"First text: {segs[0]['text']}"
    assert segs[1]["start"] == 3.0, f"Second start: {segs[1]['start']}"

    print("  PASS")
    return True


# ── Clip extraction tests ─────────────────────────────────────────────

def test_extract_clip():
    """Basic clip extraction with re-encode."""
    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "source.mp4"
        if not _generate_test_video(source, duration=10):
            print("  SKIP (ffmpeg not available)")
            return True

        out = Path(tmpdir) / "clip.mp4"
        result = clip.extract_clip(str(source), 2.0, 7.0, output_path=out)
        assert result is not None, "Clip extraction returned None"
        assert out.exists(), "Clip file should exist"
        assert out.stat().st_size > 0, "Clip should not be empty"

        # Check duration is roughly correct (5s clip)
        dur = clip._probe_duration(out)
        assert dur is not None, "Could not probe clip duration"
        assert 4.5 <= dur <= 6.0, f"Clip duration should be ~5s, got {dur:.1f}s"

    print("  PASS")
    return True


def test_extract_clip_stream_copy():
    """Clip extraction with stream copy (fast mode)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "source.mp4"
        if not _generate_test_video(source, duration=10):
            print("  SKIP (ffmpeg not available)")
            return True

        out = Path(tmpdir) / "clip_copy.mp4"
        result = clip.extract_clip(str(source), 1.0, 6.0, output_path=out,
                                   reencode=False)
        assert result is not None, "Stream copy clip returned None"
        assert out.exists(), "Clip file should exist"

    print("  PASS")
    return True


def test_extract_clip_invalid_range():
    """Clip extraction rejects invalid time ranges."""
    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "source.mp4"
        if not _generate_test_video(source, duration=5):
            print("  SKIP (ffmpeg not available)")
            return True

        out = Path(tmpdir) / "bad.mp4"
        result = clip.extract_clip(str(source), 10.0, 5.0, output_path=out)
        assert result is None, "Should reject end < start"

    print("  PASS")
    return True


def test_extract_clip_missing_source():
    """Clip extraction handles missing source gracefully."""
    result = clip.extract_clip("/nonexistent/video.mp4", 0, 5)
    assert result is None, "Should return None for missing source"
    print("  PASS")
    return True


def test_extract_clip_padding():
    """Clip extraction applies padding correctly."""
    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "source.mp4"
        if not _generate_test_video(source, duration=10):
            print("  SKIP (ffmpeg not available)")
            return True

        out = Path(tmpdir) / "padded.mp4"
        result = clip.extract_clip(str(source), 3.0, 7.0, output_path=out,
                                   padding=0.5)
        assert result is not None, "Padded clip returned None"
        dur = clip._probe_duration(out)
        # 4s clip + 1s padding total = ~5s
        assert dur is not None and dur >= 4.0, f"Padded clip should be >= 4s, got {dur}"

    print("  PASS")
    return True


# ── Render tests ──────────────────────────────────────────────────────

def test_crop_filter_landscape():
    """Crop filter for landscape source -> 9:16 target."""
    f = render._build_crop_filter(1920, 1080, 1080, 1920)
    assert "scale" in f, "Should contain scale"
    assert "crop" in f, "Should contain crop"
    assert "1080" in f and "1920" in f, f"Should reference target dimensions: {f}"
    print("  PASS")
    return True


def test_crop_filter_portrait():
    """Crop filter for portrait source -> 9:16 target."""
    f = render._build_crop_filter(1080, 1920, 1080, 1920)
    assert "scale" in f, "Should contain scale"
    assert "crop" in f, "Should contain crop"
    print("  PASS")
    return True


def test_crop_filter_square():
    """Crop filter for square source -> 9:16 target."""
    f = render._build_crop_filter(1080, 1080, 1080, 1920)
    assert "scale" in f, "Should contain scale"
    assert "crop" in f, "Should contain crop"
    print("  PASS")
    return True


def test_render_short_no_captions():
    """Render a 9:16 Short without captions."""
    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "clip.mp4"
        if not _generate_test_video(source, duration=5, width=1920, height=1080):
            print("  SKIP (ffmpeg not available)")
            return True

        out = Path(tmpdir) / "short.mp4"
        result = render.render_short(str(source), output_path=out)
        assert result is not None, "Render returned None"
        assert out.exists(), "Rendered file should exist"
        assert out.stat().st_size > 0, "Rendered file should not be empty"

        # Verify output dimensions
        w, h = render._probe_dimensions(out)
        assert w == 1080, f"Width should be 1080, got {w}"
        assert h == 1920, f"Height should be 1920, got {h}"

    print("  PASS")
    return True


def test_render_short_with_captions():
    """Render a 9:16 Short with ASS captions burned in."""
    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "clip.mp4"
        if not _generate_test_video(source, duration=8, width=1920, height=1080):
            print("  SKIP (ffmpeg not available)")
            return True

        # Generate ASS
        ass_path = Path(tmpdir) / "subs.ass"
        captions.generate_ass(
            SYNTHETIC_SEGMENTS[:4], clip_start=0, clip_end=8,
            output_path=ass_path,
        )
        assert ass_path.exists(), "ASS file should exist"

        out = Path(tmpdir) / "captioned.mp4"
        result = render.render_short(str(source), ass_path=str(ass_path),
                                     output_path=out)
        assert result is not None, "Captioned render returned None"
        assert out.exists(), "Rendered file should exist"

        w, h = render._probe_dimensions(out)
        assert w == 1080, f"Width should be 1080, got {w}"
        assert h == 1920, f"Height should be 1920, got {h}"

    print("  PASS")
    return True


def test_render_short_missing_clip():
    """Render handles missing clip gracefully."""
    result = render.render_short("/nonexistent/clip.mp4")
    assert result is None, "Should return None for missing clip"
    print("  PASS")
    return True


def test_render_candidate_full():
    """Full render_candidate pipeline: ASS + crop + encode."""
    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "clip.mp4"
        if not _generate_test_video(source, duration=20, width=1920, height=1080):
            print("  SKIP (ffmpeg not available)")
            return True

        orig_dir = render.RENDERS_DIR
        render.RENDERS_DIR = Path(tmpdir) / "renders"
        try:
            result = render.render_candidate(
                CANDIDATE_RECORD, str(source), SYNTHETIC_SEGMENTS,
            )
        finally:
            render.RENDERS_DIR = orig_dir
        assert result is not None, "render_candidate returned None"
        assert "render_path" in result, "Missing render_path"
        assert "ass_path" in result, "Missing ass_path"
        assert Path(result["render_path"]).exists(), "Rendered file should exist"
        assert Path(result["ass_path"]).exists(), "ASS file should exist"
        assert result["candidate_id"] == "test_cand_01", "Wrong candidate_id"

    print("  PASS")
    return True


# ── Approval gate tests ───────────────────────────────────────────────

def _gate_case(**overrides):
    cand = dict(CANDIDATE_RECORD)
    cand.update(overrides)
    return cand


def test_gate_refuses_unapproved_statuses():
    """pending / rejected / deferred / missing status are never renderable."""
    for status in ("pending", "rejected", "deferred"):
        ok, reason = clip.check_renderable(_gate_case(review_status=status))
        assert not ok, f"'{status}' must be refused"
        assert status in reason
    cand = _gate_case()
    del cand["review_status"]
    ok, _ = clip.check_renderable(cand)
    assert not ok, "missing review_status must be refused"
    print("  PASS")
    return True


def test_gate_refuses_unverified_rights():
    """An approved candidate with unverified rights is refused."""
    ok, reason = clip.check_renderable(
        _gate_case(rights={"category": "unknown", "verified": False}))
    assert not ok and "rights" in reason
    ok, _ = clip.check_renderable(_gate_case(rights={}))
    assert not ok, "missing rights must be refused"
    print("  PASS")
    return True


def test_gate_allows_approved_verified():
    ok, reason = clip.check_renderable(_gate_case())
    assert ok, reason
    print("  PASS")
    return True


def test_render_candidate_refuses_unapproved():
    """render_candidate and extract_candidate_clip refuse and write nothing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "clip.mp4"
        if not _generate_test_video(source, duration=20):
            print("  SKIP (ffmpeg not available)")
            return True
        orig_dir = render.RENDERS_DIR
        render.RENDERS_DIR = Path(tmpdir) / "renders"
        try:
            for bad in (_gate_case(review_status="pending"),
                        _gate_case(review_status="rejected"),
                        _gate_case(review_status="deferred"),
                        _gate_case(rights={"verified": False})):
                assert render.render_candidate(bad, str(source), SYNTHETIC_SEGMENTS) is None
                assert clip.extract_candidate_clip(bad, source_dir=tmpdir) is None
        finally:
            render.RENDERS_DIR = orig_dir
        assert not (Path(tmpdir) / "renders").exists() or \
            not list((Path(tmpdir) / "renders").iterdir()), "nothing may be written"
    print("  PASS")
    return True


def test_render_approved_only_renders_approved():
    """render_approved reads status from disk and renders only approved ones."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        (tmp / "sources").mkdir()
        (tmp / "transcripts").mkdir()
        if not _generate_test_video(tmp / "sources" / "vid.mp4", duration=30):
            print("  SKIP (ffmpeg not available)")
            return True
        (tmp / "transcripts" / "vid.meta.json").write_text(
            json.dumps({"segments": SYNTHETIC_SEGMENTS}))

        def cand(cid, status):
            return _gate_case(candidate_id=cid, review_status=status,
                              source_filename="vid.mp4", start=2.0, end=20.0)
        cands_file = tmp / "vid_candidates.json"
        cands_file.write_text(json.dumps({"candidates": [
            cand("c_ok", "approved"), cand("c_pend", "pending"),
            cand("c_rej", "rejected"), cand("c_def", "deferred")]}))

        orig_r, orig_c = render.RENDERS_DIR, clip.CLIPS_DIR
        render.RENDERS_DIR = tmp / "renders"
        clip.CLIPS_DIR = tmp / "clips"
        render.RENDERS_DIR.mkdir()
        clip.CLIPS_DIR.mkdir()
        try:
            results = render.render_approved(
                cands_file, source_dir=tmp / "sources",
                transcripts_dir=tmp / "transcripts")
        finally:
            render.RENDERS_DIR, clip.CLIPS_DIR = orig_r, orig_c

        assert [r["candidate_id"] for r in results] == ["c_ok"], results
        mp4s = sorted(p.name for p in (tmp / "renders").glob("*.mp4"))
        assert mp4s == ["c_ok_short.mp4"], f"only approved rendered: {mp4s}"
    print("  PASS")
    return True


# ── Integration tests ─────────────────────────────────────────────────

def test_end_to_end_clip_to_short():
    """End-to-end: source -> clip -> captions -> rendered Short."""
    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "full_video.mp4"
        if not _generate_test_video(source, duration=30, width=1920, height=1080):
            print("  SKIP (ffmpeg not available)")
            return True

        # Extract clip
        clip_path = clip.extract_clip(str(source), 5.0, 20.0,
                                      output_path=Path(tmpdir) / "clip.mp4")
        assert clip_path is not None, "Clip extraction failed"

        # Generate ASS for the clip range
        ass_path = Path(tmpdir) / "captions.ass"
        captions.generate_ass(
            SYNTHETIC_SEGMENTS, clip_start=5.0, clip_end=20.0,
            output_path=ass_path,
        )
        assert ass_path.exists(), "ASS generation failed"

        # Render final Short
        short_path = render.render_short(
            str(clip_path), ass_path=str(ass_path),
            output_path=Path(tmpdir) / "final_short.mp4",
        )
        assert short_path is not None, "Render failed"

        w, h = render._probe_dimensions(short_path)
        assert w == 1080 and h == 1920, f"Wrong dimensions: {w}x{h}"

        # Verify file size is reasonable (should be small for synthetic)
        size_mb = short_path.stat().st_size / (1024 * 1024)
        assert size_mb < 50, f"Output suspiciously large: {size_mb:.1f} MB"

    print("  PASS")
    return True


def test_portrait_source_renders():
    """Already-portrait source video renders to 9:16."""
    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "portrait.mp4"
        if not _generate_test_video(source, duration=5, width=1080, height=1920):
            print("  SKIP (ffmpeg not available)")
            return True

        out = Path(tmpdir) / "short.mp4"
        result = render.render_short(str(source), output_path=out)
        assert result is not None, "Portrait render failed"

        w, h = render._probe_dimensions(out)
        assert w == 1080 and h == 1920, f"Wrong dimensions: {w}x{h}"

    print("  PASS")
    return True


# ── Run all tests ─────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("  AI Shorts Factory — Stage 3 Tests")
    print("  9:16 Rendering Engine")
    print("=" * 60)

    # Caption tests
    run_test("ASS timestamp formatting", test_ass_time_format)
    run_test("Text wrapping for subtitles", test_wrap_text)
    run_test("Segment range filtering and rebasing", test_segments_for_range)
    run_test("Segment chunking", test_chunk_segments)
    run_test("ASS file generation", test_generate_ass_file)
    run_test("SRT parsing", test_parse_srt)

    # Clip tests
    run_test("Clip extraction (re-encode)", test_extract_clip)
    run_test("Clip extraction (stream copy)", test_extract_clip_stream_copy)
    run_test("Clip extraction invalid range", test_extract_clip_invalid_range)
    run_test("Clip extraction missing source", test_extract_clip_missing_source)
    run_test("Clip extraction with padding", test_extract_clip_padding)

    # Render tests
    run_test("Crop filter — landscape", test_crop_filter_landscape)
    run_test("Crop filter — portrait", test_crop_filter_portrait)
    run_test("Crop filter — square", test_crop_filter_square)
    run_test("Render Short without captions", test_render_short_no_captions)
    run_test("Render Short with ASS captions", test_render_short_with_captions)
    run_test("Render missing clip", test_render_short_missing_clip)
    run_test("render_candidate full pipeline", test_render_candidate_full)

    # Approval gate tests
    run_test("Gate refuses unapproved statuses", test_gate_refuses_unapproved_statuses)
    run_test("Gate refuses unverified rights", test_gate_refuses_unverified_rights)
    run_test("Gate allows approved + verified", test_gate_allows_approved_verified)
    run_test("render_candidate refuses unapproved", test_render_candidate_refuses_unapproved)
    run_test("render_approved renders approved only", test_render_approved_only_renders_approved)

    # Integration tests
    run_test("End-to-end clip to Short", test_end_to_end_clip_to_short)
    run_test("Portrait source renders correctly", test_portrait_source_renders)

    # Summary
    total = passed + failed
    print(f"\n{'=' * 60}")
    print(f"  Results: {passed}/{total} passed, {failed} failed")
    print(f"{'=' * 60}")
    sys.exit(0 if failed == 0 else 1)
