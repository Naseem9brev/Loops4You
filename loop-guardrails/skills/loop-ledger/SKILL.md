---
name: loop-ledger
description: Use this at the start and end of every loop iteration to record what you tried and to detect when you are stuck repeating the same failed action.
---

## When to use this

Use this in **any** looped/iterated agent run — i.e. any time the agent will
make more than one pass at a task. Specifically:

- At the **start** of each iteration: run `ledger.py tail 5` to see what has
  already been tried and what the last `next_step` was.
- At the **end** of each iteration: run `ledger.py append ...` to record what
  you intended, what you did, the result, evidence, and the next step.
- Before starting a new iteration: run `ledger.py stuck`. If it exits `3`,
  **stop and ask the user** — you are repeating yourself.

Do not use this for a single-shot task that has no iteration.

## What it does

- Maintains an **append-only** `LOOP-LEDGER.md` with one block per iteration.
- Each entry has: `iteration`, `timestamp`, `intent`, `action_taken`, `result`
  (`ok`/`fail`), `evidence`, `next_step`.
- `append` auto-increments the iteration counter; never edits history.
- `tail N` prints the last N entries so the agent can orient itself.
- `stuck` reads the last 3 entries, builds `intent + " " + action_taken` for
  each, normalizes (lowercase, strip punctuation, collapse whitespace, token
  set), and computes pairwise **token-set Jaccard similarity**. If the minimum
  pairwise similarity is `>= 0.8`, it prints `no progress — stop and ask` and
  exits `3`. Otherwise exits `0`.

A single genuinely different entry among the last three is enough to keep the
loop going — `stuck` only fires when **all three** recent entries are
near-identical.

## How to apply it

Run these exact steps each iteration, from your working directory (the repo
root where you want `LOOP-LEDGER.md` to live):

1. **Start of iteration** — orient yourself:
   ```sh
   python3 ledger.py tail 5
   ```
   Read the last `intent`, `result`, and `next_step`. Do not redo a `fail`
   action the same way.

2. **Do your work** for this iteration.

3. **End of iteration** — record what happened:
   ```sh
   python3 ledger.py append \
       --intent "fix the multiply test failure" \
       --action-taken "edit calc/core.py multiply to return a*b" \
       --result ok \
       --evidence "python3 -m unittest tests.test_calc -> OK" \
       --next-step "done"
   ```
   `--result` must be exactly `ok` or `fail`. `--evidence` must be concrete
   (command output, file path, test name) — not "I think it works".

4. **Before the next iteration** — check for a no-progress loop:
   ```sh
   python3 ledger.py stuck
   ```
   If the exit code is `3`, **stop and ask the user**. Do not start another
   iteration. If exit code is `0`, continue.

You can also pipe `key: value` lines on stdin to `append` instead of using
flags (useful when the agent composes the entry as a heredoc):

```sh
python3 ledger.py append <<EOF
intent: fix the multiply test failure
action_taken: edit calc/core.py multiply to return a*b
result: ok
evidence: unittest -> OK
next_step: done
EOF
```

## Files in this skill

- **`ledger.py`** — the only script. Subcommands: `append`, `tail N`, `stuck`.
  Pure Python 3 stdlib. `--help` on every level. Ledger path via `--ledger` or
  `$LOOP_LEDGER_PATH` (default `./LOOP-LEDGER.md`). No hardcoded paths.
- **`LOOP-LEDGER.md`** — the format spec for the ledger file (the schema this
  skill generates and expects). Ship this alongside `ledger.py` so any agent or
  human can validate the ledger by eye.
- **`SKILL.md`** — this file.
- **`example/run.sh`** — proof-of-run script: resets a fresh ledger, appends 3
  near-identical entries, runs `stuck` (exit 3), runs `tail 3`, prints the
  generated ledger.
- **`example/output.txt`** — real captured output of `example/run.sh`.
- **`example/sample-repo/`** — a fresh copy of the shared sample repo, used as
  the working directory for the example (the shared repo is never modified).

## Setup / wiring

This skill is a single Python 3 script with no external dependencies. To
install:

1. Copy `ledger.py` and `LOOP-LEDGER.md` (the spec) into your repo, or keep
   them on `PATH`.
2. Make `ledger.py` executable: `chmod +x ledger.py`.
3. Make sure `python3` is available (stdlib only — no pip installs).

Wire it as a per-iteration hook in any agent by running the generic shell
invocation below at the start and end of each iteration. The exact hook
mechanism differs per agent, but the commands are agent-agnostic:

```sh
# Start of each iteration (orient):
python3 /path/to/ledger.py --ledger ./LOOP-LEDGER.md tail 5

# End of each iteration (record):
python3 /path/to/ledger.py --ledger ./LOOP-LEDGER.md append \
    --intent "<goal>" --action-taken "<what you did>" \
    --result ok|fail --evidence "<proof>" --next-step "<next>"

# Before next iteration (guard against no-progress):
python3 /path/to/ledger.py --ledger ./LOOP-LEDGER.md stuck
# exit 3  -> STOP and ask the user
# exit 0  -> continue
```

Generic hook wiring (pseudo-code, works in any agent that can run shell):

