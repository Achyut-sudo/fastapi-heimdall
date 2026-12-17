import pytest

from fastapi_heimdall.budget import Budget
from fastapi_heimdall.enums import CountMode
from fastapi_heimdall.errors import DuplicateIdentityError, EmptyPolicySetError, InvalidFailureStatusError
from fastapi_heimdall.identity import IP, Identity
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.policy_set import PolicySet
from fastapi_heimdall.rules import HourRule, MinuteRule

USER = Identity.from_header("X-User", shared=False)
LOGIN_IP = Policy(IP, MinuteRule(5), name="login_ip")
LOGIN_USER = Policy(USER, HourRule(20), name="login_user")


class TestValidBudget:
    def test_defaults(self):
        budget = Budget("auth", LOGIN_IP)
        assert budget.name == "auth"
        assert budget.count is CountMode.ALL
        assert budget.failure_statuses == frozenset({401, 403})

    def test_holds_a_policy_set(self):
        budget = Budget("auth", LOGIN_IP, LOGIN_USER)
        assert isinstance(budget.policies, PolicySet)
        assert list(budget.policies) == [LOGIN_USER, LOGIN_IP]

    def test_count_failures(self):
        budget = Budget("auth", LOGIN_IP, count=CountMode.FAILURES, failure_statuses={401})
        assert budget.count is CountMode.FAILURES
        assert budget.failure_statuses == frozenset({401})

    def test_failure_statuses_accepts_any_collection(self):
        assert Budget("auth", LOGIN_IP, failure_statuses=[401, 429]).failure_statuses == frozenset({401, 429})
        assert Budget("auth", LOGIN_IP, failure_statuses=(403,)).failure_statuses == frozenset({403})

    def test_failure_statuses_is_frozen_and_a_copy(self):
        given = {401}
        budget = Budget("auth", LOGIN_IP, failure_statuses=given)
        given.add(418)
        assert budget.failure_statuses == frozenset({401})
        assert isinstance(budget.failure_statuses, frozenset)

    def test_empty_statuses_allowed_with_count_all(self):
        assert Budget("auth", LOGIN_IP, failure_statuses=set()).failure_statuses == frozenset()

    def test_same_policy_object_may_also_be_used_alone(self):
        Budget("auth", LOGIN_IP)
        Budget("other", LOGIN_IP)

    @pytest.mark.parametrize("prop", ["name", "policies", "count", "failure_statuses"])
    def test_properties_are_read_only(self, prop):
        budget = Budget("auth", LOGIN_IP)
        with pytest.raises(AttributeError):
            setattr(budget, prop, None)

    def test_repr(self):
        assert repr(Budget("auth", LOGIN_IP, LOGIN_USER)) == "Budget('auth', login_user, login_ip)"


class TestBudgetChecks:
    @pytest.mark.parametrize("name", ["auth budget", "", "a:b", 5])
    def test_name_is_checked(self, name):
        with pytest.raises(ValueError):
            Budget(name, LOGIN_IP)

    def test_needs_at_least_one_policy(self):
        with pytest.raises(EmptyPolicySetError):
            Budget("auth")

    def test_policies_need_different_identities(self):
        with pytest.raises(DuplicateIdentityError):
            Budget("auth", LOGIN_IP, Policy(IP, HourRule(1), name="other_ip"))

    def test_items_must_be_policies(self):
        with pytest.raises(TypeError):
            Budget("auth", LOGIN_IP, "login_user")

    def test_budget_cannot_contain_a_budget(self):
        with pytest.raises(TypeError):
            Budget("outer", Budget("inner", LOGIN_IP))

    @pytest.mark.parametrize("count", ["failures", 1, None])
    def test_count_must_be_count_mode(self, count):
        with pytest.raises(TypeError):
            Budget("auth", LOGIN_IP, count=count)

    @pytest.mark.parametrize("statuses", ["401", b"401", 401, None])
    def test_failure_statuses_must_be_a_collection(self, statuses):
        with pytest.raises(TypeError):
            Budget("auth", LOGIN_IP, failure_statuses=statuses)

    @pytest.mark.parametrize("status", [401.0, "401", True])
    def test_each_status_must_be_an_int(self, status):
        with pytest.raises(TypeError):
            Budget("auth", LOGIN_IP, failure_statuses={status})

    @pytest.mark.parametrize("status", [200, 302, 399, 500, 503, 600])
    def test_only_4xx_statuses(self, status):
        with pytest.raises(InvalidFailureStatusError) as info:
            Budget("auth", LOGIN_IP, failure_statuses={401, status})
        assert info.value.owner == "budget 'auth'"
        assert info.value.statuses == {401, status}

    def test_empty_statuses_refused_with_count_failures(self):
        with pytest.raises(InvalidFailureStatusError):
            Budget("auth", LOGIN_IP, count=CountMode.FAILURES, failure_statuses=set())
