---
name: circuit-breaker
description: Use this to kill runaway agent loops that burn spend or spin on the same failing tool call with no progress.
---

## When to use this

Use this skill when an agent is running in a loop (iterating on a task, retrying tool calls, or repeatedly editing/searching) and you want a hard, automatic backstop against:

- running too many iterations,
- spending too much (in caller-supplied USD estimates),
- repeating the same failing tool call over and over, or
- making no progress by calling the exact same tool with the exact same arguments repeatedly.

It is a guardrail, not a planner: it does not decide what the agent should do, it only stops the loop when one of those limits is breached.

## What it does

`guard.py` maintains a small JSON state file across iterations. Each `record` call logs one iteration (the tool name, its args, pass/fail, and a per-iteration cost estimate) and updates:

- `iteration_count` — total iterations recorded,
- `cumulative_cost_usd` — sum of caller-supplied per-iteration costs,
- `consecutive_failures` — number of `fail` statuses in a row (reset to 0 on a `pass`),
- `recent_hashes` — a rolling list of the last 20 SHA256 hashes of `(tool_name + args)`.

Each `check` call evaluates the state against the limits in `breaker.config.json`:

| limit | default | breach condition |
| --- | --- | --- |
| `max_iterations` | 30 | `iteration_count >= max_iterations` |
| `max_cost_usd` | 5.00 | `cumulative_cost_usd >= max_cost_usd` |
| `max_consecutive_failures` | 3 | `consecutive_failures >= max_consecutive_failures` |
| no-progress | repeat 3 in last 10 | the same `(tool+args)` hash appears `>= no_progress_repeat` times in the last `no_progress_window` entries |

On a breach, `check` prints a clear `STOP: <reason>` line, writes a STOP file (default `breaker.STOP`), and exits `2` so a pre-iteration/pre-tool hook can abort the loop. On no breach it prints an `ok:` status line and exits `0`.

`reset` clears the state file back to the fresh starting point and removes any stale STOP file.

## How to apply it

Run this exact sequence each iteration / run:

1. **Before the iteration starts**, run `check`. If it exits `2`, stop the loop (the hook does this for you — see Setup / wiring).
   ```
   python3 guard.py --config breaker.config.json --state breaker.state.json --stop breaker.STOP check
   ```
2. **Do the agent's tool call** for this iteration.
3. **After the tool call**, run `record` with the tool name, args, pass/fail, and a cost estimate:
   ```
   python3 guard.py --config breaker.config.json --state breaker.state.json --stop breaker.STOP record \
     --tool <tool_name> --args "<args>" --status pass|fail --cost <usd_estimate>
   ```
4. **At the start of a fresh task**, run `reset`:
   ```
   python3 guard.py --config breaker.config.json --state breaker.state.json --stop breaker.STOP reset
   ```

All paths are overridable with `--config`, `--state`, and `--stop`; defaults are next to `guard.py`, so there are no hardcoded absolute paths.

## Files in this skill

- `guard.py` — the breaker itself (Python 3 stdlib only). Subcommands: `record`, `check`, `reset`. Has `--help`. Reads `breaker.config.json`, writes the state file and the STOP file.
- `breaker.config.json` — the limits (valid JSON): `max_iterations`, `max_cost_usd`, `max_consecutive_failures`, `no_progress_repeat`, `no_progress_window`, `hash_window`.
- `example/breaker.state.json` — a sample/fresh state file showing the documented schema.
- `example/run.sh` — the proof-of-run script that resets, records iterations (including a no-progress repeat and a consecutive-failures breach), shows `check` exiting 2 and a STOP file, and captures all output to `example/output.txt`.
- `example/hook-demo.sh` — a tiny POSIX shell hook that runs `check` (or forwards args like `record`) and exits with guard.py's code, so a pre-iteration hook aborts the loop on exit 2.
- `example/output.txt` — the real captured terminal output from `run.sh`.
- `example/sample-repo/` — a fresh copy of the shared sample repo to run against (copied with `cp -R`; no git operations touch the shared repo).

### State-file schema (`breaker.state.json`)

```json
{
  "iteration_count": 0,
  "cumulative_cost_usd": 0.0,
  "consecutive_failures": 0,
  "recent_hashes": [
    { "hash": "<sha256 of tool_name + args>", "tool": "<tool_name>", "args": "<args string>" }
  ]
}
```

