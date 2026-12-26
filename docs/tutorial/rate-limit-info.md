# Reading the usage

An endpoint can learn how much room the caller has left, for example to show "2 attempts
left", or to send `RateLimit-*` headers.

## Declare a parameter

```python
from fastapi import Response
from fastapi_heimdall.info import RateLimitInfo


@app.get("/reports")
@limiter.rate_limit(Policy(IP, MinuteRule(10), DayRule(200)))
async def reports(response: Response, info: RateLimitInfo | None = None):
    if info is not None:
        policy, rule = info.tightest
        response.headers["RateLimit-Limit"] = str(rule.limit)
        response.headers["RateLimit-Remaining"] = str(rule.remaining)
        response.headers["RateLimit-Reset"] = str(rule.reset)
    return {"reports": []}
```

A parameter annotated `RateLimitInfo | None` receives the usage of the current request.
FastAPI never sees it: it isn't read from the request, and it doesn't appear in the
OpenAPI schema.

## The tightest rule

`info.tightest` is the rule that will **reject soonest**: the one with the fewest
requests left, across all policies. On a tie, the one that frees up later.

```python
@app.get("/usage")
@limiter.rate_limit(Policy(IP, MinuteRule(10), name="ip"))
async def usage(info: RateLimitInfo | None = None):
    if info is None:
        return None
    policy, rule = info.tightest
    return {
        "policy": policy,             # "ip": the policy's name
        "window": rule.window,        # 60: the rule's window in seconds
        "limit": rule.limit,          # 10: requests allowed per window
        "remaining": rule.remaining,  # 9: requests left now
        "reset": rule.reset,          # 60: seconds until a slot frees up
    }
```

## Every policy and rule

`info.policy_infos` holds everything, sorted tightest first:

```python
@app.get("/usage/all")
@limiter.rate_limit(Policy(IP, MinuteRule(10), DayRule(200), name="ip"))
async def all_usage(info: RateLimitInfo | None = None):
    if info is None:
        return []
    return [
        {
            "policy": policy.name,
            "rules": [
                {"window": r.window, "limit": r.limit, "remaining": r.remaining, "reset": r.reset}
                for r in policy.rule_infos
            ],
        }
        for policy in info.policy_infos
    ]
```

## When it is None

The value is `None` when nothing was checked:

- an **exempt** request;
- a **disabled** limiter;
- `FAIL_OPEN` during a **storage outage** (see [Storage outages](../deployment/outages.md)).

A rejected request never reaches the endpoint, so the endpoint always sees either real
usage or `None`.

## The rules for the parameter

These are checked when the decorator is applied:

- the annotation must be exactly `RateLimitInfo | None` (or `Optional[RateLimitInfo]`):
  a plain `RateLimitInfo` is refused, since the value can be `None`;
- at most one such parameter, with no default or `= None`;
- a normal or keyword-only parameter, not positional-only, `*args` or `**kwargs`.

!!! note "The library never sends these headers itself"
    Remaining attempts are useful to legitimate clients, and to attackers. The library
    leaves the decision to you: on a public API, send them; on a sign-in endpoint,
    probably not.

## Next

[Error responses](error-responses.md): change what a rejected client sees.
