#!/bin/sh
# example/run.sh — proof-of-run for the loop-ledger skill.
#
# Resets a fresh LOOP-LEDGER.md inside example/sample-repo, appends 3
# near-identical entries, runs `stuck` (expect exit 3) and `tail 3`, and prints
# everything. Run from this directory:
#
#     sh example/run.sh > example/output.txt 2>&1
#
# (We capture to output.txt by redirecting at the call site so the script
# itself stays simple and re-runnable.)

set -u

# Resolve paths relative to this script so it works from any cwd.
HERE=$(cd "$(dirname "$0")" && pwd)
LEDGER_PY="$HERE/../ledger.py"
WORK="$HERE/sample-repo"
LEDGER="$WORK/LOOP-LEDGER.md"

# Use python3 from PATH (stdlib only).
PY="${PYTHON:-python3}"

echo "=== loop-ledger proof-of-run ==="
echo "ledger.py : $LEDGER_PY"
echo "work dir  : $WORK"
echo "ledger    : $LEDGER"
echo "python    : $($PY --version)"
echo

# 1. Reset / create a fresh ledger.
echo "=== step 1: reset fresh LOOP-LEDGER.md ==="
rm -f "$LEDGER"
echo "removed old ledger (if any)."
echo

# 2. Append 3 near-identical entries (same intent + nearly same action).
#    Not byte-identical: tiny word additions keep token-set similarity ~0.82-0.90.
echo "=== step 2: append 3 near-identical entries ==="
"$PY" "$LEDGER_PY" --ledger "$LEDGER" append \
    --intent "fix the multiply test failure" \
    --action-taken "edit core.py multiply function" \
    --result fail \
    --evidence "test_multiply_fails still fails" \
    --next-step "check return statement"

"$PY" "$LEDGER_PY" --ledger "$LEDGER" append \
    --intent "fix the multiply test failure" \
    --action-taken "edit core.py multiply function now" \
    --result fail \
    --evidence "still failing after edit" \
    --next-step "try returning a*b"

"$PY" "$LEDGER_PY" --ledger "$LEDGER" append \
    --intent "fix the multiply test failure" \
    --action-taken "edit core.py multiply function again" \
    --result fail \
    --evidence "no change in test result" \
    --next-step "review imports"
echo

# 3. Run stuck — expect exit 3 and "no progress — stop and ask".
echo "=== step 3: run stuck (expect exit 3) ==="
"$PY" "$LEDGER_PY" --ledger "$LEDGER" stuck
stuck_exit=$?
echo "stuck exit code = $stuck_exit"
echo

# 4. Show tail 3.
echo "=== step 4: tail 3 ==="
"$PY" "$LEDGER_PY" --ledger "$LEDGER" tail 3
echo

# 5. Show the generated ledger file.
echo "=== step 5: generated LOOP-LEDGER.md ==="
cat "$LEDGER"
echo

echo "=== done ==="
echo "stuck exit code = $stuck_exit (3 = stuck, as required)"
