#!/usr/bin/env python3
"""Human review interface for candidate moments.

Lets the creator view, approve, reject or defer candidates before they
enter the production pipeline. No candidate should reach rendering
without explicit human approval.
"""

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CANDIDATES_DIR = PROJECT_ROOT / "candidates"


def _load_candidates(path):
    """Load candidates from a JSON file."""
    data = json.loads(Path(path).read_text())
    if isinstance(data, dict) and "candidates" in data:
        return data["candidates"], data
    if isinstance(data, list):
        return data, {"candidates": data}
    return [], data


def _save_candidates(candidates, wrapper, path):
    """Save candidates back to their JSON file."""
    wrapper["candidates"] = candidates
    wrapper["candidate_count"] = len(candidates)
    Path(path).write_text(json.dumps(wrapper, indent=2))


def _format_score_bar(score, max_score):
    """Render a compact score bar."""
    filled = round(score / max_score * 10)
    return "█" * filled + "░" * (10 - filled)


def show_candidate(candidate, index=None, total=None):
    """Print a detailed candidate card."""
    header = f"\n{'=' * 60}"
    if index is not None and total is not None:
        header += f"\n  Candidate {index + 1} of {total}"
    header += f"\n  ID: {candidate.get('candidate_id', 'unknown')}"
    header += f"\n  Status: {candidate.get('review_status', 'pending').upper()}"
    print(header)
    print(f"{'=' * 60}")

    print(f"\n  Category:  {candidate.get('category', 'unknown')}")
    print(f"  Source:    {candidate.get('source_filename', 'unknown')}")
    print(f"  Time:      {candidate.get('start', 0):.1f}s — {candidate.get('end', 0):.1f}s")
    print(f"  Duration:  {candidate.get('duration', 0):.1f}s")

    # Rights
    rights = candidate.get("rights", {})
    verified = "YES" if rights.get("verified") else "NO"
    print(f"\n  Rights:    {rights.get('description', 'unknown')} (verified: {verified})")
    if rights.get("notes"):
        print(f"  Notes:     {rights['notes']}")

    # Scores
    print(f"\n  Total Score: {candidate.get('total_score', 0)}/100 — Priority: {candidate.get('priority', 'unknown').upper()}")
    scores = candidate.get("scores", {})
    for name, detail in scores.items():
        label = name.replace("_", " ").title()
        bar = _format_score_bar(detail["score"], detail["max"])
        print(f"    {label:22s} {bar} {detail['score']:2d}/{detail['max']}")
        if detail.get("reason"):
            print(f"    {'':22s} {detail['reason']}")

    # Suggested content
    print(f"\n  Hook:      {candidate.get('suggested_hook', '—')}")
    print(f"  Ending:    {candidate.get('suggested_ending', '—')}")
    print(f"  Storyline: {candidate.get('suggested_caption_storyline', '—')}")

    # Selection reason
    if candidate.get("reason"):
        print(f"\n  Why selected: {candidate['reason']}")

    # Transcript excerpt (truncated)
    transcript = candidate.get("transcript_excerpt", "")
    if transcript:
        lines = transcript.split()
        if len(lines) > 40:
            excerpt = " ".join(lines[:20]) + " [...] " + " ".join(lines[-15:])
        else:
            excerpt = transcript
        print(f"\n  Transcript:\n  {excerpt}")