```
on_iteration_start:
  run: python3 ledger.py tail 5
on_iteration_end:
  run: python3 ledger.py append --intent "$INTENT" --action-taken "$ACTION" \
       --result "$RESULT" --evidence "$EVIDENCE" --next-step "$NEXT"
  run: python3 ledger.py stuck
  if exit_code == 3: halt and surface to user
```

You can point every agent at the same `LOOP-LEDGER.md` (via `--ledger` or
`$LOOP_LEDGER_PATH`) so they share one memory, or give each its own.

## Worked example

Real commands run inside `example/sample-repo/` (a fresh copy of the shared
sample repo). Full captured output is in `example/output.txt`; reproduced here:

```sh
# from skills/loop-ledger/
sh example/run.sh
```

Real output:

```
=== loop-ledger proof-of-run ===
ledger.py : /Users/avi/Loops4You/loop-guardrails/skills/loop-ledger/example/../ledger.py
work dir  : /Users/avi/Loops4You/loop-guardrails/skills/loop-ledger/example/sample-repo
ledger    : /Users/avi/Loops4You/loop-guardrails/skills/loop-ledger/example/sample-repo/LOOP-LEDGER.md
python    : Python 3.14.2

=== step 1: reset fresh LOOP-LEDGER.md ===
removed old ledger (if any).

=== step 2: append 3 near-identical entries ===
appended iteration 1 to .../example/sample-repo/LOOP-LEDGER.md (result=fail)
appended iteration 2 to .../example/sample-repo/LOOP-LEDGER.md (result=fail)
appended iteration 3 to .../example/sample-repo/LOOP-LEDGER.md (result=fail)

=== step 3: run stuck (expect exit 3) ===
stuck: pairwise similarities = 0.900, 0.900, 0.818; min = 0.818; threshold = 0.80
no progress — stop and ask
stuck exit code = 3

=== step 4: tail 3 ===

## Iteration 1
- timestamp: 2026-06-25T16:51:01+00:00
- intent: fix the multiply test failure
- action_taken: edit core.py multiply function
- result: fail
- evidence: test_multiply_fails still fails
- next_step: check return statement

## Iteration 2
- timestamp: 2026-06-25T16:51:01+00:00
- intent: fix the multiply test failure
- action_taken: edit core.py multiply function now
- result: fail
- evidence: still failing after edit
- next_step: try returning a*b

## Iteration 3
- timestamp: 2026-06-25T16:51:01+00:00
- intent: fix the multiply test failure
- action_taken: edit core.py multiply function again
- result: fail
- evidence: no change in test result
- next_step: review imports

=== step 5: generated LOOP-LEDGER.md ===
# LOOP-LEDGER

Append-only iteration ledger. See LOOP-LEDGER.md format spec.

## Iteration 1
- timestamp: 2026-06-25T16:51:01+00:00
- intent: fix the multiply test failure
- action_taken: edit core.py multiply function
- result: fail
- evidence: test_multiply_fails still fails
- next_step: check return statement


## Iteration 2
- timestamp: 2026-06-25T16:51:01+00:00
- intent: fix the multiply test failure
- action_taken: edit core.py multiply function now
- result: fail
- evidence: still failing after edit
- next_step: try returning a*b


## Iteration 3
- timestamp: 2026-06-25T16:51:01+00:00
- intent: fix the multiply test failure
- action_taken: edit core.py multiply function again
- result: fail
- evidence: no change in test result
- next_step: review imports


=== done ===
stuck exit code = 3 (3 = stuck, as required)
```

The three entries are **near-identical but not byte-identical**: same intent,
and actions that differ only by a trailing word (`now`, `again`). The
token-set Jaccard similarities are `0.900, 0.900, 0.818` — minimum `0.818`,
above the `0.8` threshold — so `stuck` correctly exits `3` and prints
`no progress — stop and ask`.

## Honest limitations

- **Token-set Jaccard is coarse.** Two entries can share all tokens but differ
  in meaning (e.g. "open file A" vs "close file A" share `{open, file, a}` only
  partially, but "fix test" vs "test fix" are identical). It catches
  copy-pasted/repeated work well; it will not catch subtle semantic loops.
- **Needs >= 3 entries.** `stuck` exits `0` with fewer than 3 entries — it
  cannot judge a no-progress loop on the first two iterations.
- **All-three rule.** `stuck` fires only when **all three** pairwise
  similarities are `>= 0.8`. One genuinely different iteration among the last
  three resets the detector. This avoids false positives but means a loop that
  alternates two near-identical actions with one token-different one will not
  trigger.
- **Append-only by convention.** The script never edits or deletes entries, but
  nothing physically prevents a user/agent from editing `LOOP-LEDGER.md` by
  hand. If history is tampered with, iteration numbering and `stuck` can break.
- **Single-line values.** The parser splits on the first `:` of each line;
  multi-line values are not supported. Keep evidence on one line.
- **Not a substitute for tests.** The ledger records *what* happened; it does
  not verify correctness. Pair it with a real test/green-gate skill for that.
- **Timestamps are UTC ISO-8601 to the second.** Sub-second ordering is not
  captured; if you append two entries within the same second they share a
  timestamp (iteration number still disambiguates order).