- `iteration_count` — integer, incremented by each `record`.
- `cumulative_cost_usd` — float, sum of `--cost` values passed to `record`.
- `consecutive_failures` — integer, +1 on `--status fail`, reset to 0 on `--status pass`.
- `recent_hashes` — array, last `hash_window` (default 20) entries; each entry is the SHA256 of `tool_name + "\x00" + args` plus the original `tool`/`args` for readable STOP reasons.

## Setup / wiring

Install by dropping the `circuit-breaker/` directory into your agent's skills folder. No external installs; `python3` (stdlib only) is required.

Wire it as a **pre-iteration (or pre-tool) hook** in any agent that lets you run a shell command before each iteration/tool call. The hook runs `check`; if it exits non-zero (specifically `2` on a breach), the agent aborts the loop. After the tool call, run `record` to log the iteration.

Generic shell invocation for the hook (this is what `example/hook-demo.sh` does):

```sh
#!/usr/bin/env sh
SKILL_DIR="/path/to/circuit-breaker"
python3 "$SKILL_DIR/guard.py" \
  --config "$SKILL_DIR/breaker.config.json" \
  --state "$SKILL_DIR/breaker.state.json" \
  --stop "$SKILL_DIR/breaker.STOP" \
  check
# exit code propagates: 0 = continue, 2 = breach (abort loop), 1 = error
```

And after each tool call, log it:

```sh
python3 "$SKILL_DIR/guard.py" \
  --config "$SKILL_DIR/breaker.config.json" \
  --state "$SKILL_DIR/breaker.state.json" \
  --stop "$SKILL_DIR/breaker.STOP" \
  record --tool "$TOOL_NAME" --args "$TOOL_ARGS" --status pass --cost 0.10
```

For agents whose hook config is "run a command before each tool call and abort if it fails", point that command at `example/hook-demo.sh` (or the inline snippet above). The `--state`/`--stop` paths can be pointed anywhere; keep them out of your repo's tracked source if you don't want them committed.

## Worked example

This is the real output captured by running `example/run.sh` (also saved verbatim in `example/output.txt`). It demonstrates: `--help`, `reset`, healthy `record` calls, a **no-progress** breach (same `grep` tool+args 3x → `check` exits 2 and writes `breaker.STOP`), a second `reset`, and a **consecutive-failures** breach (3 failing `exec` calls → `check` exits 2 and writes `breaker.STOP`). Both `exit=2` lines and both `cat breaker.STOP` blocks are the evidence.

