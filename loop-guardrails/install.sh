#!/usr/bin/env sh
# install.sh — one-command installer for the loop-guardrails skill suite.
#
# Usage:
#   ./install.sh /path/to/target-repo [--agent claude|codex|cursor|generic]
#
# - Copies skills/<name>/ into the target repo's agent skills directory.
#   Default portable location: <repo>/.agent/skills/  (used when --agent is
#   omitted or unknown).
# - Per-agent skills paths:
#     claude  -> <repo>/.claude/skills/
#     codex   -> <repo>/.codex/skills/        (Codex CLI; create if absent)
#     cursor  -> <repo>/.cursor/skills/       (Cursor; create if absent)
#     generic -> <repo>/.agent/skills/        (portable, agent-agnostic)
# - Makes every script executable.
# - Verifies python3 and git are present.
# - For --agent claude: appends circuit-breaker + green-gate hook entries to the
#   target's hook config (<repo>/.claude/settings.json), creating it (with a
#   .bak backup) if absent. For other agents: prints the exact manual wiring
#   step.
# - Idempotent: safe to re-run. Never overwrites user files without a .bak.
#
# Exit codes: 0 success, 1 usage/env error, 2 target repo missing.

set -u   # fail on unset vars; we handle command errors explicitly

# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
log()  { printf 'install: %s\n' "$*"; }
warn() { printf 'install: WARN: %s\n' "$*" >&2; }
err()  { printf 'install: ERROR: %s\n' "$*" >&2; }

# Print usage to stderr.
usage() {
  cat >&2 <<'EOF'
Usage: ./install.sh /path/to/target-repo [--agent claude|codex|cursor|generic]

Copies the loop-guardrails skill suite into the target repo's agent skills
directory, makes scripts executable, and wires hooks where supported.

Options:
  --agent <name>   Agent flavor. Determines the skills directory and hook wiring:
                     claude   -> .claude/skills/  + hooks appended to .claude/settings.json
                     codex    -> .codex/skills/   + manual wiring printed
                     cursor   -> .cursor/skills/  + manual wiring printed
                     generic  -> .agent/skills/   + manual wiring printed (default)
  -h, --help       Show this help.

Examples:
  ./install.sh ./my-project --agent claude
  ./install.sh ./my-project                 # generic / portable
EOF
}

# Backup a file to <file>.bak if it exists and no backup yet this run.
# Usage: backup_if_exists <path>
backup_if_exists() {
  _p="$1"
  [ -f "$_p" ] || return 0
  if [ -f "$_p.bak" ]; then
    log "existing backup kept: $_p.bak"
  else
    cp "$_p" "$_p.bak"
    log "backed up: $_p -> $_p.bak"
  fi
}

# ----------------------------------------------------------------------------
# Parse args
# ----------------------------------------------------------------------------
TARGET_REPO=""
AGENT="generic"

while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --agent)
      [ $# -ge 2 ] || { err "--agent requires a value"; usage; exit 1; }
      AGENT="$2"
      shift 2
      ;;
    --agent=*)
      AGENT="${1#--agent=}"
      shift
      ;;
    *)
      if [ -z "$TARGET_REPO" ]; then
        TARGET_REPO="$1"
        shift
      else
        err "unexpected extra argument: $1"
        usage
        exit 1
      fi
      ;;
  esac
done

case "$AGENT" in
  claude|codex|cursor|generic) : ;;  # valid
  *) err "unknown --agent '$AGENT' (expected claude|codex|cursor|generic)"; exit 1 ;;
esac

if [ -z "$TARGET_REPO" ]; then
  err "target repo path is required"
  usage
  exit 1
fi

# Resolve to an absolute path (keep it portable: no readlink -f dependency).
# This works when the path already exists.
if [ -d "$TARGET_REPO" ]; then
  TARGET_REPO=$(cd "$TARGET_REPO" && pwd)
else
  err "target repo does not exist: $TARGET_REPO"
  exit 2
fi

# ----------------------------------------------------------------------------
# Resolve own location (the loop-guardrails repo root)
# ----------------------------------------------------------------------------
# $0 may be relative; resolve via the cwd we were invoked from.
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
SKILLS_SRC="$SCRIPT_DIR/skills"

if [ ! -d "$SKILLS_SRC" ]; then
  err "could not find skills/ next to install.sh (looked in: $SKILLS_SRC)"
  err "make sure you run install.sh from inside the loop-guardrails repo."
  exit 1
fi

# ----------------------------------------------------------------------------
# Verify environment: python3 + git
# ----------------------------------------------------------------------------
log "checking environment..."
if ! command -v python3 >/dev/null 2>&1; then
  err "python3 is required but was not found on PATH."
  exit 1
