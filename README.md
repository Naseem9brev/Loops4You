<p align="center">
  <img src="loop-guardrails/docs/logo.jpg" alt="Loops4You logo" width="220" />
</p>

<h1 align="center">Loops4You</h1>

<p align="center">
  Guardrails for running coding agents in <code>/loop</code> — unattended, safe, and human-readable.
</p>

---

## What this repo is for

**Loops4You** is a cross-agent suite of small, agent-agnostic skills that make it
safe to run coding agents (Claude Code `/loop`, Codex, Cursor, Devin, or any
looped shell) **unattended** — i.e. when you kick off a loop and walk away.

Looping amplifies failure. A single bad iteration can snowball into:

- **runaway token spend** — the loop keeps calling tools long after it should have stopped,
- **false "done"** — the model declares success that isn't real,
- **compounding errors** — each iteration builds on top of broken work from the last,
- **no-progress spinning** — the agent repeats the exact same failing action forever,
- **owner blindness** — when you come back, you're staring at a wall of logs with no idea what happened.

Loops4You ships **five guardrails** that catch each of those failure modes, plus a
**one-command installer** and a **friendly, non-technical debrief** so a human owner
can read what happened overnight in 30 seconds.

Everything is plain markdown + portable POSIX shell / Python 3 stdlib. **No
vendor-locked syntax, no external installs, no pip, no network.** Each skill is
self-contained and ships its own `SKILL.md`, the real scripts/config that make it
work, and a runnable `example/` with captured proof-of-run output.

> The guardrail suite itself lives in [`loop-guardrails/`](./loop-guardrails). That
> folder has its own [README](./loop-guardrails/README.md) with the full
> fit-together diagram and quickstart. This file is the repo-front overview.

## The five skills

| Skill | What it does | Failure mode it kills |
| --- | --- | --- |
| **[circuit-breaker](./loop-guardrails/skills/circuit-breaker)** | Maintains a JSON state file across iterations tracking iteration count, cumulative cost, consecutive failures, and a rolling list of the last 20 `(tool + args)` hashes. On breach it prints a clear reason, writes a `STOP` file, and exits `2` so a pre-iteration hook aborts the loop. | Runaway spend + no-progress spin |
| **[done-criteria](./loop-guardrails/skills/done-criteria)** | `done.yaml` lists machine-checkable criteria (a shell command that must exit 0, a file that must exist, a grep that must (not) match). `verify_done.py` runs every check, prints a checklist with the real evidence, and exits `0` **only** if all pass. A model saying "done" without a green run does not count. | False completion |
| **[loop-ledger](./loop-guardrails/skills/loop-ledger)** | An append-only `LOOP-LEDGER.md` records each iteration (intent, action, result, evidence, next step). `stuck` compares the last 3 entries by normalized text similarity and exits `3` when they're near-identical — telling the agent to stop and ask for help. | Cold-start amnesia + no-progress |
| **[green-gate](./loop-guardrails/skills/green-gate)** | Auto-detects the project's verify command (`npm test`, `pytest`/`unittest`, `cargo test`, `go test`). On **pass** it commits a `green: iter <n>` checkpoint. On **fail** it rolls back the iteration's uncommitted changes to the last commit so the loop never builds on red. Committed history is never discarded. | Compounding errors |
| **[night-shift-report](./loop-guardrails/skills/night-shift-report)** | The flagship debrief. Reads the ledger + circuit-breaker state and writes a short, warm, lightly humorous plain-English report for a **non-technical** owner — what got done, what it got stuck on (and that it wisely stopped), money in human terms ("about one latte ($4.10)"), landmines, and a clear "Your move:" call to action. Degrades gracefully if inputs are missing. | Owner blindness |

### How they fit together

```
  done-criteria  ──defines success──►   (what "done" really means)
        │
        ▼
  loop-ledger     ──remembers──►        (what was tried, what worked, what's next)
        │
        ▼
  circuit-breaker ──keeps iterations safe──► (stop on runaway spend / no progress)
  green-gate      ──keeps iterations safe──► (never build on red; checkpoint on green)
        │
        ▼
  night-shift-report ──hands back──►    (a human-readable debrief for the owner)
```

`done-criteria` defines success up front so the loop can't self-grade on vibes.
`loop-ledger` gives every iteration a memory so the agent doesn't repeat itself.
`circuit-breaker` and `green-gate` keep each iteration safe — one watches the
budget and progress, the other watches the code's correctness. When the loop
ends (or trips the breaker), `night-shift-report` turns the ledger and breaker
state into a plain-English summary for the person who kicked it off.

## Example

Here's what a guarded loop looks like in practice — the **night-shift-report**
generated from a real example run (full output in
[`loop-guardrails/skills/night-shift-report/example/report-example.md`](./loop-guardrails/skills/night-shift-report/example/report-example.md)):

