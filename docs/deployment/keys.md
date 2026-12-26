# Keys and prefixes

## What a key looks like

Every counter, lock and strike count is one storage key:

```
shop-prod:{765e9ba89ff5}:r[header.x-api-key]|r[ip]:b9b799995ee2424f:minute
└── prefix ┘└── scope ───┘└── identity kinds and names ─┘└── hash ──────┘└ suffix
```

| Part | Meaning |
|---|---|
| prefix | The limiter's prefix. |
| scope | A code for the endpoint's HTTP method and path template, or `budget[<name>]` for a budget. In braces: it is the Redis Cluster hash tag. |
| identity | The kinds and names of the policy's identity (`r` = read from the request). |
| hash | A hash of the identity's **values**: raw values (IPs, emails, tokens) never reach the storage. |
| suffix | `minute`, `hour`, `day`, `lockout` or `strikes`. |

With `RateLimiter(..., long_keys=True)`, the kinds are spelled out
(`request_based[ip]`), which is easier to read while debugging.

## One prefix per service and environment

The prefix keeps services apart. Use one per service **and** environment:

```python
RateLimiter(storage, "shop-prod")
RateLimiter(storage, "shop-staging")
RateLimiter(storage, "billing-prod")
```

Two services with the same prefix and the same paths would share counters. Two
environments sharing one Redis with the same prefix would rate limit each other.

## What changes a key

Changing any part of a key starts fresh counters: the old keys are simply no longer used,
and expire on their own. Before a deploy, check whether you change one of these:

| Change | Effect |
|---|---|
| the prefix, or `long_keys` | every counter, lock and strike starts again |
| an endpoint's path (or a router prefix), or its HTTP method | that endpoint's counters start again |
| a budget's name | that budget's counters start again |
| a policy's identity (another header, another combination) | that policy's counters start again |

These **don't** change any key, so the counts carry on:

- a rule's limit (`MinuteRule(5)` → `MinuteRule(10)`);
- a policy's action, its name, `reset_on_success` or `on_cache_failure`;
- `count` and `failure_statuses`.

A new rule window (adding an `HourRule`) starts empty; the existing windows keep their
counts.

!!! note "Each method counts separately"
    The scope is the HTTP method **and** the path template, so `GET /items` and
    `POST /items` keep separate counters, even when their policies use the same
    identity. A single route that serves several methods
    (`@app.api_route("/search", methods=["GET", "POST"])`) counts each method
    separately too. To count several endpoints or methods together, use a
    [shared budget](../tutorial/budgets.md): a budget is one ledger for everything
    that uses it.

## Clearing keys

For development and tests, delete every key of a prefix:

```python
await storage.flush("shop-dev")
```

It scans for the keys and deletes them in batches. It isn't atomic, and on a busy
production Redis it is slow: don't use it as a routine operation in production.
