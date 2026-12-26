# Error responses

## The defaults

`bind` installs a handler for each library error that reaches a client:

| Situation | Status | Body |
|---|---|---|
| Rate limited | 429 | `{"error": "rate_limited", "error_description": "Too many attempts. Please try again later."}` |
| Rate limited, locked | 429 | the same, plus `"retry_after": <seconds>`, and a `Retry-After` header |
| Identity missing | 401 | `{"error": "identity_missing", "error_description": "The request is missing information required to process it."}` |
| Storage down (`FAIL_CLOSED`) | 503 | `{"error": "service_unavailable", "error_description": "The service is temporarily unavailable. Please try again later."}` |

## Your own responses

Register your own handler **before** `bind`; `bind` only installs the handlers the app
doesn't have:

```python
from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi_heimdall.errors import RateLimitedError


@app.exception_handler(RateLimitedError)
async def rate_limited(request: Request, exc: RateLimitedError):
    headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else {}
    return JSONResponse(
        {"detail": "Slow down."},
        status_code=429,
        headers=headers,
    )


fastapi_heimdall.bind(app)
```

`exc.retry_after` is the number of seconds to report, or `None` when no lock may be
reported.

The same works for `MissingIdentity` (the 401) and `StorageUnavailableError` (the 503).

## Mounted apps

Exceptions raised inside a mounted FastAPI or Starlette app are handled by **that** app.
`bind` copies the main app's handlers, yours included, into every mounted app that has
none of its own, so the responses look the same everywhere.

## Next

The tutorial is complete. Before going live, read [Deployment](../deployment/redis.md).
