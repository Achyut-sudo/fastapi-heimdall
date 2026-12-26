# Shared budgets

A `rate_limit` belongs to one endpoint. A **budget** is a limit that several endpoints
draw from together.

```python
from fastapi_heimdall.budget import Budget

search = Budget("search", Policy(IP, MinuteRule(60)))


@app.get("/v1/search")
@limiter.shared_rate_limit(search)
async def search_v1(q: str):
    ...


@app.get("/v2/search")
@limiter.shared_rate_limit(search)
async def search_v2(q: str):
    ...
```

One IP can make 60 searches a minute **in total**, across both versions.

A budget is built like a `rate_limit`: up to five policies, and the same `count` and
`failure_statuses` options:

```python
verification = Budget(
    "verification",
    Policy(USER, HourRule(10), name="user"),
    Policy(IP, HourRule(50), name="ip"),
    count=CountMode.FAILURES,
    failure_statuses={400, 401},
)
```

!!! tip "Create each budget once"
    Define the budget in one place and pass **the same object** to every endpoint. Two
    different `Budget` objects with the same name are refused
    (`DuplicateBudgetNameError`), since their counters would collide.

## Looking a budget up

Budgets used by `shared_rate_limit` are registered with the limiter automatically, and
can be found by name, for example from admin tooling:

```python
limiter.get_budget("search")
```

## Next

[Defaults and exemptions](defaults-and-exemptions.md).
