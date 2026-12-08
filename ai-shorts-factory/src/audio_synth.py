#!/usr/bin/env python3
"""Original music and sound-effect synthesis (numpy only, $0, no samples).

Every sound is generated mathematically from scratch, so there is no
third-party audio and nothing to license. Music is a soft lo-fi chord loop;
SFX are message pops, typing blips, a whoosh, an alarm and a cartoon "wah
wah" sting. Events are driven by the same skit script as the visuals.
"""

import subprocess
import wave
from pathlib import Path

import numpy as np

SR = 48000

CHORDS = {
    "Am": ("A2", ["A3", "C4", "E4"]),
    "F": ("F2", ["F3", "A3", "C4"]),
    "C": ("C3", ["C4", "E4", "G4"]),
    "G": ("G2", ["G3", "B3", "D4"]),
}
_NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def note_freq(name):
    semis = _NOTE[name[0]] + (1 if "#" in name else 0)
    octave = int(name[-1])
    return 440.0 * 2 ** ((semis + 12 * (octave - 4) - 9) / 12)


def _t(dur):
    return np.arange(int(dur * SR)) / SR


def _env(n, attack, release):
    e = np.ones(n)
    a, r = min(int(attack * SR), n), min(int(release * SR), n)
    if a:
        e[:a] = np.linspace(0, 1, a)
    if r:
        e[-r:] *= np.linspace(1, 0, r)
    return e


def _add(buf, sig, at, gain=1.0):
    i = int(at * SR)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(sig))
    buf[i:j] += sig[: j - i] * gain


# ── sound effects ───────────────────────────────────────────────────────

def _soften(sig, n=5):
    """Cheap low-pass (moving average) to round off harsh highs."""
    return np.convolve(sig, np.ones(n) / n, mode="same")


def sfx_pop(f0, f1, dur=0.14):
    """Soft, rounded 'bloop' (slow attack, no click)."""
    t = _t(dur)
    freq = np.linspace(f0, f1, len(t))
    phase = 2 * np.pi * np.cumsum(freq) / SR
    sig = (np.sin(phase) + 0.18 * np.sin(2 * phase)) * np.exp(-t / 0.05)
    return _soften(sig, 6) * _env(len(t), 0.010, 0.03)


def sfx_whoosh(dur):
    t = _t(dur)
    rng = np.random.default_rng(3)
    noise = np.convolve(rng.standard_normal(len(t)), np.ones(10) / 10, "same")
    freq = 150 * (3200 / 150) ** (t / dur)
    chirp = np.sin(2 * np.pi * np.cumsum(freq) / SR)
    shape = np.sin(np.pi * np.clip(t / dur, 0, 1)) ** 2
    return (0.5 * chirp + 0.8 * noise) * shape


def sfx_alarm(dur):
    out = np.zeros(int(dur * SR))
    t_beep = _t(0.11)
    beep = np.sin(2 * np.pi * 1318 * t_beep) + 0.35 * np.sin(2 * np.pi * 2637 * t_beep)
    beep = _soften(beep, 4) * _env(len(t_beep), 0.008, 0.02) * 0.5
    pos = 0.0
    while pos < dur - 0.11:
        for _ in range(3):
            if pos >= dur - 0.11:
                break
            _add(out, beep, pos)
            pos += 0.19
        pos += 0.26
    return out


def sfx_sting():
    """Gentle cartoon 'wah wah waaah' on a soft, low-passed descending voice."""
    notes = [(330.0, 0.28), (311.0, 0.28), (294.0, 0.28), (262.0, 0.75)]
    segs = []
    for k, (f, d) in enumerate(notes):
        t = _t(d)
        last = k == len(notes) - 1
        vib = 1 + (0.010 * np.sin(2 * np.pi * 5.5 * t) if last else 0)
        f_t = f * vib * (1 - 0.035 * (t / d) ** 2) if last else f * vib
        phase = 2 * np.pi * np.cumsum(f_t * np.ones(len(t))) / SR
        sig = sum(np.sin(h * phase) / h for h in range(1, 5))
        wah = 0.6 + 0.4 * np.sin(np.pi * np.clip(t / d, 0, 1))
        sig = _soften(sig * wah, 4) * _env(len(t), 0.03, 0.08 if not last else 0.3)
        segs.append(sig)
        segs.append(np.zeros(int(0.03 * SR)))
    return np.concatenate(segs) * 0.32


# ── music ───────────────────────────────────────────────────────────────

