# Storage outages

When Redis is unreachable, the limiter can't check anything. Each policy decides what
happens then, with `on_cache_failure`:

```python
from fastapi_heimdall.policy import OnCacheFailure

Policy(IP, MinuteRule(5), on_cache_failure=OnCacheFailure.FAIL_CLOSED)   # the default
Policy(IP, MinuteRule(60), on_cache_failure=OnCacheFailure.FAIL_OPEN)
```

| | During an outage |
|---|---|
| `FAIL_CLOSED` (default) | The request is refused with **503**: `{"error": "service_unavailable", ...}` |
| `FAIL_OPEN` | The request is **allowed**, without rate limiting and without being counted |

When the policies of one endpoint disagree, `FAIL_CLOSED` wins.

## Which to choose

- **`FAIL_CLOSED`** for endpoints the limit protects: sign-in, OTP and password reset,
  anything expensive or abusable. An attacker who can disrupt Redis must not get
  unlimited attempts.
- **`FAIL_OPEN`** for endpoints where availability matters more than the limit: reading
  public data, health checks, search.

## What happens

- A warning is logged for each affected request, naming the endpoint and the error, and
  whether the request was refused or allowed.
- Only real outages count: connection errors and timeouts. Any other error is a bug and
  is raised as it is.
- Recovery is automatic: as soon as Redis answers again, requests are checked again. No
  restart is needed.
- With `FAIL_OPEN`, `RateLimitInfo` is `None` during the outage.

Set short socket timeouts on the Redis client (see
[Redis and Redis Cluster](redis.md#connecting)), so that an outage is detected in
milliseconds, not after the operating system's default timeout.
