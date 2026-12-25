import math
import time
from collections import OrderedDict
from collections.abc import Callable

from fastapi_heimdall.checks import CheckResult
from fastapi_heimdall.checks import DayRuleCheckResult
from fastapi_heimdall.checks import EscalateActionCheck
from fastapi_heimdall.checks import EscalateActionCheckResult
from fastapi_heimdall.checks import HourRuleCheckResult
from fastapi_heimdall.checks import LockoutActionCheck
from fastapi_heimdall.checks import LockoutActionCheckResult
from fastapi_heimdall.checks import MinuteRuleCheckResult
from fastapi_heimdall.checks import PolicyCheck
from fastapi_heimdall.checks import PolicyCheckResult
from fastapi_heimdall.checks import RejectActionCheckResult
from fastapi_heimdall.checks import _ActionCheckResult
from fastapi_heimdall.checks import _RuleCheck
from fastapi_heimdall.checks import _RuleCheckResult
from fastapi_heimdall.contants import KeyConstants
from fastapi_heimdall.windows import Window

__all__ = [
    "InMemoryStorage",
]


class InMemoryStorage :

    __slots__ = ("_clock", "_rules", "_locks", "_strikes")

    def __init__(self) -> None :
        self._clock : Callable[[], float] = time.monotonic
        self._rules : dict[str, OrderedDict[str, float]] = {}
        self._locks : dict[str, float] = {}
        self._strikes : dict[str, tuple[int, float]] = {}

    def __repr__(self) -> str :
        return "InMemoryStorage()"

    async def check_and_record(self, checks : tuple[PolicyCheck, ...], request_id : str) -> CheckResult :
        now = self._clock()
        rejected = False
        locked_for : list[int] = []

        for check in checks :
            lock_remaining = self._lock_remaining(check.lockout_key, now)
            if lock_remaining is not None :
                rejected = True
                locked_for.append(math.ceil(lock_remaining))
                continue

            if not self._any_rule_full(check, now) :
                locked_for.append(0)
                continue

            rejected = True
            duration = self._apply_action(check, now)
            locked_for.append(0 if duration is None else math.ceil(duration))

        policy_check_results = []
        for check, policy_locked_for in zip(checks, locked_for, strict=True) :
            rule_check_results = []
            for rule in check.rules :
                rule_key = check.rule_key(rule)
                oldest_entry, entries = self._get_current_oldest(rule, rule_key, now, add_key=not rejected)

                if not rejected :
                    entries[request_id] = now
                    if oldest_entry is None :
                        oldest_entry = now

                rule_check_results.append(
                    self._build_rule_check_result(
                        rule=rule,
                        now=now,
                        crnt_oldest=oldest_entry,
                        entries=entries,
                    )
                )

            policy_check_results.append(
                PolicyCheckResult(
                    name=check.name,
                    rules=tuple(rule_check_results),
                    action=self._build_action_check_result(check, policy_locked_for, now),
                    reset_on_success=check.reset_on_success,
                )
            )

        return CheckResult(not rejected, tuple(policy_check_results))

    def _build_rule_check_result(
        self,
        rule : _RuleCheck,
        now : float,
        crnt_oldest : float | None,
        entries : OrderedDict[str, float] | None,
    ) -> _RuleCheckResult :

        return_class = None
        match(rule._window) :

            case(Window.MINUTE) :
                return_class = MinuteRuleCheckResult
            case(Window.HOUR) :
                return_class = HourRuleCheckResult
            case(Window.DAY) :
                return_class = DayRuleCheckResult

        count = len(entries) if entries else 0
        return return_class(
            limit = rule.limit,
            remaining= max(0, rule.limit - count),
            reset_after= 0 if crnt_oldest is None else max(0, math.ceil(crnt_oldest + rule.window - now)),
        )

    def _build_action_check_result(self, check : PolicyCheck, locked_for : int, now : float) -> _ActionCheckResult :

        match(check.action) :

            case(EscalateActionCheck()) :
                return EscalateActionCheckResult(
                    strikes=self._strike_count(check.strikes_key, now),
                    locked_for=locked_for,
                    report_retry_after=check.action.report_retry_after,
                )

            case(LockoutActionCheck()) :
                return LockoutActionCheckResult(
                    locked_for=locked_for,
                    report_retry_after=check.action.report_retry_after,
                )

        return RejectActionCheckResult()

    async def settle(
        self,
        checks : tuple[PolicyCheck, ...],
        request_id : str,
        *,
        refund : bool,
        reset : tuple[PolicyCheck, ...],
    ) -> None :
        if refund :
            for check in checks :
                for key in (check.rule_key(rule) for rule in check.rules) :
                    entries = self._rules.get(key)
                    if entries is None :
                        continue
                    entries.pop(request_id, None)
                    if not entries :
                        del self._rules[key]

        for check in reset :
            for key in (check.rule_key(rule) for rule in check.rules) :
                self._rules.pop(key, None)
            if check.strikes_key is not None :
                self._strikes.pop(check.strikes_key, None)

    async def unlock(self, keys : tuple[str, ...]) -> None :
        for key in keys :
            self._locks.pop(key, None)
            self._strikes.pop(key, None)

    async def flush(self, prefix : str) -> None :
        start = prefix + KeyConstants.JOINER
        for store in (self._rules, self._locks, self._strikes) :
            for key in [key for key in store if key.startswith(start)] :
                del store[key]

    def _lock_remaining(self, lockout_key : str | None, now : float) -> float | None :
        if lockout_key is None :
            return None
        expires = self._locks.get(lockout_key)
        if expires is None :
            return None
        if expires <= now :
            del self._locks[lockout_key]
            return None
        return expires - now

    def _get_current_oldest(
        self,
        rule : _RuleCheck,
        rule_key : str,
        now : float,
        add_key : bool = False,
    ) -> tuple[float | None, OrderedDict[str, float] | None] :
        entries = self._rules.get(rule_key)
        if entries is None :
            if add_key :
                entries = self._rules.setdefault(rule_key, OrderedDict())
            return None, entries

        oldest_allowed = now - rule.window
        while entries and next(iter(entries.values())) <= oldest_allowed :
            entries.popitem(last=False)

        if not entries and not add_key :
            del self._rules[rule_key]
            return None, None

        crnt_oldest = next(iter(entries.values())) if entries else None
        return crnt_oldest, entries

    def _any_rule_full(self, check : PolicyCheck, now : float) -> bool :
        full = False
        for rule in check.rules :
            _, entries = self._get_current_oldest(rule, check.rule_key(rule), now)
            if entries and len(entries) >= rule.limit :
                full = True
        return full

    def _apply_action(self, check : PolicyCheck, now : float) -> float | None :
        action = check.action
        if isinstance(action, EscalateActionCheck) :
            strikes = self._strike_count(check.strikes_key, now)
            strikes = min(strikes + 1, len(action.durations))
            duration = action.durations[strikes - 1]
            self._locks[check.lockout_key] = now + duration
            self._strikes[check.strikes_key] = (strikes, now + duration + action.reset_after)
            return duration
        if isinstance(action, LockoutActionCheck) :
            duration = action.durations[0]
            self._locks[check.lockout_key] = now + duration
            return duration
        return None

    def _strike_count(self, strikes_key : str, now : float) -> int :
        stored = self._strikes.get(strikes_key)
        if stored is None :
            return 0
        count, expires = stored
        if expires <= now :
            del self._strikes[strikes_key]
            return 0
        return count
