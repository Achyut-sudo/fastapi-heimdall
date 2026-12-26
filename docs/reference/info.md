# `fastapi_heimdall.info`

An endpoint receives the current usage through a parameter annotated
`RateLimitInfo | None`. Rules:

- The annotation must be exactly `RateLimitInfo | None` (or `Optional[RateLimitInfo]`;
  string annotations work). A plain `RateLimitInfo`, other unions, `Annotated[...]`,
  two such parameters, or a default other than `None` are refused when the decorator is
  applied.
- It must be a normal or keyword-only parameter (not positional-only, `*args` or
  `**kwargs`).
- The value is `None` for an exempt request, a disabled limiter, or `FAIL_OPEN` during a
  storage outage.
- The parameter is not visible to FastAPI (not read from the request, not in OpenAPI).

## `RateLimitInfo`

| Member | Meaning |
|---|---|
| `policy_infos` | A tuple of `PolicyInfo`, sorted tightest first. |
| `tightest` | `Tightest(policy, rule)`: the policy name and the `RuleInfo` that will reject soonest. |

**Tightest** = the fewest `remaining` across all policies; on a tie, the larger `reset`.

## `PolicyInfo(name, rule_infos)`

`rule_infos`: a tuple of `RuleInfo`, sorted tightest first.

## `RuleInfo(window, limit, remaining, reset)`

| Field | Meaning |
|---|---|
| `window` | The window in seconds: 60, 3600 or 86 400. |
| `limit` | Requests allowed per window. |
| `remaining` | Requests left now, including this one already counted. |
| `reset` | Seconds until the oldest counted request leaves the window (a slot frees up). 0 = nothing counted. |

## `Tightest(policy, rule)`

A named tuple: `policy, rule = info.tightest`, or `info.tightest.rule.remaining`.
