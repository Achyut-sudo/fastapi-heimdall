# `fastapi_heimdall.actions`

| Action | Effect when a rule is full |
|---|---|
| `Reject()` | This request gets a 429. No lock, no `Retry-After`. The default. |
| `Lockout(seconds, report_retry_after=True)` | Every request of this identity gets a 429 for `seconds`. |
| `RandomLockout(min, max, report_retry_after=True)` | Like `Lockout`, for a random whole number of seconds in `[min, max]`, drawn per lock. |
| `EscalatingLockout(base, mode, max, reset_after, max_jitter=0.0, report_retry_after=True)` | A longer lock on each repeated violation (see below). |

## `EscalatingLockout`

Each violation adds a **strike**. Strike *n* locks for the *n*-th duration, capped at
`max`; once the last duration is reached, it stays there.

- `base`: the first lock, in seconds.
- `mode`: `LinearLockoutMode(step)` adds `step` seconds each time (60, 120, 180, …);
  `ExponentialLockoutMode(factor)` multiplies by `factor` (60, 120, 240, …).
- `max`: the longest lock, in seconds.
- `reset_after`: the strikes are forgiven `reset_after` seconds after the last lock
  ends.
- `max_jitter`: a `float` from `0.0` to `0.5`. Each lock is made randomly longer or
  shorter by up to this fraction (still capped at `max`), so that many locked callers
  don't all come back at the same second.

While a policy is locked, its requests are rejected without counting and without a new
strike.

## `report_retry_after`

`True`: the 429 carries `Retry-After` (and `retry_after` in the body) with the remaining
lock. `False`: the lock is kept secret. When several policies are locked, the longest
reported lock is sent.
