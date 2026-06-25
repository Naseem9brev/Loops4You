#!/usr/bin/env python3
"""loop-ledger: append-only iteration ledger for agentic loops.

Kills cold-start amnesia (agent forgets what it already tried) and no-progress
loops (agent keeps doing the same thing). The agent reads the ledger at the
START of each iteration (``tail``) and writes an entry at the END (``append``).
``stuck`` compares the last 3 entries' intent+action; if they are near-identical
(token-set similarity >= 0.8) it exits 3 to tell the agent to stop and ask.

Subcommands:
  append   Append a new iteration entry to LOOP-LEDGER.md.
  tail N   Print the last N entries.
  stuck    Compare last 3 entries; exit 3 if no progress, else 0.

POSIX-friendly: pure Python 3 stdlib, no external installs.
"""

import argparse
import datetime
import os
import re
import sys
from typing import List, Dict, Optional

# Default ledger path. Overridable via --ledger or $LOOP_LEDGER_PATH so the
# script never hardcodes a location.
DEFAULT_LEDGER = os.environ.get("LOOP_LEDGER_PATH", "LOOP-LEDGER.md")

# Header written once when a fresh ledger is created.
LEDGER_HEADER = "# LOOP-LEDGER\n\n" \
                "Append-only iteration ledger. See LOOP-LEDGER.md format spec.\n"

# Fields that make up one entry, in canonical order.
FIELDS = ["iteration", "timestamp", "intent", "action_taken",
          "result", "evidence", "next_step"]


# ---------------------------------------------------------------------------
# Ledger file I/O
# ---------------------------------------------------------------------------

def _read_ledger(path: str) -> str:
    """Return the raw ledger text, or empty string if it does not exist."""
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _ensure_ledger(path: str) -> None:
    """Create the ledger with a header if it does not yet exist."""
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(LEDGER_HEADER)


