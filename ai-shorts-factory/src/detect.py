#!/usr/bin/env python3
"""Candidate moment detection engine.

Analyses transcripts, scene boundaries and audio characteristics to find
potential Short-worthy moments. All detection is transcript-based and
rule-driven — no visual understanding model is integrated.

Visual analysis (frame content, on-screen text, facial expressions) would
require a vision model such as a CLIP-based classifier or an LLM with
vision. This module is structured so that a visual analyser can be added
as another signal alongside transcript and scene signals, without changing
the candidate format.
"""

import json
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Load editorial config
_editorial_path = PROJECT_ROOT / "config" / "editorial.json"
_channel_path = PROJECT_ROOT / "config" / "channel.json"
EDITORIAL = json.loads(_editorial_path.read_text()) if _editorial_path.exists() else {}
CHANNEL = json.loads(_channel_path.read_text()) if _channel_path.exists() else {}

# ── Humour signal patterns ──────────────────────────────────────────────

RELATABLE_SIGNALS = {
    "everyday_life": [
        r"\b(alarm|morning|wake up|coffee|commute|traffic|late|running late)\b",
        r"\b(grocery|shopping|checkout|queue|line|waiting)\b",
        r"\b(cooking|burnt|microwave|fridge|leftovers|takeout)\b",
    ],
    "pov_comedy": [
        r"\bpov\b",
        r"\bwhen (you|your|someone)\b",
        r"\bthat (moment|feeling|face) when\b",
    ],
    "workplace": [
        r"\b(boss|meeting|email|deadline|overtime|coworker|office|work from home)\b",
        r"\b(monday|friday|weekend|shift|salary|paycheck)\b",
    ],
    "student_school": [
        r"\b(homework|exam|teacher|class|lecture|assignment|grade|student)\b",
        r"\b(study|studying|semester|campus|dorm)\b",
    ],
    "friendship": [
        r"\b(best friend|group chat|squad|hang out|party|invite)\b",
        r"\b(bro|dude|mate|fam)\b",
    ],
    "relationship": [
        r"\b(girlfriend|boyfriend|ex|crush|date|dating|text back|left on read)\b",
        r"\b(married|wife|husband|anniversary)\b",
    ],
    "socially_awkward": [
        r"\b(awkward|cringe|embarrass|silent|stare|wave)\b",
        r"\b(wrong name|wrong person|walk in on)\b",
    ],
    "money_struggles": [
        r"\b(broke|payday|rent|bills|bank account|overdraft|budget)\b",
        r"\b(expensive|afford|cheap|free|discount)\b",
    ],
    "expectations_vs_reality": [
        r"\b(expect|thought|supposed to|turns out|actually|reality)\b",
        r"\b(vs|versus|compared to)\b",
    ],
    "unexpected_reactions": [
        r"\b(wait what|hold on|excuse me|did (he|she|they) just)\b",
        r"\b(no way|oh my|what the|seriously|bruh)\b",
        r"\b(scream|jump|scared|shock|surprise)\b",
    ],
}

GTA_SIGNALS = {
    "npc_behaviour": [
        r"\b(npc|pedestrian|civilian|random (guy|person|dude))\b",
        r"\b(walks? into|ran into|just (stood|walked|drove) (there|away))\b",
    ],
    "physics_glitch": [
        r"\b(glitch|bug|clip(ped)?( through)?|launch(ed)?|fly(ing)?|ragdoll)\b",
        r"\b(physics|bounced?|catapult|yeet(ed)?)\b",
    ],
    "mission_fail": [
        r"\b(mission failed|wasted|busted|died|killed|blew up)\b",
        r"\b(fail(ed)?|mess(ed)? up|wrong (turn|way|car))\b",
    ],
    "vehicle_chaos": [
        r"\b(crash(ed)?|explod(e|ed)|flip(ped)?|roll(ed)?( over)?)\b",
        r"\b(helicopter|tank|plane|jet|motorcycle|bike)\b",
    ],
    "wanted_level": [
        r"\b(cop|police|wanted|star|chase|siren|swat|military)\b",
        r"\b(five star|5 star|one star|run(ning)? from)\b",
    ],
    "gta_vs_reality": [
        r"\b(real life|irl|in real life|gta logic)\b",
        r"\b(only in gta|gta be like)\b",
    ],
    "streamer_reaction": [
        r"\b(react|reaction|clip it|chat|stream|streamer)\b",
        r"\b(oh no|let'?s go|no no no|this is (crazy|insane))\b",
    ],
}

# ── Comedy structure patterns ───────────────────────────────────────────

SETUP_INDICATORS = [
    r"\b(so|okay so|right so|basically)\b",
    r"\b(imagine|picture this|you know when)\b",
    r"\bwhen (you|your|someone|I)\b",
]

