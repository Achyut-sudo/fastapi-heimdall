from dataclasses import dataclass
from typing import NamedTuple

from fastapi_heimdall.checks import CheckResult
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError

__all__ = [
    "PolicyInfo",
    "RateLimitInfo",
    "RuleInfo",
    "Tightest",
]


def _non_negative_int(value : object) -> bool :
    return type(value) is int and value >= 0


@dataclass(frozen=True, slots=True)
class RuleInfo :

    window : int
    limit : int
    remaining : int
    reset : int

    def __post_init__(self) :
        if type(self.window) is not int or self.window <= 0 :
            raise HeimdallValueError(f"RuleInfo: window must be a positive int of seconds, got {self.window!r}")
        if type(self.limit) is not int or self.limit <= 0 :
            raise HeimdallValueError(f"RuleInfo: limit must be a positive int, got {self.limit!r}")
        if not _non_negative_int(self.remaining) or self.remaining > self.limit :
            raise HeimdallValueError(
                f"RuleInfo: remaining must be an int from 0 to the limit ({self.limit}), got {self.remaining!r}"
            )
        if not _non_negative_int(self.reset) :
            raise HeimdallValueError(f"RuleInfo: reset must be a non-negative int of seconds, got {self.reset!r}")


def _tightness(rule : RuleInfo) -> tuple[int, int] :
    # fewest remaining first; on a tie, the longer wait
    return (rule.remaining, -rule.reset)


@dataclass(frozen=True, slots=True)
class PolicyInfo :

    name : str
    rule_infos : tuple[RuleInfo, ...]

    def __post_init__(self) :
        if type(self.name) is not str or not self.name :
            raise HeimdallTypeError(f"PolicyInfo: name must be a non-empty str, got {self.name!r}")
        if not isinstance(self.rule_infos, tuple) or not all(isinstance(rule, RuleInfo) for rule in self.rule_infos) :
            raise HeimdallTypeError(f"PolicyInfo: rule_infos must be a tuple of RuleInfo, got {self.rule_infos!r}")
        if not self.rule_infos :
            raise HeimdallValueError("PolicyInfo: needs at least one rule_info")
        object.__setattr__(self, "rule_infos", tuple(sorted(self.rule_infos, key=_tightness)))


class Tightest(NamedTuple) :

    policy : str
    rule : RuleInfo


@dataclass(frozen=True, slots=True)
class RateLimitInfo :

    policy_infos : tuple[PolicyInfo, ...]

    def __post_init__(self) :
        if not isinstance(self.policy_infos, tuple) or not all(isinstance(policy, PolicyInfo) for policy in self.policy_infos) :
            raise HeimdallTypeError(f"RateLimitInfo: policy_infos must be a tuple of PolicyInfo, got {self.policy_infos!r}")
        if not self.policy_infos :
            raise HeimdallValueError("RateLimitInfo: needs at least one policy_info")
        # sorted once here, so tightest is always policy_infos[0].rule_infos[0]
        object.__setattr__(self, "policy_infos", tuple(sorted(self.policy_infos, key=lambda policy : _tightness(policy.rule_infos[0]))))

    @property
    def tightest(self) -> Tightest :
        policy = self.policy_infos[0]
        return Tightest(policy.name, policy.rule_infos[0])

    @classmethod
    def _from_check_result(cls, result : CheckResult) -> "RateLimitInfo" :
        return cls(
            tuple(
                PolicyInfo(
                    name=policy.name,
                    rule_infos=tuple(
                        RuleInfo(window=rule.window, limit=rule.limit, remaining=rule.remaining, reset=rule.reset_after)
                        for rule in policy.rules
                    ),
                )
                for policy in result.policy_check_results
            )
        )
