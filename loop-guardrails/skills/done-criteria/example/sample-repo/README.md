# sample-repo

A throwaway project used to exercise the loop-guardrails skills.

It is a tiny Python package (`calc`) with two tests: one that passes and one
that is deliberately broken, so guardrails like `green-gate` and
`done-criteria` have something real to fail/pass against.

## Run the tests

```sh
python3 -m unittest discover -s tests -v
```

No external dependencies. Uses only the Python 3 standard library.