def review_interactive(path):
    """Interactive review loop."""
    candidates, wrapper = _load_candidates(path)
    if not candidates:
        print("No candidates to review.")
        return

    pending = [i for i, c in enumerate(candidates) if c.get("review_status", "pending") == "pending"]
    if not pending:
        print("All candidates have been reviewed.")
        _show_summary(candidates)
        return

    print(f"\n  {len(pending)} candidates pending review out of {len(candidates)} total")
    print("  Commands: [a]pprove  [r]eject  [l]ater  [s]kip  [q]uit  [v]iew all\n")

    idx = 0
    while idx < len(pending):
        ci = pending[idx]
        show_candidate(candidates[ci], index=ci, total=len(candidates))

        while True:
            try:
                action = input("\n  Action [a/r/l/s/q]: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                action = "q"

            if action in ("a", "approve"):
                candidates[ci]["review_status"] = "approved"
                print("  >> APPROVED")
                _save_candidates(candidates, wrapper, path)
                break
            elif action in ("r", "reject"):
                candidates[ci]["review_status"] = "rejected"
                try:
                    reason = input("  Rejection reason (optional): ").strip()
                except (EOFError, KeyboardInterrupt):
                    reason = ""
                if reason:
                    candidates[ci]["rejection_reason"] = reason
                print("  >> REJECTED")
                _save_candidates(candidates, wrapper, path)
                break
            elif action in ("l", "later"):
                candidates[ci]["review_status"] = "deferred"
                print("  >> DEFERRED")
                _save_candidates(candidates, wrapper, path)
                break
            elif action in ("s", "skip"):
                break
            elif action in ("q", "quit"):
                _save_candidates(candidates, wrapper, path)
                _show_summary(candidates)
                return
            elif action in ("v", "view"):
                _show_summary(candidates)
            else:
                print("  Unknown command. Use: a(pprove), r(eject), l(ater), s(kip), q(uit), v(iew)")

        idx += 1

    _save_candidates(candidates, wrapper, path)
    _show_summary(candidates)


def _show_summary(candidates):
    """Print a review summary."""
    statuses = {}
    for c in candidates:
        s = c.get("review_status", "pending")
        statuses[s] = statuses.get(s, 0) + 1

    print(f"\n{'=' * 60}")
    print("  Review Summary")
    print(f"{'=' * 60}")
    for status, count in sorted(statuses.items()):
        print(f"    {status.upper():12s} {count}")
    print(f"    {'TOTAL':12s} {len(candidates)}")


def list_candidates(path, status_filter=None):
    """List candidates with optional status filter."""
    candidates, _ = _load_candidates(path)
    if status_filter:
        candidates = [c for c in candidates if c.get("review_status") == status_filter]

    if not candidates:
        print(f"No candidates{' with status ' + status_filter if status_filter else ''}.")
        return

    print(f"\n{'ID':14s} {'Cat':20s} {'Score':>5s} {'Priority':>8s} {'Status':>10s} {'Time':>12s}")
    print("-" * 75)
    for c in candidates:
        cid = c.get("candidate_id", "?")[:12]
        cat = c.get("category", "?")[:20]
        score = c.get("total_score", 0)
        pri = c.get("priority", "?")
        status = c.get("review_status", "pending")
        time_range = f"{c.get('start', 0):.1f}-{c.get('end', 0):.1f}s"
        print(f"{cid:14s} {cat:20s} {score:5d} {pri:>8s} {status:>10s} {time_range:>12s}")


def get_approved(path):
    """Return only approved candidates from a file."""
    candidates, _ = _load_candidates(path)
    return [c for c in candidates if c.get("review_status") == "approved"]


def main():
    parser = argparse.ArgumentParser(description="Review candidate moments")
    parser.add_argument("candidates_file", help="Path to candidates JSON")
    parser.add_argument("--list", action="store_true", help="List candidates without reviewing")
    parser.add_argument("--status", choices=["pending", "approved", "rejected", "deferred"],
                        help="Filter by review status")
    parser.add_argument("--approved-only", action="store_true",
                        help="Show only approved candidates")
    args = parser.parse_args()

    if args.approved_only:
        approved = get_approved(args.candidates_file)
        if approved:
            for c in approved:
                show_candidate(c)
        else:
            print("No approved candidates.")
    elif args.list:
        list_candidates(args.candidates_file, status_filter=args.status)
    else:
        review_interactive(args.candidates_file)


if __name__ == "__main__":
    main()
