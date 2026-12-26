# First steps

## Install

```console
$ pip install fastapi-heimdall
```

## The smallest example

```python title="main.py"
from fastapi import FastAPI

import fastapi_heimdall
from fastapi_heimdall import RateLimiter
from fastapi_heimdall.identity import IP
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.rules import MinuteRule
from fastapi_heimdall.storage import InMemoryStorage

limiter = RateLimiter(InMemoryStorage(), "myapp")  # (1)!

app = FastAPI()


@app.get("/items")  # (2)!
@limiter.rate_limit(Policy(IP, MinuteRule(5)))  # (3)!
async def list_items():
    return {"items": []}


fastapi_heimdall.bind(app)  # (4)!
```

1. One limiter for the app. The storage keeps the counters; the prefix starts every
   storage key.
2. The route decorator comes **first**.
3. The rate limit comes **below** it: at most 5 requests per minute per client IP.
4. `bind` comes **last**, after every router is included.

Run it:

```console
$ fastapi dev main.py
```

and call `/items` six times within a minute. The sixth call gets:

```http
HTTP/1.1 429 Too Many Requests
content-type: application/json

{"error": "rate_limited", "error_description": "Too many attempts. Please try again later."}
```

## What each part does

### The limiter

```python
limiter = RateLimiter(InMemoryStorage(), "myapp")
```

- **The storage** keeps the counters. `InMemoryStorage` keeps them in the process's
  memory, which is perfect for trying things out and for tests. In production you use
  `RedisStorage`, so that every worker and every server shares the same counts (see
  [Redis and Redis Cluster](../deployment/redis.md)).
- **The prefix** is required. It starts every key in the storage, so two services
  sharing one Redis never share counters by accident. Use one per service and
  environment, such as `"shop-prod"`.

### A policy

```python
Policy(IP, MinuteRule(5))
```

A policy says **who** is counted (the identity, here the client IP) and **how much** is
allowed (its rules). A policy can have up to three rules, one per window:

```python
from fastapi_heimdall.rules import DayRule, HourRule, MinuteRule

Policy(IP, MinuteRule(5), HourRule(100), DayRule(1000))
```

The windows slide: a request counts for exactly one minute (or hour, or day) after it
was made, so there is no burst at the turn of the minute.

### The decorator

```python
@app.get("/items")
@limiter.rate_limit(Policy(IP, MinuteRule(5)))
async def list_items():
    ...
```

The rate-limit decorator goes **below** the route decorator, so that FastAPI registers
the rate-limited function. An endpoint can have only one `rate_limit` (or
`shared_rate_limit`), but it can hold up to five policies; see
[Identities](identities.md).

### bind

```python
fastapi_heimdall.bind(app)
```

`bind` connects everything, once, after the whole app is assembled:

- it finds every rate-limited endpoint, including those in included routers and mounted
  apps, under every path where it is served;
- it checks the whole configuration, and refuses to start when something is wrong,
  listing every problem at once;
- it installs the middleware and the default error responses.

!!! tip "Call `bind` after including your routers"
    `bind` only knows about the routes that exist when it runs. With routers, call it at
    the end:

    ```python
    from fastapi import APIRouter

    users = APIRouter(prefix="/users")
    items = APIRouter(prefix="/items")

    app.include_router(users)
    app.include_router(items)

    fastapi_heimdall.bind(app)
    ```

    An endpoint that was decorated but never added to the app is reported as a problem.

## Routers

Rate limits work the same in routers:

```python
from fastapi import APIRouter

router = APIRouter(prefix="/items")


@router.get("/")
@limiter.rate_limit(Policy(IP, MinuteRule(5)))
async def list_items():
    return {"items": []}
```

The counters belong to the endpoint's **full path** (`/items/`), with every router prefix
included.

## Next

So far every client is counted by IP. Next, count by API key, user, email or anything
else: [Identities](identities.md).
