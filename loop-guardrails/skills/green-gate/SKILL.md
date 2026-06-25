---
name: green-gate
description: Run the project's verify command each iteration and either checkpoint a green commit or roll back the iteration's uncommitted changes so the loop never builds on red.
---

## When to use this

Use this at the end of every loop iteration (or every agent "run") where you are
mutating code inside a git repo and there is a verify command (tests, build,
type-check, etc.) that defines "done for this step". It is most valuable when:

- An autonomous loop is making many small edits and you do not want a single
  red iteration to poison every subsequent iteration.
- You want a rolling history of green checkpoints you can bisect or roll back to.
- You want the loop to *stop* (non-zero exit) the moment it goes red, instead of
  silently continuing on broken code.

Do **not** use this if you are not inside a git repo, or if you need to preserve
uncommitted WIP across a red iteration (green-gate deliberately discards it).

## What it does

1. **Detects the verify command** for the current repo (`detect_verify.sh`):
   - `package.json` -> `npm test` (or `npm run build` if there is no `test`
     script; `test` is preferred).
   - `pyproject.toml` or `requirements.txt` -> `pytest` if installed, **else**
     `python3 -m unittest discover -s tests` (works on a clean machine with no
     pytest).
   - `Cargo.toml` -> `cargo test`.
   - `go.mod` -> `go test ./...`.
   - Override with the `VERIFY_CMD` env var or a `.green-gate.conf` file in the
     repo root (`VERIFY_CMD=...`). Overrides win over auto-detection.
   - If nothing is recognized, it exits non-zero with a helpful message.
2. **Runs the verify command** (`gate.sh`).
3. **On PASS**: stages everything (`git add -A`) and commits a checkpoint
   `green: iter <n>`, then exits `0`. `<n>` comes from an env var, an arg, or a
   small `.green-gate-iter` counter file (auto-incremented after each pass).
4. **On FAIL**: runs `git reset --hard HEAD` (and `git clean -fd` for untracked
   junk created this iteration) to revert the working tree to the last commit,
   then exits `1`. **Committed history is never discarded or rewritten** -- only
   the current iteration's uncommitted work is thrown away.

`gate.sh` operates only on the **current working git repo** (it `cd`s to the
repo root and stays there). It never touches any other repository.

## How to apply it

Run `gate.sh` once at the end of each iteration/run, from inside the git repo
you are mutating. The agent runs these exact steps each iteration:

1. Make this iteration's code changes (as usual).
2. From the repo root, run:
   ```sh
   path/to/green-gate/gate.sh
   ```
   Optionally pass an explicit iteration number:
   ```sh
   path/to/green-gate/gate.sh 7
   ```
   Or set it via env:
   ```sh
   GREEN_GATE_ITER=7 path/to/green-gate/gate.sh
   ```
3. Check the exit code:
   - `0` -> verify passed; a `green: iter <n>` checkpoint was committed. The
     loop may continue to the next iteration from this green baseline.
   - `1` -> verify failed; this iteration's uncommitted changes were rolled
     back to `HEAD`. The loop should **stop** (or retry the iteration from the
     last green checkpoint), never continue building on red.
   - `2` -> usage error / not a git repo / detect_verify.sh could not find a
     command. Fix the environment and re-run.

To override the verify command without editing scripts, either:

```sh
VERIFY_CMD="python3 -m pytest -q" path/to/green-gate/gate.sh
```

or create `.green-gate.conf` in the repo root:

```sh
printf 'VERIFY_CMD=python3 -m pytest -q\n' > .green-gate.conf
```

## Files in this skill

- `detect_verify.sh` -- POSIX sh. Auto-detects the verify command from repo-root
  files, honoring `VERIFY_CMD` env var and `.green-gate.conf` overrides. Prints
  the command on stdout and exits `0`, or exits non-zero with a helpful message.
  Has `--help`.
- `gate.sh` -- POSIX sh. The actual gate. Resolves the verify command (via
  `detect_verify.sh` or `VERIFY_CMD`), runs it, and either commits a
  `green: iter <n>` checkpoint (pass) or rolls back uncommitted changes to
  `HEAD` (fail). Has `--help`. Safe inside a git repo; only touches the current
  working repo.
