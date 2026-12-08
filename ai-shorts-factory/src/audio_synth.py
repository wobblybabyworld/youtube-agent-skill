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
    a, r = int(attack * SR), int(release * SR)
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

def sfx_pop(f0, f1, dur=0.10):
    t = _t(dur)
    freq = np.linspace(f0, f1, len(t))
    phase = 2 * np.pi * np.cumsum(freq) / SR
    return np.sin(phase) * np.exp(-t / 0.032) * _env(len(t), 0.002, 0.01)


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
    t_beep = _t(0.10)
    beep = (np.sin(2 * np.pi * 1760 * t_beep) + 0.6 * np.sin(2 * np.pi * 2217 * t_beep))
    beep *= _env(len(t_beep), 0.005, 0.01) * 0.5
    pos = 0.0
    while pos < dur - 0.1:
        for _ in range(4):
            if pos >= dur - 0.1:
                break
            _add(out, beep, pos)
            pos += 0.17
        pos += 0.22
    return out


def sfx_sting():
    """Cartoon 'wah wah wah waaah' on a descending sawtooth-ish voice."""
    notes = [(392.0, 0.34), (370.0, 0.34), (349.0, 0.34), (330.0, 1.05)]
    segs = []
    for k, (f, d) in enumerate(notes):
        t = _t(d)
        vib = 1 + (0.012 * np.sin(2 * np.pi * 6 * t) if k == len(notes) - 1 else 0)
        f_t = f * vib * (1 - 0.04 * (t / d) ** 2) if k == len(notes) - 1 else f * vib
        phase = 2 * np.pi * np.cumsum(f_t * np.ones(len(t))) / SR
        sig = sum(np.sin(h * phase) / h for h in range(1, 8))
        wah = 0.55 + 0.45 * np.sin(np.pi * np.clip(t / d, 0, 1))
        segs.append(sig * wah * _env(len(t), 0.02, 0.08 if k < 3 else 0.35))
        segs.append(np.zeros(int(0.03 * SR)))
    return np.concatenate(segs) * 0.5


# ── music ───────────────────────────────────────────────────────────────

def _chord_block(name, dur, bpm):
    root, tones = CHORDS[name]
    t = _t(dur)
    out = np.zeros(len(t))
    for n in tones:
        f = note_freq(n)
        for detune in (-1.2, 1.2):
            tri = (2 / np.pi) * np.arcsin(np.sin(2 * np.pi * (f + detune) * t))
            out += tri * 0.10
    bass_f = note_freq(root)
    out += np.sin(2 * np.pi * bass_f * t) * 0.30 * (0.7 + 0.3 * np.exp(-((t % (60 / bpm)) / 0.25)))
    out *= _env(len(t), 0.35, 0.45)
    beat = 60 / bpm
    for k in range(int(dur / (beat / 2))):
        at = k * beat / 2
        tone = note_freq(tones[k % len(tones)]) * 2
        tt = _t(0.35)
        pluck = (np.sin(2 * np.pi * tone * tt) + 0.3 * np.sin(4 * np.pi * tone * tt)) * np.exp(-tt / 0.09)
        _add(out, pluck, at, 0.07)
        if k % 2 == 1:
            rng = np.random.default_rng(k)
            hat = np.diff(rng.standard_normal(int(0.04 * SR) + 1)) * np.exp(-_t(0.04)[: int(0.04 * SR)] / 0.008)
            _add(out, hat, at, 0.05)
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

def build(script, out_wav, loudnorm=True):
    """Synthesise and mix the full soundtrack for a skit script. Returns Path."""
    dur = script["duration"]
    cfg = script.get("audio", {})
    n = int(dur * SR)

    music = build_music(dur, cfg) if "minor" in cfg else np.zeros(n)
    gain = np.full(n, 0.34)
    alarm = script.get("alarm")
    if alarm:
        a0, a1 = int(alarm["from"] * SR), int(alarm["to"] * SR)
        gain[a0:a1] = 0.08
    gain[-int(1.4 * SR):] *= np.linspace(1, 0, int(1.4 * SR))
    music *= gain

    sfx = np.zeros(n)
    for m in script["messages"]:
        if m.get("typing_from") is not None:
            _add(sfx, sfx_pop(300, 420, 0.07), m["typing_from"], 0.22)
        if m["side"] == "me":
            _add(sfx, sfx_pop(520, 700), m["t"], 0.55)
        else:
            _add(sfx, sfx_pop(780, 1080), m["t"], 0.6)
    wh = cfg.get("whoosh")
    if wh:
        _add(sfx, sfx_whoosh(wh["to"] - wh["from"]), wh["from"], 0.6)
    if alarm:
        _add(sfx, sfx_alarm(alarm["to"] - alarm["from"]), alarm["from"], 0.55)
    if "sting_at" in cfg:
        _add(sfx, sfx_sting(), cfg["sting_at"], 0.7)

    mix = music + sfx
    peak = np.max(np.abs(mix)) or 1.0
    mix = mix / peak * 0.89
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
               "-af", f"loudnorm=I=-14:TP=-1.0:LRA=11,atrim=0:{dur:.3f},apad=whole_dur={dur:.3f}",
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
