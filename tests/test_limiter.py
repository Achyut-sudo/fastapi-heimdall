import inspect
import threading

import pytest
from fastapi import FastAPI, Request
from _client import make_client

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
from fastapi_heimdall.binding import bind
from fastapi_heimdall.handlers import install_default_handlers
from fastapi_heimdall.errors import ExemptResolverError, HeimdallRuntimeError
from fastapi_heimdall.limits import _EndpointLimit, _SharedLimit
from fastapi_heimdall.settings import KeySettings, LogSettings
from fastapi_heimdall.storage import CheckResult


class FakeStorage:
    async def check_and_record(self, checks, request_id):
        return CheckResult(True)

    async def settle(self, checks, request_id, *, refund, reset): ...

    async def unlock(self, keys): ...

    async def flush(self, prefix): ...


def budget(name="auth"):
    return Budget(name, Policy(IP, MinuteRule(5)))


class TestConstruction:
    def test_storage_is_the_only_required_argument(self):
        storage = FakeStorage()
        limiter = RateLimiter(storage, prefix="h_rl")
        assert limiter.storage is storage
        assert limiter.key_settings == KeySettings(prefix="h_rl")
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
            logger_name="myapp.ratelimit",
        )
        assert limiter.key_settings == KeySettings(prefix="app", long_keys=True)
        assert limiter.log_settings.logger_name == "myapp.ratelimit"
        assert limiter.log_settings.use_hash_values is False

    def test_hash_value_is_not_a_setting(self):
        with pytest.raises(TypeError, match="hash_value"):
            RateLimiter(FakeStorage(), "app", hash_value=False)

    @pytest.mark.parametrize("name", ["log_values", "log_hash_values"])
    def test_value_logging_is_not_offered_yet(self, name):
        with pytest.raises(TypeError, match=name):
            RateLimiter(FakeStorage(), "app", **{name: True})

    def test_other_arguments_are_keyword_only(self):
        with pytest.raises(TypeError):
            RateLimiter(FakeStorage(), "rl", prefix="h_rl")

    @pytest.mark.parametrize("storage", [None, object(), "redis://localhost"])
    def test_storage_must_implement_the_interface(self, storage):
        with pytest.raises(TypeError, match="must implement the Storage interface"):
            RateLimiter(storage, prefix="h_rl")

    def test_default_policy(self):
        policy = Policy(IP, MinuteRule(5))
        assert RateLimiter(FakeStorage(), default_policy=policy, prefix="h_rl").default_policy is policy
        with pytest.raises(TypeError, match="default_policy must be a Policy or None"):
            RateLimiter(FakeStorage(), default_policy="ip", prefix="h_rl")

    def test_default_budget_is_registered(self):
        auth = budget()
        limiter = RateLimiter(FakeStorage(), default_budget=auth, prefix="h_rl")
        assert limiter.get_budget("auth") is auth

    def test_default_budget_must_be_a_budget(self):
        with pytest.raises(TypeError, match="default_budget must be a Budget or None"):
            RateLimiter(FakeStorage(), default_budget="auth", prefix="h_rl")

    @pytest.mark.parametrize(
        ("kwargs", "error", "message"),
        [
            ({"prefix": "a:b"}, ValueError, "key prefix must match"),
            ({"long_keys": 1}, TypeError, "long_keys must be a bool"),
            ({"logger_name": ""}, ValueError, "logger_name must not be empty"),
        ],
    )
    def test_settings_errors_come_through_unchanged(self, kwargs, error, message):
        with pytest.raises(error, match=message) as info:
            RateLimiter(FakeStorage(), **{"prefix": "h_rl", **kwargs})
        assert isinstance(info.value, HeimdallError)


class TestExempt:
    def test_callable_is_kept(self):
        def exempt(ctx):
            return False

        assert RateLimiter(FakeStorage(), exempt=exempt, prefix="h_rl").exempt is exempt

    def test_true_is_refused(self):
        with pytest.raises(ValueError, match="exempt=True would exempt every request"):
            RateLimiter(FakeStorage(), exempt=True, prefix="h_rl")

    def test_false_is_only_for_decorators(self):
        with pytest.raises(ValueError, match="exempt=False is only meaningful on a decorator"):
            RateLimiter(FakeStorage(), exempt=False, prefix="h_rl")

    @pytest.mark.parametrize("exempt", [5, "yes"])
    def test_other_types(self, exempt):
        with pytest.raises(TypeError, match="exempt must be None or a callable"):
            RateLimiter(FakeStorage(), exempt=exempt, prefix="h_rl")


