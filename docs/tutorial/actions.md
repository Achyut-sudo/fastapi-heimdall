# Actions and lockouts

When one of a policy's rules is full, the policy applies its **action**, set with
`on_limit_exceeded`.

```python
from fastapi_heimdall.actions import (
    EscalatingLockout,
    ExponentialLockoutMode,
    LinearLockoutMode,
    Lockout,
    RandomLockout,
    Reject,
)
```

## Reject

```python
Policy(IP, MinuteRule(30))                                  # Reject() is the default
Policy(IP, MinuteRule(30), on_limit_exceeded=Reject())
```

Only the request over the limit gets a 429. As soon as the window frees a slot, the next
request goes through. No `Retry-After` header is sent.

## Lockout

```python
Policy(IP, MinuteRule(10), on_limit_exceeded=Lockout(300))
```

When the rule is full, the identity is **locked for 300 seconds**: every request it
makes gets a 429, even after the window has emptied. The response tells the caller how
long to wait:

```http
HTTP/1.1 429 Too Many Requests
retry-after: 300

{"error": "rate_limited", "error_description": "Too many attempts. Please try again later.", "retry_after": 300}
```

While a policy is locked, its requests are **not counted**, and they don't extend the
lock.

## RandomLockout

```python
Policy(IP, MinuteRule(10), on_limit_exceeded=RandomLockout(60, 180))
```

Like `Lockout`, for a random whole number of seconds between 60 and 180, drawn for each
lock. Attackers can't time their retries to the second.

## EscalatingLockout

Repeated abuse gets longer locks. Each violation adds a **strike**, and strike *n*
locks for the *n*-th duration:

```python
EscalatingLockout(
    base=60,                          # the first lock: 60 s
    mode=ExponentialLockoutMode(2),   # then x2 each time: 60, 120, 240, 480, ...
    max=900,                          # never longer than 15 minutes
    reset_after=3600,                 # strikes are forgiven 1 hour after the last lock
)
```

| Mode | Durations with `base=60` |
|---|---|
| `LinearLockoutMode(60)`, `max=300` | 60, 120, 180, 240, 300, 300, … |
| `ExponentialLockoutMode(2)`, `max=900` | 60, 120, 240, 480, 900, 900, … |

Once the longest step is reached, every further violation locks for that long, until the
strikes are forgiven: `reset_after` seconds after the last lock ended, the count starts
again from the first step.

### Jitter

```python
EscalatingLockout(base=60, mode=ExponentialLockoutMode(2), max=900, reset_after=3600, max_jitter=0.2)
```

`max_jitter` (a float from `0.0` to `0.5`) makes each lock randomly up to 20 % longer or
shorter, still capped at `max`, so that many callers locked at the same moment don't all
come back at the same second.

## Hiding the lock time

Every lockout takes `report_retry_after`:

```python
Lockout(300, report_retry_after=False)
```

The caller still gets a 429, but without `Retry-After`, so it can't tell how long the
lock lasts. When several policies are locked, the response reports the **longest** of the
locks that may be reported.

## Several policies, independent actions

Every policy is checked, and each applies its own action only when its own rule is
full:

```python
@app.post("/sign-in")
@limiter.rate_limit(
    Policy(IP, MinuteRule(20), on_limit_exceeded=Lockout(600), name="ip"),
    Policy(EMAIL, HourRule(20), name="email"),
)
async def sign_in(form: SignIn):
    ...
```

Here a full `ip` policy locks that IP for 10 minutes, while a full `email` policy only
rejects. A request rejected by any policy is **not counted by any** of them: counting
is all or nothing.

## Next

[Counting failures](counting-failures.md): count only failed attempts, and forgive on
success.
