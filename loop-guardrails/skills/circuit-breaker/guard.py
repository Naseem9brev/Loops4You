#!/usr/bin/env python3
# circuit-breaker/guard.py
#
# A self-contained circuit breaker for agent loops. Tracks iteration count,
# cumulative cost, consecutive failures, and a rolling window of
# (tool_name + args) SHA256 hashes in a JSON state file. On breach of any
# configured limit it prints a clear reason, writes a STOP file, and exits 2
# so a pre-iteration/pre-tool hook can abort the loop.
#
# Pure Python 3 stdlib only. No external installs. POSIX-friendly.
#
# Subcommands:
#   record  - log one iteration (tool + args + pass/fail + cost) into state
#   check   - evaluate limits against state; exit 2 + STOP file on breach
#   reset   - clear state back to a fresh starting point
#
# Run `guard.py --help` or `guard.py <subcommand> --help` for details.

import argparse
import hashlib
import json
import os
import sys

# Default locations are relative to this script so there are no hardcoded
# absolute paths. Users may override every path on the command line.
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(SCRIPT_DIR, "breaker.config.json")
DEFAULT_STATE = os.path.join(SCRIPT_DIR, "breaker.state.json")
DEFAULT_STOP = os.path.join(SCRIPT_DIR, "breaker.STOP")

# Rolling window size for stored hashes (spec: last 20).
HASH_WINDOW = 20
# Window scanned for the no-progress rule (spec: last 10).
NO_PROGRESS_WINDOW = 10
# Repeat count that triggers no-progress (spec: >=3).
NO_PROGRESS_REPEAT = 3

# Fresh state shape. Documented in SKILL.md as the state-file schema.
def fresh_state():
    return {
        "iteration_count": 0,
        "cumulative_cost_usd": 0.0,
        "consecutive_failures": 0,
        "recent_hashes": [],  # list of {"hash": <sha256>, "tool": <name>, "args": <str>}
    }


def load_json(path, default):
    """Read JSON from path; return default if missing/invalid."""
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (ValueError, OSError):
        # Corrupt state is treated as fresh to avoid a bad file wedging the loop.
        return default


