from abc import ABC 
from dataclasses import dataclass
from typing import ClassVar


from fastapi_heimdall.actions import Action
from fastapi_heimdall.actions import EscalatingLockout
from fastapi_heimdall.actions import LockoutAction
from fastapi_heimdall.actions import Reject
from fastapi_heimdall.enums import ActionKind
from fastapi_heimdall.enums import _PolicyKeyOrders
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError
from fastapi_heimdall.identity.context import IdentityContext
from fastapi_heimdall.keys import PolicyKeys
from fastapi_heimdall.limits import _Limit
from fastapi_heimdall.limits import _Route
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.rules import Rule
from fastapi_heimdall.settings import KeySettings
from fastapi_heimdall.windows import Window


__all__ = [
    "ActionKind",
    "CheckResult",
    "DayRuleCheck",
    "DayRuleCheckResult",
    "EscalateActionCheck",
    "EscalateActionCheckResult",
    "HourRuleCheck",
    "HourRuleCheckResult",
    "LockoutActionCheck",
    "LockoutActionCheckResult",
    "MinuteRuleCheck",
    "MinuteRuleCheckResult",
    "PolicyCheck",
    "PolicyCheckResult",
    "RejectActionCheck",
    "RejectActionCheckResult",
]


def _is_positive_int(value : object) -> bool :
    return type(value) is int and value > 0

# to be deleted 

# @dataclass(frozen=True, slots=True)
# class RuleCheck :

#     key : str
#     limit : int
#     window : int

#     def __post_init__(self) :
#         if type(self.key) is not str or not self.key :
#             raise HeimdallTypeError(f"rule key must be a non-empty str, got {self.key!r}")
#         if not _is_positive_int(self.limit) :
#             raise HeimdallValueError(f"rule {self.key!r}: limit must be a positive int, got {self.limit!r}")
#         if not _is_positive_int(self.window) :
#             raise HeimdallValueError(f"rule {self.key!r}: window must be a positive number of seconds, got {self.window!r}")


@dataclass(frozen=True, slots=True)
class _RuleCheck(ABC):

    limit : int
    _lookup_key : ClassVar[_PolicyKeyOrders]
    _window : ClassVar[Window]

    def __post_init__(self) :
        if type(self) is _RuleCheck :
            raise HeimdallTypeError("_RuleCheck is a base class; use MinuteRuleCheck, HourRuleCheck or DayRuleCheck")
        if not _is_positive_int(self.limit) :
            raise HeimdallValueError(f"{type(self).__name__}: limit must be a positive int, got {self.limit!r}")

    @property
    def window(self) -> int :
        return self._window.seconds


@dataclass(frozen=True, slots=True)
class MinuteRuleCheck(_RuleCheck):

    _lookup_key : ClassVar[_PolicyKeyOrders] = _PolicyKeyOrders.MINUTE_RULE
    _window : ClassVar[Window] = Window.MINUTE


@dataclass(frozen=True, slots=True)
class HourRuleCheck(_RuleCheck):

    _lookup_key : ClassVar[_PolicyKeyOrders] = _PolicyKeyOrders.HOUR_RULE
    _window : ClassVar[Window] = Window.HOUR


@dataclass(frozen=True, slots=True)
class DayRuleCheck(_RuleCheck):

    _lookup_key : ClassVar[_PolicyKeyOrders] = _PolicyKeyOrders.DAY_RULE
    _window : ClassVar[Window] = Window.DAY