```
=== circuit-breaker proof-of-run ===
guard: /Users/avi/Loops4You/loop-guardrails/skills/circuit-breaker/guard.py
config: /Users/avi/Loops4You/loop-guardrails/skills/circuit-breaker/breaker.config.json
state: /Users/avi/Loops4You/loop-guardrails/skills/circuit-breaker/example/breaker.state.json
stop: /Users/avi/Loops4You/loop-guardrails/skills/circuit-breaker/example/breaker.STOP

$ python3 .../guard.py --help
usage: guard.py [-h] [--config CONFIG] [--state STATE] --stop STOP]
                {record,check,reset} ...

Circuit breaker for agent loops. Tracks iterations, cost, consecutive
failures, and repeated (tool+args) calls in a JSON state file. On breach
prints a reason, writes a STOP file, and exits 2 so a hook can abort the loop.

positional arguments:
  {record,check,reset}
    record              log one iteration into state
    check               evaluate limits; exit 2 + STOP on breach
    reset               clear state to a fresh starting point

options:
  -h, --help            show this help message and exit
  --config CONFIG       path to breaker.config.json (default: next to guard.py)
  --state STATE         path to the JSON state file (default: next to guard.py)
  --stop STOP           path to the STOP file written on breach (default: next to guard.py)
(exit=0)

$ .../guard.py ... reset
reset: state cleared at .../example/breaker.state.json
(exit=0)

$ .../guard.py ... record --tool read --args example/sample-repo/calc/core.py --status pass --cost 0.10
record: iter=1 cost=0.1000 consec_fail=0 tool=read hash=72ce5c4d3972
(exit=0)

$ .../guard.py ... record --tool edit --args example/sample-repo/calc/core.py --status pass --cost 0.20
record: iter=2 cost=0.3000 consec_fail=0 tool=edit hash=2cb8c9c37617
(exit=0)

$ .../guard.py ... record --tool grep --args "pattern=TODO path=example/sample-repo" --status pass --cost 0.05
record: iter=3 cost=0.3500 consec_fail=0 tool=grep hash=6dc44ed7e7d4
(exit=0)

$ .../guard.py ... record --tool grep --args "pattern=TODO path=example/sample-repo" --status pass --cost 0.05
record: iter=4 cost=0.4000 consec_fail=0 tool=grep hash=6dc44ed7e7d4
(exit=0)

$ .../guard.py ... record --tool grep --args "pattern=TODO path=example/sample-repo" --status pass --cost 0.05
record: iter=5 cost=0.4500 consec_fail=0 tool=grep hash=6dc44ed7e7d4
(exit=0)

$ .../guard.py ... check
STOP: no_progress breached: tool=grep args='pattern=TODO path=example/sample-repo' repeated 3 times in last 10
stop_file: .../example/breaker.STOP
(exit=2)

$ cat .../example/breaker.STOP
circuit-breaker STOP
reason: no_progress breached: tool=grep args='pattern=TODO path=example/sample-repo' repeated 3 times in last 10

$ .../guard.py ... reset
reset: state cleared at .../example/breaker.state.json
(exit=0)

$ .../guard.py ... record --tool exec --args "pytest example/sample-repo/tests" --status fail --cost 0.15
record: iter=1 cost=0.1500 consec_fail=1 tool=exec hash=2595a71c4782
(exit=0)

$ .../guard.py ... record --tool exec --args "pytest example/sample-repo/tests" --status fail --cost 0.15
record: iter=2 cost=0.3000 consec_fail=2 tool=exec hash=2595a71c4782
(exit=0)

$ .../guard.py ... record --tool exec --args "pytest example/sample-repo/tests" --status fail --cost 0.15
record: iter=3 cost=0.4500 consec_fail=3 tool=exec hash=2595a71c4782
(exit=0)

$ .../guard.py ... check
STOP: max_consecutive_failures breached: 3 >= 3
stop_file: .../example/breaker.STOP
(exit=2)

$ cat .../example/breaker.STOP
circuit-breaker STOP
reason: max_consecutive_failures breached: 3 >= 3

$ cat .../example/breaker.state.json
{
  "consecutive_failures": 3,
  "cumulative_cost_usd": 0.45,
  "iteration_count": 3,
  "recent_hashes": [
    {
      "args": "pytest example/sample-repo/tests",
      "hash": "2595a71c478233e8d2dac141a7045642ff610af45dd41faa7716984c60bddfc4",
      "tool": "exec"
    },
    {
      "args": "pytest example/sample-repo/tests",
      "hash": "2595a71c478233e8d2dac141a7045642ff610af45dd41faa7716984c60bddfc4",
      "tool": "exec"
    },
    {
      "args": "pytest example/sample-repo/tests",
      "hash": "2595a71c478233e8d2dac141a7045642ff610af45dd41faa7716984c60bddfc4",
      "tool": "exec"
    }
  ]
}

=== end proof-of-run ===
```

To reproduce exactly: `cd skills/circuit-breaker && sh example/run.sh` (output is tee'd to `example/output.txt`).

## Honest limitations

- **Markdown alone only REQUESTS this.** The SKILL.md text asks the agent to run `check`/`record`; an agent that ignores instructions can still spin. The **hook** is what makes it hard: wiring `check` as a pre-iteration/pre-tool hook that aborts on exit 2 turns this into an enforced backstop rather than a polite suggestion. Without a hook layer that actually aborts on non-zero exit, this skill is advisory.
- **Cost is a caller-supplied estimate.** `guard.py` has no way to know real spend; it sums whatever `--cost` you pass to `record`. If the agent lies or guesses wrong, `max_cost_usd` is only as accurate as the estimate.
- **No-progress is structural, not semantic.** It catches the exact same `(tool+args)` repeated. It will not catch an agent that makes tiny, meaningless variations to args (e.g. changing whitespace) to dodge the hash, or that spins across *different* tools without progressing. It also won't detect "progress that isn't real" (e.g. editing the same file back and forth).
- **State is a single JSON file.** Concurrent writers can race; the atomic-ish write (`os.replace`) protects against partial writes but not against two loops sharing one state file. Give each loop its own `--state` path.
- **`max_consecutive_failures` resets on any `pass`.** A single success in the middle of a failing streak resets the counter, which is usually desired but can mask flaky retry storms.
- **Python 3 only.** No Python 2, no external packages. The state file is human-readable JSON on purpose so it can be inspected/edited by hand.
