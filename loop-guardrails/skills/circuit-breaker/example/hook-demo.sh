#!/usr/bin/env sh
# example/hook-demo.sh - minimal pre-iteration hook that aborts the loop on
# a circuit-breaker breach (exit 2). Wire this as the command run before each
# tool call / iteration in any agent that supports pre-hooks.
#
# Usage:
#   ./hook-demo.sh            # runs `check`; exits 2 on breach
#   ./hook-demo.sh record ... # forwards extra args to guard.py (e.g. record)
#
# A real agent hook would invoke `check` (no extra args) before each
# iteration; if this script exits non-zero, the agent stops the loop.

set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SKILL_DIR="$(cd "$HERE/.." && pwd)"

GUARD="$SKILL_DIR/guard.py"
CONFIG="$SKILL_DIR/breaker.config.json"
STATE="$HERE/breaker.state.json"
STOP="$HERE/breaker.STOP"

# Default action is `check`; pass through any extra args to allow `record`.
if [ "$#" -gt 0 ]; then
  python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" "$@"
else
  python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" check
fi