class TestBudgets:
    def test_add_and_get(self):
        limiter = RateLimiter(FakeStorage(), prefix="h_rl")
        auth = budget()
        limiter.add_budget(auth)
        assert limiter.get_budget("auth") is auth
        assert dict(limiter.budgets) == {"auth": auth}

    def test_same_object_twice_is_harmless(self):
        limiter = RateLimiter(FakeStorage(), prefix="h_rl")
        auth = budget()
        limiter.add_budget(auth)
        limiter.add_budget(auth)
        assert len(limiter.budgets) == 1

    def test_another_object_with_the_same_name_is_refused(self):
        limiter = RateLimiter(FakeStorage(), prefix="h_rl")
        first, second = budget(), budget()
        limiter.add_budget(first)
        with pytest.raises(DuplicateBudgetNameError) as info:
            limiter.add_budget(second)
        assert (info.value.name, info.value.existing, info.value.duplicate) == ("auth", first, second)
        assert limiter.get_budget("auth") is first

    def test_add_needs_a_budget_object(self):
        with pytest.raises(TypeError, match="add_budget needs a Budget object"):
            RateLimiter(FakeStorage(), prefix="h_rl").add_budget("auth")

    def test_unknown_name(self):
        limiter = RateLimiter(FakeStorage(), prefix="h_rl")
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
            RateLimiter(FakeStorage(), prefix="h_rl").get_budget("auth")

    def test_get_needs_a_name(self):
        with pytest.raises(TypeError, match="get_budget needs a budget name"):
            RateLimiter(FakeStorage(), prefix="h_rl").get_budget(budget())

    def test_budgets_view_is_read_only(self):
        limiter = RateLimiter(FakeStorage(), prefix="h_rl")
        with pytest.raises(TypeError):
            limiter.budgets["auth"] = budget()

    def test_registries_are_per_limiter(self):
        first, second = RateLimiter(FakeStorage(), prefix="h_rl"), RateLimiter(FakeStorage(), prefix="h_rl")
        first.add_budget(budget())
        assert dict(second.budgets) == {}
        second.add_budget(budget())


POLICY = Policy(IP, MinuteRule(5))


class CountingStorage(FakeStorage):
    def __init__(self):
        self.calls = 0

    async def check_and_record(self, checks, request_id):
        self.calls += 1
        return CheckResult(True)


def serve(limiter, endpoint, path="/x"):
    app = FastAPI()
    install_default_handlers(app)
    app.add_api_route(path, endpoint, methods=["GET"])
    bind(app)
    return make_client(app, raise_server_exceptions=False)


class TestDecorators:
    def test_rate_limit_registers_an_endpoint_limit(self):
        limiter = RateLimiter(FakeStorage(), prefix="h_rl")

        @limiter.rate_limit(POLICY)
        async def endpoint(): ...

        assert len(limiter.limits) == 1
        assert isinstance(limiter.limits[0], _EndpointLimit)
        assert list(limiter.limits[0].policies) == [POLICY]

    def test_rate_limit_uses_the_default_policy(self):
        limiter = RateLimiter(FakeStorage(), default_policy=POLICY, prefix="h_rl")

        @limiter.rate_limit()
        async def endpoint(): ...

        assert len(limiter.limits[0].policies) == 1

    def test_rate_limit_needs_a_policy_or_a_default(self):
        with pytest.raises(ValueError, match="rate_limit\\(\\) needs at least one policy, or a default_policy"):
            RateLimiter(FakeStorage(), prefix="h_rl").rate_limit()

    def test_shared_rate_limit_registers_the_limit_and_the_budget(self):
        limiter = RateLimiter(FakeStorage(), prefix="h_rl")

        @limiter.shared_rate_limit(budget())
        async def endpoint(): ...

        assert isinstance(limiter.limits[0], _SharedLimit)
        assert list(limiter.budgets) == ["auth"]

    def test_shared_rate_limit_uses_the_default_budget(self):
        default = budget("default")
        limiter = RateLimiter(FakeStorage(), default_budget=default, prefix="h_rl")

        @limiter.shared_rate_limit()
        async def endpoint(): ...

        assert limiter.limits[0].budget is default

    def test_shared_rate_limit_needs_a_budget_or_a_default(self):
        with pytest.raises(ValueError, match="needs a budget, or a default_budget"):
            RateLimiter(FakeStorage(), prefix="h_rl").shared_rate_limit()

    def test_stacked_decorators_are_refused_and_not_registered(self):
        limiter = RateLimiter(FakeStorage(), prefix="h_rl")

        async def endpoint(): ...

        wrapped = limiter.rate_limit(POLICY)(endpoint)
        with pytest.raises(ValueError, match="already has a rate limit"):
            limiter.rate_limit(POLICY)(wrapped)
        assert len(limiter.limits) == 1

    def test_wrapper_keeps_the_name_and_signature(self):
        limiter = RateLimiter(FakeStorage(), prefix="h_rl")

        async def login(username: str, request: Request): ...

        wrapped = limiter.rate_limit(POLICY)(login)
        assert wrapped.__name__ == "login"
        assert list(inspect.signature(wrapped).parameters) == ["username", "request"]

    def test_hidden_request_parameter_is_added_when_missing(self):
        limiter = RateLimiter(FakeStorage(), prefix="h_rl")

        async def login(username: str): ...

        wrapped = limiter.rate_limit(POLICY)(login)
        assert list(inspect.signature(wrapped).parameters) == ["username", "heimdall_request"]

    def test_reserved_parameter_name_is_refused(self):
        limiter = RateLimiter(FakeStorage(), prefix="h_rl")

        async def login(heimdall_request: str): ...

        with pytest.raises(ValueError, match="is reserved by the rate limiter"):
            limiter.rate_limit(POLICY)(login)


