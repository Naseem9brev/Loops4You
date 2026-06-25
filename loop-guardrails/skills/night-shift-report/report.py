#!/usr/bin/env python3
"""night-shift-report: turn a loop ledger + circuit-breaker state into a
warm, lightly humorous plain-English debrief for a non-technical owner.

Reads:
  - a LOOP-LEDGER.md file (entries with: iteration, timestamp, intent,
    action_taken, result (ok/fail), evidence, next_step)
  - (optional) a breaker state JSON file (iteration_count, cumulative_cost_usd,
    consecutive_failures, status/reason, etc.)

Emits a filled-in report from report.template.md.

Degrades gracefully: missing ledger -> "no ledger found" message;
missing breaker state -> skips money/stuck bits.

POSIX-friendly: pure Python 3 stdlib. No external installs.
Run:  python3 report.py --help
"""

import argparse
import datetime
import json
import os
import re
import sys

# ---------------------------------------------------------------------------
# Config / constants
# ---------------------------------------------------------------------------

DEFAULT_TEMPLATE_NAME = "report.template.md"

# Exit codes
EXIT_OK = 0
EXIT_BAD_ARGS = 2
EXIT_MISSING_TEMPLATE = 3
EXIT_LEDGER_MISSING = 4  # not used as a hard fail; we degrade gracefully

# ---------------------------------------------------------------------------
# Ledger parsing
# ---------------------------------------------------------------------------

# A ledger entry looks like:
#   ## Iteration 3  —  2025-05-14 02:14
#   - intent: fix the multiply bug
#   - action_taken: edited src/math.py, ran pytest
#   - result: ok
#   - evidence: tests passed (4/4)
#   - next_step: move on to the rounding issue
#
# We parse loosely so minor formatting drift still works.

_ENTRY_HEADER = re.compile(
    r"^#+\s*(?:iteration\s*)?(\d+)",  # capture iteration number
    re.IGNORECASE,
)


def parse_ledger(text):
    """Parse ledger markdown text into a list of entry dicts.

    Each entry: {iteration, timestamp, intent, action_taken, result,
                 evidence, next_step}
    Returns [] if no entries found.
    """
    if not text:
        return []

    entries = []
    current = None
    current_header_buf = []

    lines = text.splitlines()
    for line in lines:
        header_match = _ENTRY_HEADER.match(line.strip())
        if header_match:
            # flush previous entry
            if current is not None:
                entries.append(_finalize_entry(current))
            current = {
                "iteration": header_match.group(1),
                "timestamp": _extract_timestamp(line),
                "intent": "",
                "action_taken": "",
                "result": "",
                "evidence": "",
                "next_step": "",
            }
            continue

        if current is None:
            continue

        # key: value style lines
        m = re.match(r"^-\s*([a-z_]+)\s*:\s*(.*)$", line.strip(), re.IGNORECASE)
        if m:
            key = m.group(1).lower()
            val = m.group(2).strip()
            if key in current:
                if current[key]:
                    current[key] += " " + val
                else:
                    current[key] = val

    if current is not None:
        entries.append(_finalize_entry(current))

    return entries


def _extract_timestamp(header_line):
    """Pull a trailing timestamp like '2025-05-14 02:14' out of the header."""
    m = re.search(r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?)", header_line)
    if m:
        return m.group(1)
    return ""


def _finalize_entry(entry):
    entry["result"] = (entry.get("result") or "").strip().lower() or "unknown"
    return entry


# ---------------------------------------------------------------------------
# Breaker state parsing
# ---------------------------------------------------------------------------


def load_state(path):
    """Load breaker state JSON. Returns dict or None if missing/invalid."""
    if not path:
        return None
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return None
        return data
    except (json.JSONDecodeError, OSError):
        return None


# ---------------------------------------------------------------------------
# Human-friendly formatting
# ---------------------------------------------------------------------------


