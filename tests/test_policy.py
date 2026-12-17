import pytest

from fastapi_heimdall.actions import EscalatingLockout, ExponentialLockoutMode, Lockout, RandomLockout, Reject
from fastapi_heimdall.enums import OnCacheFailure
from fastapi_heimdall.errors import (
    ClaimedIdentityLockoutError,
    DuplicateWindowError,
    RuleCountError,
    SharedIdentityResetError,
)
from fastapi_heimdall.identity import IP, Identity
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.rules import DayRule, HourRule, MinuteRule, Rule
from fastapi_heimdall.windows import Window

CLAIMED = Identity.from_header("X-User")
PROVEN_USER = Identity.from_argument("user_id", claimed=False)


class TestValidPolicy:
    def test_minimal_policy_and_defaults(self):
        policy = Policy(IP, MinuteRule(5), name="login_ip")
        assert policy.name == "login_ip"
        assert policy.key_by is IP
        assert policy.rules == (MinuteRule(5),)
        assert policy.on_limit_exceeded == Reject()
        assert policy.on_cache_failure is OnCacheFailure.FAIL_CLOSED
        assert policy.reset_on_success is False

    def test_all_fields(self):
        policy = Policy(
            IP,
            MinuteRule(5),
            HourRule(20),
            on_limit_exceeded=Lockout(900),
            on_cache_failure=OnCacheFailure.FAIL_OPEN,
            name="login_ip",
        )
        assert policy.on_limit_exceeded == Lockout(900)
        assert policy.on_cache_failure is OnCacheFailure.FAIL_OPEN

    def test_rules_are_a_tuple_in_minute_hour_day_order(self):
        policy = Policy(IP, DayRule(100), MinuteRule(5), HourRule(20), name="p")
        assert isinstance(policy.rules, tuple)
        assert [rule.window for rule in policy.rules] == [Window.MINUTE, Window.HOUR, Window.DAY]
        assert [rule.limit for rule in policy.rules] == [5, 20, 100]

    def test_plain_rules_and_shortcuts_mix(self):
        policy = Policy(IP, Rule(5, Window.MINUTE), HourRule(20), name="p")
        assert [rule.window for rule in policy.rules] == [Window.MINUTE, Window.HOUR]

    @pytest.mark.parametrize("prop", ["name", "key_by", "rules", "on_limit_exceeded", "on_cache_failure", "reset_on_success"])
    def test_properties_are_read_only(self, prop):
        policy = Policy(IP, MinuteRule(5), name="p")
        with pytest.raises(AttributeError):
            setattr(policy, prop, None)

    def test_rules_tuple_cannot_change_the_policy(self):
        policy = Policy(IP, MinuteRule(5), name="p")
        rules = policy.rules
        with pytest.raises(TypeError):
            rules[0] = HourRule(1)
        assert policy.rules == (MinuteRule(5),)


class TestDefaultName:
    def test_name_defaults_to_the_identity_name(self):
        assert Policy(IP, MinuteRule(5)).name == "ip"

    def test_composite_identity_name(self):
        assert Policy(IP | CLAIMED, MinuteRule(5)).name == (IP | CLAIMED).name

    def test_explicit_name_wins(self):
        assert Policy(IP, MinuteRule(5), name="login_ip").name == "login_ip"

    def test_default_name_appears_in_errors(self):
        with pytest.raises(RuleCountError) as info:
            Policy(IP)
        assert info.value.policy_name == "ip"


class TestRuleCount:
    def test_no_rules(self):
        with pytest.raises(RuleCountError) as info:
            Policy(IP, name="login_ip")
        assert (info.value.policy_name, info.value.count) == ("login_ip", 0)
        assert "between 1 and 3" in str(info.value)

    def test_four_rules(self):
        with pytest.raises(RuleCountError) as info:
            Policy(IP, MinuteRule(1), HourRule(2), DayRule(3), Rule(4, Window.DAY), name="p")
        assert info.value.count == 4

    def test_is_a_value_error(self):
        with pytest.raises(ValueError):
            Policy(IP, name="p")