PUNCHLINE_INDICATORS = [
    r"\b(and then|but then|turns out|plot twist)\b",
    r"\b(bro|dude|man|dead|i'?m done|i can'?t)\b",
    r"[!?]{2,}",
    r"\b(lmao|lol|haha|lmfao)\b",
]

REACTION_INDICATORS = [
    r"\b(no way|wait|what|oh my (god|gosh)|holy)\b",
    r"\b(screaming|crying|dead|i'?m (dead|crying|screaming))\b",
]


def _match_signals(text, signal_dict):
    """Score text against a dictionary of signal patterns. Returns {category: count}."""
    text_lower = text.lower()
    hits = {}
    for category, patterns in signal_dict.items():
        count = 0
        for pattern in patterns:
            count += len(re.findall(pattern, text_lower, re.IGNORECASE))
        if count > 0:
            hits[category] = count
    return hits


def _has_comedy_structure(segments):
    """Check whether a sequence of transcript segments has setup/punchline structure."""
    full_text = " ".join(s["text"] for s in segments).lower()
    setup_count = sum(len(re.findall(p, full_text, re.IGNORECASE)) for p in SETUP_INDICATORS)
    punch_count = sum(len(re.findall(p, full_text, re.IGNORECASE)) for p in PUNCHLINE_INDICATORS)
    reaction_count = sum(len(re.findall(p, full_text, re.IGNORECASE)) for p in REACTION_INDICATORS)
    return {
        "has_setup": setup_count > 0,
        "has_punchline": punch_count > 0,
        "has_reaction": reaction_count > 0,
        "setup_signals": setup_count,
        "punchline_signals": punch_count,
        "reaction_signals": reaction_count,
    }


def find_candidates(segments, scenes=None, duration_range=(20, 40), context_padding=2.0):
    """Scan transcript segments for candidate moments.

    Returns a list of raw candidate dicts with timestamps, transcript,
    matched signals, comedy structure and content category.
    """
    if not segments:
        return []

    min_dur, max_dur = duration_range
    candidates = []
    total_duration = segments[-1]["end"] if segments else 0

    # Sliding window over segments
    for i in range(len(segments)):
        window_segments = [segments[i]]
        window_text = segments[i]["text"]
        start_time = segments[i]["start"]

        for j in range(i + 1, len(segments)):
            window_end = segments[j]["end"]
            window_dur = window_end - start_time

            if window_dur > max_dur + context_padding:
                break

            window_segments.append(segments[j])
            window_text += " " + segments[j]["text"]

            if window_dur < min_dur - context_padding:
                continue

            # Check signals
            relatable_hits = _match_signals(window_text, RELATABLE_SIGNALS)
            gta_hits = _match_signals(window_text, GTA_SIGNALS)
            comedy = _has_comedy_structure(window_segments)

            total_signals = sum(relatable_hits.values()) + sum(gta_hits.values())
            comedy_signals = comedy["setup_signals"] + comedy["punchline_signals"] + comedy["reaction_signals"]

            if total_signals < 2:
                continue
            if total_signals < 3 and comedy_signals < 3:
                continue

            # Classify
            relatable_score = sum(relatable_hits.values())
            gta_score = sum(gta_hits.values())

            if gta_score > relatable_score:
                category = "gta_entertainment"
            else:
                category = "relatable_humour"

            # Pad timestamps for context
            padded_start = max(0, start_time - context_padding)
            padded_end = min(total_duration, window_end + context_padding)

            candidates.append({
                "start": round(padded_start, 3),
                "end": round(padded_end, 3),
                "duration": round(padded_end - padded_start, 3),
                "category": category,
                "transcript": window_text.strip(),
                "segments": window_segments,
                "signals": {
                    "relatable": relatable_hits,
                    "gta": gta_hits,
                    "comedy_structure": comedy,
                },
                "signal_count": total_signals + comedy_signals,
            })

    # Deduplicate overlapping candidates — keep highest signal count
    candidates.sort(key=lambda c: c["signal_count"], reverse=True)
    kept = []
    used_ranges = []
    for c in candidates:
        overlap = False
        for start, end in used_ranges:
            overlap_start = max(c["start"], start)
            overlap_end = min(c["end"], end)
            if overlap_end - overlap_start > min(c["duration"], end - start) * 0.5:
                overlap = True
                break
        if not overlap:
            kept.append(c)
            used_ranges.append((c["start"], c["end"]))

    return kept


def detect_from_files(transcript_meta_path, scenes_path=None, duration_range=(20, 40)):
    """Load Stage 1 outputs and run candidate detection."""
    meta = json.loads(Path(transcript_meta_path).read_text())
    segments = meta.get("segments", [])

    scenes = None
    if scenes_path and Path(scenes_path).exists():
        scenes_data = json.loads(Path(scenes_path).read_text())
        scenes = scenes_data.get("scenes", [])

    return find_candidates(segments, scenes=scenes, duration_range=duration_range)
