#!/usr/bin/env python3
"""Automated quality control for a finished Short (read-only: never modifies the video).

Usage: python3 src/qc.py renders/<id>_short.mp4 scripts/<id>.json [--min 20 --max 22]

Measures what can be measured (format, duration, loudness, true peak, audio balance,
dead air, frame-0 content, clock hold, caption spoilers, safe areas, originality scan).
Judgement calls (is it funny, does it look good) are NOT automated: inspect frames.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))
import skit

STOP = {"your", "that", "have", "this", "with", "what", "from", "when", "then", "and", "the", "you"}


def _run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def _decode_gray(mp4, w=270, h=480):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(mp4), "-vf", f"scale={w}:{h},format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.int16)


def _frame(mp4, t):
    p = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(mp4), "-frames:v", "1",
                        "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
    import io
    return np.array(Image.open(io.BytesIO(p)).convert("RGB"))


def _text_bbox(img, y0=0, y1=skit.CARD_Y0 - 15):
    """Bounding box of large white text blocks (ignores sparse white star pixels)."""
    reg = img[y0:y1]
    white = (reg[..., 0] > 240) & (reg[..., 1] > 240) & (reg[..., 2] > 225)
    rows = np.where(white.sum(axis=1) >= 25)[0]
    if len(rows) < 15:
        return None
    sub = white[rows.min():rows.max() + 1]
    cols = np.where(sub.sum(axis=0) >= 8)[0]
    return int(cols.min()), int(rows.min() + y0), int(cols.max()), int(rows.max() + y0)


def run_qc(mp4, script_path, dur_range=(20, 22), min_kbps=1500):
    script = skit.load_script(script_path)
    out = []

    def add(name, ok, detail):
        out.append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})

    info = json.loads(_run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(mp4)]).stdout)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    dur = float(info["format"]["duration"])
    kbps = round(int(v.get("bit_rate", 0)) / 1000)

    add("Format 1080x1920 9:16, h264 + aac, 30fps",
        (v["width"], v["height"]) == (1080, 1920) and v["codec_name"] == "h264" and a and a["codec_name"] == "aac"
        and v["r_frame_rate"] == "30/1", f"{v['width']}x{v['height']} {v['codec_name']}/{a['codec_name'] if a else None} {v['r_frame_rate']}")
    add(f"Duration {dur_range[0]}-{dur_range[1]}s", dur_range[0] <= dur <= dur_range[1], f"{dur:.2f}s")
    add(f"Video bitrate >= {min_kbps} kbps", kbps >= min_kbps, f"{kbps} kbps")

    eb = _run(["ffmpeg", "-hide_banner", "-i", str(mp4), "-af", "ebur128=peak=true", "-vn", "-f", "null", "-"]).stderr
    tail = eb[eb.rfind("Summary:"):]
    lufs = float(re.search(r"\n\s*I:\s+(-?[\d.]+) LUFS", tail).group(1))
    lra = float(re.search(r"LRA:\s+(-?[\d.]+) LU", tail).group(1))
    tp = float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail).group(1))
    add("Loudness -14 LUFS (+/-1.5)", -15.5 <= lufs <= -12.5, f"{lufs} LUFS, LRA {lra} LU")
    add("True peak <= -1.0 dBTP", tp <= -1.0, f"{tp} dBTP")

    # audio balance (left channel, relative levels only)
    sr = 48000
    pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(mp4), "-vn", "-af", "pan=mono|c0=c0",
                          "-ar", str(sr), "-f", "f32le", "-"], capture_output=True).stdout
    x = np.frombuffer(pcm, "<f4")
    db = lambda v_: 20 * np.log10(max(float(v_), 1e-9))
    rms = lambda seg: db(np.sqrt((seg ** 2).mean())) if len(seg) else -99
    win = int(0.25 * sr)
    levels = [rms(x[i:i + win]) for i in range(0, len(x) - win, win)]
    bed = float(np.percentile(levels, 25))
    # Balance is measured on the separate music/SFX stems (the final mix hides which part is loud).
    import audio_synth
    music, sfx = audio_synth.render_stems(script)
    sr_s = audio_synth.SR
    stem_delta = lambda t0, t1: rms(sfx[int(t0 * sr_s):int(t1 * sr_s)]) - rms(music[int(t0 * sr_s):int(t1 * sr_s)])
    pop_d = [stem_delta(m["t"], m["t"] + 0.2) for m in script["messages"] if m["t"] > 0.05]
    cfg = script.get("audio", {})
    sting = cfg.get("sting_at")
    sting_d = stem_delta(sting, sting + 1.5) if sting else 0
    wh = cfg.get("whoosh")
    wh_d = stem_delta(wh["from"], wh["to"]) if wh else 0
    al = script.get("alarm")
    al_d = stem_delta(al["from"], al["to"]) if al else 0
    sfx_pk, mus_pk = db(np.abs(sfx).max()), db(np.abs(music).max())
    add("Message pops never louder than the music (0.2s RMS, stems)", max(pop_d) <= 0,
        f"pops {min(pop_d):+.1f} to {max(pop_d):+.1f} dB vs music at that moment")
    add("Ending sting <= +3 dB vs music", sting_d <= 3, f"sting {sting_d:+.1f} dB")
    add("Whoosh <= +3 dB vs music", wh_d <= 3, f"whoosh {wh_d:+.1f} dB")
    add("Alarm <= +6 dB vs (ducked) music", al_d <= 6, f"alarm {al_d:+.1f} dB")
    add("SFX peaks below music peaks (nothing spiky)", sfx_pk <= mus_pk + 1, f"SFX peak {sfx_pk:.1f} dB, music peak {mus_pk:.1f} dB")
    add("Audio not silent / not clipped", np.abs(x).max() > 0.05 and np.abs(x).max() < 1.0, f"sample peak {db(np.abs(x).max()):.1f} dBFS")

    # dead air / freezes
    g = _decode_gray(mp4)
    d = np.abs(np.diff(g, axis=0)).mean(axis=(1, 2))
    fps = 30
    run = best = best_end = 0
    for i, val in enumerate(d):
        run = run + 1 if val < 0.03 else 0
        if run > best:
            best, best_end = run, i
    print(f"    (longest low-motion stretch ends at {best_end / fps:.2f}s, length {best / fps:.2f}s)")
    exact = int((d == 0).sum())
    add("No static freeze >= 0.5s", best / fps < 0.5, f"longest low-motion stretch {best / fps:.2f}s; exact-duplicate frames {exact}")

    # frame 0
    f0 = _frame(mp4, 0.0)
    area = f0[skit.CARD_Y0 + skit.HEADER_H:skit.CARD_Y1 - 30, skit.CARD_X0:skit.CARD_X1].astype(int)
    bubble = (np.abs(area - np.array(skit.COL_THEM[:3])).sum(axis=2) < 24).sum()
    cap0 = _text_bbox(f0)
    first = script["messages"][0]
    add("First chat message visible at frame 0", first["t"] == 0 and bubble > 4000, f"bubble pixels {bubble}, message: \"{first['text']}\"")
    add("Hook caption on screen at frame 0", cap0 is not None and script["captions"][0]["start"] == 0, f"caption bbox {cap0}")

    # clock hold
    sk = skit.Skit(script)
    reveal = next((m["t"] for m in script["messages"] if "3:47" in m["text"]), None)
    pre = {sk.clock_text(t / 20) for t in range(0, int(reveal * 20) - 1)} if reveal else set()
    post = sk.clock_text(reveal + 0.3) if reveal else ""
    add("Clock holds 3:07 until the 3:47 reveal", pre == {"3:07 AM"} and post == "3:47 AM", f"before reveal {sorted(pre)}, after {post}")

    # captions: spoilers + timing
    spoilers = []
    for c in script["captions"]:
        cw = {w for w in re.findall(r"[a-z0-9']+", c["text"].lower()) if len(w) >= 4 and w not in STOP}
        for m in script["messages"]:
            mw = {w for w in re.findall(r"[a-z0-9']+", m["text"].lower()) if len(w) >= 4 and w not in STOP}
            if c["start"] + 0.05 < m["t"] <= c["end"] + 3 and len(cw & mw) >= 1:
                spoilers.append((c["text"], m["text"], sorted(cw & mw)))
    add("Captions don't reveal jokes before the dialogue", not spoilers,
        "captions: " + " | ".join(f"[{c['start']}-{c['end']}s] {c['text']}" for c in script["captions"]) + (f"; OVERLAP {spoilers}" if spoilers else ""))

    # safe areas
    boxes = []
    for c in script["captions"]:
        tm = (c["start"] + min(c["end"], c["start"] + 1.5)) / 2 if c["start"] > 0 else 1.2
        bb = _text_bbox(_frame(mp4, tm))
        boxes.append(bb)
    ok_cap = all(b and b[1] >= 170 and b[3] <= skit.CARD_Y0 - 40 and b[0] >= 60 and b[2] <= 1080 - 100 for b in boxes)
    bubble_right = skit.CARD_X1 - 40
    add("Safe areas: captions below top UI, text clear of right buttons and bottom UI",
        ok_cap and bubble_right <= 940 and skit.CARD_Y1 + 20 < 1536,
        f"caption boxes {boxes}; chat text right edge x={bubble_right} (<=940); chat bottom y={skit.CARD_Y1} (<1536)")

    # originality scan
    risky = re.compile(r"requests|urllib|http|socket|yt_dlp|download|Image\.open")
    hits = []
    for mod in ("skit.py", "audio_synth.py", "make_short.py"):
        for i, line in enumerate((PROJECT_ROOT / "src" / mod).read_text().splitlines(), 1):
            if risky.search(line) and not line.strip().startswith("#"):
                hits.append(f"{mod}:{i}")
    add("Originality: no network or external image/audio loading in generator code", not hits,
        "generator reads only the script JSON and system fonts (Inter, SIL OFL)" if not hits else f"review {hits}")

    for r in out:
        print(f"  [{r['status']}] {r['check']}\n         {r['detail']}")
    fails = [r for r in out if r["status"] == "FAIL"]
    print(f"\n  {len(out) - len(fails)}/{len(out)} automated checks passed")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mp4")
    ap.add_argument("script")
    ap.add_argument("--min", type=float, default=20)
    ap.add_argument("--max", type=float, default=22)
    ap.add_argument("--min-kbps", type=int, default=1500)
    ap.add_argument("--json-out", default=None)
    a = ap.parse_args()
    res = run_qc(a.mp4, a.script, (a.min, a.max), a.min_kbps)
    if a.json_out:
        Path(a.json_out).write_text(json.dumps(res, indent=2))
    sys.exit(1 if any(r["status"] == "FAIL" for r in res) else 0)