class TestSwitchesAndFreeze:
    def test_disable_and_enable_before_bind(self):
        limiter = RateLimiter(FakeStorage(), prefix="h_rl")
        limiter.disable()
        assert limiter.is_enabled is False
        limiter.enable()
        assert limiter.is_enabled is True

    def test_frozen_after_bind(self):
        limiter = RateLimiter(FakeStorage(), prefix="h_rl")
        limiter.bind()
        for method, name in [(limiter.disable, "disable"), (limiter.enable, "enable")]:
            with pytest.raises(HeimdallRuntimeError, match=f"cannot call {name}\\(\\): the rate limiter is frozen after bind"):
                method()
        with pytest.raises(HeimdallRuntimeError, match="already bound"):
            limiter.bind()

    def test_repr(self):
        limiter = RateLimiter(FakeStorage(), prefix="app")
        assert repr(limiter).startswith("RateLimiter(prefix='app', storage=")
        assert repr(limiter).endswith("enabled=True, bound=False)")


class TestEndpointCalls:
    def test_async_endpoint_is_counted(self):
        storage = CountingStorage()
        limiter = RateLimiter(storage, prefix="h_rl")

        @limiter.rate_limit(POLICY)
        async def endpoint():
            return {"ok": True}

        assert serve(limiter, endpoint).get("/x").json() == {"ok": True}
        assert storage.calls == 1

    def test_sync_endpoint_runs_in_a_thread(self):
        limiter = RateLimiter(CountingStorage(), prefix="h_rl")
        main_thread = threading.get_ident()

        @limiter.rate_limit(POLICY)
        def endpoint():
            return {"same_thread": threading.get_ident() == main_thread}

        assert serve(limiter, endpoint).get("/x").json() == {"same_thread": False}

    def test_endpoint_receives_its_arguments_and_request(self):
        limiter = RateLimiter(CountingStorage(), prefix="h_rl")

        @limiter.rate_limit(POLICY)
        async def endpoint(name: str, request: Request):
            return {"name": name, "path": request.url.path}

        assert serve(limiter, endpoint).get("/x", params={"name": "a"}).json() == {"name": "a", "path": "/x"}


class TestExemptCalls:
    @pytest.mark.parametrize("kind", ["sync", "async", "async_callable"])
    def test_every_kind_of_exempt_skips_counting(self, kind):
        async def async_exempt(ctx):
            return True

        class AsyncCallable:
            async def __call__(self, ctx):
                return True

        exempt = {"sync": lambda ctx: True, "async": async_exempt, "async_callable": AsyncCallable()}[kind]
        storage = CountingStorage()
        limiter = RateLimiter(storage, exempt=exempt, prefix="h_rl")

        @limiter.rate_limit(POLICY)
        async def endpoint():
            return {}

        assert serve(limiter, endpoint).get("/x").status_code == 200
        assert storage.calls == 0

    def test_false_result_is_counted(self):
        storage = CountingStorage()
        limiter = RateLimiter(storage, exempt=lambda ctx: False, prefix="h_rl")

        @limiter.rate_limit(POLICY)
        async def endpoint():
            return {}

        serve(limiter, endpoint).get("/x")
        assert storage.calls == 1

    @pytest.mark.parametrize(
        ("exempt", "message"),
        [(lambda ctx: 1, "must return True or False, got int"), (lambda ctx: 1 / 0, "ZeroDivisionError")],
    )
    def test_bad_exempt_raises_exempt_resolver_error(self, exempt, message):
        limiter = RateLimiter(CountingStorage(), exempt=exempt, prefix="h_rl")

        @limiter.rate_limit(POLICY)
        async def endpoint():
            return {}

        app = FastAPI()
        install_default_handlers(app)
        app.add_api_route("/x", endpoint, methods=["GET"])
        bind(app)
        with pytest.raises(ExemptResolverError, match=message):
            make_client(app).get("/x")
