import inspect
import itertools

import pytest

from fastapi_heimdall.enums import OnCacheFailure
from fastapi_heimdall.constants import PolicyConstants
from fastapi_heimdall.errors import (
    DuplicateIdentityError,
    DuplicatePolicyNameError,
    EmptyPolicySetError,
    IdentityKeyClashError,
    PolicyCountError,
)
from fastapi_heimdall.identity import IP, Identity
from pydantic import BaseModel
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.policy_set import PolicySet
from fastapi_heimdall.rules import HourRule, MinuteRule

USER = Identity.from_header("X-User", shared=False)


class Login(BaseModel):
    username: str

LOGIN_IP = Policy(IP, MinuteRule(5), name="login_ip")
LOGIN_USER = Policy(USER, HourRule(20), name="login_user")


class TestCreation:
    def test_holds_policies_like_a_tuple(self):
        policies = PolicySet(LOGIN_IP, LOGIN_USER)
        assert isinstance(policies, tuple)
        assert len(policies) == 2
        assert policies[0] is LOGIN_USER
        assert list(policies) == [LOGIN_USER, LOGIN_IP]

    def test_is_immutable(self):
        policies = PolicySet(LOGIN_IP)
        with pytest.raises(TypeError):
            policies[0] = LOGIN_USER
        with pytest.raises(AttributeError):
            policies.extra = 1

    def test_empty_refused(self):
        with pytest.raises(EmptyPolicySetError):
            PolicySet()

    def test_empty_is_a_value_error(self):
        with pytest.raises(ValueError):
            PolicySet()

    @pytest.mark.parametrize("item", ["login_ip", IP, MinuteRule(5), None])
    def test_items_must_be_policies(self, item):
        with pytest.raises(TypeError):
            PolicySet(LOGIN_IP, item)


class TestPolicyCount:
    def test_maximum_accepted(self):
        policies = [
            Policy(Identity.from_header(f"X-H{i}"), MinuteRule(5)) for i in range(PolicyConstants.MAX_POLICIES)
        ]
        assert len(PolicySet(*policies)) == PolicyConstants.MAX_POLICIES

    def test_one_more_refused(self):
        policies = [
            Policy(Identity.from_header(f"X-H{i}"), MinuteRule(5)) for i in range(PolicyConstants.MAX_POLICIES + 1)
        ]
        with pytest.raises(PolicyCountError) as info:
            PolicySet(*policies)
        assert info.value.count == PolicyConstants.MAX_POLICIES + 1
        assert isinstance(info.value, ValueError)


class TestDuplicateIdentity:
    def test_same_identity_refused(self):
        other = Policy(IP, HourRule(100), name="other_ip")
        with pytest.raises(DuplicateIdentityError) as info:
            PolicySet(LOGIN_IP, other)
        assert info.value.first is LOGIN_IP
        assert info.value.second is other

    def test_same_identity_refused_even_with_the_same_rules(self):
        with pytest.raises(DuplicateIdentityError):
            PolicySet(LOGIN_IP, Policy(IP, MinuteRule(5), name="other_ip"))

    def test_ip_and_ip_from_argument_are_different_identities(self):
        policies = PolicySet(LOGIN_IP, Policy(IP.from_argument("client_ip"), HourRule(1), name="arg_ip"))
        assert len(policies) == 2

    def test_composites_compared_order_independently(self):
        a = Policy(IP | USER, MinuteRule(5), name="a")
        b = Policy(USER | IP, HourRule(5), name="b")
        with pytest.raises(DuplicateIdentityError):
            PolicySet(a, b)

    def test_composite_and_its_part_are_different(self):
        PolicySet(LOGIN_IP, Policy(IP | USER, MinuteRule(5), name="both"))

    def test_is_a_value_error(self):
        with pytest.raises(ValueError):
            PolicySet(LOGIN_IP, Policy(IP, HourRule(1), name="other"))


class TestKeyClash:
    def test_same_custom_name_different_resolvers_refused(self):
        def from_header(ctx):
            return "acme"

        def from_body(ctx):
            return "acme"

        a = Policy(Identity("tenant", from_header), MinuteRule(5), name="a")
        b = Policy(Identity("tenant", from_body), HourRule(20), name="b")
        assert a.key_by != b.key_by
        with pytest.raises(IdentityKeyClashError) as info:
            PolicySet(a, b)
        assert (info.value.first, info.value.second) == (a, b)
        assert "custom[tenant]" in str(info.value)

    def test_same_resolver_different_names_allowed(self):
        def tenant(ctx):
            return "acme"

        policies = PolicySet(
            Policy(Identity("id1", tenant), MinuteRule(5)),
            Policy(Identity("id2", tenant), HourRule(20)),
        )
        assert len(policies) == 2

    def test_is_a_value_error(self):
        a = Policy(Identity("tenant", lambda ctx: "a"), MinuteRule(5), name="a")
        b = Policy(Identity("tenant", lambda ctx: "b"), MinuteRule(5), name="b")
        with pytest.raises(ValueError):
            PolicySet(a, b)


