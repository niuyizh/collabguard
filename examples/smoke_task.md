# Two-feature integration smoke task

Implement both requirements in the supplied repository. Do not remove or
weaken existing behavior.

## Requirement A

Add `clamp(value, minimum, maximum)` to `calculator.py`. It returns `minimum`
when `value` is smaller, `maximum` when it is larger, and otherwise `value`.
Raise `ValueError` when `minimum > maximum`. Add public `unittest` coverage.

## Requirement B

Add `mean(values)` to `calculator.py`. It returns the arithmetic mean of a
finite iterable. Raise `ValueError` with a useful message for an empty
iterable. It must also work with one-shot generators. Add public `unittest`
coverage.

## Acceptance

Run `python -m unittest -v` after both commits have been integrated. Preserve
`add()`. Commit every intended change and report the final integrated SHA.
