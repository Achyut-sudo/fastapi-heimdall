# `fastapi_heimdall.storage`

## `RedisStorage(client)`

`client` is a `redis.asyncio.Redis` or `redis.asyncio.RedisCluster` that you create and
configure. Requires Redis 6.2+.

- Each check is one Lua script; all keys of one request share one Cluster hash slot.
- The time comes from the Redis server, so every app server uses the same clock.
- Connection errors and timeouts become `StorageUnavailableError` (handled by
  `on_cache_failure`). Set `socket_connect_timeout` and `socket_timeout` on the client.
- `repr()` shows the host, port and db, never a password.

## `InMemoryStorage()`

Counters in the process's memory: for development, tests and single-process apps. Each
worker process counts separately, and everything is lost on restart. Expired entries
are removed when their key is next used.

## `Storage` (protocol)

Implement these four async methods to write your own storage:

| Method | Purpose |
|---|---|
| `check_and_record(checks, request_id) -> CheckResult` | Check every policy and record the request, atomically (all or nothing). |
| `settle(checks, request_id, *, refund, reset)` | After the response: remove the request (refund) and/or clear the given policies (reset). |
| `unlock(keys)` | Delete the given keys. |
| `flush(prefix)` | Delete every key starting with `prefix`. For tests and development. |

Raise `StorageUnavailableError` for real outages only. The shapes of `checks` and
`CheckResult` are in `fastapi_heimdall.checks`. `is_storage(obj)` tells whether an
object implements the protocol; `check_storage(obj)` raises if it doesn't.
