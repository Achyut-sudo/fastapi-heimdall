# `fastapi_heimdall.errors`

All library errors derive from `fastapi_heimdall.errors.HeimdallError`.

## At request time

| Error | Default response | When |
|---|---|---|
| `RateLimitedError` | 429 `rate_limited`, `Retry-After` if locked | A policy rejected the request. Has `retry_after` (`int` or `None`). |
| `MissingIdentity` | 401 `identity_missing` | An identity's value is absent. |
| `StorageUnavailableError` | 503 `service_unavailable` | The storage is down and a policy is `FAIL_CLOSED`. Has `reason`. |
| `IdentityResolverError` | 500 | A custom resolver failed or returned no value. |
| `ExemptResolverError` | 500 | An `exempt` function failed or returned something other than a `bool`. |

Register your own handler for any of the first three **before** `bind(app)` to change
the response.

## At configuration time

| Error | Raised when |
|---|---|
| `HeimdallTypeError`, `HeimdallValueError` | An argument has the wrong type or value. Also subclasses of `TypeError` / `ValueError`. |
| `HeimdallRuntimeError` | The library is used in the wrong order (for example, configuring after bind), or `bind` found problems. Also a `RuntimeError`. |
| `RuleCountError`, `DuplicateWindowError` | A policy has no rules, more than 3, or two for one window. |
| `EmptyPolicySetError`, `PolicyCountError` | An endpoint or budget has no policies, or more than 5. |
| `DuplicateIdentityError`, `DuplicatePolicyNameError`, `IdentityKeyClashError` | Two policies of one endpoint or budget would share counters or names. |
| `IdentityComponentCountError`, `DuplicateComponentError`, `DuplicateComponentNameError` | A combined identity has more than 5 parts, or the same part twice. |
| `SharedIdentityResetError` | `reset_on_success` on an identity that is entirely shared. |
| `ClaimedIdentityLockoutError` | A lockout on an identity that is entirely claimed. |
| `InvalidFailureStatusError` | A failure status is not a 4xx code, or none is given with `FAILURES`. |
| `InvalidIdentityResolverError` | A resolver is not usable as one. |
| `DuplicateBudgetNameError`, `UnknownBudgetError` | Two budgets share a name, or a budget name is unknown. |
| `UnboundEndpointError` | A rate-limited endpoint was never found by `bind`. |