def _chord_block(name, dur, bpm):
    root, tones = CHORDS[name]
    t = _t(dur)
    pad = np.zeros(len(t))
    for n in tones:
        f = note_freq(n)
        for detune in (-1.0, 1.0):
            pad += (2 / np.pi) * np.arcsin(np.sin(2 * np.pi * (f + detune) * t)) * 0.09
    pad = _soften(pad, 26)
    pad *= 0.8 + 0.2 * np.sin(2 * np.pi * 0.25 * t)
    bass = np.sin(2 * np.pi * note_freq(root) * t) * 0.26
    bass += np.sin(2 * np.pi * note_freq(root) * 2 * t) * 0.05
    out = (pad + bass) * _env(len(t), 0.30, 0.40)
    beat = 60 / bpm
    for k in range(int(dur / (beat / 2))):
        at = k * beat / 2
        tone = note_freq(tones[(k * 2) % len(tones)]) * 2
        tt = _t(0.6)
        keys = (np.sin(2 * np.pi * tone * tt) + 0.35 * np.sin(4 * np.pi * tone * tt) * np.exp(-tt / 0.15)
                + 0.12 * np.sin(6 * np.pi * tone * tt) * np.exp(-tt / 0.06)) * np.exp(-tt / 0.22)
        keys *= 1 + 0.15 * np.sin(2 * np.pi * 5 * tt)
        _add(out, _soften(keys, 3), at, 0.11 if k % 2 == 0 else 0.07)
    return out


def _room(sig):
    """Soft echo/'room' so the music feels warm rather than dry."""
    out = sig.copy()
    for delay, gain in ((0.19, 0.28), (0.37, 0.16), (0.61, 0.08)):
        d = int(delay * SR)
        out[d:] += sig[:-d] * gain
    return out


def build_music(duration, cfg):
    bpm = cfg.get("bpm", 76)
    bar = 4 * 60 / bpm
    buf = np.zeros(int(duration * SR))
    switch = cfg.get("switch_at", duration)
    for prog, start, end in ((cfg["minor"], 0.0, switch), (cfg.get("major", cfg["minor"]), switch, duration)):
        t, k = start, 0
        while t < end - 0.05:
            seg = min(bar, end - t)
            block = _chord_block(prog[k % len(prog)], seg, bpm)
            block *= _env(len(block), 0.02, 0.15 if t + seg >= end - 0.01 else 0.02)
            _add(buf, block, t)
            t += bar
            k += 1
    return buf


# ── mix ─────────────────────────────────────────────────────────────────

def render_stems(script):
    """Return (music, sfx) float arrays, already level-balanced against each other."""
    dur = script["duration"]
    cfg = script.get("audio", {})
    n = int(dur * SR)

    music = _room(build_music(dur, cfg)) if "minor" in cfg else np.zeros(n)
    gain = np.full(n, 0.62)
    alarm = script.get("alarm")
    if alarm:
        a0, a1 = int(alarm["from"] * SR), int(alarm["to"] * SR)
        gain[a0:a1] = 0.20
    gain[-int(0.8 * SR):] *= np.linspace(1, 0.25, int(0.8 * SR))
    music *= gain

    sfx = np.zeros(n)
    for m in script["messages"]:
        if m.get("typing_from") is not None:
            _add(sfx, sfx_pop(240, 300, 0.09), m["typing_from"], 0.10)
        if m["side"] == "me":
            _add(sfx, sfx_pop(400, 520), m["t"], 0.20)
        else:
            _add(sfx, sfx_pop(560, 760), m["t"], 0.22)
    if script.get("trailing_typing"):
        _add(sfx, sfx_pop(240, 300, 0.09), script["trailing_typing"]["from"], 0.10)
    wh = cfg.get("whoosh")
    if wh:
        _add(sfx, sfx_whoosh(wh["to"] - wh["from"]), wh["from"], 0.20)
    if alarm:
        _add(sfx, sfx_alarm(alarm["to"] - alarm["from"]), alarm["from"], 0.30)
    if "sting_at" in cfg:
        _add(sfx, sfx_sting(), cfg["sting_at"], 0.55)

    return music, sfx


def build(script, out_wav, loudnorm=True):
    """Synthesise and mix the full soundtrack for a skit script. Returns Path."""
    dur = script["duration"]
    n = int(dur * SR)
    music, sfx = render_stems(script)
    mix = music + sfx
    peak = np.max(np.abs(mix)) or 1.0
    mix = mix / peak * 0.80
    pcm = (np.clip(mix, -1, 1) * 32767).astype("<i2")
    stereo = np.repeat(pcm[:, None], 2, axis=1)

    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    raw = out_wav.with_suffix(".raw.wav")
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(stereo.tobytes())

    if loudnorm:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw),
               "-af", f"loudnorm=I=-14:TP=-2.0:LRA=9,atrim=0:{dur:.3f},apad=whole_dur={dur:.3f}",
               "-ar", str(SR), str(out_wav)]
        if subprocess.run(cmd).returncode != 0:
            raise RuntimeError("ffmpeg loudnorm failed")
        raw.unlink()
    else:
        raw.replace(out_wav)
    return out_wav


if __name__ == "__main__":
    import argparse
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import skit

    ap = argparse.ArgumentParser(description="Synthesise the soundtrack for a skit script")
    ap.add_argument("script")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(build(skit.load_script(a.script), a.out))
