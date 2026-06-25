---
name: night-shift-report
description: Use this when a loop has finished (or stopped) and you want a friendly, non-technical debrief for the human owner instead of raw logs.
---

## When to use this

Use this at the end of an autonomous loop run — whether the loop succeeded, failed, or got stopped by a circuit breaker. It's the skill you reach for when a non-technical owner asks "so what happened overnight?" and you'd rather not hand them a wall of JSON and stack traces. It reads the loop ledger and the circuit-breaker state and writes a short, warm, lightly funny report a human can read in 30 seconds.

## What it does

`report.py` reads two inputs:

1. **LOOP-LEDGER.md** — the loop-ledger format: one entry per iteration with `iteration`, `timestamp`, `intent`, `action_taken`, `result` (ok/fail/stuck/stop), `evidence`, and `next_step`.
2. **breaker state JSON** (optional) — a JSON file with fields like `iteration_count`, `cumulative_cost_usd`, `consecutive_failures`, `status`, and `stop_reason`.

It fills in `report.template.md` (a plain `{{key}}`-placeholder template) and emits a human-readable debrief covering:

- **What got done** — the `ok` entries, in plain English.
- **What it got stuck on** — the `fail`/`stuck`/`stop` entries, plus the "wisely stopped" framing from the breaker's stop reason.
- **The damage (in coffee)** — `cumulative_cost_usd` translated into a relatable comparison ("about one latte ($4.10)").
- **Landmines to know about** — half-finished work, losing streaks, anything the owner should glance at before building on top.
- **Your move** — a clear call to action telling the owner what to do next.

It degrades gracefully: no ledger → "no ledger found, the loop may not have run"; no breaker state → skips the money/stopped bits and says so honestly. No external dependencies, pure Python 3 stdlib.

## How to apply it

Each time a loop run wraps up (or trips the breaker), run this once:

1. Make sure the loop wrote its `LOOP-LEDGER.md` somewhere (this skill doesn't write the ledger — it only reads it).
2. Make sure the circuit breaker wrote its state JSON somewhere (again, this skill only reads it).
3. Run `report.py` with the ledger, state, template, and output paths:

   ```sh
   python3 report.py \
     --ledger path/to/LOOP-LEDGER.md \
     --state path/to/breaker.state.json \
     --template path/to/report.template.md \
     --out path/to/night-shift-report.md \
     --stdout
   ```

4. Hand the resulting markdown to the owner (or paste it into Slack/email/the PR description). The `--stdout` flag also prints it to stdout so you can pipe it anywhere.

If either input is missing, the script still produces a report — it just tells the owner what it couldn't find, rather than crashing.

## Files in this skill

- **`report.py`** — the generator. Parses the ledger, loads the breaker state, fills the template, writes the report. Has `--help`, all paths via flags, no hardcoded paths.
- **`report.template.md`** — the mustache-ish plain-markdown template the script fills in. Edit this to change the voice/structure of the report.
- **`example/LOOP-LEDGER.md`** — a synthetic but realistic 5-entry ledger (2 ok, 2 fail, 1 stuck/STOP) used as proof-of-run.
- **`example/breaker.state.json`** — a synthetic breaker state with `cumulative_cost_usd` ≈ 4.10, `iteration_count` 8, `consecutive_failures` 3, and a STOP reason.
- **`example/report-example.md`** — the real generated report from the synthetic inputs.
- **`example/output.txt`** — the same report captured from stdout.

## Setup / wiring

This skill is a single Python 3 script plus a template. To install:

1. Drop `report.py` and `report.template.md` into your agent's skills/tool directory (anywhere — all paths are passed via flags, nothing is hardcoded).
2. Make `report.py` executable: `chmod +x report.py`.
3. Wire it as a post-loop hook. The generic shell invocation (works for any agent that can run a shell command after a loop ends):

   ```sh
   python3 /path/to/skills/night-shift-report/report.py \
     --ledger "$LOOP_LEDGER_PATH" \
     --state "$BREAKER_STATE_PATH" \
     --template /path/to/skills/night-shift-report/report.template.md \
     --out "$RUN_DIR/night-shift-report.md" \
     --stdout
   ```

   Point `--ledger` and `--state` at wherever your loop and circuit-breaker skills write their files. If you don't have a breaker state file yet, just omit `--state` — the report will gracefully skip the money/stopped sections.

4. No `pip install`, no venv, no network. Pure stdlib.

## Worked example

Using the synthetic inputs in `example/`:

```sh
cd skills/night-shift-report
python3 report.py \
  --ledger example/LOOP-LEDGER.md \
  --state example/breaker.state.json \
  --template report.template.md \
  --out example/report-example.md \
  --stdout
```

Real generated output (`example/report-example.md`):

```
# Night Shift Report

*Filed Thursday, June 25 at 08:49 PM*

Hey boss — your agent pulled the night shift. Here's the debrief.

## What got done

It knocked out **2 things**:
- **fix the multiply bug in src/math.py** — tests passed (4/4), multiply(-2, 3) now returns -6
- **add rounding helper for currency output** — tests passed (6/6), round_cents(2.345) -> 2.35

## What it got stuck on (and why it wisely stopped)

It hit a wall on these:
- **fix the flaky integration test in tests/test_api.py** — tried: added a retry wrapper around the network call. Next thought: investigate whether the mock server is the real culprit
- **investigate the mock server as the source of flakiness** — tried: added logging to the mock server, re-ran the integration test. Next thought: read the mock server's connection handling code
- **fix the mock server's intermittent 500s** — tried: inspected connection handling, attempted a timeout tweak. Next thought: STOP — circuit breaker tripped after 3 consecutive failures, handing back to owner

Rather than flailing forever, it **wisely stopped**. Official reason: *circuit breaker tripped: 3 consecutive failures, cumulative cost ceiling not yet hit but progress stalled*. Sensible — burning more cycles wasn't going to help.

## The damage (in coffee)

Over 8 iterations, it spent about **about one latte ($4.10)**. Not bad for a night's work — and a lot cheaper than hiring a junior dev to stay up till 4am.

## Landmines to know about

- Something was left half-done: "fix the mock server's intermittent 500s" — partial — timeout tweak reduced 500s but didn't eliminate them; not confident in the fix
- It ended on a losing streak, so the last attempted fix is almost certainly *not* applied. Don't trust the working tree.

## Your move

**Your move:** take a look at the last stuck item (fix the mock server's intermittent 500s). Either point the agent at it again with a hint, or fix it yourself — it's genuinely stuck, not lazy.

---

*Auto-generated by night-shift-report. Be nice to your bots.*
```

## Honest limitations

- **It only reads, it doesn't verify.** The report trusts whatever the ledger and breaker state say. If the ledger claims a test passed, the report says so — it does not re-run the test. Treat it as a summary, not a source of truth.
- **Ledger parsing is loose.** It expects `## Iteration N` headers and `- key: value` lines. Wildly different formats will produce an empty or partial report. Keep your ledger in the documented format.
- **The money comparisons are US-centric and a bit silly.** "About one latte" assumes you buy lattes. Edit `_money_to_human()` in `report.py` if your audience thinks in different currency/items.
- **No i18n.** Output is English. The voice is intentionally casual; if you need corporate tone, rewrite `report.template.md` and the section builders.
- **It does not send the report anywhere.** It writes a file and/or stdout. Wiring it into Slack/email/PR comments is your job (by design — keeps it agent-agnostic).
- **Timestamp in the header is "now", not the run's end time.** It uses the current time when the report is generated. If you need the run's actual end time, pass it in via the breaker state or edit the template.
