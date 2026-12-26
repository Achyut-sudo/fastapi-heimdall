# Defaults and exemptions

## A default policy

Most endpoints of an app often share the same limit. Set it once on the limiter:

```python
limiter = RateLimiter(
    storage,
    "myapp",
    default_policy=Policy(IP, MinuteRule(60)),
)


@app.get("/items")
@limiter.rate_limit()                    # uses default_policy
async def list_items():
    ...


@app.post("/items")
@limiter.rate_limit(Policy(IP, MinuteRule(10)))   # its own policy instead
async def create_item():
    ...
```

`rate_limit()` without policies and without a `default_policy` is an error.

## A default budget

The same for budgets: `shared_rate_limit()` without a budget uses `default_budget`.

```python
limiter = RateLimiter(
    storage,
    "myapp",
    default_budget=Budget("general", Policy(IP, MinuteRule(600))),
)


@app.get("/status")
@limiter.shared_rate_limit()             # draws from "general"
async def status():
    ...
```

## Exemptions

An `exempt` function decides which requests are **never** checked or counted:

```python
TRUSTED = {"10.0.0.5", "10.0.0.6"}

limiter = RateLimiter(
    storage,
    "myapp",
    exempt=lambda ctx: ctx.client_ip in TRUSTED,
)
```

- It receives the same `IdentityContext` as identity resolvers.
- It may be **sync or async**, so an async lookup (an allowlist in a database) works.
- It must return exactly `True` or `False`. Anything else, or an exception, answers the
  request with a 500, since it is a bug in the function.

An endpoint can set its own, which replaces the limiter's:

```python
@app.get("/health")
@limiter.rate_limit(Policy(IP, MinuteRule(60)), exempt=lambda ctx: ctx.method == "HEAD")
async def health():
    ...
```

`exempt=True` is refused: to switch a limit off for good, remove the decorator.

!!! danger "Never exempt on something the client can send"
    `exempt=lambda ctx: ctx.headers.get("x-internal") == "true"` lets anyone bypass every
    limit by sending that header. Exempt on facts the client can't choose, such as an
    address your own network assigns, or the result of real authentication.

## Switching rate limiting off

To run an app without limits, for example in a test environment, disable the limiter
**before** `bind`:

```python
if settings.environment == "test":
    limiter.disable()

fastapi_heimdall.bind(app)
```

Every endpoint of that limiter then runs without limits, and a warning is logged at
startup, so it can't happen by accident in production unnoticed. After `bind`, the
limiter is frozen: `disable()` and `enable()` raise.

## Next

[Reading the usage](rate-limit-info.md) inside an endpoint.
