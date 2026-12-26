# `fastapi_heimdall.budget`

## `Budget`

```python
Budget(name, *policies, count=CountMode.ALL, failure_statuses={401, 403})
```

A named group of 1 to 5 policies whose counters are shared by every endpoint decorated
with `shared_rate_limit(budget)`. Create each budget **once** and pass the same object
to every endpoint. Properties: `name`, `policies`, `count`, `failure_statuses`,
`on_cache_failure`.

## `CountMode`

| Member | Counts | Refunds |
|---|---|---|
| `ALL` (default) | every response | 5xx |
| `FAILURES` | responses in `failure_statuses` | 5xx and everything else |

A request that a policy rejects (429) is never counted, and neither is an exempt one.