class TestDuplicateWindow:
    def test_duplicate_window(self):
        first, second = MinuteRule(5), Rule(9, Window.MINUTE)
        with pytest.raises(DuplicateWindowError) as info:
            Policy(IP, first, second, name="login_ip")
        assert info.value.policy_name == "login_ip"
        assert info.value.existing is first
        assert info.value.duplicate is second
        assert str(info.value) == (
            "policy 'login_ip' has two rules for window 'minute' (limits 5 and 9); "
            "each window may appear in at most one rule"
        )

    def test_is_a_value_error(self):
        with pytest.raises(ValueError):
            Policy(IP, HourRule(1), HourRule(2), name="p")


class TestTypes:
    @pytest.mark.parametrize("name", ["login ip", "", "a:b", "a{b}", 5])
    def test_bad_name(self, name):
        with pytest.raises(ValueError):
            Policy(IP, MinuteRule(5), name=name)

    def test_rule_must_be_a_rule(self):
        with pytest.raises(TypeError):
            Policy(IP, "5/min", name="p")

    def test_key_by_must_be_an_identity(self):
        with pytest.raises(TypeError):
            Policy("ip", MinuteRule(5), name="p")

    def test_on_limit_exceeded_must_be_an_action(self):
        with pytest.raises(TypeError):
            Policy(IP, MinuteRule(5), on_limit_exceeded="lock", name="p")

    def test_on_cache_failure_must_be_the_enum(self):
        with pytest.raises(TypeError):
            Policy(IP, MinuteRule(5), on_cache_failure="fail_open", name="p")

    @pytest.mark.parametrize("value", [1, 0, "yes", None])
    def test_reset_on_success_must_be_a_bool(self, value):
        with pytest.raises(TypeError):
            Policy(IP, MinuteRule(5), reset_on_success=value, name="p")


class TestSharedIdentityReset:
    def test_reset_on_success_refused_on_shared_identity(self):
        with pytest.raises(SharedIdentityResetError) as info:
            Policy(IP, MinuteRule(5), reset_on_success=True, name="login_ip")
        assert (info.value.policy_name, info.value.identity_name) == ("login_ip", "ip")

    def test_refused_when_every_part_is_shared(self):
        shared_query = Identity.from_query("client_id")
        with pytest.raises(SharedIdentityResetError):
            Policy(IP | shared_query, MinuteRule(5), reset_on_success=True, name="p")

    def test_allowed_when_one_part_is_not_shared(self):
        policy = Policy(IP | CLAIMED, MinuteRule(5), reset_on_success=True, name="p")
        assert policy.reset_on_success is True

    def test_allowed_on_a_non_shared_identity(self):
        assert Policy(CLAIMED, MinuteRule(5), reset_on_success=True, name="p").reset_on_success is True


class TestClaimedIdentityLockout:
    @pytest.mark.parametrize(
        "action",
        [
            Lockout(900),
            RandomLockout(60, 120),
            EscalatingLockout(base=60, mode=ExponentialLockoutMode(2), max=480, reset_after=3600),
        ],
    )
    def test_lockouts_refused_on_claimed_identity(self, action):
        with pytest.raises(ClaimedIdentityLockoutError) as info:
            Policy(CLAIMED, MinuteRule(5), on_limit_exceeded=action, name="p")
        assert info.value.policy_name == "p"
        assert info.value.identity_name == "header.x-user"
        assert info.value.action is action

    def test_reject_allowed_on_claimed_identity(self):
        assert Policy(CLAIMED, MinuteRule(5), on_limit_exceeded=Reject(), name="p").on_limit_exceeded == Reject()

    def test_lockout_allowed_when_one_part_is_proven(self):
        Policy(IP | CLAIMED, MinuteRule(5), on_limit_exceeded=Lockout(900), name="p")

    def test_lockout_allowed_on_proven_identities(self):
        Policy(IP, MinuteRule(5), on_limit_exceeded=Lockout(900), name="p")
        Policy(PROVEN_USER, MinuteRule(5), on_limit_exceeded=Lockout(900), name="p")
