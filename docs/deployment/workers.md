# Several workers and servers

A FastAPI app in production usually runs several worker processes:

```console
$ fastapi run main.py --workers 4
```

Each worker is a separate process, with its own memory.

## InMemoryStorage counts per process

With `InMemoryStorage`, each worker keeps **its own** counters. A limit of 10 per minute
then really allows 10 per minute **per worker**: 40 with four workers, more with several
servers, and the exact number depends on which worker each request happens to reach.

`InMemoryStorage` is meant for development, tests and single-process apps. Its counters
are also lost on every restart.

## RedisStorage counts once

With `RedisStorage`, every worker on every server reads and writes the same counters,
atomically. Sixty simultaneous requests against a limit of 10 get exactly 10 through,
whichever workers they reach.

```python
import redis.asyncio as redis

from fastapi_heimdall import RateLimiter
from fastapi_heimdall.storage import RedisStorage

client = redis.Redis.from_url("redis://redis.internal:6379/0", socket_connect_timeout=0.5, socket_timeout=0.5)
limiter = RateLimiter(RedisStorage(client), "shop-prod")
```

Create the limiter at import time, as in the examples: each worker creates its own
limiter object, and they all share the counters through Redis.

## Same configuration everywhere

All workers and servers must use the **same configuration** (prefix, policies,
identities), which is the case when they run the same code. Two versions running side
by side during a rolling deploy share counters as long as their keys are the same; see
[Keys and prefixes](keys.md) for what changes a key.
