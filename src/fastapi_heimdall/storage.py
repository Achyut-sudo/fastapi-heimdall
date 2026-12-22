from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError
from fastapi_heimdall.policy import Policy

__all__ = [
    "CheckResult",
    "PolicyCheck",
    "Storage",
]


@dataclass(frozen=True, slots=True)
class PolicyCheck :

    policy : Policy
    rule_keys : tuple[str, ...]
    lockout_key : str | None = None
    strikes_key : str | None = None

    def __post_init__(self) :
        if not isinstance(self.policy, Policy) :
            raise HeimdallTypeError(f"policy must be a Policy, got {type(self.policy).__name__}")
        if not isinstance(self.rule_keys, tuple) or any(type(key) is not str for key in self.rule_keys) :
            raise HeimdallTypeError(f"rule_keys must be a tuple of str, got {self.rule_keys!r}")
        if len(self.rule_keys) != len(self.policy.rules) :
            raise HeimdallValueError(
                f"policy {self.policy.name!r} has {len(self.policy.rules)} rule(s) but "
                f"{len(self.rule_keys)} rule key(s) were given"
            )
        for label, key in (("lockout_key", self.lockout_key), ("strikes_key", self.strikes_key)) :
            if key is not None and type(key) is not str :
                raise HeimdallTypeError(f"{label} must be a str or None, got {key!r}")


@dataclass(frozen=True, slots=True)
class CheckResult :

    allowed : bool
    retry_after : int | None = None

    def __post_init__(self) :
        if type(self.allowed) is not bool :
            raise HeimdallTypeError(f"allowed must be a bool, got {self.allowed!r}")
        if self.retry_after is not None :
            if type(self.retry_after) is not int :
                raise HeimdallTypeError(f"retry_after must be an int or None, got {self.retry_after!r}")
            if self.retry_after <= 0 :
                raise HeimdallValueError(f"retry_after must be positive, got {self.retry_after}")
            if self.allowed :
                raise HeimdallValueError("retry_after is only reported for a rejected request")


@runtime_checkable
class Storage(Protocol) :

    async def check_and_record(self, checks : Sequence[PolicyCheck], request_id : str) -> CheckResult : ...

    # async def refund(self, checks : Sequence[PolicyCheck], request_id : str) -> None : ...

    # async def reset(self, checks : Sequence[PolicyCheck]) -> None : ...

    async def settle(self,checks : Sequence[PolicyCheck], request_id : str, refund : bool , checks : Sequence[PolicyCheck] ) -> None : ...

    async def unlock(self, keys : Sequence[str]) -> None : ...

    async def flush(self, prefix : str) -> None : ...


_STORAGE_METHODS = ("check_and_record","settle" , "unlock", "flush")    # removed "refund", "reset"


def _missing_members(obj : object) -> list[str] :
    return [method for method in _STORAGE_METHODS if not callable(getattr(obj, method, None))]


def is_storage(obj : object) -> bool :
    return not _missing_members(obj)


def check_storage(obj : object) -> None :
    missing = _missing_members(obj)
    if missing :
        raise HeimdallTypeError(
            f"storage must implement the Storage interface ({', '.join(_STORAGE_METHODS)}); "
            f"{type(obj).__name__} is missing {', '.join(missing)}"
        )