- `example/sample-repo/` -- an independent git copy of the shared sample repo,
  used for the worked example. Isolated; safe to mutate.
- `example/run.sh` -- POSIX sh. Reproduces both the ROLLBACK and CHECKPOINT
  paths from a clean state and captures their output.
- `example/output-rollback.txt` -- real captured output of the rollback path.
- `example/output-checkpoint.txt` -- real captured output of the checkpoint path.
- `.green-gate.conf` (optional, user-created) -- key=value config file to
  override the verify command (`VERIFY_CMD=...`).
- `.green-gate-iter` (auto-created by `gate.sh` on pass) -- small counter file
  that auto-increments the iteration number.

## Setup / wiring

Both scripts are POSIX sh and need no external installs beyond git and the
project's own toolchain. Make them executable (already done in this skill):

```sh
chmod +x skills/green-gate/gate.sh skills/green-gate/detect_verify.sh
```

Wire as an end-of-iteration hook for any agent by invoking `gate.sh` at the end
of each iteration/run, from inside the repo you are mutating. The generic shell
invocation (works for any agent that can run a shell command):

```sh
# Generic end-of-iteration guardrail. Non-zero exit means STOP the loop.
/path/to/skills/green-gate/gate.sh || { echo "green-gate: iteration went red; stopping loop" >&2; exit 1; }
```

For agents that support a "post-iteration" or "after each run" shell hook, point
that hook at the absolute path of `gate.sh`. For agents that only support
pre-commit hooks, you can instead wire `gate.sh` as a pre-commit hook, but note
green-gate is designed to run *after* the agent's edit step, not on every
`git commit`, because it itself commits the checkpoint.

No vendor-locked syntax is required: it is plain `sh` + markdown, so any agent
that can execute a shell command can use it.

## Worked example

These are **real** commands and **real** output, captured by
`example/run.sh` against an isolated git copy of the shared sample repo. The
sample repo is a tiny Python package (`calc`) with two tests: `test_add_passes`
(passes) and `test_multiply_fails` (deliberately broken until `calc/core.py` is
fixed). There is no `pytest` installed, so `detect_verify.sh` falls back to
`python3 -m unittest discover -s tests`.

### Setup (run once)

```sh
cp -R /Users/avi/Loops4You/loop-guardrails/sample-repo example/sample-repo
cd example/sample-repo
rm -rf .git && git init -q && git add -A && git commit -q -m "initial"
```

### Detect the verify command

```sh
$ /Users/avi/Loops4You/loop-guardrails/skills/green-gate/detect_verify.sh
python3 -m unittest discover -s tests
```

### (a) ROLLBACK path -- verify FAILS, uncommitted work reverted

We make a throwaway uncommitted change (a junk file + a scratch comment edit in
`calc/core.py`), then run `gate.sh`. The verify command still fails (the
multiply bug is unfixed), so `gate.sh` rolls the working tree back to `HEAD` and
exits `1`. Committed history is untouched.

```sh
$ cd example/sample-repo
$ git log --oneline
c737c7d initial

$ git status --short
# (clean)

# throwaway uncommitted change for a bad iteration
$ echo "throwaway junk from a bad iteration" > JUNK-throwaway.txt
$ printf '%s\n' "# in-progress scratch edit (bad iteration)" >> calc/core.py
$ git status --short
 M calc/core.py
?? JUNK-throwaway.txt

$ sh /Users/avi/Loops4You/loop-guardrails/skills/green-gate/gate.sh 1
gate.sh: iter=1 verify="python3 -m unittest discover -s tests"
gate.sh: running verify...
.F
======================================================================
FAIL: test_multiply_fails (test_calc.TestMultiply.test_multiply_fails)
----------------------------------------------------------------------
Traceback (most recent call last):
  File ".../tests/test_calc.py", line 17, in test_multiply_fails
    self.assertEqual(multiply(2, 3), 6)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^
AssertionError: 5 != 6

----------------------------------------------------------------------
Ran 2 tests in 0.000s

FAILED (failures=1)
gate.sh: verify FAILED (rc=1). Rolling back uncommitted changes to HEAD.
HEAD is now at c737c7d initial
Removing JUNK-throwaway.txt
gate.sh: rolled back to HEAD. Committed history is untouched.
$ echo "gate.sh exit code: $?"
gate.sh exit code: 1

$ git status --short
# (clean -- junk gone, comment edit reverted)

$ git log --oneline
c737c7d initial
```

