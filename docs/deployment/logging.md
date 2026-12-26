# Logging and monitoring

## The logger

The library logs through Python's standard `logging`, to the logger named
**`fastapi_heimdall`**.

!!! warning "Configure logging, or you won't see the warnings"
    Like most libraries, `fastapi-heimdall` attaches a `NullHandler` to its logger, so it
    prints nothing on its own. Its warnings, including storage outages, only appear once
    your app configures logging. Uvicorn configures its own loggers, not this one, so
    under `uvicorn main:app` you need to do it yourself, for example at startup:

    ```python
    import logging

    logging.basicConfig(level=logging.WARNING)
    ```

    Or route only the library's messages to a handler of your choice:

    ```python
    logger = logging.getLogger("fastapi_heimdall")
    logger.addHandler(logging.StreamHandler())
    logger.setLevel(logging.WARNING)
    ```

To use another logger, or none at all:

```python
RateLimiter(storage, "shop-prod", logger_name="shop.ratelimit")   # another logger
RateLimiter(storage, "shop-prod", logger_name=False)              # no logging
```

!!! warning
    `logger_name=False` silences the warnings below too, including storage outages.

## What is logged

All messages are warnings:

| When | Message |
|---|---|
| startup, a disabled limiter | `limiter disabled: 3 endpoint(s) run without limits (...)` |
| startup, a disabled limit | `endpoint '...': limit disabled, runs without limits` |
| each request during a storage outage | `endpoint '...': the rate-limit storage is unavailable: ConnectionError talking to RedisStorage(host=..., port=..., db=...); FAIL_CLOSED: the request is rejected with 503` (or `FAIL_OPEN: the request is allowed without rate limiting`) |
| after a response, if updating the counters failed | `rate limit after-phase failed for request ... (status ...): ...; the response was not affected` |

The storage's description never includes a password or a full URL.

Configuration problems found by `bind` are not logged: with `strict=True` (the default)
they stop the app with an error that lists them all; with `strict=False` each becomes a
Python `RuntimeWarning`.

## Monitoring

Useful signals to alert on:

- **storage outage warnings**: Redis is unreachable, and requests are being refused
  (`FAIL_CLOSED`) or let through unlimited (`FAIL_OPEN`);
- **the rate of 429 responses** per endpoint, from your server or proxy metrics: a
  sudden rise is either an attack being stopped or a limit that is too strict;
- **"limiter disabled"** at startup in production: rate limiting is off.

## Identity values in logs

None of the messages above contain identity values (IPs, emails, tokens), and in storage
keys values are always hashed. Per-request debug logging, optionally with the values, is
planned for a later version.
