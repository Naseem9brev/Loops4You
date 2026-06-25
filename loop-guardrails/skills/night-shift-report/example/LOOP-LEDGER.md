# LOOP-LEDGER.md

## Iteration 1 — 2025-05-14 01:02
- intent: fix the multiply bug in src/math.py
- action_taken: edited the multiply function to handle negative operands, ran pytest
- result: ok
- evidence: tests passed (4/4), multiply(-2, 3) now returns -6
- next_step: move on to the rounding issue

## Iteration 2 — 2025-05-14 01:18
- intent: add rounding helper for currency output
- action_taken: added round_cents() in src/format.py, added 2 unit tests
- result: ok
- evidence: tests passed (6/6), round_cents(2.345) -> 2.35
- next_step: tackle the flaky integration test

## Iteration 3 — 2025-05-14 01:41
- intent: fix the flaky integration test in tests/test_api.py
- action_taken: added a retry wrapper around the network call
- result: fail
- evidence: test still flaky — failed on 2 of 5 runs, retry didn't help
- next_step: investigate whether the mock server is the real culprit

## Iteration 4 — 2025-05-14 02:09
- intent: investigate the mock server as the source of flakiness
- action_taken: added logging to the mock server, re-ran the integration test
- result: fail
- evidence: mock server returns 500 intermittently; root cause not yet found
- next_step: read the mock server's connection handling code

## Iteration 5 — 2025-05-14 02:34
- intent: fix the mock server's intermittent 500s
- action_taken: inspected connection handling, attempted a timeout tweak
- result: stuck
- evidence: partial — timeout tweak reduced 500s but didn't eliminate them; not confident in the fix
- next_step: STOP — circuit breaker tripped after 3 consecutive failures, handing back to owner