@dataclass(frozen=True, slots=True)
class _ActionCheck(ABC) :

    _kind : ClassVar[ActionKind]
    _key_lookups : ClassVar[tuple[_PolicyKeyOrders, ...]]

    def __post_init__(self) :
        if type(self) is _ActionCheck :
            raise HeimdallTypeError(
                "_ActionCheck is a base class; use RejectActionCheck, LockoutActionCheck or EscalateActionCheck"
            )

    @property
    def kind(self) -> ActionKind :
        return self._kind

    def _check_report_retry_after(self, value : object) -> None :
        if type(value) is not bool :
            raise HeimdallTypeError(f"{type(self).__name__}: report_retry_after must be a bool, got {value!r}")

    def _check_durations(self, durations : object) -> None :
        if not isinstance(durations, tuple) or not durations or not all(_is_positive_int(d) for d in durations) :
            raise HeimdallTypeError(
                f"{type(self).__name__}: durations must be a non-empty tuple of positive ints, got {durations!r}"
            )


@dataclass(frozen=True, slots=True)
class RejectActionCheck(_ActionCheck) :

    _kind : ClassVar[ActionKind] = ActionKind.REJECT
    _key_lookups : ClassVar[tuple[_PolicyKeyOrders, ...]] = ()


@dataclass(frozen=True, slots=True)
class LockoutActionCheck(_ActionCheck) :

    durations : tuple[int, ...]
    report_retry_after : bool = True

    _kind : ClassVar[ActionKind] = ActionKind.LOCKOUT
    _key_lookups : ClassVar[tuple[_PolicyKeyOrders, ...]] = (_PolicyKeyOrders.LOCKOUT,)

    def __post_init__(self) :
        super(LockoutActionCheck, self).__post_init__()
        self._check_durations(self.durations)
        if len(self.durations) != 1 :
            raise HeimdallValueError(
                f"LockoutActionCheck: durations must hold exactly one duration, got {len(self.durations)}"
            )
        self._check_report_retry_after(self.report_retry_after)


@dataclass(frozen=True, slots=True)
class EscalateActionCheck(_ActionCheck) :

    durations : tuple[int, ...]
    reset_after : int
    report_retry_after : bool = True

    _kind : ClassVar[ActionKind] = ActionKind.ESCALATE
    _key_lookups : ClassVar[tuple[_PolicyKeyOrders, ...]] = (_PolicyKeyOrders.LOCKOUT, _PolicyKeyOrders.STRIKE)

    def __post_init__(self) :
        super(EscalateActionCheck, self).__post_init__()
        self._check_durations(self.durations)
        if not _is_positive_int(self.reset_after) :
            raise HeimdallValueError(f"EscalateActionCheck: reset_after must be a positive int, got {self.reset_after!r}")
        self._check_report_retry_after(self.report_retry_after)


# to be deleted 


# @dataclass(frozen=True, slots=True)
# class ActionCheck :

#     kind : ActionKind
#     lockout_key : str | None = None
#     strikes_key : str | None = None
#     durations : tuple[int, ...] = ()
#     report_retry_after : bool = True
#     reset_after : int | None = None

#     def __post_init__(self) :
#         if not isinstance(self.kind, ActionKind) :
#             raise HeimdallTypeError(f"action kind must be an ActionKind, got {self.kind!r}")
#         if type(self.report_retry_after) is not bool :
#             raise HeimdallTypeError(f"report_retry_after must be a bool, got {self.report_retry_after!r}")
#         if not isinstance(self.durations, tuple) or not all(_is_positive_int(duration) for duration in self.durations) :
#             raise HeimdallTypeError(f"durations must be a tuple of positive ints, got {self.durations!r}")
#         for label, key in (("lockout_key", self.lockout_key), ("strikes_key", self.strikes_key)) :
#             if key is not None and (type(key) is not str or not key) :
#                 raise HeimdallTypeError(f"{label} must be a non-empty str or None, got {key!r}")
#         if self.reset_after is not None and not _is_positive_int(self.reset_after) :
#             raise HeimdallValueError(f"reset_after must be a positive int or None, got {self.reset_after!r}")

