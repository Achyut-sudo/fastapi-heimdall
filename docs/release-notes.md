# Release notes

## 0.1.0

The first release.

### Features

- `RateLimiter` with `rate_limit` (per endpoint) and `shared_rate_limit` (budgets shared
  by several endpoints), and `bind(app)` to connect them to an app.
- Policies with up to three sliding-window rules (per minute, hour and day) and up to
  five policies per endpoint or budget.
- Identities: `IP`, headers, cookies, `Authorization` credentials, path and query
  parameters, body model fields, endpoint arguments (including dependencies), custom
  resolvers, and combinations with `|`.
- Actions: `Reject`, `Lockout`, `RandomLockout`, and `EscalatingLockout` (linear or
  exponential, with forgiveness and jitter).
- Counting modes: every request, or only failure statuses; server errors are always
  refunded; `reset_on_success` per policy.
- `RateLimitInfo`: the current usage, injected into endpoints that ask for it.
- Storages: `RedisStorage` (one atomic Lua script per request, Redis Cluster supported)
  and `InMemoryStorage`.
- Storage outages: `FAIL_CLOSED` (503) or `FAIL_OPEN` per policy.
- Default error responses (429, 401, 503), replaceable with your own handlers, also in
  mounted apps.
- Startup checks for unsafe or inconsistent configurations.

### Requirements

- Python 3.14+, FastAPI 0.100+, `redis` 4.3+, Redis server 6.2+.
