#!/usr/bin/env sh
# example/run.sh - proof-of-run for the circuit-breaker skill.
#
# Demonstrates: reset, several record calls (including a no-progress repeat
# of the same tool+args 3x and a consecutive-failures breach), then `check`
# exiting 2 and writing a STOP file. All output is tee'd to example/output.txt.
#
# This script only touches files inside example/. It does NOT run any git
# operations against the shared sample-repo.
set -u

# Resolve paths relative to this script so it runs from anywhere.
HERE="$(cd "$(dirname "$0")" && pwd)"
SKILL_DIR="$(cd "$HERE/.." && pwd)"

GUARD="$SKILL_DIR/guard.py"
CONFIG="$SKILL_DIR/breaker.config.json"
STATE="$HERE/breaker.state.json"
STOP="$HERE/breaker.STOP"
OUT="$HERE/output.txt"

# Run a command, print a banner with the real exit code, and append output to
# OUT. We avoid `tee` through a pipe because POSIX sh has no PIPESTATUS, so a
# pipe would mask the command's real exit code. Instead we capture to a temp
# file, then append that file to OUT.
TMP="$HERE/.run.tmp"
run() {
  echo "\$ $*" | tee -a "$OUT"
  "$@" >"$TMP" 2>&1
  rc=$?
  cat "$TMP" >>"$OUT"
  cat "$TMP"  # also show on the terminal
  echo "(exit=$rc)" | tee -a "$OUT"
  echo | tee -a "$OUT"
}

echo "=== circuit-breaker proof-of-run ===" | tee "$OUT"
echo "guard: $GUARD" | tee -a "$OUT"
echo "config: $CONFIG" | tee -a "$OUT"
echo "state: $STATE" | tee -a "$OUT"
echo "stop: $STOP" | tee -a "$OUT"
echo | tee -a "$OUT"

# 1. Help works.
run python3 "$GUARD" --help

# 2. Reset to a clean state.
run python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" reset

# 3. Record a few healthy iterations against example/sample-repo.
run python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" record \
  --tool read --args "example/sample-repo/calc/core.py" --status pass --cost 0.10
run python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" record \
  --tool edit --args "example/sample-repo/calc/core.py" --status pass --cost 0.20

# 4. No-progress: same tool+args 3 times in a row. After the 3rd record,
#    a following `check` should trip the no-progress rule.
run python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" record \
  --tool grep --args "pattern=TODO path=example/sample-repo" --status pass --cost 0.05
run python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" record \
  --tool grep --args "pattern=TODO path=example/sample-repo" --status pass --cost 0.05
run python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" record \
  --tool grep --args "pattern=TODO path=example/sample-repo" --status pass --cost 0.05

# 4a. check should now exit 2 with a no-progress STOP file.
run python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" check

# 4b. Show the STOP file contents.
echo "\$ cat $STOP" | tee -a "$OUT"
cat "$STOP" 2>&1 | tee -a "$OUT"
echo | tee -a "$OUT"

# 5. Reset again and demonstrate the consecutive-failures breach.
run python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" reset
run python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" record \
  --tool exec --args "pytest example/sample-repo/tests" --status fail --cost 0.15
run python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" record \
  --tool exec --args "pytest example/sample-repo/tests" --status fail --cost 0.15
run python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" record \
  --tool exec --args "pytest example/sample-repo/tests" --status fail --cost 0.15

# 5a. check should exit 2 with a consecutive-failures STOP file.
run python3 "$GUARD" --config "$CONFIG" --state "$STATE" --stop "$STOP" check

# 5b. Show the STOP file contents.
echo "\$ cat $STOP" | tee -a "$OUT"
cat "$STOP" 2>&1 | tee -a "$OUT"
echo | tee -a "$OUT"

# 6. Final state file for the record.
echo "\$ cat $STATE" | tee -a "$OUT"
cat "$STATE" 2>&1 | tee -a "$OUT"
echo | tee -a "$OUT"

echo "=== end proof-of-run ===" | tee -a "$OUT"
