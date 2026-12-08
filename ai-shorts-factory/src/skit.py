#!/usr/bin/env python3
"""Original chat-skit animation renderer (Pillow, $0, runs on CPU).

Takes a skit script (scripts/*.json) and draws every frame of a vertical
1080x1920 animated group-chat style skit from scratch. No third-party footage,
images or fonts-as-art are used; everything on screen is generated in code.
Frames are piped straight to FFmpeg.
"""

import json
import math
import random
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920

CARD_X0, CARD_Y0, CARD_X1, CARD_Y1 = 40, 440, 950, 1440
CARD_W, CARD_H = CARD_X1 - CARD_X0, CARD_Y1 - CARD_Y0
HEADER_H = 150
AREA_H = CARD_H - HEADER_H - 30
FONT_PX = 46
MAX_TEXT_W = 600
TYPING_W, TYPING_H = 170, 92
GAP = 22

FONTS_BOLD = [
    "/usr/share/fonts/opentype/inter/Inter-Bold.otf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
FONTS_REG = [
    "/usr/share/fonts/opentype/inter/Inter-Medium.otf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

COL_THEM = (47, 52, 66, 255)
COL_ME = (108, 92, 231, 255)
COL_CARD = (21, 23, 32, 255)
COL_HEADER = (29, 32, 44, 255)
COL_TEXT = (255, 255, 255, 255)

_font_cache = {}


def _font(candidates, size):
    key = (candidates[0], size)
    if key in _font_cache:
        return _font_cache[key]
    for path in candidates:
        if Path(path).exists():
            _font_cache[key] = ImageFont.truetype(path, size)
            return _font_cache[key]
    _font_cache[key] = ImageFont.load_default()
    return _font_cache[key]


def load_script(path):
    script = json.loads(Path(path).read_text())
    validate_script(script)
    return script


def validate_script(script):
    """Raise ValueError if the script timing is inconsistent."""
    for key in ("id", "duration", "messages", "captions"):
        if key not in script:
            raise ValueError(f"script missing '{key}'")
    dur = script["duration"]
    if not 15 <= dur <= 40:
        raise ValueError(f"duration {dur}s outside the 15-40s Shorts target")
    last_t = -1
    for i, m in enumerate(script["messages"]):
        if m["side"] not in ("me", "them"):
            raise ValueError(f"message {i}: side must be 'me' or 'them'")
        if m["t"] <= last_t:
            raise ValueError(f"message {i}: times must increase")
        tf = m.get("typing_from")
        if tf is not None and not (last_t < tf < m["t"]):
            raise ValueError(f"message {i}: typing_from must sit between previous message and t")
        if m["t"] > dur:
            raise ValueError(f"message {i}: after end of video")
        last_t = m["t"]
    tt = script.get("trailing_typing")
    if tt and not (last_t < tt["from"] < dur):
        raise ValueError("trailing_typing must start after the last message and before the end")
    for i, c in enumerate(script["captions"]):
        if not (0 <= c["start"] < c["end"] <= dur):
            raise ValueError(f"caption {i}: invalid time range")


# ── easing ──────────────────────────────────────────────────────────────

def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def _ease_out_cubic(u):
    return 1 - (1 - u) ** 3


def _ease_out_back(u):
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (u - 1) ** 3 + c1 * (u - 1) ** 2


def _composite_clipped(layer, sprite, x, y):
    """alpha_composite that tolerates sprites partly outside the layer."""
    w, h = sprite.size
    if y + h <= 0:
        return
    if y < 0:
        sprite = sprite.crop((0, -y, w, h))
        y = 0
    if sprite.height <= 0 or y >= layer.height:
        return
    if y + sprite.height > layer.height:
        sprite = sprite.crop((0, 0, sprite.width, layer.height - y))
    layer.alpha_composite(sprite, (x, y))


# ── sprites ─────────────────────────────────────────────────────────────

def _wrap(text, font, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if font.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def make_bubble(text, side):
    """Anti-aliased message bubble sprite (drawn at 2x, downsampled)."""
    S = 2
    font = _font(FONTS_REG, FONT_PX * S)
    lines = _wrap(text, font, MAX_TEXT_W * S)
    line_h = int(FONT_PX * S * 1.3)
    tw = max(font.getlength(l) for l in lines)
    pad_x, pad_y = 34 * S, 24 * S
    bw, bh = int(tw + 2 * pad_x), int(len(lines) * line_h + 2 * pad_y)
    img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, bw - 1, bh - 1), radius=44 * S,
                        fill=COL_ME if side == "me" else COL_THEM)
    for i, line in enumerate(lines):
        d.text((pad_x, pad_y + i * line_h + line_h / 2), line, font=font,
               fill=COL_TEXT, anchor="lm")
    return img.resize((bw // S, bh // S), Image.LANCZOS)


def make_typing(t, side="them"):
    S = 2
    img = Image.new("RGBA", (TYPING_W * S, TYPING_H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, TYPING_W * S - 1, TYPING_H * S - 1),
                        radius=46 * S, fill=COL_ME if side == "me" else COL_THEM)
    for i in range(3):
        a = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(2 * math.pi * (t * 1.7 - i * 0.18)))
        c = int(255 * a)
        cx = (46 + i * 39) * S
        d.ellipse((cx - 11 * S, TYPING_H * S // 2 - 11 * S,
                   cx + 11 * S, TYPING_H * S // 2 + 11 * S), fill=(c, c, c, 255))
    return img.resize((TYPING_W, TYPING_H), Image.LANCZOS)


# ── backgrounds ─────────────────────────────────────────────────────────

def _gradient(top, bottom, seed=0):
    """Vertical gradient with fixed dither noise so 8-bit steps don't band."""
    import numpy as np
    u = np.linspace(0, 1, H)[:, None, None]
    col = np.array(top)[None, None, :] + (np.array(bottom) - np.array(top))[None, None, :] * u
    col = np.repeat(col, W, axis=1)
    noise = np.random.default_rng(seed).normal(0, 0.9, col.shape)
    return Image.fromarray(np.clip(col + noise, 0, 255).astype("uint8"), "RGB")


def make_backgrounds():
    night = _gradient((9, 13, 38), (46, 27, 84), seed=1)
    rng = random.Random(7)
    d = ImageDraw.Draw(night)
    for _ in range(140):
        x, y = rng.randint(0, W), rng.randint(0, CARD_Y0 - 40)
        r = rng.choice((1, 1, 2, 2, 3))
        c = rng.randint(150, 255)
        d.ellipse((x - r, y - r, x + r, y + r), fill=(c, c, min(255, c + 20)))
    for _ in range(60):
        x, y = rng.randint(0, W), rng.randint(CARD_Y1, H)
        d.ellipse((x - 1, y - 1, x + 1, y + 1), fill=(170, 170, 210))
    dawn = _gradient((74, 96, 170), (255, 158, 102), seed=2)
    return night, dawn


def make_celestials():
    """Moon and sun as separate RGBA sprites, so crossfading never leaves a ghost disc."""
    S = 3
    m = Image.new("L", (130 * S, 130 * S), 0)
    md = ImageDraw.Draw(m)
    md.ellipse((15 * S, 15 * S, 115 * S, 115 * S), fill=255)
    md.ellipse((38 * S, 2 * S, 138 * S, 102 * S), fill=0)
    m = m.resize((130, 130), Image.LANCZOS)
    moon = Image.new("RGBA", (130, 130), (238, 238, 214, 0))
    moon.putalpha(m)

    from PIL import ImageFilter
    glow = Image.new("L", (320, 320), 0)
    ImageDraw.Draw(glow).ellipse((60, 60, 260, 260), fill=110)
    glow = glow.filter(ImageFilter.GaussianBlur(26))
    disc = Image.new("L", (320, 320), 0)
    ImageDraw.Draw(disc).ellipse((82, 82, 238, 238), fill=255)
    sun = Image.new("RGBA", (320, 320), (255, 214, 140, 0))
    sun.putalpha(glow)
    core = Image.new("RGBA", (320, 320), (255, 238, 176, 0))
    core.putalpha(disc)
    sun.alpha_composite(core)
    return moon, sun


def _blit(frame, sprite, cx, cy, alpha):
    if alpha <= 0.01:
        return
    sp = sprite.copy()
    sp.putalpha(sprite.getchannel("A").point(lambda v: int(v * min(1.0, alpha))))
    frame.alpha_composite(sp, (int(cx - sprite.width / 2), int(cy - sprite.height / 2)))


def _card_base(script):
    img = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, CARD_W - 1, CARD_H - 1), radius=56, fill=COL_CARD)
    d.rounded_rectangle((0, 0, CARD_W - 1, HEADER_H + 40), radius=56, fill=COL_HEADER)
    d.rectangle((0, HEADER_H - 10, CARD_W - 1, HEADER_H + 40), fill=COL_CARD)
    d.rectangle((0, HEADER_H - 10, CARD_W - 1, HEADER_H - 8), fill=(45, 49, 64, 255))
    contact = script.get("contact", {"name": "Chat", "initial": "C"})
    d.ellipse((36, 33, 120, 117), fill=(236, 120, 160, 255))
    d.text((78, 76), contact["initial"], font=_font(FONTS_BOLD, 44), fill=COL_TEXT, anchor="mm")
    d.text((144, 62), contact["name"], font=_font(FONTS_BOLD, 40), fill=COL_TEXT, anchor="lm")
    d.ellipse((146, 100, 162, 116), fill=(72, 214, 120, 255))
    d.text((174, 108), "online", font=_font(FONTS_REG, 28), fill=(150, 156, 176, 255), anchor="lm")
    return img


# ── timeline ────────────────────────────────────────────────────────────

class Skit:
    def __init__(self, script):
        validate_script(script)
        self.s = script
        self.fps = script.get("fps", 30)
        self.night, self.dawn = make_backgrounds()
        self.card_base = _card_base(script)
        self.msgs = script["messages"]
        self.sprites = [make_bubble(m["text"], m["side"]) for m in self.msgs]
        self.tops = []
        y = 0
        prev = None
        for m, sp in zip(self.msgs, self.sprites):
            if prev and prev != m["side"]:
                y += 10
            self.tops.append(y)
            y += sp.height + GAP
            prev = m["side"]
        self.trail = script.get("trailing_typing")
        self.trail_top = y + (10 if prev and prev != "them" else 0)
        self.moon, self.sun = make_celestials()
        rng = random.Random(11)
        self.stars = [(rng.randint(20, W - 20),
                       rng.randint(30, CARD_Y0 - 60) if rng.random() < 0.7 else rng.randint(CARD_Y1 + 20, H - 40),
                       rng.choice((2, 2, 3)), rng.random()) for _ in range(30)]
        self.scroll_events = self._scroll_events()
        self.font_clock = _font(FONTS_BOLD, 40)
        self._bg_cache = {}

    def _scroll_events(self):
        ev = []
        for m, sp, top in zip(self.msgs, self.sprites, self.tops):
            if m.get("typing_from") is not None:
                ev.append((m["typing_from"], top + TYPING_H))
            ev.append((m["t"], top + sp.height))
        if self.trail:
            ev.append((self.trail["from"], self.trail_top + TYPING_H))
        out, prev = [], 0.0
        for t, bottom in sorted(ev):
            target = max(0.0, bottom + 20 - AREA_H)
            out.append((t, prev, target))
            prev = target
        return out

    def scroll_at(self, t):
        cur = 0.0
        for t_ev, prev, target in self.scroll_events:
            if t >= t_ev:
                u = _ease_out_cubic(_clamp((t - t_ev) / 0.30))
                cur = prev + (target - prev) * u
            else:
                break
        return cur

    def clock_text(self, t):
        keys = self.s.get("clock", [{"t": 0, "minutes": 187}])
        minutes = keys[0]["minutes"]
        for a, b in zip(keys, keys[1:] + [None]):
            if t >= a["t"]:
                if b is None or t >= b["t"]:
                    minutes = (b or a)["minutes"]
                else:
                    u = (t - a["t"]) / (b["t"] - a["t"])
                    minutes = a["minutes"] + (b["minutes"] - a["minutes"]) * u
        m = int(minutes)
        h24, mm = (m // 60) % 24, m % 60
        h12 = h24 % 12 or 12
        return f"{h12}:{mm:02d} {'AM' if h24 < 12 else 'PM'}"

    def clock_flash(self, t):
        return any(f["t"] <= t < f["t"] + f.get("dur", 0.5) for f in self.s.get("clock_flash", []))

    def dawn_amount(self, t):
        d = self.s.get("dawn")
        if not d:
            return 0.0
        return _clamp((t - d["from"]) / (d["to"] - d["from"]))

    def background(self, t):
        f = round(self.dawn_amount(t) * 40) / 40
        if f not in self._bg_cache:
            if len(self._bg_cache) > 60:
                self._bg_cache.clear()
            self._bg_cache[f] = (self.night if f == 0 else
                                 self.dawn if f == 1 else Image.blend(self.night, self.dawn, f))
        return self._bg_cache[f]

    def shake_offset(self, t, frame_idx):
        sh = self.s.get("shake")
        if not sh or not (sh["from"] <= t <= sh["to"]):
            return 0, 0
        rng = random.Random(frame_idx)
        a = sh.get("amp", 10)
        return rng.randint(-a, a), rng.randint(-a, a) // 2

    def alarm_active(self, t):
        a = self.s.get("alarm")
        return bool(a and a["from"] <= t <= a["to"])

    def _pop(self, sprite, age, side, y_bottom, layer):
        if age < 0:
            return
        u = _clamp(age / 0.24)
        scale = 0.80 + 0.20 * _ease_out_back(u)
        alpha = _clamp(age / 0.10)
        w, h = max(1, int(sprite.width * scale)), max(1, int(sprite.height * scale))
        sp = sprite if scale == 1 else sprite.resize((w, h), Image.BILINEAR)
        if alpha < 1:
            sp = sp.copy()
            sp.putalpha(sp.getchannel("A").point(lambda v: int(v * alpha)))
        x = (CARD_W - 40 - w) if side == "me" else 40
        _composite_clipped(layer, sp, x, int(y_bottom - h))

    def render_frame(self, idx):
        t = idx / self.fps
        dawn = self.dawn_amount(t)
        frame = self.background(t).copy().convert("RGBA")

        if dawn < 1:
            sd = ImageDraw.Draw(frame, "RGBA")
            for x, y, r, ph in self.stars:
                a = (0.35 + 0.65 * (0.5 + 0.5 * math.sin(2 * math.pi * (t * 0.6 + ph)))) * (1 - dawn)
                sd.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 235, int(255 * a)))
        bob = 5 * math.sin(2 * math.pi * t / 4.0)
        mf = _clamp(dawn / 0.45)
        sf = _clamp((dawn - 0.55) / 0.45)
        _blit(frame, self.moon, 850, 1520 + bob + 110 * mf, 1 - mf)
        _blit(frame, self.sun, 850, 1520 + bob + 130 * (1 - _ease_out_cubic(sf)), sf)

        card = self.card_base.copy()
        d = ImageDraw.Draw(card)
        clock_col = (255, 255, 255, 255)
        if self.clock_flash(t):
            clock_col = (255, 214, 64, 255)
        if self.alarm_active(t) and int(t * 4) % 2 == 0:
            clock_col = (255, 90, 90, 255)
        d.text((CARD_W - 44, 76), self.clock_text(t), font=self.font_clock,
               fill=clock_col, anchor="rm")

        layer = Image.new("RGBA", (CARD_W, AREA_H), (0, 0, 0, 0))
        scroll = self.scroll_at(t)
        for m, sp, top in zip(self.msgs, self.sprites, self.tops):
            tf = m.get("typing_from")
            y_bottom_msg = top - scroll + sp.height
            if tf is not None and tf <= t < m["t"]:
                self._pop(make_typing(t, m["side"]), t - tf, m["side"], top - scroll + TYPING_H, layer)
            if t >= m["t"]:
                if y_bottom_msg > -20:
                    age = 1.0 if m.get("instant") else t - m["t"]
                    self._pop(sp, age, m["side"], y_bottom_msg, layer)
        if self.trail and t >= self.trail["from"]:
            self._pop(make_typing(t), t - self.trail["from"], "them",
                      self.trail_top - scroll + TYPING_H, layer)
        card.alpha_composite(layer, (0, HEADER_H))

        k = 1.0
        if t < 0.35:
            k = 1 + 0.05 * (1 - _ease_out_cubic(t / 0.35))
        pi = self.s.get("push_in")
        if pi and t >= pi["from"]:
            k *= 1 + pi["scale"] * _clamp((t - pi["from"]) / (pi["to"] - pi["from"]))
        if k != 1.0:
            cw, ch = int(CARD_W * k), int(CARD_H * k)
            card = card.resize((cw, ch), Image.BILINEAR)
            ox, oy = (CARD_W - cw) // 2, (CARD_H - ch) // 2
        else:
            ox = oy = 0
        dx, dy = self.shake_offset(t, idx)
        frame.alpha_composite(card, (CARD_X0 + dx + ox, CARD_Y0 + dy + oy + int(6 * math.sin(2 * math.pi * t / 3.4))))
        return frame.convert("RGB")

    def frame_count(self):
        return int(round(self.s["duration"] * self.fps))


def render_video(script, out_path, audio_path=None, progress=True, crf=12):
    """Render all frames and encode to an MP4 (with optional audio). Returns Path."""
    skit = Skit(script)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n = skit.frame_count()
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(skit.fps), "-i", "-"]
    if audio_path:
        cmd += ["-i", str(audio_path)]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p"]
    if audio_path:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-t", f"{script['duration']:.3f}"]
    cmd += [str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(n):
            proc.stdin.write(skit.render_frame(i).tobytes())
            if progress and i % 100 == 0:
                print(f"    frame {i}/{n}", flush=True)
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed while encoding skit frames")
    except BrokenPipeError:
        raise RuntimeError("ffmpeg closed the pipe early")
    return out_path


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Render a chat skit script to a silent/with-audio MP4")
    ap.add_argument("script")
    ap.add_argument("--out", required=True)
    ap.add_argument("--audio", default=None)
    ap.add_argument("--still", type=float, default=None, help="Render one still at this time (s) to --out PNG")
    a = ap.parse_args()
    sc = load_script(a.script)
    if a.still is not None:
        Skit(sc).render_frame(int(a.still * sc.get("fps", 30))).save(a.out)
    else:
        render_video(sc, a.out, a.audio)
