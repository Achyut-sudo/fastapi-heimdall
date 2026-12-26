# `fastapi_heimdall`

## `RateLimiter`

```python title="Signature"
from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi_heimdall.budget import Budget
from fastapi_heimdall.identity import IdentityContext
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.storage import Storage


class RateLimiter:
    def __init__(
        self,
        storage: Storage,
        prefix: str,
        *,
        default_policy: Policy | None = None,
        default_budget: Budget | None = None,
        exempt: Callable[[IdentityContext], bool | Awaitable[bool]] | None = None,
        long_keys: bool = False,
        logger_name: str | Literal[False] | None = None,
    ) -> None: ...
```

| Argument | Type | Meaning |
|---|---|---|
| `storage` | `Storage` | Where counters live: `RedisStorage` or `InMemoryStorage`. |
| `prefix` | `str` | Required. Starts every key. Letters, digits, `_`, `.`, `-`; at most 64 characters. Use one prefix per service. |
| `default_policy` | `Policy \| None` | Used by `rate_limit()` called with no policies. |
| `default_budget` | `Budget \| None` | Used by `shared_rate_limit()` called with no budget. |
| `exempt` | callable `\| None` | `exempt(ctx: IdentityContext) -> bool`, sync or async. `True` = the request is never checked or counted. Applies to every endpoint that sets no `exempt` of its own. |
| `long_keys` | `bool` | Readable kind names in keys (`request_based[ip]`) instead of codes (`r[ip]`). |
| `logger_name` | `str \| None \| False` | `None`: the `fastapi_heimdall` logger. A name: `logging.getLogger(name)` (`"root"` for the root logger). `False`: no logging. The default logger has a `NullHandler`: configure logging to see its warnings (see [Logging and monitoring](../deployment/logging.md)). |

### `limiter.rate_limit(*policies, count=CountMode.ALL, failure_statuses={401, 403}, exempt=None)`

Decorator for one endpoint. Place it **below** the route decorator.

- `policies`: 1 to 5 `Policy` objects, each with a different identity and a different
  name. None: the limiter's `default_policy`.
- `count`: `CountMode.ALL` counts every response except server errors;
  `CountMode.FAILURES` counts only responses whose status is in `failure_statuses`.
- `failure_statuses`: 4xx status codes that count as a failed attempt. They also decide
  what a success is for `reset_on_success`: any response that is neither a failure
  status nor a 5xx.
- `exempt`: like the limiter's `exempt`, for this endpoint only (it replaces the
  limiter's). `exempt=True` is refused: remove the decorator instead.

An endpoint can carry only one `rate_limit` or `shared_rate_limit`.

### `limiter.shared_rate_limit(budget=None, exempt=None)`

Decorator that counts the endpoint against a `Budget` shared with other endpoints. No
budget: the limiter's `default_budget`. `count` and `failure_statuses` come from the
budget.

### `limiter.add_budget(budget)` / `limiter.get_budget(name)`

Register a budget, or look one up by name (for example, for admin tooling). Budgets used
by `shared_rate_limit` are registered automatically. Two different `Budget` objects with
the same name raise `DuplicateBudgetNameError`; an unknown name raises
`UnknownBudgetError`.

### `limiter.disable()` / `limiter.enable()`

Switch every endpoint of this limiter off or on. Only before `bind`: the limiter is
frozen afterwards. A disabled limiter logs a warning at startup, and its endpoints run
without limits (`RateLimitInfo` is `None`).

### Properties

`storage`, `bound` (`True` after bind), `is_enabled`, `budgets`, `default_policy`,
`exempt`, `limits`, `key_settings`, `log_settings`.

## `bind(app, strict=True)`

Call once on the main app, **after every router is included and every app is mounted**.

- Finds every rate-limited endpoint, in the main app and in mounted FastAPI / Starlette
  apps, under every path it is served at.
- Checks the whole configuration: endpoints that were decorated but never added to the
  app, a route reachable under two paths, routes shadowed by an earlier route with the
  same path, budget conflicts, plain Starlette routes carrying a limit (not supported:
  FastAPI routes only), missing error handlers in mounted apps.
- `strict=True`: any problem raises `HeimdallRuntimeError` listing all of them.
  `strict=False`: each problem is a `RuntimeWarning`, and the app still starts (a plain
  Starlette route with a limit is always an error).
- Installs the outcome middleware and the default error handlers (only those the app
  has not registered itself), and copies them into mounted apps that have none.
- The work runs at application startup (the lifespan), or on the first request when the
  server runs no lifespan. `bind` refuses an app that has already started.
