from fastapi_heimdall.actions.actions import Action, Lockout, LockoutAction, RandomLockout, Reject
from fastapi_heimdall.actions.escalation import (
    EscalatingLockout,
    EscalatingLockoutMode,
    ExponentialLockoutMode,
    LinearLockoutMode,
    LockoutMode,
)

type OnLimitExceeded = Reject | Lockout | RandomLockout | EscalatingLockout

__all__ = [
    "Action",
    "EscalatingLockout",
    "EscalatingLockoutMode",
    "ExponentialLockoutMode",
    "LinearLockoutMode",
    "Lockout",
    "LockoutAction",
    "LockoutMode",
    "OnLimitExceeded",
    "RandomLockout",
    "Reject",
]

for _public in (
    Action,
    EscalatingLockout,
    EscalatingLockoutMode,
    ExponentialLockoutMode,
    LinearLockoutMode,
    Lockout,
    LockoutAction,
    RandomLockout,
    Reject,
) :
    _public.__module__ = __name__
del _public