Proof the rollback worked: `JUNK-throwaway.txt` was removed and the scratch
comment edit in `calc/core.py` was reverted. The commit history still shows only
`initial` -- no committed history was discarded.

### (b) CHECKPOINT path -- bug fixed, verify PASSES, checkpoint committed

Now fix the actual bug (`multiply` should return `a * b`) and run `gate.sh`
again. Verify passes, so `gate.sh` commits `green: iter 1` and exits `0`.

```sh
$ sed -i.bak 's/return a + b  # bug: should be a \* b/return a * b/' calc/core.py
$ rm -f calc/core.py.bak
$ grep -n "return a \* b" calc/core.py
15:    return a * b

$ git status --short
 M calc/core.py

$ sh /Users/avi/Loops4You/loop-guardrails/skills/green-gate/gate.sh 1
gate.sh: iter=1 verify="python3 -m unittest discover -s tests"
gate.sh: running verify...
..
----------------------------------------------------------------------
Ran 2 tests in 0.000s

OK
gate.sh: verify PASSED. Checkpoint committed: green: iter 1
gate.sh: new HEAD=0656c24
$ echo "gate.sh exit code: $?"
gate.sh exit code: 0

$ git log --oneline
0656c24 green: iter 1
c737c7d initial
```

Proof the checkpoint worked: `git log` shows `green: iter 1` on top of
`initial`. The loop now has a known-green restore point it can continue from.

### Reproduce

To reproduce both paths from a clean state:

```sh
cd /Users/avi/Loops4You/loop-guardrails/skills/green-gate/example
./run.sh
# outputs are captured to:
#   example/output-rollback.txt
#   example/output-checkpoint.txt
```

## Honest limitations

- **Only uncommitted work is rolled back on red.** `git reset --hard HEAD`
  reverts the working tree and index to the last commit. It does **not** discard
  or rewrite committed history. If an iteration *commits* broken code before
  `gate.sh` runs, that commit stays in history; green-gate only protects against
  building uncommitted red work on top of a green baseline. Run `gate.sh` *before*
  you manually commit, and let it do the checkpointing.
- **`git clean -fd` removes untracked files** created during the failed
  iteration (e.g. a junk file). It does **not** use `-x`, so files matched by
  `.gitignore` (like `__pycache__/`) are left alone. If you created important
  untracked files during a red iteration, they will be lost -- commit them
  yourself first if you want to keep them.
- **Auto-detection is heuristic, not perfect.** It looks at repo-root filenames.
  Monorepos, non-standard layouts, or projects whose verify command is not
  `npm test` / `pytest` / `unittest` / `cargo test` / `go test` will need an
  explicit `VERIFY_CMD` (env var or `.green-gate.conf`). That is by design --
  the override always wins.
- **`npm test` preference**: for `package.json`, green-gate picks `npm test`
  when a `test` script key exists, otherwise `npm run build`. It does not try to
  infer richer scripts (e.g. `npm run test:ci`). Override with `VERIFY_CMD` if
  you need something else.
- **Python fallback assumes a `tests/` directory.** The unittest fallback is
  `python3 -m unittest discover -s tests`. If your tests live elsewhere, set
  `VERIFY_CMD="python3 -m unittest discover -s <dir>"` or install `pytest`.
- **Iteration number is advisory.** It is used only for the commit message and
  the counter file. It does not enforce ordering or uniqueness across parallel
  loops.
- **Not a substitute for CI.** It is a fast, local, in-loop guardrail. It runs
  whatever verify command the repo defines; it does not spin up databases,
  containers, or network fixtures. Use real CI for authoritative gating.
- **POSIX sh only, stdlib Python only.** No external installs are required for
  the scripts themselves, but the *verify command* may need the project's
  toolchain installed (e.g. `npm`, `cargo`, `go`). The Python unittest fallback
  specifically exists so the sample repo runs on a clean machine with no pytest.
