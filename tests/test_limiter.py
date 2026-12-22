import pytest

from fastapi_heimdall import RateLimiter
from fastapi_heimdall.budget import Budget
from fastapi_heimdall.errors import (
    DuplicateBudgetNameError,
    HeimdallError,
    UnknownBudgetError,
)
from fastapi_heimdall.identity import IP
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.rules import MinuteRule
from fastapi_heimdall.settings import KeySettings, LogSettings
from fastapi_heimdall.storage import CheckResult


class FakeStorage:
    async def check_and_record(self, checks, request_id):
        return CheckResult(True)

    async def refund(self, checks, request_id): ...

    async def reset(self, checks): ...

    async def unlock(self, keys): ...

    async def flush(self, prefix): ...


def budget(name="auth"):
    return Budget(name, Policy(IP, MinuteRule(5)))


class TestConstruction:
    def test_storage_is_the_only_required_argument(self):
        storage = FakeStorage()
        limiter = RateLimiter(storage)
        assert limiter.storage is storage
        assert limiter.key_settings == KeySettings()
        assert limiter.log_settings == LogSettings()
        assert limiter.default_policy is None
        assert limiter.exempt is None
        assert limiter.limits == ()
        assert dict(limiter.budgets) == {}

    def test_flat_settings_build_the_settings_objects(self):
        limiter = RateLimiter(
            FakeStorage(),
            prefix="app",
            long_keys=True,
            hash_value=False,
            logger_name="myapp.ratelimit",
            log_values=True,
            log_hash_values=True,
        )
        assert limiter.key_settings == KeySettings(prefix="app", long_keys=True, hash_value=False)
        assert limiter.log_settings.logger_name == "myapp.ratelimit"
        assert limiter.log_settings.use_hash_values is True

    def test_other_arguments_are_keyword_only(self):
        with pytest.raises(TypeError):
            RateLimiter(FakeStorage(), "rl")

    @pytest.mark.parametrize("storage", [None, object(), "redis://localhost"])
    def test_storage_must_implement_the_interface(self, storage):
        with pytest.raises(TypeError, match="must implement the Storage interface"):
            RateLimiter(storage)

    def test_default_policy(self):
        policy = Policy(IP, MinuteRule(5))
        assert RateLimiter(FakeStorage(), default_policy=policy).default_policy is policy
        with pytest.raises(TypeError, match="default_policy must be a Policy or None"):
            RateLimiter(FakeStorage(), default_policy="ip")

    def test_default_budget_is_registered(self):
        auth = budget()
        limiter = RateLimiter(FakeStorage(), default_budget=auth)
        assert limiter.get_budget("auth") is auth

    def test_default_budget_must_be_a_budget(self):
        with pytest.raises(TypeError, match="default_budget must be a Budget or None"):
            RateLimiter(FakeStorage(), default_budget="auth")

    @pytest.mark.parametrize(
        ("kwargs", "error", "message"),
        [
            ({"prefix": "a:b"}, ValueError, "key prefix must match"),
            ({"long_keys": 1}, TypeError, "long_keys must be a bool"),
            ({"logger_name": ""}, ValueError, "logger_name must not be empty"),
            ({"log_hash_values": True}, ValueError, "has no effect unless log_values=True"),
        ],
    )
    def test_settings_errors_come_through_unchanged(self, kwargs, error, message):
        with pytest.raises(error, match=message) as info:
            RateLimiter(FakeStorage(), **kwargs)
        assert isinstance(info.value, HeimdallError)


class TestExempt:
    def test_callable_is_kept(self):
        def exempt(ctx):
            return False

        assert RateLimiter(FakeStorage(), exempt=exempt).exempt is exempt

    def test_true_is_refused(self):
        with pytest.raises(ValueError, match="exempt=True would exempt every request"):
            RateLimiter(FakeStorage(), exempt=True)

    def test_false_is_only_for_decorators(self):
        with pytest.raises(ValueError, match="exempt=False is only meaningful on a decorator"):
            RateLimiter(FakeStorage(), exempt=False)

    @pytest.mark.parametrize("exempt", [5, "yes"])
    def test_other_types(self, exempt):
        with pytest.raises(TypeError, match="exempt must be None or a callable"):
            RateLimiter(FakeStorage(), exempt=exempt)


class TestBudgets:
    def test_add_and_get(self):
        limiter = RateLimiter(FakeStorage())
        auth = budget()
        limiter.add_budget(auth)
        assert limiter.get_budget("auth") is auth
        assert dict(limiter.budgets) == {"auth": auth}

    def test_same_object_twice_is_harmless(self):
        limiter = RateLimiter(FakeStorage())
        auth = budget()
        limiter.add_budget(auth)
        limiter.add_budget(auth)
        assert len(limiter.budgets) == 1

    def test_another_object_with_the_same_name_is_refused(self):
        limiter = RateLimiter(FakeStorage())
        first, second = budget(), budget()
        limiter.add_budget(first)
        with pytest.raises(DuplicateBudgetNameError) as info:
            limiter.add_budget(second)
        assert (info.value.name, info.value.existing, info.value.duplicate) == ("auth", first, second)
        assert limiter.get_budget("auth") is first

    def test_add_needs_a_budget_object(self):
        with pytest.raises(TypeError, match="add_budget needs a Budget object"):
            RateLimiter(FakeStorage()).add_budget("auth")

    def test_unknown_name(self):
        limiter = RateLimiter(FakeStorage())
        limiter.add_budget(budget("auth"))
        limiter.add_budget(budget("export"))
        with pytest.raises(UnknownBudgetError) as info:
            limiter.get_budget("ai")
        assert info.value.name == "ai"
        assert info.value.registered == ("auth", "export")
        assert isinstance(info.value, KeyError)
        assert str(info.value) == "no budget named 'ai' is registered with this limiter; registered: 'auth', 'export'"

    def test_unknown_name_with_no_budgets(self):
        with pytest.raises(UnknownBudgetError, match="registered: none"):
            RateLimiter(FakeStorage()).get_budget("auth")

    def test_get_needs_a_name(self):
        with pytest.raises(TypeError, match="get_budget needs a budget name"):
            RateLimiter(FakeStorage()).get_budget(budget())

    def test_budgets_view_is_read_only(self):
        limiter = RateLimiter(FakeStorage())
        with pytest.raises(TypeError):
            limiter.budgets["auth"] = budget()

    def test_registries_are_per_limiter(self):
        first, second = RateLimiter(FakeStorage()), RateLimiter(FakeStorage())
        first.add_budget(budget())
        assert dict(second.budgets) == {}
        second.add_budget(budget())