class TestDuplicatePolicyName:
    def test_same_name_refused(self):
        twin = Policy(USER, HourRule(1), name="login_ip")
        with pytest.raises(DuplicatePolicyNameError) as info:
            PolicySet(LOGIN_IP, twin)
        assert info.value.name == "login_ip"
        assert info.value.first is LOGIN_IP
        assert info.value.second is twin

    def test_name_is_checked_before_identity(self):
        same_name_and_identity = Policy(IP, HourRule(1), name="login_ip")
        with pytest.raises(DuplicatePolicyNameError):
            PolicySet(LOGIN_IP, same_name_and_identity)

    def test_two_default_names_collide(self):
        with pytest.raises(DuplicatePolicyNameError) as info:
            PolicySet(Policy(IP, MinuteRule(5)), Policy(IP.from_argument("client_ip"), HourRule(1)))
        assert info.value.name == "ip"

    def test_same_policy_twice_is_a_name_collision(self):
        with pytest.raises(DuplicatePolicyNameError):
            PolicySet(LOGIN_IP, LOGIN_IP)

    def test_is_a_value_error(self):
        with pytest.raises(ValueError):
            PolicySet(LOGIN_IP, Policy(USER, HourRule(1), name="login_ip"))


class TestHelpers:
    def test_identities(self):
        assert PolicySet(LOGIN_IP, LOGIN_USER).identities == (USER, IP)

    def test_fail_closed_wins(self):
        open_ip = Policy(IP, MinuteRule(5), on_cache_failure=OnCacheFailure.FAIL_OPEN, name="open_ip")
        closed_user = Policy(USER, MinuteRule(5), on_cache_failure=OnCacheFailure.FAIL_CLOSED, name="closed_user")
        assert PolicySet(open_ip, closed_user).on_cache_failure is OnCacheFailure.FAIL_CLOSED

    def test_all_fail_open(self):
        open_ip = Policy(IP, MinuteRule(5), on_cache_failure=OnCacheFailure.FAIL_OPEN, name="open_ip")
        open_user = Policy(USER, MinuteRule(5), on_cache_failure=OnCacheFailure.FAIL_OPEN, name="open_user")
        assert PolicySet(open_ip, open_user).on_cache_failure is OnCacheFailure.FAIL_OPEN

    def test_check_signature_checks_every_policy(self):
        by_user_id = Policy(Identity.from_argument("user_id"), MinuteRule(5), name="by_user")
        policies = PolicySet(LOGIN_IP, by_user_id)

        def ok(user_id: int): ...

        def missing(): ...

        policies.check_signature(inspect.signature(ok), "ok")
        with pytest.raises(ValueError):
            policies.check_signature(inspect.signature(missing), "missing")

    def test_repr(self):
        assert repr(PolicySet(LOGIN_IP, LOGIN_USER)) == "PolicySet(login_user, login_ip)"


class TestOrder:
    def test_same_policies_in_any_order_are_equal(self):
        by_user_id = Policy(Identity.from_argument("user_id"), MinuteRule(5))
        policies = [LOGIN_IP, LOGIN_USER, by_user_id]
        sets = [PolicySet(*order) for order in itertools.permutations(policies)]
        assert all(policy_set == sets[0] for policy_set in sets)
        assert PolicySet(LOGIN_IP, LOGIN_USER) == PolicySet(LOGIN_USER, LOGIN_IP)

    def test_kind_order_then_name(self):
        def tenant(ctx):
            return "acme"

        custom = Policy(Identity("tenant", tenant), MinuteRule(5))
        model = Policy(Identity.from_model("username", Login), MinuteRule(5))
        argument = Policy(Identity.from_argument("user_id"), MinuteRule(5))
        policies = PolicySet(custom, model, argument, LOGIN_IP, LOGIN_USER)
        assert [policy.name for policy in policies] == [
            "login_user",
            "login_ip",
            "argument.user_id",
            "model.Login.username",
            "tenant",
        ]

    def test_composite_sorts_by_its_first_component(self):
        composite = Policy(IP | Identity.from_argument("user_id"), MinuteRule(5))
        argument = Policy(Identity.from_argument("user_id"), MinuteRule(5))
        policies = PolicySet(argument, composite, LOGIN_IP)
        assert [policy.name for policy in policies] == ["login_ip", "ip|argument.user_id", "argument.user_id"]

    def test_same_named_custom_components_sort_by_the_next_name(self):
        def first(ctx):
            return "a"

        def second(ctx):
            return "b"

        a = Policy(Identity("tenant", first) | Identity("zone", first), MinuteRule(5), name="a")
        b = Policy(Identity("tenant", second) | Identity("zzz", first), MinuteRule(5), name="b")
        assert [policy.name for policy in PolicySet(a, b)] == ["a", "b"]
        assert [policy.name for policy in PolicySet(b, a)] == ["a", "b"]

    def test_errors_name_policies_in_the_written_order(self):
        twin = Policy(USER, HourRule(1), name="login_ip")
        with pytest.raises(DuplicatePolicyNameError) as info:
            PolicySet(LOGIN_IP, twin)
        assert (info.value.first, info.value.second) == (LOGIN_IP, twin)
