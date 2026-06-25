---
name: done-criteria
description: Use this when a task looks finished to force a machine-checked definition of "done" before the loop is allowed to stop.
---

## When to use this

Use this skill whenever an agent loop is about to declare a task "done" or
"complete". It kills false completion: a model saying "I'm done" does **not**
count. The loop may stop **only** when `verify_done.py` exits 0 against a
`done.yaml` that lists the real, machine-checkable acceptance criteria.

Reach for it when:
- A task has objective, automatable success conditions (tests pass, a file
  exists, a forbidden marker is gone, a command exits 0).
- You want to stop an agent from self-grading on vibes and instead gate the
  loop on green evidence.
- You are running an iterative agent loop and need a hard stop condition.

Do **not** use it when "done" is inherently subjective or has no checkable
signal — there is nothing for `verify_done.py` to verify.

## What it does

`done.yaml` is a list of criteria. Each criterion has an `id`, a human
`description`, and a `check` of one of three forms:

| type          | fields                                  | passes when…                                       |
|---------------|------------------------------------------|----------------------------------------------------|
| `shell`       | `command`, optional `cwd`, optional `env`| the command exits 0                                |
| `file_exists` | `path`                                   | the file (or directory) exists                     |
| `grep`        | `pattern`, `path`, optional `negate`, optional `ignore` | the pattern matches (or, with `negate: true`, matches **nowhere**) |

`verify_done.py` reads `done.yaml`, runs every check, and prints a checklist:

```
[x] unit-tests-pass -- All unit tests pass via unittest discovery.
    type: shell | exit 0
    | ..
    | Ran 2 tests in 0.000s
    | OK
[ ] some-criterion -- ...
    type: shell | exit 1
    | <real command output showing the failure>
```

It exits `0` **only** if every criterion passes; exits `1` if any fail;
exits `2` if the config cannot be read or parsed; exits `64` on bad CLI usage.

Paths in checks are resolved relative to the directory containing `done.yaml`
(unless absolute, or unless a `shell` check sets `cwd`). This makes a
`done.yaml` portable: drop it next to a repo and point the verifier at it.

## How to apply it

Run this **every iteration/run** before allowing the loop to stop:

1. **Author `done.yaml` once, up front.** Write the criteria *before* you start
   iterating, so "done" is defined objectively, not retro-fitted to whatever
   the agent happened to produce. One criterion per real acceptance signal.
2. **Each iteration, before declaring done**, run:
   ```sh
   python3 verify_done.py --config done.yaml
   ```
3. **Read the checklist.** Any `[ ]` line means NOT done. The evidence under
   each failing check is the exact thing the agent must fix next — feed it
   back into the loop as the next task.
4. **Stop only on green.** The loop may terminate only when the run prints
   `RESULT: ALL PASS` and exits `0`. A model's verbal claim of "done" without
   a green `verify_done.py` run is, by rule, not done.
5. **Do not weaken criteria mid-loop** to make them pass. If a criterion is
   wrong, fix the *criterion* explicitly and note why; never silently delete a
   failing check.

## Files in this skill

- `done.yaml` — schema + a documented example. Copy this as the starting
  point for your own criteria file. Comments inside document every check form.
- `verify_done.py` — the verifier. POSIX-friendly Python 3 stdlib only. Reads
  `done.yaml` from `--config` (default `./done.yaml`), runs every check,
  prints a checkmark/cross checklist with evidence, and exits 0 only on full
  pass. Has `--help` and `--quiet`.
- `example/` — a self-contained proof-of-run:
  - `example/sample-repo/` — a fresh copy of the shared sample repo (with the
    `multiply` bug fixed, to show the green run).
  - `example/done.yaml` — criteria for that repo (tests pass + package init
    exists + no TODO/FIXME left in `calc/`).
  - `example/output-fail.txt` — real captured output against the broken repo
    (one cross, exit 1).
  - `example/output-pass.txt` — real captured output after the fix (all
    checkmarks, exit 0).

## Setup / wiring

`verify_done.py` needs only Python 3 (stdlib). No pip installs. Make it
executable and point any agent at it as the loop's stop-condition gate.

Generic shell invocation (works for any agent that can run a shell command):

```sh
# From the directory containing your done.yaml:
python3 /path/to/verify_done.py --config done.yaml && echo "DONE-GREEN" || echo "DONE-RED"
```

Wire it as a hook/guard in any agent loop by running that command at the end
of each iteration and only allowing the loop to exit when it prints
`DONE-GREEN` (i.e. exit 0). For example, in a generic shell loop:

```sh
while true; do
  # ... agent does its work for this iteration ...
  if python3 verify_done.py --config done.yaml >/tmp/done.out 2>&1; then
    cat /tmp/done.out
    echo "All done-criteria satisfied; stopping loop."
    break
  fi
  cat /tmp/done.out
  echo "Criteria not yet met; continuing loop."
  # ... feed failing evidence back to the agent ...
done
```

For agents that support a "stop" hook, call `verify_done.py` from that hook
and veto the stop unless it exits 0. The skill is agent-agnostic: it is just
a command with a meaningful exit code.

## Worked example

This is a real run against `example/sample-repo/` (a copy of the shared
sample repo). The repo ships with a deliberately broken `multiply`:

```python
# calc/core.py (broken)
def multiply(a, b):
    return a + b  # bug: should be a * b
```

The `example/done.yaml` requires three things: the unittest suite passes,
`calc/__init__.py` exists, and no `TODO`/`FIXME` markers remain in `calc/`.

**Step 1 — run against the BROKEN repo (one cross, exit non-zero):**

```sh
$ cd example
$ python3 ../verify_done.py --config done.yaml; echo "EXIT=$?"
```

Real captured output (`example/output-fail.txt`):

```
[ ] unit-tests-pass -- All unit tests pass via unittest discovery.
    type: shell | exit 1
    | .F
    | ======================================================================
    | FAIL: test_multiply_fails (test_calc.TestMultiply.test_multiply_fails)
    | ----------------------------------------------------------------------
    | Traceback (most recent call last):
    |   File ".../example/sample-repo/tests/test_calc.py", line 17, in test_multiply_fails
    |     self.assertEqual(multiply(2, 3), 6)
    |     ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^
    | AssertionError: 5 != 6
    |
    | ----------------------------------------------------------------------
    | Ran 2 tests in 0.000s
    |
    | FAILED (failures=1)
[x] calc-package-init-exists -- The calc package is importable (calc/__init__.py exists).
    type: file_exists | file: .../example/sample-repo/calc/__init__.py
    | .../example/sample-repo/calc/__init__.py
[x] no-leftover-todos -- No TODO/FIXME markers remain in calc source.
    type: grep | no matches for /TODO|FIXME/ (as required)

RESULT: 1/3 FAILED -- NOT done.
EXIT=1
```

The loop must **not** stop here despite two of three checks being green.

**Step 2 — fix the bug in `example/sample-repo/calc/core.py`:**

```python
# calc/core.py (fixed)
def multiply(a, b):
    return a * b
```

**Step 3 — re-run (all checkmarks, exit 0):**

```sh
$ python3 ../verify_done.py --config done.yaml; echo "EXIT=$?"
```

Real captured output (`example/output-pass.txt`):

```
[x] unit-tests-pass -- All unit tests pass via unittest discovery.
    type: shell | exit 0
    | ..
    | ----------------------------------------------------------------------
    | Ran 2 tests in 0.000s
    |
    | OK
[x] calc-package-init-exists -- The calc package is importable (calc/__init__.py exists).
    type: file_exists | file: .../example/sample-repo/calc/__init__.py
    | .../example/sample-repo/calc/__init__.py
[x] no-leftover-todos -- No TODO/FIXME markers remain in calc source.
    type: grep | no matches for /TODO|FIXME/ (as required)

RESULT: ALL PASS -- done criteria satisfied.
EXIT=0
```

Only now may the loop stop.

## Honest limitations

- **YAML subset, not full YAML.** `verify_done.py` ships a tiny stdlib parser
  for the subset `done.yaml` uses (mappings, lists, string/bool scalars,
  comments, quoted strings). It deliberately does **not** support anchors,
  flow collections, multi-line strings, or tabs for indentation. If you need
  those, write your `done.yaml` in this subset or pre-convert it to JSON
  (which the parser also accepts as a subset). It does not require PyYAML.
- **`shell` checks run real commands.** They execute via `shell=True`, so only
  put commands you trust in `done.yaml`. Keep checks hermetic (no network, no
  external installs) so they are reproducible every run.
- **`grep` is line-based and regex, not literal.** Patterns are Python `re`
  regular expressions matched per line. Binary files are read as text with
  replacement chars; skip them with `ignore`.
- **It verifies, it does not define.** A green run means your *criteria* are
  met — not that your criteria were the right ones. Writing good criteria is a
  human judgment call this skill cannot make for you.
- **No partial credit.** One failing check fails the whole task, by design.
  That is the point: "done" is binary.
- **Platform.** Python 3 stdlib only, tested on macOS/Linux. `file_exists`
  and `grep` use OS-agnostic path joins; `shell` checks assume a POSIX shell.
