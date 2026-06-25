#!/bin/sh
# detect_verify.sh - auto-detect the "verify" command for the current repo.
#
# Looks at files in the repo root and prints a single shell command string that
# should be run to verify the project. Exits 0 on success and prints the
# command on stdout. Exits non-zero with a helpful message on stderr when no
# project type is recognized.
#
# Precedence (highest first):
#   1. $VERIFY_CMD env var
#   2. ./.green-gate.conf file (key=value, e.g. VERIFY_CMD=...)
#   3. auto-detection from repo-root files
#
# POSIX sh only. No external installs. No hardcoded paths.

set -eu

# --- helpers --------------------------------------------------------------

print_help() {
    cat <<'EOF'
detect_verify.sh - detect the verify command for the current repo.

Usage:
    detect_verify.sh              # print command, exit 0
    detect_verify.sh --help       # this help

Precedence for choosing the command:
    1. VERIFY_CMD environment variable
    2. ./.green-gate.conf file (key=value lines: VERIFY_CMD=...)
    3. auto-detection from repo-root files:
         package.json       -> npm test (or npm run build if no test script)
         pyproject.toml     -> pytest if installed, else
                               python3 -m unittest discover -s tests
         requirements.txt   -> same as pyproject.toml
         Cargo.toml         -> cargo test
         go.mod             -> go test ./...

Exit codes:
    0  command detected and printed on stdout
    1  no project type recognized
    2  bad usage / help requested
EOF
}

die() {
    # die <exit_code> <message>
    rc="$1"; shift
    printf 'detect_verify.sh: %s\n' "$*" >&2
    exit "$rc"
}

# config file is relative to CWD, not to this script, so the skill is portable
conf_file="./.green-gate.conf"

read_conf_value() {
    # read_conf_value <key> -> prints value or nothing
    key="$1"
    [ -f "$conf_file" ] || return 0
    # POSIX: strip comments, skip blanks, match key=, print rhs
    while IFS= read -r line || [ -n "$line" ]; do
        # strip leading/trailing whitespace
        line=$(printf '%s' "$line" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
        case "$line" in
            ''|\#*) continue ;;
        esac
        case "$line" in
            "$key"=*)
                val=${line#*=}
                printf '%s\n' "$val"
                return 0
                ;;
        esac
    done < "$conf_file"
    return 0
}

has_cmd() {
    # has_cmd <name> -> 0 if command exists, 1 otherwise
    command -v "$1" >/dev/null 2>&1
}

# --- arg parsing ----------------------------------------------------------

while [ $# -gt 0 ]; do
    case "$1" in
        --help|-h) print_help; exit 0 ;;
        *) die 2 "unknown argument: $1 (try --help)" ;;
    esac
done

# --- 1. env var override --------------------------------------------------

if [ -n "${VERIFY_CMD:-}" ]; then
    printf '%s\n' "$VERIFY_CMD"
    exit 0
fi

# --- 2. config file override ----------------------------------------------

conf_val=$(read_conf_value VERIFY_CMD || true)
if [ -n "$conf_val" ]; then
    printf '%s\n' "$conf_val"
    exit 0
fi

# --- 3. auto-detection ----------------------------------------------------

# package.json -> npm test (or npm run build if no test script)
if [ -f "./package.json" ]; then
    # Prefer `npm test` when a "test" script is defined; otherwise build.
    if has_cmd npm; then
        # grep for a "test" script key. POSIX grep, no jq dependency.
        if grep -Eq '"test"[[:space:]]*:' ./package.json; then
            printf 'npm test\n'
        else
            printf 'npm run build\n'
        fi
        exit 0
    fi
    die 1 "found package.json but 'npm' is not on PATH; install Node.js or set VERIFY_CMD"
fi

# pyproject.toml or requirements.txt -> pytest if installed, else unittest
if [ -f "./pyproject.toml" ] || [ -f "./requirements.txt" ]; then
    if has_cmd pytest; then
        printf 'pytest\n'
        exit 0
    fi
    # Fall back to stdlib unittest so it works on a clean machine.
    # `discover -s tests` discovers tests under the tests/ dir.
    printf 'python3 -m unittest discover -s tests\n'
    exit 0
fi

# Cargo.toml -> cargo test
if [ -f "./Cargo.toml" ]; then
    if has_cmd cargo; then
        printf 'cargo test\n'
        exit 0
    fi
    die 1 "found Cargo.toml but 'cargo' is not on PATH; install Rust or set VERIFY_CMD"
fi

# go.mod -> go test ./...
if [ -f "./go.mod" ]; then
    if has_cmd go; then
        printf 'go test ./...\n'
        exit 0
    fi
    die 1 "found go.mod but 'go' is not on PATH; install Go or set VERIFY_CMD"
fi

# --- nothing recognized ---------------------------------------------------

die 1 "no recognized project files in $(pwd). Set VERIFY_CMD or create .green-gate.conf with VERIFY_CMD=..."
