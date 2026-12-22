import pytest

from fastapi_heimdall.errors import HeimdallError
from fastapi_heimdall.identity import IP
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.rules import HourRule, MinuteRule
from fastapi_heimdall.storage import CheckResult, PolicyCheck, Storage, check_storage, is_storage

POLICY = Policy(IP, MinuteRule(5), HourRule(20))


class CompleteStorage:
    async def check_and_record(self, checks, request_id):
        return CheckResult(True)

    async def refund(self, checks, request_id): ...

    async def reset(self, checks): ...

    async def unlock(self, keys): ...

    async def flush(self, prefix): ...


class PartialStorage:
    async def check_and_record(self, checks, request_id): ...


class NotCallable(CompleteStorage):
    flush = None


class TestStorageCheck:
    def test_complete_storage(self):
        assert is_storage(CompleteStorage())
        assert isinstance(CompleteStorage(), Storage)
        check_storage(CompleteStorage())

    def test_partial_storage_names_the_missing_methods(self):
        assert not is_storage(PartialStorage())
        with pytest.raises(HeimdallError, match="missing refund, reset, unlock, flush") as info:
            check_storage(PartialStorage())
        assert isinstance(info.value, TypeError)

    def test_attribute_that_is_not_callable(self):
        assert not is_storage(NotCallable())
        with pytest.raises(TypeError, match="missing flush"):
            check_storage(NotCallable())

    @pytest.mark.parametrize("obj", [None, object(), "redis://localhost"])
    def test_other_objects(self, obj):
        assert not is_storage(obj)
        with pytest.raises(TypeError):
            check_storage(obj)


class TestPolicyCheck:
    def test_one_key_per_rule(self):
        check = PolicyCheck(POLICY, ("minute-key", "hour-key"), lockout_key="lock", strikes_key=None)
        assert check.rule_keys == ("minute-key", "hour-key")
        assert check.lockout_key == "lock"

    def test_wrong_number_of_rule_keys(self):
        with pytest.raises(ValueError, match="has 2 rule\\(s\\) but 1 rule key\\(s\\)"):
            PolicyCheck(POLICY, ("only-one",))

    def test_policy_must_be_a_policy(self):
        with pytest.raises(TypeError, match="policy must be a Policy"):
            PolicyCheck("ip", ("a", "b"))

    @pytest.mark.parametrize("keys", [["a", "b"], ("a", 2)])
    def test_rule_keys_must_be_a_tuple_of_str(self, keys):
        with pytest.raises(TypeError, match="rule_keys must be a tuple of str"):
            PolicyCheck(POLICY, keys)

    @pytest.mark.parametrize("field", ["lockout_key", "strikes_key"])
    def test_optional_keys_must_be_str(self, field):
        with pytest.raises(TypeError, match=f"{field} must be a str or None"):
            PolicyCheck(POLICY, ("a", "b"), **{field: 5})

    def test_is_frozen(self):
        check = PolicyCheck(POLICY, ("a", "b"))
        with pytest.raises(AttributeError):
            check.lockout_key = "x"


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
