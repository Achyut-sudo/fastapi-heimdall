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
- Only real outages count (see [What counts as an outage](#what-counts-as-an-outage)).
  Any other error is a bug, and is raised as it is.
- Recovery is automatic: as soon as Redis answers again, requests are checked again. No
  restart is needed.
- With `FAIL_OPEN`, `RateLimitInfo` is `None` during the outage.

## What counts as an outage

`on_cache_failure` applies only when Redis **can't serve right now**:

| Situation | redis-py error |
|---|---|
| Redis unreachable, connection refused or dropped | `ConnectionError` |
| no answer in time | `TimeoutError` |
| Redis still loading its data after a restart | `BusyLoadingError` |
| too many clients, or the connection pool is full | `MaxClientsReachedError`, `MaxConnectionsError` |
| a failover in progress: a write reached a read-only replica | `ReadOnlyError` |
| a Redis Cluster that is down, lost a master, or is resharding | `ClusterDownError`, `MasterDownError`, `TryAgainError` |
| no cluster node reachable, or part of the cluster missing | `RedisClusterUnreachableError`, `SlotNotCoveredError` |
| Redis out of memory, refusing writes | `OutOfMemoryError` |

!!! warning "A wrong password is not an outage"
    `AuthenticationError` (a wrong password) and `AuthorizationError` (a refused ACL
    user) are **configuration mistakes**. They are raised as they are, and the request
    fails with a **500**, even on a `FAIL_OPEN` policy. Otherwise a typo in the Redis
    URL would silently switch rate limiting off, and look like an outage in the logs.

Every other error, such as a script error or a missing command permission, is a bug,
and is raised as it is too.

Set short socket timeouts on the Redis client (see
[Redis and Redis Cluster](redis.md#connecting)), so that an outage is detected in
milliseconds, not after the operating system's default timeout.