def _parse_entries(text: str) -> List[Dict[str, str]]:
    """Parse the markdown ledger into a list of entry dicts.

    Each entry is a fenced block starting with a header line of the form
    ``## Iteration N`` followed by ``key: value`` lines.
    """
    entries: List[Dict[str, str]] = []
    # Match each entry block: "## Iteration <n>" then key: value lines.
    pattern = re.compile(
        r"^##\s+Iteration\s+(\d+)\s*$"
        r"(.*?)(?=^##\s+Iteration\s+\d+\s*$|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    for m in pattern.finditer(text):
        iteration = m.group(1).strip()
        body = m.group(2)
        entry: Dict[str, str] = {"iteration": iteration}
        for line in body.splitlines():
            line = line.strip()
            if not line:
                continue
            # Lines look like "- key: value"; strip a leading list marker.
            if line.startswith("- "):
                line = line[2:].strip()
            elif line.startswith("* "):
                line = line[2:].strip()
            # "key: value" — split on the first colon.
            if ":" in line:
                key, _, value = line.partition(":")
                entry[key.strip()] = value.strip()
        entries.append(entry)
    return entries


def _next_iteration(entries: List[Dict[str, str]]) -> int:
    """Return the next iteration number (1 if ledger is empty)."""
    if not entries:
        return 1
    nums = []
    for e in entries:
        try:
            nums.append(int(e.get("iteration", "0")))
        except ValueError:
            nums.append(0)
    return max(nums) + 1


def _format_entry(entry: Dict[str, str]) -> str:
    """Render an entry dict as a markdown block."""
    lines = ["", "## Iteration %s" % entry["iteration"]]
    # Print the remaining fields in canonical order, skipping iteration.
    for key in FIELDS:
        if key == "iteration":
            continue
        value = entry.get(key, "")
        lines.append("- %s: %s" % (key, value))
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Normalisation + similarity (token-set Jaccard)
# ---------------------------------------------------------------------------

def _normalize(text: str) -> set:
    """Normalize text to a token set for similarity comparison.

    Lowercase, collapse whitespace, strip punctuation, split on whitespace.
    """
    if not text:
        return set()
    text = text.lower()
    # Strip everything that is not a word char or whitespace.
    text = re.sub(r"[^\w\s]", " ", text)
    # Collapse runs of whitespace.
    text = re.sub(r"\s+", " ", text).strip()
    return set(text.split()) if text else set()


def _similarity(a: set, b: set) -> float:
    """Token-set Jaccard similarity in [0, 1]."""
    if not a and not b:
        return 1.0  # two empty strings are identical
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------

def cmd_append(args: argparse.Namespace) -> int:
    """Append a new entry to the ledger."""
    path = args.ledger
    _ensure_ledger(path)
    entries = _parse_entries(_read_ledger(path))
    iteration = _next_iteration(entries)

    # Fields can come from flags or stdin (flags win). If a required field is
    # missing and stdin is not a tty, read the whole stdin as "intent" fallback.
    intent = args.intent
    action = args.action_taken
    result = args.result
    evidence = args.evidence
    next_step = args.next_step

    # If --intent not given and stdin has data, treat stdin lines as
    # "key: value" pairs for convenience.
    if intent is None and not sys.stdin.isatty():
        for line in sys.stdin.read().splitlines():
            if ":" in line:
                key, _, value = line.partition(":")
                key = key.strip()
                value = value.strip()
                if key == "intent" and intent is None:
                    intent = value
                elif key == "action_taken" and action is None:
                    action = value
                elif key == "result" and result is None:
                    result = value
                elif key == "evidence" and evidence is None:
                    evidence = value
                elif key == "next_step" and next_step is None:
                    next_step = value

    # Validate required fields.
    missing = []
    if not intent:
        missing.append("intent")
    if not action:
        missing.append("action_taken")
    if not result:
        missing.append("result")
    if missing:
        sys.stderr.write(
            "ledger: append: missing required field(s): %s\n"
            "Use --intent/--action-taken/--result (or pipe 'key: value' lines on stdin).\n"
            % ", ".join(missing)
        )
        return 2

    if result not in ("ok", "fail"):
        sys.stderr.write(
            "ledger: append: --result must be 'ok' or 'fail' (got %r)\n" % result
        )
        return 2

    timestamp = args.timestamp or datetime.datetime.now(
        datetime.timezone.utc).isoformat(timespec="seconds")

    entry = {
        "iteration": str(iteration),
        "timestamp": timestamp,
        "intent": intent,
        "action_taken": action,
        "result": result,
        "evidence": evidence or "",
        "next_step": next_step or "",
    }

    block = _format_entry(entry)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(block + "\n")

    # Echo a one-line confirmation to stdout.
    sys.stdout.write(
        "appended iteration %s to %s (result=%s)\n"
        % (iteration, path, result)
    )
    return 0


def cmd_tail(args: argparse.Namespace) -> int:
    """Print the last N entries."""
    entries = _parse_entries(_read_ledger(args.ledger))
    n = args.n
    if n < 0:
        sys.stderr.write("ledger: tail: N must be >= 0\n")
        return 2
    last = entries[-n:] if n > 0 else []
    if not last:
        sys.stdout.write("(no entries)\n")
        return 0
    for entry in last:
        sys.stdout.write(_format_entry(entry))
    return 0


def cmd_stuck(args: argparse.Namespace) -> int:
    """Compare last 3 entries; exit 3 if near-identical (no progress)."""
    entries = _parse_entries(_read_ledger(args.ledger))
    if len(entries) < 3:
        sys.stdout.write(
            "stuck: only %d entry(s); need >= 3 to judge. exit 0\n" % len(entries))
        return 0

    last3 = entries[-3:]
    # Build combined text = intent + " " + action_taken for each.
    texts = []
    for e in last3:
        combined = "%s %s" % (e.get("intent", ""), e.get("action_taken", ""))
        texts.append(combined)
    norms = [_normalize(t) for t in texts]

    # Pairwise similarity; require ALL three pairwise >= threshold to call it
    # stuck (so a single outlier is enough to keep going).
    threshold = args.threshold
    sims = []
    for i in range(3):
        for j in range(i + 1, 3):
            sims.append(_similarity(norms[i], norms[j]))
    min_sim = min(sims) if sims else 0.0

    sys.stdout.write(
        "stuck: pairwise similarities = %s; min = %.3f; threshold = %.2f\n"
        % (", ".join("%.3f" % s for s in sims), min_sim, threshold))

    if min_sim >= threshold:
        sys.stdout.write("no progress — stop and ask\n")
        return 3

    sys.stdout.write("progress detected — continue\n")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ledger.py",
        description="Append-only iteration ledger for agentic loops.",
    )
    parser.add_argument(
        "--ledger", default=DEFAULT_LEDGER,
        help="Path to LOOP-LEDGER.md (default: $LOOP_LEDGER_PATH or ./LOOP-LEDGER.md).")
    sub = parser.add_subparsers(dest="command", required=True)

    # append
    p_append = sub.add_parser("append", help="Append a new iteration entry.")
    p_append.add_argument("--intent", default=None,
                          help="What you set out to do this iteration.")
    p_append.add_argument("--action-taken", dest="action_taken", default=None,
                          help="What you actually did.")
    p_append.add_argument("--result", default=None, choices=None,
                          help="Outcome: 'ok' or 'fail'.")
    p_append.add_argument("--evidence", default=None,
                          help="Concrete proof (command output, file path, etc.).")
    p_append.add_argument("--next-step", dest="next_step", default=None,
                          help="Planned next step.")
    p_append.add_argument("--timestamp", default=None,
                          help="Override timestamp (default: now, UTC ISO-8601).")
    p_append.set_defaults(func=cmd_append)

    # tail
    p_tail = sub.add_parser("tail", help="Print the last N entries.")
    p_tail.add_argument("n", type=int, nargs="?", default=5,
                        help="Number of entries to print (default 5).")
    p_tail.set_defaults(func=cmd_tail)

    # stuck
    p_stuck = sub.add_parser("stuck", help="Detect no-progress loop (exit 3 if stuck).")
    p_stuck.add_argument("--threshold", type=float, default=0.8,
                         help="Token-set similarity threshold (default 0.8).")
    p_stuck.set_defaults(func=cmd_stuck)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
