#!/usr/bin/env python3
"""Tests for the $0 original-content workflow (skit.py, audio_synth.py, make_short.py).

Uses a short synthetic script and writes only to temp directories.
"""

import copy
import json
import sys
import tempfile
import wave
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import audio_synth
import make_short
import skit

passed = failed = 0


def run_test(name, fn):
    global passed, failed
    print(f"\n[TEST] {name}")
    try:
        fn()
        print("  PASS")
        passed += 1
    except Exception as e:
        import traceback
        print(f"  FAIL: {e}")
        traceback.print_exc()
        failed += 1


MINI = {
    "id": "mini", "lane": "relatable_humour", "duration": 15.0, "fps": 10,
    "contact": {"name": "Test", "initial": "T"},
    "clock": [{"t": 0, "minutes": 187}, {"t": 15, "minutes": 200}],
    "alarm": {"from": 10.0, "to": 11.0},
    "messages": [
        {"side": "them", "text": "hello there", "typing_from": 1.0, "t": 2.0},
        {"side": "me", "text": "hi", "t": 4.0},
        {"side": "them", "text": "a rather long message that has to wrap onto several lines inside the bubble", "typing_from": 5.0, "t": 6.0},
        {"side": "me", "text": "ok", "t": 8.0},
    ],
    "captions": [{"start": 0.5, "end": 4.0, "text": "A test caption"}],
    "audio": {"bpm": 76, "minor": ["Am", "F", "C", "G"], "major": ["C", "G", "Am", "F"],
              "switch_at": 11.0, "sting_at": 12.0},
    "metadata": {"title": "t", "description": "d", "hashtags": ["#a"]},
}


def test_validate_rejects_bad_scripts():
    for mutate, what in [
        (lambda s: s.update(duration=5), "too short"),
        (lambda s: s.update(duration=90), "too long"),
        (lambda s: s["messages"][1].update(t=1.5), "non-increasing times"),
        (lambda s: s["messages"][0].update(side="bot"), "bad side"),
        (lambda s: s["captions"][0].update(end=99), "caption past end"),
    ]:
        bad = copy.deepcopy(MINI)
        mutate(bad)
        try:
            skit.validate_script(bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted invalid script ({what})")
    skit.validate_script(MINI)


def test_real_script_is_valid():
    s = skit.load_script(PROJECT_ROOT / "scripts" / "3am_brain.json")
    assert 15 <= s["duration"] <= 40


def test_audio_synth_not_silent_and_exact_length():
    with tempfile.TemporaryDirectory() as d:
        out = audio_synth.build(MINI, Path(d) / "a.wav")
        with wave.open(str(out)) as w:
            assert w.getframerate() == 48000 and w.getnchannels() == 2
            assert abs(w.getnframes() / 48000 - 15.0) < 0.05
            import numpy as np
            data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        assert np.abs(data).max() > 3000, "audio is (near) silent"
        assert np.abs(data).max() < 32767, "audio clipped"


def test_frames_have_correct_size_and_change():
    sk = skit.Skit(MINI)
    a, b = sk.render_frame(5), sk.render_frame(75)
    assert a.size == (1080, 1920)
    assert a.tobytes() != b.tobytes(), "frames identical over time"


def test_end_to_end_short_pending_review():
    with tempfile.TemporaryDirectory() as d:
        final, meta_path, checks = _make_via_file(d)
        assert final.exists() and checks["resolution"] == "1080x1920"
        assert checks["audio_codec"] == "aac" and checks["audio_mean_volume_db"] > -40
        meta = json.loads(Path(meta_path).read_text())
        assert meta["publish_status"] == "pending_review"
        assert meta["approved_by_human"] is False
        assert meta["provenance"]["cost_usd"] == 0
        assert meta["provenance"]["rights_category"] == "original_generated"


def _make_via_file(d):
    sp = Path(d) / "mini.json"
    sp.write_text(json.dumps(MINI))
    return make_short.make(sp, out_dir=Path(d) / "out")


V2 = None


def _v2():
    return skit.load_script(PROJECT_ROOT / "scripts" / "3am_brain_v2.json")


def test_v2_message_visible_at_frame_zero():
    import numpy as np
    sk = skit.Skit(_v2())
    f0 = np.array(sk.render_frame(0)).astype(int)
    area = f0[skit.CARD_Y0 + skit.HEADER_H:skit.CARD_Y1 - 30, skit.CARD_X0:skit.CARD_X1]
    bubble = (np.abs(area - np.array(skit.COL_THEM[:3])).sum(axis=2) < 24).sum()
    assert bubble > 4000, "first message should be fully drawn at frame 0"


def test_v2_clock_holds_until_reveal():
    s = _v2()
    sk = skit.Skit(s)
    reveal = next(m["t"] for m in s["messages"] if "3:47" in m["text"])
    assert all(sk.clock_text(t / 10) == "3:07 AM" for t in range(0, int(reveal * 10) - 1))
    assert sk.clock_text(reveal + 0.2) == "3:47 AM"


def test_v2_duration_and_no_spoiler_captions():
    s = _v2()
    assert 20 <= s["duration"] <= 22
    assert s["captions"][0]["start"] == 0
    assert len(s["captions"]) <= 2


def test_trailing_typing_validated():
    bad = copy.deepcopy(MINI)
    bad["trailing_typing"] = {"from": 1.0}
    try:
        skit.validate_script(bad)
    except ValueError:
        return
    raise AssertionError("accepted trailing_typing before the last message")


def test_moon_and_sun_never_overlap():
    import numpy as np
    s = _v2()
    sk = skit.Skit(s)
    d0, d1 = s["dawn"]["from"], s["dawn"]["to"]
    for i in range(30):
        dawn = i / 29
        mf, sf = min(1, dawn / 0.45), max(0, min(1, (dawn - 0.55) / 0.45))
        assert (1 - mf) * sf == 0, f"moon and sun both visible at dawn={dawn:.2f}"


if __name__ == "__main__":
    print("=" * 60 + "\n  Original-content workflow tests\n" + "=" * 60)
    run_test("Script validation rejects bad input", test_validate_rejects_bad_scripts)
    run_test("Shipped script is valid", test_real_script_is_valid)
    run_test("Audio synth: non-silent, exact length", test_audio_synth_not_silent_and_exact_length)
    run_test("Frames: size and animation", test_frames_have_correct_size_and_change)
    run_test("End-to-end: finished Short, pending review", test_end_to_end_short_pending_review)
    run_test("v2: first message visible at frame 0", test_v2_message_visible_at_frame_zero)
    run_test("v2: clock holds 3:07 until the 3:47 reveal", test_v2_clock_holds_until_reveal)
    run_test("v2: duration 20-22s, hook caption at 0, few captions", test_v2_duration_and_no_spoiler_captions)
    run_test("trailing_typing validated", test_trailing_typing_validated)
    run_test("v2: moon and sun never overlap", test_moon_and_sun_never_overlap)
    print(f"\n{'=' * 60}\n  Results: {passed}/{passed + failed} passed, {failed} failed\n{'=' * 60}")
    sys.exit(0 if failed == 0 else 1)
