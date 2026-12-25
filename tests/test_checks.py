from types import MappingProxyType

import pytest
from fastapi.routing import APIRoute
from starlette.requests import Request

from fastapi_heimdall import RateLimiter
from fastapi_heimdall.actions import EscalatingLockout, ExponentialLockoutMode, Lockout, RandomLockout
from fastapi_heimdall.budget import Budget
from fastapi_heimdall.checks import (
    CheckResult,
    DayRuleCheck,
    EscalateActionCheck,
    HourRuleCheck,
    LockoutActionCheck,
    MinuteRuleCheck,
    PolicyCheck,
    RejectActionCheck,
    _action_check,
    _ActionCheck,
    _RuleCheck,
)
from fastapi_heimdall.enums import ActionKind, _PoliyKeyOrders
from fastapi_heimdall.identity import IP, Identity, IdentityContext
from fastapi_heimdall.keys import PolicyKeys
from fastapi_heimdall.limits import _EndpointLimit, _Route, _SharedLimit
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.policy_set import PolicySet
from fastapi_heimdall.rules import DayRule, HourRule, MinuteRule
from fastapi_heimdall.settings import KeySettings

ESCALATING = EscalatingLockout(base=60, mode=ExponentialLockoutMode(2), max=480, reset_after=3600)
USER = Identity.from_header("X-User", shared=False, claimed=False)


class FakeStorage:
    async def check_and_record(self, checks, request_id):
        return CheckResult(True)

    async def settle(self, checks, request_id, *, refund, reset): ...

    async def unlock(self, keys): ...

    async def flush(self, prefix): ...


def policy_keys(*parts):
    return PolicyKeys(MappingProxyType({_PoliyKeyOrders[part]: f"rl:s:{{t}}:{part.lower()}" for part in parts}))


def context():
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/login",
            "headers": [(b"x-user", b"alice")],
            "client": ("1.2.3.4", 5000),
            "query_string": b"",
            "path_params": {},
        }
    )
    return IdentityContext(request=request, endpoint_kwargs={}, route_path="/login")


async def endpoint(): ...


ROUTE = _Route("/login", "POST")


def endpoint_limit(policy):
    limit = _EndpointLimit(RateLimiter(FakeStorage()), endpoint, PolicySet(policy))
    limit.add_routes("/login", APIRoute("/login", endpoint, methods=["POST"]))
    return limit


class TestRuleChecks:
    @pytest.mark.parametrize(
        ("cls", "window", "lookup"),
        [
            (MinuteRuleCheck, 60, _PoliyKeyOrders.MINUTE_RULE),
            (HourRuleCheck, 3600, _PoliyKeyOrders.HOUR_RULE),
            (DayRuleCheck, 86400, _PoliyKeyOrders.DAY_RULE),
        ],
    )
    def test_window_and_lookup(self, cls, window, lookup):
        rule = cls(5)
        assert rule.limit == 5
        assert rule.window == window
        assert rule._lookup_key is lookup

    def test_base_class_is_refused(self):
        with pytest.raises(TypeError, match="_RuleCheck is a base class"):
            _RuleCheck(5)

    @pytest.mark.parametrize("limit", [0, -1, 1.5, True, "5"])
    def test_limit_must_be_a_positive_int(self, limit):
        with pytest.raises(ValueError, match="MinuteRuleCheck: limit must be a positive int"):
            MinuteRuleCheck(limit)

    def test_is_frozen_and_slotted(self):
        rule = MinuteRuleCheck(5)
        assert not hasattr(rule, "__dict__")
        with pytest.raises(AttributeError):
            rule.limit = 10


