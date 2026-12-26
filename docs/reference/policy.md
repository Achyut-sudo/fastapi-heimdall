# `fastapi_heimdall.policy`

## `Policy`

```python title="Signature"
from fastapi_heimdall.actions import Action, Reject
from fastapi_heimdall.identity import Identity
from fastapi_heimdall.policy import OnCacheFailure
from fastapi_heimdall.rules import Rule


class Policy:
    def __init__(
        self,
        key_by: Identity,
        *rules: Rule,
        on_limit_exceeded: Action = Reject(),
        on_cache_failure: OnCacheFailure = OnCacheFailure.FAIL_CLOSED,
        reset_on_success: bool = False,
        name: str | None = None,
    ) -> None: ...
```

| Argument | Meaning |
|---|---|
| `key_by` | The `Identity` to count by. |
| `rules` | 1 to 3 rules, at most one per window (`DuplicateWindowError`, `RuleCountError`). |
| `on_limit_exceeded` | The action when a rule is full. |
| `on_cache_failure` | What to do when the storage is unavailable. |
| `reset_on_success` | After a successful response, clear this policy's counters and strikes (not an active lock). |
| `name` | Identifies the policy in `RateLimitInfo`, logs and errors. Default: the identity's name. |

Refused combinations:

- `reset_on_success=True` with an identity whose every part is **shared**
  (`SharedIdentityResetError`): one caller's success would reset everyone.
- A lockout action with an identity whose every part is **claimed**
  (`ClaimedIdentityLockoutError`): anyone could lock out the owner of a value.

Properties: `key_by`, `rules`, `minute_rule`, `hour_rule`, `day_rule`,
`on_limit_exceeded`, `on_cache_failure`, `reset_on_success`, `name`.

## `OnCacheFailure`

| Member | Meaning |
|---|---|
| `FAIL_CLOSED` (default) | The request is answered with 503. |
| `FAIL_OPEN` | The request is allowed without rate limiting. |

A warning is logged in both cases. When the policies of one endpoint disagree,
`FAIL_CLOSED` wins.
