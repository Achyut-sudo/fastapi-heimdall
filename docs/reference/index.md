# API reference

Every public name has one import path. The package root exports only `RateLimiter` and
`bind`; everything else lives in a namespace module:

| Module | Names |
|---|---|
| [`fastapi_heimdall`](limiter.md) | `RateLimiter`, `bind` |
| [`fastapi_heimdall.policy`](policy.md) | `Policy`, `OnCacheFailure` |
| [`fastapi_heimdall.rules`](rules.md) | `MinuteRule`, `HourRule`, `DayRule`, `Rule`, `Window` |
| [`fastapi_heimdall.identity`](identity.md) | `IP`, `Identity`, `IdentityContext` |
| [`fastapi_heimdall.actions`](actions.md) | `Reject`, `Lockout`, `RandomLockout`, `EscalatingLockout`, `LinearLockoutMode`, `ExponentialLockoutMode`, and the base classes `Action`, `LockoutAction`, `EscalatingLockoutMode` |
| [`fastapi_heimdall.budget`](budget.md) | `Budget`, `CountMode` |
| [`fastapi_heimdall.storage`](storage.md) | `RedisStorage`, `InMemoryStorage`, `Storage`, `check_storage`, `is_storage` |
| [`fastapi_heimdall.info`](info.md) | `RateLimitInfo`, `PolicyInfo`, `RuleInfo`, `Tightest` |
| [`fastapi_heimdall.errors`](errors.md) | every error class (see [errors](errors.md)) |

All configuration objects are immutable and validated when they are created: a wrong
argument fails at import time or when `bind` runs, never on the first request.

The storage key format is described in [Keys and prefixes](../deployment/keys.md).