def _money_to_human(cost_usd):
    """Convert a USD amount into a warm human comparison."""
    try:
        cost = float(cost_usd)
    except (TypeError, ValueError):
        return "an unknown amount of money"

    if cost <= 0:
        return "basically nothing ($0.00) — cheaper than the napkins"
    # pick a relatable comparison
    comparisons = [
        (4.5, "about one latte"),
        (7.0, "about a fancy latte"),
        (10.0, "about a sandwich and a coffee"),
        (15.0, "about a takeout dinner"),
        (30.0, "about a nice takeout dinner for two"),
        (60.0, "about a tank of gas"),
        (120.0, "about a cheap pair of sneakers"),
        (500.0, "about a budget laptop"),
    ]
    label = f"${cost:.2f}"
    human = "a surprising amount"
    for threshold, phrase in comparisons:
        if cost <= threshold:
            human = phrase
            break
    else:
        human = "enough that you should probably sit down"
    return f"{human} ({label})"


def _pluralize(n, word):
    n = int(n)
    return f"{n} {word}{'s' if n != 1 else ''}"


def _clean(text):
    """Tidy a free-text field for display."""
    text = (text or "").strip()
    if not text:
        return "(nothing noted)"
    return text


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------


def build_wins_block(entries):
    """What got done: ok entries."""
    wins = [e for e in entries if e.get("result") == "ok"]
    if not wins:
        if not entries:
            return (
                "Nothing — and I mean *nothing*. No ledger was found, so the "
                "loop may not have run at all. Check that it's actually wired up."
            )
        return (
            "Honestly? Not a lot. No clean wins to report this shift. "
            "It tried, but nothing landed in the 'done' column."
        )

    lines = []
    lines.append(f"It knocked out **{_pluralize(len(wins), 'thing')}**:")
    for e in wins:
        intent = _clean(e.get("intent"))
        evidence = _clean(e.get("evidence"))
        lines.append(f"- **{intent}** — {evidence}")
    return "\n".join(lines)


def build_stuck_block(entries, state):
    """What it got stuck on + that it wisely stopped."""
    fails = [e for e in entries if e.get("result") in ("fail", "stuck", "stop")]
    parts = []

    if fails:
        parts.append("It hit a wall on these:")
        for e in fails:
            intent = _clean(e.get("intent"))
            action = _clean(e.get("action_taken"))
            next_step = _clean(e.get("next_step"))
            parts.append(
                f"- **{intent}** — tried: {action}. "
                f"Next thought: {next_step}"
            )
    else:
        parts.append("No outright failures logged this shift.")

    # Stopping framing from breaker state
    stop_reason = None
    if state:
        stop_reason = (
            state.get("stop_reason")
            or state.get("reason")
            or state.get("status_reason")
        )
        status = (state.get("status") or "").lower()
        if not stop_reason and status in ("stop", "stopped", "halted", "tripped"):
            stop_reason = "the circuit breaker tripped"

    if stop_reason:
        parts.append(
            f"\nRather than flailing forever, it **wisely stopped**. "
            f"Official reason: *{stop_reason}*. "
            "Sensible — burning more cycles wasn't going to help."
        )
    elif state and state.get("consecutive_failures"):
        cf = state["consecutive_failures"]
        parts.append(
            f"\nIt racked up {_pluralize(cf, 'consecutive failure')} "
            "and decided to call it a night rather than keep breaking things. "
            "That's the circuit breaker doing its job."
        )

    return "\n".join(parts)


def build_money_block(state):
    """Money in human terms."""
    if not state:
        return (
            "I don't have the cost ledger for this run, so I can't tell you "
            "what it spent. Probably not a yacht."
        )

    cost = state.get("cumulative_cost_usd")
    if cost is None:
        return (
            "No cost figure was recorded, so your wallet is a mystery to me. "
            "Assume it was a reasonable amount of coffee."
        )

    human = _money_to_human(cost)
    iters = state.get("iteration_count", "?")
    return (
        f"Over {_pluralize(iters, 'iteration')}, it spent about **{human}**. "
        "Not bad for a night's work — and a lot cheaper than hiring a junior dev "
        "to stay up till 4am."
    )


def build_caveats_block(entries, state):
    """Caveats / landmines."""
    caveats = []

    # Look for evidence that hints at skipped tests, partial fixes, etc.
    for e in entries:
        ev = (e.get("evidence") or "").lower()
        if "skip" in ev or "partial" in ev or "todo" in ev or "not run" in ev:
            caveats.append(
                f"- Something was left half-done: "
                f"\"{e.get('intent')}\" — {e.get('evidence')}"
            )

    if state and state.get("consecutive_failures"):
        caveats.append(
            "- It ended on a losing streak, so the last attempted fix is "
            "almost certainly *not* applied. Don't trust the working tree."
        )

    if not caveats:
        caveats.append(
            "- No obvious landmines spotted, but I'm a report, not a mind reader. "
            "Glance at the diff before you build on top of it."
        )

    return "\n".join(caveats)