class TestActionChecks:
    def test_kinds(self):
        assert RejectActionCheck().kind is ActionKind.REJECT
        assert LockoutActionCheck((60,)).kind is ActionKind.LOCKOUT
        assert EscalateActionCheck((60, 120), 3600).kind is ActionKind.ESCALATE

    def test_fields(self):
        lockout = LockoutActionCheck((900,), report_retry_after=False)
        assert (lockout.durations, lockout.report_retry_after) == ((900,), False)
        escalate = EscalateActionCheck((60, 120), 3600)
        assert (escalate.durations, escalate.reset_after, escalate.report_retry_after) == ((60, 120), 3600, True)

    def test_base_class_is_refused(self):
        with pytest.raises(TypeError, match="_ActionCheck is a base class"):
            _ActionCheck()

    @pytest.mark.parametrize("durations", [(), [60], (0,), (-5,), (1.5,), (True,)])
    def test_durations_must_be_a_non_empty_tuple_of_positive_ints(self, durations):
        with pytest.raises(TypeError, match="durations must be a non-empty tuple of positive ints"):
            LockoutActionCheck(durations)
        with pytest.raises(TypeError, match="durations must be a non-empty tuple of positive ints"):
            EscalateActionCheck(durations, 3600)

    def test_lockout_has_exactly_one_duration(self):
        with pytest.raises(ValueError, match="exactly one duration, got 2"):
            LockoutActionCheck((60, 120))

    @pytest.mark.parametrize("value", [1, "yes", None])
    def test_report_retry_after_must_be_a_bool(self, value):
        with pytest.raises(TypeError, match="report_retry_after must be a bool"):
            LockoutActionCheck((60,), report_retry_after=value)
        with pytest.raises(TypeError, match="report_retry_after must be a bool"):
            EscalateActionCheck((60,), 3600, report_retry_after=value)

    @pytest.mark.parametrize("reset_after", [0, -1, 1.5, None])
    def test_reset_after_must_be_a_positive_int(self, reset_after):
        with pytest.raises(ValueError, match="reset_after must be a positive int"):
            EscalateActionCheck((60,), reset_after)

    def test_slotted(self):
        assert not hasattr(RejectActionCheck(), "__dict__")
        assert not hasattr(LockoutActionCheck((60,)), "__dict__")
        assert not hasattr(EscalateActionCheck((60,), 3600), "__dict__")


class TestPolicyCheck:
    def test_rules_are_sorted_into_key_order(self):
        check = PolicyCheck(policy_keys("MINUTE_RULE", "DAY_RULE"), (DayRuleCheck(100), MinuteRuleCheck(5)), RejectActionCheck())
        assert [type(rule) for rule in check.rules] == [MinuteRuleCheck, DayRuleCheck]

    def test_helpers(self):
        hour = HourRuleCheck(20)
        check = PolicyCheck(
            policy_keys("MINUTE_RULE", "HOUR_RULE", "LOCKOUT", "STRIKE"),
            (hour, MinuteRuleCheck(5)),
            EscalateActionCheck((60, 120), 3600),
            reset_on_success=True,
        )
        assert check.rule_keys == ("rl:s:{t}:minute_rule", "rl:s:{t}:hour_rule")
        assert check.rule_key(hour) == "rl:s:{t}:hour_rule"
        assert check.lockout_key == "rl:s:{t}:lockout"
        assert check.strikes_key == "rl:s:{t}:strike"
        assert check.script_keys == (
            "rl:s:{t}:minute_rule",
            "rl:s:{t}:hour_rule",
            "rl:s:{t}:lockout",
            "rl:s:{t}:strike",
        )
        assert check.reset_on_success is True

    def test_reject_has_no_lockout_or_strikes_key(self):
        check = PolicyCheck(policy_keys("MINUTE_RULE"), (MinuteRuleCheck(5),), RejectActionCheck())
        assert check.lockout_key is None
        assert check.strikes_key is None
        assert check.reset_on_success is False

    def test_rule_key_of_another_rule(self):
        check = PolicyCheck(policy_keys("MINUTE_RULE"), (MinuteRuleCheck(5),), RejectActionCheck())
        with pytest.raises(ValueError, match="is not a rule of this policy check"):
            check.rule_key(DayRuleCheck(100))

    def test_keys_must_be_policy_keys(self):
        with pytest.raises(TypeError, match="keys must be a PolicyKeys, got dict"):
            PolicyCheck({}, (MinuteRuleCheck(5),), RejectActionCheck())

    @pytest.mark.parametrize("rules", [[MinuteRuleCheck(5)], (MinuteRuleCheck(5), "hour")])
    def test_rules_must_be_a_tuple_of_rule_checks(self, rules):
        with pytest.raises(TypeError, match="rules must be a tuple of rule checks"):
            PolicyCheck(policy_keys("MINUTE_RULE"), rules, RejectActionCheck())

    def test_needs_at_least_one_rule(self):
        with pytest.raises(ValueError, match="at least one rule"):
            PolicyCheck(policy_keys(), (), RejectActionCheck())

    def test_one_rule_per_window(self):
        with pytest.raises(ValueError, match="at most one rule per window"):
            PolicyCheck(policy_keys("MINUTE_RULE"), (MinuteRuleCheck(5), MinuteRuleCheck(9)), RejectActionCheck())

    def test_action_must_be_an_action_check(self):
        with pytest.raises(TypeError, match="action must be an action check, got str"):
            PolicyCheck(policy_keys("MINUTE_RULE"), (MinuteRuleCheck(5),), "reject")

    def test_reset_on_success_must_be_a_bool(self):
        with pytest.raises(TypeError, match="reset_on_success must be a bool"):
            PolicyCheck(policy_keys("MINUTE_RULE"), (MinuteRuleCheck(5),), RejectActionCheck(), 1)

    @pytest.mark.parametrize(
        ("parts", "action", "missing", "unexpected"),
        [
            (("MINUTE_RULE",), LockoutActionCheck((60,)), "['lockout']", "[]"),
            (("MINUTE_RULE", "LOCKOUT"), EscalateActionCheck((60,), 3600), "['strike']", "[]"),
            (("MINUTE_RULE", "LOCKOUT"), RejectActionCheck(), "[]", "['lockout']"),
            (("MINUTE_RULE", "HOUR_RULE"), RejectActionCheck(), "[]", "['hour_rule']"),
        ],
    )
    def test_keys_must_match_rules_and_action(self, parts, action, missing, unexpected):
        message = f"missing {missing}, unexpected {unexpected}"
        with pytest.raises(ValueError, match=message.replace("[", r"\[").replace("]", r"\]")):
            PolicyCheck(policy_keys(*parts), (MinuteRuleCheck(5),), action)

    def test_is_frozen(self):
        check = PolicyCheck(policy_keys("MINUTE_RULE"), (MinuteRuleCheck(5),), RejectActionCheck())
        with pytest.raises(AttributeError):
            check.reset_on_success = True


