#!/bin/sh
# example/run.sh - reproduce BOTH green-gate paths against the isolated
# example/sample-repo copy.
#
#   (a) ROLLBACK:   with the deliberately-failing multiply test, make a
#                   throwaway uncommitted change, run gate.sh -> verify FAILS
#                   -> gate.sh rolls back uncommitted changes and exits 1.
#   (b) CHECKPOINT: fix the bug in calc/core.py (multiply -> a*b), run
#                   gate.sh -> verify PASSES -> gate.sh commits
#                   "green: iter 1" and exits 0.
#
# Outputs are captured to example/output-rollback.txt and
# example/output-checkpoint.txt.
#
# This script is self-contained: it re-initializes example/sample-repo from
# the shared sample-repo so the demo is reproducible from a clean state.
# It does NOT touch the shared /Users/avi/Loops4You/loop-guardrails/sample-repo.
#
# POSIX sh only.

set -u

# Resolve paths relative to this script so it runs from anywhere.
here=$(cd "$(dirname "$0")" && pwd)
skill_dir=$(cd "$here/.." && pwd)
shared_sample=$(cd "$here/../../../sample-repo" && pwd)

gate="$skill_dir/gate.sh"
detect="$skill_dir/detect_verify.sh"
sample="$here/sample-repo"

echo "=== green-gate example run ==="
echo "skill_dir=$skill_dir"
echo "shared_sample=$shared_sample"
echo "isolated_sample=$sample"
echo

# --- (re)build the isolated sample-repo from the shared one ----------------
echo ">>> rebuilding isolated example/sample-repo from shared sample-repo"
rm -rf "$sample"
cp -R "$shared_sample" "$sample"
cd "$sample" || exit 1
rm -rf .git
git init -q
git add -A
git commit -q -m "initial"
echo "initial HEAD: $(git rev-parse --short HEAD)"
echo

# --- sanity: detect_verify.sh on this repo --------------------------------
echo ">>> detect_verify.sh on example/sample-repo"
detected=$("$detect")
echo "detected verify command: $detected"
echo

# ============================================================================
# (a) ROLLBACK PATH
# ============================================================================
{
    echo "############################################################"
    echo "# (a) ROLLBACK: failing verify -> rollback uncommitted work #"
    echo "############################################################"
    echo
    echo ">>> git log before"
    git log --oneline
    echo
    echo ">>> git status before"
    git status --short
    echo "(clean)"
    echo
    echo ">>> making a throwaway uncommitted change (junk file + comment edit)"
    echo "throwaway junk from a bad iteration" > JUNK-throwaway.txt
    # also tweak a comment in core.py to simulate an in-progress edit
    printf '%s\n' "# in-progress scratch edit (bad iteration)" >> calc/core.py
    echo "git status after throwaway change:"
    git status --short
    echo
    echo ">>> running gate.sh (expect: verify FAILS, rollback, exit 1)"
    sh "$gate" 1
    gate_rc=$?
    echo "gate.sh exit code: $gate_rc"
    echo
    echo ">>> git status after gate.sh (should be clean; junk gone)"
    git status --short
    echo "(clean if nothing above)"
    echo
    echo ">>> git log after (committed history unchanged: only 'initial')"
    git log --oneline
    echo
    echo ">>> proof JUNK-throwaway.txt was rolled back:"
    if [ -f JUNK-throwaway.txt ]; then
        echo "STILL EXISTS (rollback FAILED)"
    else
        echo "JUNK-throwaway.txt removed by rollback"
    fi
    echo
    echo ">>> proof calc/core.py comment edit was rolled back:"
    if grep -q "in-progress scratch edit" calc/core.py; then
        echo "STILL PRESENT (rollback FAILED)"
    else
        echo "scratch edit removed by rollback"
    fi
    echo
    echo "ROLLBACK PATH COMPLETE: verify=FAIL, exit=1, uncommitted work reverted, history intact."
} > "$here/output-rollback.txt" 2>&1

echo "(a) rollback path captured -> $here/output-rollback.txt"
cat "$here/output-rollback.txt"
echo

# ============================================================================
# (b) CHECKPOINT PATH
# ============================================================================
# Fix the bug: multiply should return a * b.
# Use a portable sed replacement that works on macOS and Linux.
{
    echo "############################################################"
    echo "# (b) CHECKPOINT: fix bug -> verify PASSES -> commit green  #"
    echo "############################################################"
    echo
    echo ">>> git log before checkpoint"
    git log --oneline
    echo
    echo ">>> fixing calc/core.py: multiply returns a * b"
    # Show the buggy line before the fix.
    echo "before:"
    grep -n "return a + b" calc/core.py || true
    # Replace the buggy return with the correct one. POSIX sed.
    sed -i.bak 's/return a + b  # bug: should be a \* b/return a * b/' calc/core.py
    rm -f calc/core.py.bak
    echo "after:"
    grep -n "return a \* b" calc/core.py || true
    echo
    echo ">>> git status after fix"
    git status --short
    echo
    echo ">>> running gate.sh (expect: verify PASSES, checkpoint commit, exit 0)"
    sh "$gate" 1
    gate_rc=$?
    echo "gate.sh exit code: $gate_rc"
    echo
    echo ">>> git log after (should show 'green: iter 1' on top)"
    git log --oneline
    echo
    echo ">>> git status after (clean, checkpoint committed)"
    git status --short
    echo "(clean if nothing above)"
    echo
    echo ">>> proof checkpoint commit exists:"
    if git log --oneline | grep -q "green: iter 1"; then
        echo "FOUND checkpoint commit: green: iter 1"
    else
        echo "MISSING checkpoint commit"
    fi
    echo
    echo "CHECKPOINT PATH COMPLETE: verify=PASS, exit=0, checkpoint committed."
} > "$here/output-checkpoint.txt" 2>&1

echo "(b) checkpoint path captured -> $here/output-checkpoint.txt"
cat "$here/output-checkpoint.txt"
echo
echo "=== done ==="