#         match self.kind :
#             case ActionKind.REJECT :
#                 if self.lockout_key is not None or self.strikes_key is not None or self.durations or self.reset_after is not None :
#                     raise HeimdallValueError("a reject action has no lockout key, strikes key, durations or reset_after")
#             case ActionKind.LOCKOUT :
#                 if self.lockout_key is None or self.strikes_key is not None or len(self.durations) != 1 or self.reset_after is not None :
#                     raise HeimdallValueError(
#                         "a lockout action needs a lockout key and exactly one duration, and has no strikes key or reset_after"
#                     )
#             case ActionKind.ESCALATE :
#                 if self.lockout_key is None or self.strikes_key is None or not self.durations or self.reset_after is None :
#                     raise HeimdallValueError(
#                         "an escalate action needs a lockout key, a strikes key, at least one duration and reset_after"
#                     )


_RULE_CHECKS : dict[Window, type[_RuleCheck]] = {
    Window.MINUTE : MinuteRuleCheck,
    Window.HOUR : HourRuleCheck,
    Window.DAY : DayRuleCheck,
}


def _rule_check(rule : Rule) -> _RuleCheck :
    rule_check = _RULE_CHECKS.get(rule.window)
    if rule_check is None :
        raise HeimdallTypeError(f"unsupported rule window {rule.window!r}")
    return rule_check(rule.limit)


def _action_check(action : Action) -> _ActionCheck :
    if isinstance(action, Reject) :
        return RejectActionCheck()
    if isinstance(action, EscalatingLockout) :
        return EscalateActionCheck(
            durations=tuple(action.durations()),
            reset_after=action.reset_after,
            report_retry_after=action.report_retry_after,
        )
    if isinstance(action, LockoutAction) :
        return LockoutActionCheck(
            durations=tuple(action.durations()),
            report_retry_after=action.report_retry_after,
        )
    raise HeimdallTypeError(f"unsupported action {type(action).__name__}")


@dataclass(frozen=True, slots=True)
class PolicyCheck :

    name : str 
    keys : PolicyKeys
    rules : tuple[_RuleCheck, ...]
    action : _ActionCheck
    reset_on_success : bool = False

    def __post_init__(self) :

        if type(self.name) is not str or not self.name :
            raise HeimdallTypeError(f"PolicyCheck: name must be a non-empty str, got {self.name!r}")

        if not isinstance(self.keys, PolicyKeys) :
            raise HeimdallTypeError(f"keys must be a PolicyKeys, got {type(self.keys).__name__}")
        if not isinstance(self.rules, tuple) or not all(isinstance(rule, _RuleCheck) for rule in self.rules) :
            raise HeimdallTypeError(f"rules must be a tuple of rule checks, got {self.rules!r}")
        if not self.rules :
            raise HeimdallValueError("a policy check needs at least one rule")
        windows = [type(rule).__name__ for rule in self.rules]
        if len(set(windows)) != len(windows) :
            raise HeimdallValueError(f"a policy check has at most one rule per window, got {windows}")
        if not isinstance(self.action, _ActionCheck) :
            raise HeimdallTypeError(f"action must be an action check, got {type(self.action).__name__}")
        if type(self.reset_on_success) is not bool :
            raise HeimdallTypeError(f"reset_on_success must be a bool, got {self.reset_on_success!r}")

        object.__setattr__(self, "rules", tuple(sorted(self.rules, key=lambda rule : rule._lookup_key.order)))

        expected = {rule._lookup_key for rule in self.rules} | set(self.action._key_lookups)
        present = set(self.keys.keys)
        if expected != present :
            missing = sorted(key.value for key in expected - present)
            unexpected = sorted(key.value for key in present - expected)
            raise HeimdallValueError(
                f"the policy keys do not match the rules and action: missing {missing}, unexpected {unexpected}"
            )

    def rule_key(self, rule : _RuleCheck) -> str :
        if rule not in self.rules :
            raise HeimdallValueError(f"{rule!r} is not a rule of this policy check")
        return self.keys.keys[rule._lookup_key]

    @property
    def rule_keys(self) -> tuple[str, ...] :
        return tuple(self.keys.keys[rule._lookup_key] for rule in self.rules)

    @property
    def rules_with_keys(self) -> tuple[tuple[_RuleCheck, str], ...] :
        return tuple((rule, self.keys.keys[rule._lookup_key]) for rule in self.rules)

    @property
    def lockout_key(self) -> str | None :
        return self.keys.lockout

    @property
    def strikes_key(self) -> str | None :
        return self.keys.strikes

    @property
    def script_keys(self) -> tuple[str, ...] :
        return tuple(self.keys.keys[key] for key in sorted(self.keys.keys, key=lambda key : key.order))


    @classmethod
    def new(cls, route : _Route,  key_settings : KeySettings , policy : Policy, limit : _Limit, ctx :IdentityContext) -> PolicyCheck :

        return cls(
            name= policy.name,
            keys=PolicyKeys.new(route, key_settings, policy, limit, ctx),
            rules=tuple(_rule_check(rule) for rule in policy.rules),
            action=_action_check(policy.on_limit_exceeded),
            reset_on_success=policy.reset_on_success,
        )




