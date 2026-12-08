#!/usr/bin/env python3
"""Scoring engine for candidate moments.

Scores on five dimensions (total 100):
  - Hook strength: 25
  - Entertainment value: 25
  - Surprise and curiosity: 20
  - Relatability: 15
  - Ending and payoff: 15

These are editorial scores based on transcript signals, not predictions
of guaranteed virality.
"""

import json
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

WEIGHTS = {
    "hook_strength": 25,
    "entertainment": 25,
    "surprise_curiosity": 20,
    "relatability": 15,
    "payoff": 15,
}

PRIORITY_THRESHOLDS = {
    "high": 80,
    "possible": 65,
    "low": 0,
}


def score_hook(candidate):
    """Score the opening hook potential (0-25).

    Strong hooks: short punchy opening, question, surprising statement,
    direct address, strong first segment.
    """
    segments = candidate.get("segments", [])
    if not segments:
        return 0, "No transcript segments"

    first_text = segments[0]["text"].strip().lower()
    first_duration = segments[0]["end"] - segments[0]["start"]
    score = 0
    reasons = []

    # Short, punchy first segment (under 3 seconds)
    if first_duration <= 2.0:
        score += 8
        reasons.append("opening under 2s")
    elif first_duration <= 3.0:
        score += 5
        reasons.append("opening under 3s")
    else:
        score += 2
        reasons.append("opening is slow")

    # First segment contains a hook pattern
    hook_patterns = [
        (r"^(wait|hold on|okay so|bro|no way)", 6, "strong opener"),
        (r"\?$", 5, "opens with question"),
        (r"^(when |pov|imagine|picture this)", 6, "setup hook"),
        (r"^(this|that|so|i )", 3, "conversational start"),
    ]
    best_hook = 0
    best_reason = "generic opening"
    for pattern, pts, reason in hook_patterns:
        if re.search(pattern, first_text):
            if pts > best_hook:
                best_hook = pts
                best_reason = reason
    score += best_hook
    reasons.append(best_reason)

    # Comedy structure starts early
    comedy = candidate.get("signals", {}).get("comedy_structure", {})
    if comedy.get("has_setup"):
        score += 5
        reasons.append("clear setup present")
    else:
        score += 1

    # Total signal density (more signals = more hookable)
    signal_count = candidate.get("signal_count", 0)
    if signal_count >= 6:
        score += 6
        reasons.append("high signal density")
    elif signal_count >= 3:
        score += 4
        reasons.append("moderate signals")
    else:
        score += 1

    return min(score, 25), "; ".join(reasons)


def score_entertainment(candidate):
    """Score entertainment value (0-25)."""
    score = 0
    reasons = []

    comedy = candidate.get("signals", {}).get("comedy_structure", {})
    signal_count = candidate.get("signal_count", 0)

    # Comedy structure
    if comedy.get("has_setup") and comedy.get("has_punchline"):
        score += 10
        reasons.append("setup + punchline")
    elif comedy.get("has_punchline"):
        score += 6
        reasons.append("punchline without clear setup")
    elif comedy.get("has_setup"):
        score += 4
        reasons.append("setup only, no clear punchline")

    # Reaction indicators
    if comedy.get("has_reaction"):
        score += 5
        reasons.append("reaction moment")

    # Signal density
    if signal_count >= 8:
        score += 7
        reasons.append("very rich content")
    elif signal_count >= 5:
        score += 5
        reasons.append("good signal density")
    elif signal_count >= 3:
        score += 3
        reasons.append("some signals")

    # Duration fitness (20-35s is ideal for Shorts)
    duration = candidate.get("duration", 0)
    if 20 <= duration <= 35:
        score += 3
        reasons.append("ideal duration")
    elif 15 <= duration <= 40:
        score += 2
        reasons.append("acceptable duration")
    else:
        score += 0
        reasons.append("duration outside range")

    return min(score, 25), "; ".join(reasons)


def score_surprise(candidate):
    """Score surprise and curiosity potential (0-20)."""
    score = 0
    reasons = []

    signals = candidate.get("signals", {})
    comedy = signals.get("comedy_structure", {})

    # Unexpected reactions in transcript
    reaction_hits = signals.get("relatable", {}).get("unexpected_reactions", 0)
    reaction_hits += signals.get("gta", {}).get("streamer_reaction", 0)
    if reaction_hits >= 3:
        score += 8
        reasons.append("strong reaction content")
    elif reaction_hits >= 1:
        score += 5
        reasons.append("some reaction content")

    # Expectations vs reality
    if signals.get("relatable", {}).get("expectations_vs_reality", 0):
        score += 5
        reasons.append("expectation subverted")

    # GTA physics/glitches (inherently surprising)
    if signals.get("gta", {}).get("physics_glitch", 0):
        score += 5
        reasons.append("physics surprise")

    # Punchline density (surprises at the end)
    if comedy.get("punchline_signals", 0) >= 2:
        score += 4
        reasons.append("multiple punchline signals")
    elif comedy.get("has_punchline"):
        score += 2
        reasons.append("has punchline")

    return min(score, 20), "; ".join(reasons) if reasons else "low surprise signals"


