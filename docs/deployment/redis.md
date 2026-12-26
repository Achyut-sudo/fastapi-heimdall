# Redis and Redis Cluster

In production, use `RedisStorage`: every worker process and every server then shares
the same counters.

## Connecting

```python
import redis.asyncio as redis

from fastapi_heimdall import RateLimiter
from fastapi_heimdall.storage import RedisStorage

client = redis.Redis.from_url(
    "redis://redis.internal:6379/0",
    socket_connect_timeout=0.5,
    socket_timeout=0.5,
)

limiter = RateLimiter(RedisStorage(client), "shop-prod")
```

You create and configure the client: URL, password, TLS (`rediss://`), connection pool,
timeouts. The library never builds connections itself, so it follows your
infrastructure's settings exactly.

!!! warning "Set short timeouts"
    Without `socket_connect_timeout` and `socket_timeout`, a Redis that stops answering
    makes every rate-limited request **hang** instead of failing fast. With short
    timeouts, the request is answered according to its policy's `on_cache_failure`
    within half a second (see [Storage outages](outages.md)).

## Redis Cluster

Pass a cluster client instead:

```python
client = redis.RedisCluster.from_url(
    "redis://cluster.internal:6379",
    socket_connect_timeout=0.5,
    socket_timeout=0.5,
)
limiter = RateLimiter(RedisStorage(client), "shop-prod")
```

Every key of one request carries the same hash tag (the endpoint, or the budget), so
they all live on one node and one script can check them atomically.

## What runs on the server

- **One Lua script per request** checks every policy and records the request, all or
  nothing. No other request can run in between, so limits hold exactly, even under
  heavy concurrency.
- **The clock is Redis's own** (`TIME`), so servers whose clocks drift apart still
  agree on every window and lock.
- **Everything expires by itself.** Counters expire with their window, locks with their
  duration, strikes with their forgiveness time. No cleanup job is needed.

## Versions

| | Minimum |
|---|---|
| Redis server | 6.2 |
| `redis` (the Python client) | 4.3 |

Managed services (AWS ElastiCache, Azure Cache, Google Memorystore, Upstash and others)
work, as long as they support Lua scripts (`EVALSHA`).
