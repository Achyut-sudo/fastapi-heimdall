# Counting failures

For sign-in, OTP or password-reset endpoints, what matters is the number of **failed**
attempts. A user who signs in successfully ten times shouldn't be slowed down.

## count=CountMode.FAILURES

```python
from fastapi import HTTPException
from fastapi_heimdall.budget import CountMode


@app.post("/sign-in")
@limiter.rate_limit(
    Policy(IP | EMAIL, MinuteRule(5)),
    count=CountMode.FAILURES,
    failure_statuses={401},
)
async def sign_in(form: SignIn):
    if not check_password(form.email, form.password):
        raise HTTPException(status_code=401)
    return {"ok": True}
```

Each request is checked **before** the endpoint runs, as usual. After the response, the
limiter looks at its status:

| Response | `count=ALL` (default) | `count=FAILURES` |
|---|---|---|
| a status in `failure_statuses` | counted | counted |
| any other 2xx, 3xx or 4xx | counted | **refunded** |
| a 5xx, or an unhandled exception | **refunded** | **refunded** |

- A **refund** removes the request from the counters, as if it had never been made.
- Server errors are **always** refunded: a request that failed because of the server is
  never the caller's fault.
- `failure_statuses` defaults to `{401, 403}` and takes any 4xx codes.

## reset_on_success

```python
Policy(IP | EMAIL, MinuteRule(5), reset_on_success=True)
```

After a **successful** response, the policy's counters are cleared, together with its
strikes (see [EscalatingLockout](actions.md#escalatinglockout)). A user who mistypes the
password twice and then gets it right starts again from zero.

!!! info "What counts as a success"
    A response that is neither a 5xx nor one of the `failure_statuses`. With
    `failure_statuses={401}`, a 404 is a success too.

An active **lock is not lifted** by a success: a locked identity can't make a request
that succeeds in the first place.

`reset_on_success` is set per policy, so on one endpoint some policies can reset while
others keep counting:

```python
@app.post("/sign-in")
@limiter.rate_limit(
    Policy(IP, HourRule(200), name="ip"),                                      # keeps counting
    Policy(IP | EMAIL, MinuteRule(5), reset_on_success=True, name="ip-email"),  # resets
    count=CountMode.FAILURES,
    failure_statuses={401},
)
async def sign_in(form: SignIn):
    ...
```

!!! warning
    A policy whose identity is entirely **shared**, such as `IP` alone, can't use
    `reset_on_success`: one person's success would clear the counter for everyone behind
    the same IP. See [Shared and claimed](identities.md#shared-and-claimed).

## What is never counted

- A request **rejected** by the limiter (a 429): it was never served.
- An **exempt** request (see [Defaults and exemptions](defaults-and-exemptions.md)).

## Next

[Shared budgets](budgets.md): one limit across several endpoints.