def score_relatability(candidate):
    """Score relatability (0-15)."""
    score = 0
    reasons = []

    relatable = candidate.get("signals", {}).get("relatable", {})
    category = candidate.get("category", "")

    if not relatable and category != "relatable_humour":
        return 3, "not primarily relatable content"

    # Count how many relatable categories hit
    hit_categories = len(relatable)
    if hit_categories >= 3:
        score += 8
        reasons.append(f"{hit_categories} relatable categories")
    elif hit_categories >= 2:
        score += 6
        reasons.append(f"{hit_categories} relatable categories")
    elif hit_categories >= 1:
        score += 4
        reasons.append("one relatable category")

    # Key relatable categories get a bonus
    high_value = ["everyday_life", "socially_awkward", "expectations_vs_reality", "pov_comedy"]
    for cat in high_value:
        if cat in relatable:
            score += 2
            reasons.append(f"strong: {cat}")
            break

    # Global accessibility
    text = candidate.get("transcript", "").lower()
    culture_specific = re.findall(r"\b(super bowl|thanksgiving|fourth of july|nfl|nba draft)\b", text)
    if not culture_specific:
        score += 3
        reasons.append("globally accessible")
    else:
        score += 0
        reasons.append("culture-specific references")

    return min(score, 15), "; ".join(reasons) if reasons else "minimal relatability"


def score_payoff(candidate):
    """Score ending and payoff (0-15)."""
    score = 0
    reasons = []

    segments = candidate.get("segments", [])
    comedy = candidate.get("signals", {}).get("comedy_structure", {})

    if not segments:
        return 0, "no segments"

    # Last segment analysis
    last_text = segments[-1]["text"].strip().lower()

    # Strong ending patterns
    ending_patterns = [
        (r"[!?]{2,}", 4, "emphatic ending"),
        (r"\b(dead|done|can'?t|screaming|crying)\b", 4, "reaction ending"),
        (r"\b(bro|dude|man|bruh)\b", 3, "exclamation ending"),
        (r"\?$", 3, "question ending"),
    ]
    best_end = 0
    for pattern, pts, reason in ending_patterns:
        if re.search(pattern, last_text):
            if pts > best_end:
                best_end = pts
                reasons.append(reason)
    score += best_end

    # Punchline at the end
    if comedy.get("has_punchline"):
        score += 5
        reasons.append("delivers punchline")

    # Setup is paid off
    if comedy.get("has_setup") and comedy.get("has_punchline"):
        score += 4
        reasons.append("setup paid off")
    elif comedy.get("has_setup") and not comedy.get("has_punchline"):
        score += 1
        reasons.append("setup without payoff")

    # Comment-worthy ending
    comment_patterns = [r"\b(what would you|have you ever|tell me|comment)\b"]
    for pattern in comment_patterns:
        if re.search(pattern, last_text):
            score += 2
            reasons.append("engagement prompt")
            break

    return min(score, 15), "; ".join(reasons) if reasons else "weak ending"


def score_candidate(candidate):
    """Score a candidate across all five dimensions. Returns scored candidate dict."""
    hook_score, hook_reason = score_hook(candidate)
    ent_score, ent_reason = score_entertainment(candidate)
    surprise_score, surprise_reason = score_surprise(candidate)
    relate_score, relate_reason = score_relatability(candidate)
    payoff_score, payoff_reason = score_payoff(candidate)

    total = hook_score + ent_score + surprise_score + relate_score + payoff_score

    if total >= PRIORITY_THRESHOLDS["high"]:
        priority = "high"
    elif total >= PRIORITY_THRESHOLDS["possible"]:
        priority = "possible"
    else:
        priority = "low"

    return {
        "scores": {
            "hook_strength": {"score": hook_score, "max": 25, "reason": hook_reason},
            "entertainment": {"score": ent_score, "max": 25, "reason": ent_reason},
            "surprise_curiosity": {"score": surprise_score, "max": 20, "reason": surprise_reason},
            "relatability": {"score": relate_score, "max": 15, "reason": relate_reason},
            "payoff": {"score": payoff_score, "max": 15, "reason": payoff_reason},
        },
        "total_score": total,
        "max_score": 100,
        "priority": priority,
    }