fi
if ! command -v git >/dev/null 2>&1; then
  err "git is required but was not found on PATH."
  exit 1
fi
log "  python3: $(python3 --version 2>&1)"
log "  git:     $(git --version 2>&1)"

# ----------------------------------------------------------------------------
# Resolve the target skills directory for the chosen agent
# ----------------------------------------------------------------------------
case "$AGENT" in
  claude)  SKILLS_DST="$TARGET_REPO/.claude/skills" ;;
  codex)   SKILLS_DST="$TARGET_REPO/.codex/skills"  ;;
  cursor)  SKILLS_DST="$TARGET_REPO/.cursor/skills" ;;
  generic) SKILLS_DST="$TARGET_REPO/.agent/skills"  ;;
esac

# ----------------------------------------------------------------------------
# Copy each skill into the target (idempotent; merge, never clobber user files)
# ----------------------------------------------------------------------------
log "installing skills into: $SKILLS_DST"
mkdir -p "$SKILLS_DST"

# A list of the 5 skills, derived from the source directory.
SKILL_NAMES=""
for d in "$SKILLS_SRC"/*/; do
  [ -d "$d" ] || continue
  name=$(basename "$d")
  SKILL_NAMES="$SKILL_NAMES $name"
done

INSTALLED=""
SKIPPED=""
# copy_skill <src> <dst> — recursive copy that skips .git directories (a skill
# example may contain an isolated .git from its proof-of-run; we never want to
# copy that into a target repo, and its read-only objects break re-runs).
copy_skill() {
  _src="$1"
  _dst="$2"
  if command -v rsync >/dev/null 2>&1; then
    rsync -a --exclude='.git' "$_src/" "$_dst/"
    return $?
  fi
  # Portable fallback: tar pipe with --exclude=.git. Works on macOS bsdtar and
  # GNU tar. If tar isn't usable, fall back to a find-based copy.
  if (cd "$_src" && tar -cf - --exclude=.git .) | (mkdir -p "$_dst" && tar -xf - -C "$_dst") 2>/dev/null; then
    return 0
  fi
  # Last-resort: recursive find copy, skipping .git.
  (cd "$_src" && find . -path ./.git -prune -o -type f -print) | while IFS= read -r _rel; do
    _rel=${_rel#./}
    _out="$_dst/$_rel"
    mkdir -p "$(dirname "$_out")"
    cp "$_src/$_rel" "$_out"
  done
}

for name in $SKILL_NAMES; do
  src="$SKILLS_SRC/$name"
  dst="$SKILLS_DST/$name"
  if [ -d "$dst" ]; then
    # Idempotent re-run: refresh skill files (skip .git; never clobber user
    # files outside the skill's own contents — we only write files that exist
    # in the source skill).
    log "  refreshing existing skill: $name"
    copy_skill "$src" "$dst" || { warn "copy of $name had errors; continuing"; }
    INSTALLED="$INSTALLED $name"
  else
    mkdir -p "$dst"
    copy_skill "$src" "$dst" || { warn "copy of $name had errors; continuing"; }
    log "  installed skill: $name"
    INSTALLED="$INSTALLED $name"
  fi
done

# ----------------------------------------------------------------------------
# Make every shipped script executable (idempotent)
# ----------------------------------------------------------------------------
log "making scripts executable..."
CHMOD_COUNT=0
for name in $SKILL_NAMES; do
  dst="$SKILLS_DST/$name"
  # chmod top-level scripts (*.py, *.sh) in each skill dir.
  for f in "$dst"/*.py "$dst"/*.sh; do
    [ -f "$f" ] || continue
    chmod +x "$f"
    CHMOD_COUNT=$((CHMOD_COUNT + 1))
  done
done
log "  marked $CHMOD_COUNT script(s) executable"

# ----------------------------------------------------------------------------
# Hook wiring
# ----------------------------------------------------------------------------
# The two guardrails that benefit from being wired as automatic hooks are
# circuit-breaker (pre-iteration) and green-gate (post-iteration). We wire them
# only for --agent claude (which has a documented hook config); for every other
# agent we print the exact manual wiring step.

wire_claude_hooks() {
  settings="$TARGET_REPO/.claude/settings.json"
  cb_dir="$SKILLS_DST/circuit-breaker"
  gg_dir="$SKILLS_DST/green-gate"

  # Build the two hook command strings. We keep them portable sh.
  cb_abs=$(cd "$cb_dir" && pwd)
  gg_abs=$(cd "$gg_dir" && pwd)
  cb_cmd="python3 \"$cb_abs/guard.py\" --config \"$cb_abs/breaker.config.json\" --state \"\$LOOP_RUN_DIR/breaker.state.json\" --stop \"\$LOOP_RUN_DIR/breaker.STOP\" check"
  gg_cmd="\"$gg_abs/gate.sh\""

  # We use python3 (already verified) to safely read/merge JSON, since we cannot
  # rely on jq being installed.
  backup_if_exists "$settings"

  if [ -f "$settings" ]; then
    # Merge hooks into existing settings without clobbering other keys.
    python3 - "$settings" "$cb_cmd" "$gg_cmd" <<'PY'
import json, sys, os
settings_path, cb_cmd, gg_cmd = sys.argv[1], sys.argv[2], sys.argv[3]
with open(settings_path) as f:
    data = json.load(f)
hooks = data.setdefault("hooks", {})
# PreToolUse / PostToolUse are the Claude Code hook event names; we record the
# guardrails under a generic "PreIteration"/"PostIteration" key too so a
# non-Claude reader can still see the intent. Claude Code itself reads the
# "PreToolUse"/"PostToolUse" arrays.
pre = hooks.setdefault("PreToolUse", [])
post = hooks.setdefault("PostToolUse", [])
def has(cmd, arr):
    for e in arr:
        if isinstance(e, dict) and e.get("command") == cmd:
            return True
    return False
if not has(cb_cmd, pre):
    pre.append({"matcher": "*", "command": cb_cmd})
if not has(gg_cmd, post):
    post.append({"matcher": "*", "command": gg_cmd})
with open(settings_path, "w") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
print("install: merged circuit-breaker + green-gate hooks into", settings_path)
PY
  else
    # Create a fresh settings.json with the hooks.
    python3 - "$settings" "$cb_cmd" "$gg_cmd" <<'PY'
import json, sys
settings_path, cb_cmd, gg_cmd = sys.argv[1], sys.argv[2], sys.argv[3]
data = {
    "hooks": {
        "PreToolUse":  [{"matcher": "*", "command": cb_cmd}],
        "PostToolUse": [{"matcher": "*", "command": gg_cmd}],
    }
}
with open(settings_path, "w") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
print("install: created", settings_path, "with circuit-breaker + green-gate hooks")
PY
  fi
  log "claude hooks wired in: $settings"
}

print_manual_wiring() {
  cb_dir="$SKILLS_DST/circuit-breaker"
  gg_dir="$SKILLS_DST/green-gate"
  cb_abs=$(cd "$cb_dir" && pwd)
  gg_abs=$(cd "$gg_dir" && pwd)
  cat <<EOF

install: MANUAL WIRING REQUIRED for --agent $AGENT
--------------------------------------------------
No automatic hook config is supported for '$AGENT'. Add these two hooks
manually to your agent's per-iteration hook config (run a shell command
before/after each iteration or tool call):

  1) PRE-ITERATION (circuit-breaker) — abort the loop on exit 2:
       python3 "$cb_abs/guard.py" \\
         --config "$cb_abs/breaker.config.json" \\
         --state "\$LOOP_RUN_DIR/breaker.state.json" \\
         --stop "\$LOOP_RUN_DIR/breaker.STOP" check
     (exit 0 = continue, exit 2 = breach -> STOP the loop)

  2) POST-ITERATION (green-gate) — checkpoint on green, rollback on red:
       "$gg_abs/gate.sh"
     (exit 0 = checkpoint committed, exit 1 = verify failed -> rolled back)

Set \$LOOP_RUN_DIR to a writable working directory where state files live
(outside your repo's tracked source is fine).

EOF
}

case "$AGENT" in
  claude)  wire_claude_hooks ;;
  *)       print_manual_wiring ;;
esac

# ----------------------------------------------------------------------------
# Summary
# ----------------------------------------------------------------------------
cat <<EOF

install: DONE
=========
Agent:           $AGENT
Target repo:     $TARGET_REPO
Skills dir:      $SKILLS_DST
Skills installed:$INSTALLED
Scripts chmod'd: $CHMOD_COUNT
EOF

case "$AGENT" in
  claude)  echo "Hooks:           circuit-breaker + green-gate wired into $TARGET_REPO/.claude/settings.json" ;;
  *)       echo "Hooks:           manual wiring printed above (see MANUAL WIRING REQUIRED)" ;;
esac

cat <<'EOF'

Next steps:
  1. Author a done.yaml in your repo (see skills/done-criteria/done.yaml).
  2. Point \$LOOP_RUN_DIR at a writable dir for breaker/ledger state.
  3. Run your guarded loop. See README.md for the full quickstart.
EOF

exit 0
