#!/usr/bin/env python3
"""Content allocation engine — 70% relatable humour / 30% GTA entertainment.

Never forces weak candidates into the allocation to meet a percentage.
Reports shortages so the creator knows what to source next.
"""

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(PROJECT_ROOT / "src"))

_channel_path = PROJECT_ROOT / "config" / "channel.json"
CHANNEL = json.loads(_channel_path.read_text()) if _channel_path.exists() else {}

ALLOCATION = CHANNEL.get("content_allocation", {
    "relatable_humour": 70,
    "gta_entertainment": 30,
})


def allocate_batch(candidates, batch_size=5, min_priority="possible"):
    """Select a batch of candidates respecting the channel's content allocation.

    Args:
        candidates: List of scored candidate dicts.
        batch_size: How many candidates to include.
        min_priority: Minimum priority level to include ("high" or "possible").

    Returns dict with batch, allocation stats, and shortages.
    """
    priority_ok = {"high"} if min_priority == "high" else {"high", "possible"}

    relatable = sorted(
        [c for c in candidates
         if c["category"] == "relatable_humour" and c["priority"] in priority_ok],
        key=lambda c: c["total_score"], reverse=True,
    )
    gta = sorted(
        [c for c in candidates
         if c["category"] == "gta_entertainment" and c["priority"] in priority_ok],
        key=lambda c: c["total_score"], reverse=True,
    )

    rel_raw = ALLOCATION.get("relatable_humour", 70)
    rel_pct = rel_raw if rel_raw <= 1 else rel_raw / 100
    gta_raw = ALLOCATION.get("gta_entertainment", 30)
    gta_pct = gta_raw if gta_raw <= 1 else gta_raw / 100

    target_relatable = round(batch_size * rel_pct)
    target_gta = batch_size - target_relatable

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

    # Fill remaining slots from either category without forcing weak candidates
    remaining = batch_size - len(batch)
    if remaining > 0:
        all_unused = sorted(
            [c for c in candidates if c not in batch and c["priority"] in priority_ok],
            key=lambda c: c["total_score"], reverse=True,
        )
        batch.extend(all_unused[:remaining])

    batch.sort(key=lambda c: c["total_score"], reverse=True)

    actual_rel = sum(1 for c in batch if c["category"] == "relatable_humour")
    actual_gta = sum(1 for c in batch if c["category"] == "gta_entertainment")

    return {
        "batch": batch,
        "allocation": {
            "target": {"relatable_humour": target_relatable, "gta_entertainment": target_gta},
            "actual": {"relatable_humour": actual_rel, "gta_entertainment": actual_gta},
            "total": len(batch),
        },
        "shortages": shortages,
    }


def report(batch_result):
    """Print a human-readable allocation report."""
    alloc = batch_result["allocation"]
    print(f"\n  Batch: {alloc['total']} candidates")
    print(f"    Relatable: {alloc['actual']['relatable_humour']} / {alloc['target']['relatable_humour']} target")
    print(f"    GTA:       {alloc['actual']['gta_entertainment']} / {alloc['target']['gta_entertainment']} target")

    if batch_result["shortages"]:
        print("\n  Shortages:")
        for cat, info in batch_result["shortages"].items():
            print(f"    {cat}: need {info['needed']}, have {info['available']} (deficit {info['deficit']})")
        print("    >> Source more content in these categories")
    else:
        print("  Allocation targets met.")
