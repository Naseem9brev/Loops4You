# loop-guardrails

A cross-agent suite of five small, agent-agnostic skills that make it safe to
run coding agents (Claude Code, Codex, Cursor, Devin, or any looped shell) **unattended**.
Looping amplifies failure — runaway token spend, false "done", compounding
errors, no-progress spinning, scope drift. These guardrails catch each of those
and, when the loop finishes (or wisely stops), hand back a friendly, non-technical
debrief a human owner can read in 30 seconds. Everything is plain markdown plus
portable POSIX shell / Python 3 stdlib — no vendor-locked syntax, no external
installs, no pip, no network.

## The five skills

| Skill | One-line purpose |
| --- | --- |
| **circuit-breaker** | Kills runaway spend + no-progress spin: a JSON state file tracks iterations, cost, consecutive failures, and repeated tool calls; on breach it writes a STOP file and exits 2 so a hook aborts the loop. |
| **done-criteria** | Kills false completion: `done.yaml` lists machine-checkable criteria; `verify_done.py` runs them and exits 0 only when all pass — a model saying "done" without a green run does not count. |
| **loop-ledger** | Kills cold-start amnesia + no-progress: an append-only `LOOP-LEDGER.md` records each iteration; `stuck` detects 3 near-identical entries and exits 3. |
| **green-gate** | Kills compounding errors: runs the project's verify command each iteration; on pass commits a green checkpoint, on fail rolls back the iteration's uncommitted changes so the loop never builds on red. |
| **night-shift-report** | The flagship debrief: reads the ledger + breaker state and writes a warm, lightly humorous, non-technical report for the human owner ("about one latte ($4.10)") with a clear "Your move:" call to action. |

## How they fit together

```
  done-criteria  ──defines success──►  (what "done" really means)
        │
        ▼
  loop-ledger     ──remembers──►       (what was tried, what worked, what's next)
        │
        ▼
  circuit-breaker ──keeps iterations safe──► (stop on runaway spend / no progress)
  green-gate      ──keeps iterations safe──► (never build on red; checkpoint on green)
        │
        ▼
  night-shift-report ──hands back──►   (a human-readable debrief for the owner)
```

`done-criteria` defines success up front so the loop can't self-grade on vibes.
`loop-ledger` gives every iteration a memory so the agent doesn't repeat itself.
`circuit-breaker` and `green-gate` keep each iteration safe — one watches the
budget and progress, the other watches the code's correctness. When the loop
ends (or trips the breaker), `night-shift-report` turns the ledger and breaker
state into a plain-English summary for the person who kicked it off.

## Quickstart

```sh
# 1. Install the suite into a target repo (default: portable .agent/skills/).
./install.sh /path/to/your-repo
#   or, for Claude Code (wires circuit-breaker + green-gate hooks automatically):
./install.sh /path/to/your-repo --agent claude

# 2. In the target repo, author a done.yaml (copy skills/done-criteria/done.yaml
#    as a starting point) listing your real acceptance criteria.

# 3. Point LOOP_RUN_DIR at a writable dir for breaker/ledger state files:
export LOOP_RUN_DIR=/tmp/loop-run

# 4. Run your guarded loop. Each iteration the agent:
#      - runs `circuit-breaker/guard.py check`        (abort if exit 2)
#      - does its work
#      - runs `green-gate/gate.sh`                    (checkpoint or rollback)
#      - appends to LOOP-LEDGER.md via `loop-ledger/ledger.py append`
#      - runs `loop-ledger/ledger.py stuck`           (stop+ask if exit 3)
#      - runs `done-criteria/verify_done.py`          (stop only on exit 0)

# 5. When the loop ends (or trips the breaker), generate the debrief:
python3 skills/night-shift-report/report.py \
  --ledger $LOOP_RUN_DIR/LOOP-LEDGER.md \
  --state  $LOOP_RUN_DIR/breaker.state.json \
  --template skills/night-shift-report/report.template.md \
  --out $LOOP_RUN_DIR/night-shift-report.md --stdout
```

## Repository layout

```
loop-guardrails/
  README.md
  install.sh                      # one-command installer
  skills/
    circuit-breaker/              # guard.py, breaker.config.json, example/
    done-criteria/                # done.yaml, verify_done.py, example/
    loop-ledger/                  # ledger.py, LOOP-LEDGER.md, example/
    green-gate/                   # gate.sh, detect_verify.sh, example/
    night-shift-report/           # report.py, report.template.md, example/
  sample-repo/                    # throwaway Python project (1 pass + 1 fail test)
                                  # used to prove every skill runs end-to-end
```

Each skill is self-contained: it ships its own `SKILL.md`, the real
scripts/config/schemas that make it work, and an `example/` directory containing
a runnable proof-of-run with captured output. No skill assumes another exists
(though `night-shift-report` will *use* the others' output files if present, and
degrades gracefully if they are missing).

## Requirements

- Python 3 (stdlib only — no pip packages, no venv, no network).
- git (for `green-gate` and the installer's hook wiring).
- A POSIX shell (`sh`).

Tested on macOS and Linux. Every script has `--help`, reads config from a file
(no hardcoded paths), and uses sane non-zero exit codes.

## License

See `LICENSE` in the repository root.