class TestPolicyCheckNew:
    def test_reject(self):
        policy = Policy(IP, DayRule(100), MinuteRule(5))
        check = PolicyCheck.new(ROUTE, KeySettings(), policy, endpoint_limit(policy), context())
        assert [(type(rule), rule.limit) for rule in check.rules] == [(MinuteRuleCheck, 5), (DayRuleCheck, 100)]
        assert check.action == RejectActionCheck()
        assert [key.rsplit(":", 1)[1] for key in check.script_keys] == ["minute", "day"]

    def test_lockout(self):
        policy = Policy(IP, MinuteRule(5), on_limit_exceeded=Lockout(900, report_retry_after=False))
        check = PolicyCheck.new(ROUTE, KeySettings(), policy, endpoint_limit(policy), context())
        assert check.action == LockoutActionCheck((900,), report_retry_after=False)
        assert check.lockout_key.endswith(":lockout")

    def test_random_lockout_draws_one_duration(self):
        policy = Policy(IP, HourRule(20), on_limit_exceeded=RandomLockout(60, 120))
        check = PolicyCheck.new(ROUTE, KeySettings(), policy, endpoint_limit(policy), context())
        assert type(check.action) is LockoutActionCheck
        assert len(check.action.durations) == 1
        assert 60 <= check.action.durations[0] <= 120

    def test_escalate(self):
        policy = Policy(IP | USER, MinuteRule(5), HourRule(20), on_limit_exceeded=ESCALATING, reset_on_success=True)
        check = PolicyCheck.new(ROUTE, KeySettings(), policy, endpoint_limit(policy), context())
        assert check.action == EscalateActionCheck((60, 120, 240, 480), 3600)
        assert check.reset_on_success is True
        assert [key.rsplit(":", 1)[1] for key in check.script_keys] == ["minute", "hour", "lockout", "strikes"]

    def test_budget_scope(self):
        policy = Policy(IP, MinuteRule(5))
        limit = _SharedLimit(RateLimiter(FakeStorage()), endpoint, Budget("auth", policy))
        check = PolicyCheck.new(ROUTE, KeySettings(), policy, limit, context())
        assert check.rule_keys[0].startswith("h_rl:budget[auth]:{")

    def test_unsupported_action(self):
        with pytest.raises(TypeError, match="unsupported action object"):
            _action_check(object())


class TestCheckResult:
    def test_allowed(self):
        result = CheckResult(True)
        assert result.allowed is True
        assert result.retry_after is None

    def test_rejected_with_and_without_retry_after(self):
        assert CheckResult(False).retry_after is None
        assert CheckResult(False, 30).retry_after == 30

    def test_retry_after_only_for_rejected(self):
        with pytest.raises(ValueError, match="only reported for a rejected request"):
            CheckResult(True, 30)

    @pytest.mark.parametrize("retry_after", [0, -3])
    def test_retry_after_must_be_positive(self, retry_after):
        with pytest.raises(ValueError, match="must be positive"):
            CheckResult(False, retry_after)

    @pytest.mark.parametrize("retry_after", [1.5, "30", True])
    def test_retry_after_must_be_an_int(self, retry_after):
        with pytest.raises(TypeError):
            CheckResult(False, retry_after)

    @pytest.mark.parametrize("allowed", [1, "yes", None])
    def test_allowed_must_be_a_bool(self, allowed):
        with pytest.raises(TypeError, match="allowed must be a bool"):
            CheckResult(allowed)