@dataclass(frozen=True, slots=True)
class _RuleCheckResult(ABC) :

    limit : int
    remaining : int
    reset_after : int
    _window : ClassVar[Window]

    def __post_init__(self) :
        if type(self) is _RuleCheckResult :
            raise HeimdallTypeError(
                "_RuleCheckResult is a base class; use MinuteRuleCheckResult, HourRuleCheckResult or DayRuleCheckResult"
            )
        name = type(self).__name__
        if not _is_positive_int(self.limit) :
            raise HeimdallValueError(f"{name}: limit must be a positive int, got {self.limit!r}")
        if type(self.remaining) is not int or not 0 <= self.remaining <= self.limit :
            raise HeimdallValueError(
                f"{name}: remaining must be an int from 0 to the limit ({self.limit}), got {self.remaining!r}"
            )
        if type(self.reset_after) is not int or self.reset_after < 0 :
            raise HeimdallValueError(f"{name}: reset_after must be a non-negative int of seconds, got {self.reset_after!r}")

    @property
    def window(self) -> int :
        return self._window.seconds

    @property
    def window_enum(self) -> Window :
        return self._window


@dataclass(frozen=True, slots=True)
class MinuteRuleCheckResult(_RuleCheckResult) :

    _window : ClassVar[Window] = Window.MINUTE

@dataclass(frozen=True, slots=True)
class HourRuleCheckResult(_RuleCheckResult) :

    _window : ClassVar[Window] = Window.HOUR


@dataclass(frozen=True, slots=True)
class DayRuleCheckResult(_RuleCheckResult) :

    _window : ClassVar[Window] = Window.DAY


@dataclass(frozen=True, slots=True)
class _ActionCheckResult(ABC) :

    _kind : ClassVar[ActionKind]

    def __post_init__(self) :
        if type(self) is _ActionCheckResult :
            raise HeimdallTypeError(
                "_ActionCheckResult is a base class; use RejectActionCheckResult, LockoutActionCheckResult "
                "or EscalateActionCheckResult"
            )

    @property
    def kind(self) -> ActionKind :
        return self._kind

    def _check_locked_for(self, value : object) -> None :
        if type(value) is not int or value < 0 :
            raise HeimdallValueError(f"{type(self).__name__}: locked_for must be a non-negative int of seconds, got {value!r}")


@dataclass(frozen=True, slots=True)
class RejectActionCheckResult(_ActionCheckResult) :

    _kind : ClassVar[ActionKind] = ActionKind.REJECT


@dataclass(frozen=True, slots=True)
class LockoutActionCheckResult(_ActionCheckResult) :

    locked_for : int = 0
    report_retry_after : bool = True

    _kind : ClassVar[ActionKind] = ActionKind.LOCKOUT

    def __post_init__(self) :
        super(LockoutActionCheckResult, self).__post_init__()
        self._check_locked_for(self.locked_for)