def build_call_to_action(entries, state):
    """The 'Your move' line."""
    fails = [e for e in entries if e.get("result") in ("fail", "stuck", "stop")]
    if fails:
        last_fail = fails[-1]
        intent = _clean(last_fail.get("intent"))
        return (
            f"**Your move:** take a look at the last stuck item "
            f"({intent}). Either point the agent at it again with a hint, "
            "or fix it yourself — it's genuinely stuck, not lazy."
        )

    if entries:
        return (
            "**Your move:** review the work, then either give it the next task "
            "or close the loop. It earned its latte."
        )

    return (
        "**Your move:** figure out whether the loop actually ran. "
        "No ledger means either it never started or it's writing somewhere "
        "unexpected. Check your wiring."
    )


# ---------------------------------------------------------------------------
# Template rendering (tiny mustache-ish: {{key}})
# ---------------------------------------------------------------------------


def render_template(template_text, context):
    """Replace {{key}} placeholders with values from context dict."""
    def repl(match):
        key = match.group(1).strip()
        return str(context.get(key, match.group(0)))

    return re.sub(r"\{\{\s*([a-z_]+)\s*\}\}", repl, template_text, flags=re.IGNORECASE)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def build_date_line(state):
    """A friendly date line."""
    now = datetime.datetime.now().strftime("%A, %B %d at %I:%M %p")
    return f"Filed {now}"


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="report.py",
        description=(
            "Turn a loop ledger + circuit-breaker state into a friendly, "
            "non-technical debrief for the owner."
        ),
    )
    parser.add_argument(
        "--ledger",
        default=None,
        help="Path to LOOP-LEDGER.md. If omitted/missing, report says so.",
    )
    parser.add_argument(
        "--state",
        default=None,
        help="Path to breaker state JSON. If omitted/missing, money/stuck bits degrade.",
    )
    parser.add_argument(
        "--template",
        default=None,
        help="Path to report.template.md. Defaults to one next to this script.",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Path to write the rendered report. If omitted, only stdout.",
    )
    parser.add_argument(
        "--stdout",
        action="store_true",
        help="Also print the report to stdout even when --out is given.",
    )

    args = parser.parse_args(argv)

    # Resolve template path (default: alongside this script)
    template_path = args.template
    if not template_path:
        here = os.path.dirname(os.path.abspath(__file__))
        template_path = os.path.join(here, DEFAULT_TEMPLATE_NAME)

    if not os.path.exists(template_path):
        sys.stderr.write(
            f"report.py: template not found at {template_path}\n"
        )
        return EXIT_MISSING_TEMPLATE

    with open(template_path, "r", encoding="utf-8") as fh:
        template_text = fh.read()

    # Load ledger (graceful)
    ledger_text = ""
    if args.ledger and os.path.exists(args.ledger):
        try:
            with open(args.ledger, "r", encoding="utf-8") as fh:
                ledger_text = fh.read()
        except OSError as exc:
            sys.stderr.write(f"report.py: could not read ledger: {exc}\n")
            ledger_text = ""

    entries = parse_ledger(ledger_text)

    # Load breaker state (graceful)
    state = load_state(args.state)

    # Build sections
    context = {
        "date_line": build_date_line(state),
        "wins_block": build_wins_block(entries),
        "stuck_block": build_stuck_block(entries, state),
        "money_block": build_money_block(state),
        "caveats_block": build_caveats_block(entries, state),
        "call_to_action": build_call_to_action(entries, state),
    }

    rendered = render_template(template_text, context)

    # Output
    if args.out:
        try:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(rendered)
        except OSError as exc:
            sys.stderr.write(f"report.py: could not write output: {exc}\n")
            return EXIT_BAD_ARGS

    if not args.out or args.stdout:
        sys.stdout.write(rendered)
        if not rendered.endswith("\n"):
            sys.stdout.write("\n")

    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
