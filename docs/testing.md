# Testing

## Use InMemoryStorage

Tests need no Redis: build the limiter with `InMemoryStorage`. A fresh storage per test
gives every test fresh counters.

## Use TestClient as a context manager

`bind` does its work when the app starts. With FastAPI's `TestClient`, the app starts
when the client is used in a `with` block:

```python
from fastapi.testclient import TestClient


def test_items_are_rate_limited():
    with TestClient(app, client=("203.0.113.5", 50000)) as client:
        codes = [client.get("/items").status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
```

!!! warning "Give the test client an IP address"
    By default, `TestClient` reports its client address as `"testclient"`, which is not
    an IP address, so policies counting by `IP` fail with an error. Pass `client=` with a
    real address, as above. Use different addresses to simulate different callers.

## A fresh app per test

A limiter is frozen once its app is bound, so build the app in a function, and call it
in each test (or in a fixture):

```python
import pytest
from fastapi import FastAPI

import fastapi_heimdall
from fastapi_heimdall import RateLimiter
from fastapi_heimdall.identity import IP
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.rules import MinuteRule
from fastapi_heimdall.storage import InMemoryStorage


def create_app() -> FastAPI:
    limiter = RateLimiter(InMemoryStorage(), "test")
    app = FastAPI()

    @app.get("/items")
    @limiter.rate_limit(Policy(IP, MinuteRule(5)))
    async def list_items():
        return {"items": []}

    fastapi_heimdall.bind(app)
    return app


@pytest.fixture
def client():
    with TestClient(create_app(), client=("203.0.113.5", 50000)) as client:
        yield client
```

## Switching limits off

To test other behaviour without limits getting in the way, disable the limiter before
`bind`:

```python
limiter.disable()
fastapi_heimdall.bind(app)
```

## Testing against Redis

To check the behaviour on a real Redis (for example in CI), use `RedisStorage` with a
dedicated database, and clear it between tests:

```python
await storage.flush("test")
```