@dataclass(frozen=True, slots=True)
class EscalateActionCheckResult(_ActionCheckResult) :

    strikes : int
    locked_for : int = 0
    report_retry_after : bool = True

    _kind : ClassVar[ActionKind] = ActionKind.ESCALATE

    def __post_init__(self) :
        super(EscalateActionCheckResult, self).__post_init__()
        if type(self.strikes) is not int or self.strikes < 0 :
            raise HeimdallValueError(f"EscalateActionCheckResult: strikes must be a non-negative int, got {self.strikes!r}")
        self._check_locked_for(self.locked_for)


@dataclass(frozen=True, slots=True)
class PolicyCheckResult :

    name:  str 
    rules : tuple[_RuleCheckResult, ...]
    action : _ActionCheckResult
    reset_on_success : bool = False

    def __post_init__(self) :
        if type(self.name) is not str or not self.name :
            raise HeimdallTypeError(f"PolicyCheckResult: name must be a non-empty str, got {self.name!r}")

        if not isinstance(self.rules, tuple) or not all(isinstance(rule, _RuleCheckResult) for rule in self.rules) :
            raise HeimdallTypeError(f"PolicyCheckResult: rules must be a tuple of rule check results, got {self.rules!r}")
        if not self.rules :
            raise HeimdallValueError("PolicyCheckResult: needs at least one rule result")

        windows = [type(rule).__name__ for rule in self.rules]
        if len({rule.window_enum for rule in self.rules}) != len(self.rules) :
            raise HeimdallValueError(f"PolicyCheckResult: at most one result per window, got {windows}")

        if not isinstance(self.action, _ActionCheckResult) :
            raise HeimdallTypeError(f"PolicyCheckResult: action must be an action check result, got {type(self.action).__name__}")


_RULE_CHECK_RESULTS : dict[Window, type[_RuleCheckResult]] = {
    Window.MINUTE : MinuteRuleCheckResult,
    Window.HOUR : HourRuleCheckResult,
    Window.DAY : DayRuleCheckResult,
}


def _rule_check_result(rule : _RuleCheck, count : int, reset_after : int) -> _RuleCheckResult :
    return _RULE_CHECK_RESULTS[rule._window](
        limit=rule.limit,
        remaining=max(0, rule.limit - count),
        reset_after=max(0, reset_after),
    )


def _action_check_result(check : PolicyCheck, locked_for : int, strikes : int) -> _ActionCheckResult :
    action = check.action
    if isinstance(action, EscalateActionCheck) :
        return EscalateActionCheckResult(
            strikes=strikes,
            locked_for=locked_for,
            report_retry_after=action.report_retry_after,
        )
    if isinstance(action, LockoutActionCheck) :
        return LockoutActionCheckResult(locked_for=locked_for, report_retry_after=action.report_retry_after)
    return RejectActionCheckResult()


@dataclass(frozen=True, slots=True)
class CheckResult :

    allowed : bool
    policy_check_results : tuple[PolicyCheckResult, ...] = ()

    def __post_init__(self) :
        if type(self.allowed) is not bool :
            raise HeimdallTypeError(f"allowed must be a bool, got {self.allowed!r}")
        if not isinstance(self.policy_check_results, tuple) or not all(
            isinstance(result, PolicyCheckResult) for result in self.policy_check_results
        ) :
            raise HeimdallTypeError(
                f"policy_check_results must be a tuple of PolicyCheckResult, got {self.policy_check_results!r}"
            )
        if self.allowed and self.retry_after is not None :
            raise HeimdallValueError("retry_after is only reported for a rejected request")

    @property
    def action_check_results(self) -> tuple[_ActionCheckResult, ...] :
        return tuple(policy_check_result.action for policy_check_result in self.policy_check_results)

    @property
    def retry_after(self) -> int | None :
        reported = [
            result.locked_for
            for result in self.action_check_results
            if getattr(result, "report_retry_after", False) and result.locked_for > 0
        ]
        return max(reported) if reported else None
