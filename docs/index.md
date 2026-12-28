---
hide:
  - navigation
---

# fastapi-heimdall { .hero-title }

<img class="hero-logo" src="assets/logo-light.svg#only-light" alt="fastapi-heimdall">
<img class="hero-logo" src="assets/logo-dark.svg#only-dark" alt="fastapi-heimdall">

<p class="hero-tagline"><em>Rate limiting for FastAPI that knows who is knocking.</em></p>

<p class="hero-badges">
<a href="https://pypi.org/project/fastapi-heimdall/"><img src="https://img.shields.io/pypi/v/fastapi-heimdall?color=%232A2370&label=pypi&cacheSeconds=3600" alt="PyPI version"></a>
<a href="https://pypi.org/project/fastapi-heimdall/"><img src="https://img.shields.io/pypi/pyversions/fastapi-heimdall?color=%232A2370&cacheSeconds=3600" alt="Python versions"></a>
<a href="https://github.com/Achyut-sudo/fastapi-heimdall/blob/HEAD/LICENSE"><img src="https://img.shields.io/badge/license-MIT-F5A314" alt="License: MIT"></a>
</p>

---

**fastapi-heimdall** limits requests to FastAPI endpoints by *who* is calling, not only by
IP: several policies per endpoint, each with its own identity, its own windows and its
own response to abuse.

The key features are:

- **Many identities per endpoint.** Count by IP, a header, a cookie, a token, a field of
  the request body, a path or query parameter, the result of a dependency, or a function
  of your own, and combine them (`IP | EMAIL`).
- **Sliding windows.** Up to three rules per policy: per minute, per hour and per day.
- **Real responses to abuse.** Reject, lock out for a fixed or random time, or lock out
  for longer on every repeated violation, with strikes forgiven over time.
- **Count what matters.** Every request, or only failed attempts (such as 401). Server
  errors are never counted, and a success can reset a counter.
- **Shared budgets.** One limit across several endpoints.
- **Exact across workers and servers.** With Redis, each check is a single atomic Lua
  script on the server's clock. Redis Cluster works too.
- **Safe by construction.** Dangerous configurations, such as a lockout that anyone
  could trigger against someone else, are refused at startup, with a message that says
  how to fix them.
- **Typed and checked.** Every object is validated when it is created, and type checkers
  understand the whole API.

## Requirements

- Python 3.14+
- FastAPI 0.100+
- Redis 6.2+ for production (`RedisStorage`), or nothing at all for development
  (`InMemoryStorage`)

## Installation

```console
$ pip install fastapi-heimdall
```

## Example

```python
from fastapi import FastAPI

import fastapi_heimdall
from fastapi_heimdall import RateLimiter
from fastapi_heimdall.identity import IP
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.rules import HourRule, MinuteRule
from fastapi_heimdall.storage import InMemoryStorage

limiter = RateLimiter(InMemoryStorage(), "myapp")

app = FastAPI()


@app.get("/items")
@limiter.rate_limit(Policy(IP, MinuteRule(30), HourRule(500)))
async def list_items():
    return {"items": []}


fastapi_heimdall.bind(app)
```

Run it with `fastapi dev main.py` (or `uvicorn main:app`). The 31st request in a minute
from one IP gets:

```http
HTTP/1.1 429 Too Many Requests
content-type: application/json

{"error": "rate_limited", "error_description": "Too many attempts. Please try again later."}
```

## A real example: a sign-in endpoint

```python
from fastapi import HTTPException
from pydantic import BaseModel

from fastapi_heimdall.actions import ExponentialLockoutMode, EscalatingLockout, Lockout
from fastapi_heimdall.budget import CountMode
from fastapi_heimdall.identity import Identity


class SignIn(BaseModel):
    email: str
    password: str


EMAIL = Identity.from_model("email", SignIn)


@app.post("/sign-in")
@limiter.rate_limit(
    Policy(IP, MinuteRule(20), HourRule(200), on_limit_exceeded=Lockout(600), name="ip"),
    Policy(EMAIL, HourRule(20), name="email"),
    Policy(
        IP | EMAIL,
        MinuteRule(5),
        on_limit_exceeded=EscalatingLockout(
            base=60, mode=ExponentialLockoutMode(2), max=3600, reset_after=86400
        ),
        reset_on_success=True,
        name="ip-email",
    ),
    count=CountMode.FAILURES,
    failure_statuses={401},
)
async def sign_in(form: SignIn):
    if not check_password(form.email, form.password):
        raise HTTPException(status_code=401)
    return {"ok": True}
```

Only failed sign-ins (401) are counted. One IP can't try more than 20 times a minute,
one email can't be guessed more than 20 times an hour from anywhere, and the same IP and
email pair is locked out for longer on every repeated burst, until a successful sign-in
clears it.

[Start the tutorial](tutorial/first-steps.md){ .md-button .md-button--primary }
[API reference](reference/index.md){ .md-button }

## License

This project is licensed under the terms of the
[MIT license](https://github.com/Achyut-sudo/fastapi-heimdall/blob/HEAD/LICENSE).