def save_json(path, data):
    """Atomically-ish write JSON with 2-space indent for readability."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)


def load_config(path):
    cfg = load_json(path, {})
    # Fill in defaults for any missing key so the file is optional/partial.
    cfg.setdefault("max_iterations", 30)
    cfg.setdefault("max_cost_usd", 5.00)
    cfg.setdefault("max_consecutive_failures", 3)
    cfg.setdefault("no_progress_repeat", NO_PROGRESS_REPEAT)
    cfg.setdefault("no_progress_window", NO_PROGRESS_WINDOW)
    cfg.setdefault("hash_window", HASH_WINDOW)
    return cfg


def hash_call(tool_name, args_str):
    """SHA256 of (tool_name + args) as the spec requires."""
    payload = (tool_name or "") + "\x00" + (args_str or "")
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def write_stop(stop_path, reason):
    with open(stop_path, "w", encoding="utf-8") as fh:
        fh.write("circuit-breaker STOP\n")
        fh.write("reason: " + reason + "\n")


# --- subcommands ---------------------------------------------------------

def cmd_reset(args, cfg):
    """Clear state back to a fresh starting point."""
    save_json(args.state, fresh_state())
    # Remove any stale STOP file so a new run is clean.
    if os.path.exists(args.stop):
        os.remove(args.stop)
    print("reset: state cleared at " + args.state)
    return 0


def cmd_record(args, cfg):
    """Log one iteration: tool + args + pass/fail + cost estimate."""
    state = load_json(args.state, fresh_state())
    # Be defensive: if the on-disk state is missing keys, repair them.
    for k, v in fresh_state().items():
        state.setdefault(k, v)

    state["iteration_count"] = int(state["iteration_count"]) + 1
    state["cumulative_cost_usd"] = round(
        float(state["cumulative_cost_usd"]) + float(args.cost), 6
    )

    # consecutive_failures: increment on fail, reset on pass.
    if args.status == "fail":
        state["consecutive_failures"] = int(state["consecutive_failures"]) + 1
    else:
        state["consecutive_failures"] = 0

    h = hash_call(args.tool, args.args)
    entry = {"hash": h, "tool": args.tool, "args": args.args}
    state["recent_hashes"].append(entry)
    # Trim to the configured rolling window.
    window = int(cfg.get("hash_window", HASH_WINDOW))
    if len(state["recent_hashes"]) > window:
        state["recent_hashes"] = state["recent_hashes"][-window:]

    save_json(args.state, state)
    print(
        "record: iter=%d cost=%.4f consec_fail=%d tool=%s hash=%s"
        % (
            state["iteration_count"],
            state["cumulative_cost_usd"],
            state["consecutive_failures"],
            args.tool,
            h[:12],
        )
    )
    return 0


def cmd_check(args, cfg):
    """Evaluate limits; on breach print reason, write STOP, exit 2."""
    state = load_json(args.state, fresh_state())
    for k, v in fresh_state().items():
        state.setdefault(k, v)

    iters = int(state["iteration_count"])
    cost = float(state["cumulative_cost_usd"])
    fails = int(state["consecutive_failures"])
    hashes = state["recent_hashes"]

    max_iter = int(cfg["max_iterations"])
    max_cost = float(cfg["max_cost_usd"])
    max_fail = int(cfg["max_consecutive_failures"])
    np_repeat = int(cfg["no_progress_repeat"])
    np_window = int(cfg["no_progress_window"])

    # No-progress: same hash appearing >= np_repeat times in the last np_window.
    recent = hashes[-np_window:] if len(hashes) >= np_repeat else []
    counts = {}
    repeated = None
    for e in recent:
        counts[e["hash"]] = counts.get(e["hash"], 0) + 1
        if counts[e["hash"]] >= np_repeat:
            repeated = e
            break

    reason = None
    if iters >= max_iter:
        reason = "max_iterations breached: %d >= %d" % (iters, max_iter)
    elif cost >= max_cost:
        reason = "max_cost_usd breached: %.4f >= %.4f" % (cost, max_cost)
    elif fails >= max_fail:
        reason = "max_consecutive_failures breached: %d >= %d" % (fails, max_fail)
    elif repeated is not None:
        reason = (
            "no_progress breached: tool=%s args=%r repeated %d times in last %d"
            % (repeated["tool"], repeated["args"], np_repeat, np_window)
        )

    if reason is not None:
        write_stop(args.stop, reason)
        print("STOP: " + reason)
        print("stop_file: " + args.stop)
        return 2

    # Healthy: print a compact status line.
    print(
        "ok: iter=%d/%d cost=%.4f/%.4f consec_fail=%d/%d recent=%d"
        % (iters, max_iter, cost, max_cost, fails, max_fail, len(hashes))
    )
    return 0


# --- arg parsing ---------------------------------------------------------

def build_parser():
    p = argparse.ArgumentParser(
        prog="guard.py",
        description=(
            "Circuit breaker for agent loops. Tracks iterations, cost, "
            "consecutive failures, and repeated (tool+args) calls in a JSON "
            "state file. On breach prints a reason, writes a STOP file, and "
            "exits 2 so a hook can abort the loop."
        ),
    )
    # Shared path options on the top-level parser so every subcommand accepts them.
    p.add_argument(
        "--config",
        default=DEFAULT_CONFIG,
        help="path to breaker.config.json (default: next to guard.py)",
    )
    p.add_argument(
        "--state",
        default=DEFAULT_STATE,
        help="path to the JSON state file (default: next to guard.py)",
    )
    p.add_argument(
        "--stop",
        default=DEFAULT_STOP,
        help="path to the STOP file written on breach (default: next to guard.py)",
    )
    sub = p.add_subparsers(dest="command", required=True)

    pr = sub.add_parser("record", help="log one iteration into state")
    pr.add_argument("--tool", required=True, help="tool name being recorded")
    pr.add_argument("--args", default="", help="args string passed to the tool")
    pr.add_argument(
        "--status",
        choices=["pass", "fail"],
        default="pass",
        help="whether this iteration's tool call succeeded (default pass)",
    )
    pr.add_argument(
        "--cost",
        type=float,
        default=0.0,
        help="per-iteration cost estimate in USD to add to the cumulative total",
    )
    pr.set_defaults(func=cmd_record)

    pc = sub.add_parser("check", help="evaluate limits; exit 2 + STOP on breach")
    pc.set_defaults(func=cmd_check)

    prs = sub.add_parser("reset", help="clear state to a fresh starting point")
    prs.set_defaults(func=cmd_reset)

    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    try:
        return args.func(args, cfg)
    except BrokenPipeError:
        return 0
    except Exception as exc:  # noqa: BLE001 - surface a clear message + non-zero
        print("error: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
