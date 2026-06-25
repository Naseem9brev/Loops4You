#!/bin/sh
# gate.sh - the green-gate: run verify, checkpoint on green, rollback on red.
#
# Runs the verify command (auto-detected by detect_verify.sh, or overridden via
# VERIFY_CMD / .green-gate.conf). On PASS it commits a checkpoint
# "green: iter <n>". On FAIL it reverts THIS iteration's uncommitted changes
# via `git reset --hard HEAD` so the loop never builds on red.
#
# IMPORTANT: only uncommitted work in the current working repo is discarded.
# Committed history is NEVER rewritten or discarded -- we only `git reset
# --hard HEAD` to the last commit, which moves the working tree back to HEAD
# without touching commit history.
#
# Operates on the CURRENT working git repo (cwd). It does not cd elsewhere and
# does not touch any other repository.
#
# POSIX sh only. No external installs. No hardcoded paths.

set -u

# --- config ---------------------------------------------------------------

# Iteration number: env > arg > counter file > default 1.
# Counter file is relative to cwd so the skill is portable.
counter_file="./.green-gate-iter"

print_help() {
    cat <<'EOF'
gate.sh - green-gate: verify, then checkpoint (pass) or rollback (fail).

Usage:
    gate.sh                  # run verify; checkpoint on pass, rollback on fail
    gate.sh <iter>           # use <iter> as the iteration number
    gate.sh --help           # this help

Environment:
    VERIFY_CMD     override the verify command (skips detect_verify.sh)
    GREEN_GATE_ITER  override the iteration number
    GATE_DETECT     path to detect_verify.sh (default: ./detect_verify.sh
                    next to this script if run in place; otherwise auto)

Exit codes:
    0  verify passed; checkpoint committed
    1  verify failed; uncommitted changes rolled back to HEAD
    2  bad usage / not a git repo / help requested

Safety:
    - Only operates on the current working git repo.
    - Never discards committed history. On fail it runs
      `git reset --hard HEAD` which only reverts the working tree/index to
      the last commit; commit history is untouched.
EOF
}

die() {
    rc="$1"; shift
    printf 'gate.sh: %s\n' "$*" >&2
    exit "$rc"
}

# --- arg parsing ----------------------------------------------------------

iter_arg=""
while [ $# -gt 0 ]; do
    case "$1" in
        --help|-h) print_help; exit 0 ;;
        -*) die 2 "unknown option: $1 (try --help)" ;;
        *) iter_arg="$1"; shift ;;
    esac
done

# --- must be inside a git repo -------------------------------------------

if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    die 2 "not inside a git repo (cwd=$(pwd)). green-gate operates on the current working repo."
fi

# Make sure we operate from the repo root so `git add -A` captures everything.
repo_root=$(git rev-parse --show-toplevel)
cd "$repo_root" || die 2 "could not cd to repo root: $repo_root"

# --- resolve iteration number --------------------------------------------

if [ -n "${GREEN_GATE_ITER:-}" ]; then
    iter="$GREEN_GATE_ITER"
elif [ -n "$iter_arg" ]; then
    iter="$iter_arg"
elif [ -f "$counter_file" ]; then
    iter=$(cat "$counter_file" 2>/dev/null || printf '1')
    # validate it's a number-ish; otherwise default to 1
    case "$iter" in
        ''|*[!0-9]*) iter=1 ;;
    esac
else
    iter=1
fi

# --- resolve verify command ----------------------------------------------

# Locate detect_verify.sh: prefer $GATE_DETECT, else sibling of this script.
detect="${GATE_DETECT:-}"
if [ -z "$detect" ]; then
    # Resolve the directory this script lives in (portable POSIX).
    # $0 may be relative; resolve against cwd.
    script_path=$0
    case "$script_path" in
        /*) script_dir=$(dirname "$script_path") ;;
        *)  script_dir=$(dirname "$(pwd)/$script_path") ;;
    esac
    if [ -x "$script_dir/detect_verify.sh" ]; then
        detect="$script_dir/detect_verify.sh"
    else
        detect="detect_verify.sh"  # hope it's on PATH / cwd
    fi
fi

if [ -n "${VERIFY_CMD:-}" ]; then
    verify_cmd="$VERIFY_CMD"
else
    if ! [ -x "$detect" ] && ! command -v "$detect" >/dev/null 2>&1; then
        die 2 "detect_verify.sh not found/executable at: $detect"
    fi
    if ! verify_cmd=$("$detect"); then
        die 2 "detect_verify.sh failed to find a verify command for $(pwd)"
    fi
fi

printf 'gate.sh: iter=%s verify="%s"\n' "$iter" "$verify_cmd"

# --- run verify -----------------------------------------------------------
# We use a subshell so `set -e` in the verify command can't abort us early.
# Capture exit code explicitly.

printf 'gate.sh: running verify...\n'
# shellcheck disable=SC2086  # intentional word-splitting of the command
sh -c "$verify_cmd"
verify_rc=$?

if [ "$verify_rc" -ne 0 ]; then
    # --- FAIL: rollback this iteration's uncommitted changes -------------
    printf 'gate.sh: verify FAILED (rc=%s). Rolling back uncommitted changes to HEAD.\n' "$verify_rc" >&2
    # `git reset --hard HEAD` reverts working tree + index to the last commit.
    # It does NOT discard committed history -- only uncommitted work.
    git reset --hard HEAD >&2 2>&1
    # Also drop any untracked files created this iteration so the tree is clean.
    # `git clean -fd` only removes untracked, ignored-by-default files; we use
    # -fd (no -x) to respect .gitignore (e.g. __pycache__ stays ignored).
    git clean -fd >&2 2>&1 || true
    printf 'gate.sh: rolled back to HEAD. Committed history is untouched.\n' >&2
    exit 1
fi

# --- PASS: checkpoint commit ----------------------------------------------

msg="green: iter $iter"
# Stage everything (including new files) and commit the checkpoint.
git add -A
# Only commit if there is something to commit; otherwise no-op checkpoint.
if ! git diff --cached --quiet; then
    git commit -q -m "$msg"
    printf 'gate.sh: verify PASSED. Checkpoint committed: %s\n' "$msg"
    new_head=$(git rev-parse --short HEAD)
    printf 'gate.sh: new HEAD=%s\n' "$new_head"
else
    # Nothing changed since last commit; still record a checkpoint marker
    # commit so the loop has an explicit green point. Use --allow-empty.
    git commit -q --allow-empty -m "$msg"
    printf 'gate.sh: verify PASSED (no changes). Empty checkpoint committed: %s\n' "$msg"
    new_head=$(git rev-parse --short HEAD)
    printf 'gate.sh: new HEAD=%s\n' "$new_head"
fi

# Bump the counter file for the next iteration.
next_iter=$((iter + 1))
printf '%s\n' "$next_iter" > "$counter_file"

exit 0