```markdown
# Night Shift Report

*Filed Thursday, June 25 at 08:54 PM*

Hey boss — your agent pulled the night shift. Here's the debrief.

## What got done

It knocked out **2 things**:
- **fix the multiply bug in src/math.py** — tests passed (4/4), multiply(-2, 3) now returns -6
- **add rounding helper for currency output** — tests passed (6/6), round_cents(2.345) -> 2.35

## What it got stuck on (and why it wisely stopped)

It hit a wall on these:
- **fix the flaky integration test in tests/test_api.py** — tried: added a retry wrapper ...
- **fix the mock server's intermittent 500s** — tried: ... STOP — circuit breaker tripped
  after 3 consecutive failures, handing back to owner

Rather than flailing forever, it **wisely stopped**. Official reason: *circuit
breaker tripped: 3 consecutive failures, cumulative cost ceiling not yet hit but
progress stalled*. Sensible — burning more cycles wasn't going to help.

## The damage (in coffee)

Over 8 iterations, it spent about **about one latte ($4.10)**. Not bad for a
night's work — and a lot cheaper than hiring a junior dev to stay up till 4am.

## Your move

**Your move:** take a look at the last stuck item (fix the mock server's
intermittent 500s). Either point the agent at it again with a hint, or fix it
yourself — it's genuinely stuck, not lazy.
```

And here's the **green-gate** doing its job — rolling back a red iteration so the
loop never builds on broken work (full output in
[`loop-guardrails/skills/green-gate/example/output-rollback.txt`](./loop-guardrails/skills/green-gate/example/output-rollback.txt)):

```
gate.sh: iter=1 verify="python3 -m unittest discover -s tests"
gate.sh: running verify...
.F
FAIL: test_multiply_fails ... AssertionError: 5 != 6
gate.sh: verify FAILED (rc=1). Rolling back uncommitted changes to HEAD.
gate.sh exit code: 1
>>> JUNK-throwaway.txt removed by rollback
>>> scratch edit removed by rollback
ROLLBACK PATH COMPLETE: verify=FAIL, exit=1, uncommitted work reverted, history intact.
```

After the bug is fixed, the same gate commits a green checkpoint:

```
gate.sh: verify PASSED. Checkpoint committed: green: iter 1
gate.sh exit code: 0
>>> FOUND checkpoint commit: green: iter 1
CHECKPOINT PATH COMPLETE: verify=PASS, exit=0, checkpoint committed.
```

## Quickstart

```sh
# 1. Install the suite into a target repo (default: portable .agent/skills/).
./loop-guardrails/install.sh /path/to/your-repo
#   or, for Claude Code (wires circuit-breaker + green-gate hooks automatically):
./loop-guardrails/install.sh /path/to/your-repo --agent claude

# 2. In the target repo, author a done.yaml (copy
#    loop-guardrails/skills/done-criteria/done.yaml as a starting point)
#    listing your real acceptance criteria.

# 3. Point LOOP_RUN_DIR at a writable dir for breaker/ledger state files:
export LOOP_RUN_DIR=/tmp/loop-run

# 4. Run your guarded /loop. Each iteration the agent:
#      - runs circuit-breaker/guard.py check        (abort if exit 2)
#      - does its work
#      - runs green-gate/gate.sh                    (checkpoint or rollback)
#      - appends to LOOP-LEDGER.md via loop-ledger/ledger.py append
#      - runs loop-ledger/ledger.py stuck           (stop+ask if exit 3)
#      - runs done-criteria/verify_done.py          (stop only on exit 0)

# 5. When the loop ends (or trips the breaker), generate the debrief:
python3 skills/night-shift-report/report.py \
  --ledger $LOOP_RUN_DIR/LOOP-LEDGER.md \
  --state  $LOOP_RUN_DIR/breaker.state.json \
  --template skills/night-shift-report/report.template.md \
  --out $LOOP_RUN_DIR/night-shift-report.md --stdout
```

## Repository layout

```
Loops4You/
  README.md                       # this file (repo-front overview)
  LICENSE
  loop-guardrails/                # the guardrail suite
    README.md                     # detailed suite README + quickstart
    install.sh                    # one-command installer
    docs/logo.jpg                 # the logo
    skills/
      circuit-breaker/            # guard.py, breaker.config.json, example/
      done-criteria/              # done.yaml, verify_done.py, example/
      loop-ledger/                # ledger.py, LOOP-LEDGER.md, example/
      green-gate/                 # gate.sh, detect_verify.sh, example/
      night-shift-report/         # report.py, report.template.md, example/
    sample-repo/                  # throwaway Python project (1 pass + 1 fail test)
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

See [`LICENSE`](./LICENSE).
