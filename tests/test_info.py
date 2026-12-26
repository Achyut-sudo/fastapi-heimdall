import inspect
from typing import Annotated, Optional

import pytest
from fastapi import FastAPI, Query, Request
from pydantic import BaseModel

import fastapi_heimdall
from _client import make_client
from fastapi_heimdall import RateLimiter
from fastapi_heimdall.checks import (
    CheckResult,
    HourRuleCheckResult,
    LockoutActionCheckResult,
    MinuteRuleCheckResult,
    PolicyCheckResult,
    RejectActionCheckResult,
)
from fastapi_heimdall.errors import StorageUnavailableError
from fastapi_heimdall.identity import IP, Identity
from fastapi_heimdall.info import PolicyInfo, RateLimitInfo, RuleInfo, Tightest
from fastapi_heimdall.policy import OnCacheFailure, Policy
from fastapi_heimdall.rules import HourRule, MinuteRule
from fastapi_heimdall.storage import InMemoryStorage

DEVICE = Identity.from_header("X-Device", shared=False)


def rule(remaining, reset, window=60, limit=10):
    return RuleInfo(window=window, limit=limit, remaining=remaining, reset=reset)


class TestRuleInfo:
    def test_fields(self):
        info = RuleInfo(window=60, limit=3, remaining=1, reset=42)
        assert (info.window, info.limit, info.remaining, info.reset) == (60, 3, 1, 42)
        assert not hasattr(info, "__dict__")

    def test_is_frozen(self):
        with pytest.raises(AttributeError):
            rule(1, 1).remaining = 5

    @pytest.mark.parametrize(
        ("arguments", "message"),
        [
            ((0, 3, 1, 1), "window must be a positive int"),
            ((60, 0, 0, 1), "limit must be a positive int"),
            ((60, 3, 4, 1), r"remaining must be an int from 0 to the limit \(3\)"),
            ((60, 3, -1, 1), "remaining must be an int from 0 to the limit"),
            ((60, 3, 1, -1), "reset must be a non-negative int"),
            ((60, 3, 1, 1.5), "reset must be a non-negative int"),
        ],
    )
    def test_validation(self, arguments, message):
        with pytest.raises(ValueError, match=f"RuleInfo: {message}"):
            RuleInfo(*arguments)


class TestPolicyInfo:
    def test_rule_infos_are_sorted_tightest_first(self):
        policy = PolicyInfo("ip", (rule(48, 3582, window=3600, limit=50), rule(6, 42)))
        assert [r.remaining for r in policy.rule_infos] == [6, 48]

    def test_on_a_tie_the_longer_reset_is_tighter(self):
        policy = PolicyInfo("ip", (rule(2, 10), rule(2, 500, window=3600)))
        assert [r.reset for r in policy.rule_infos] == [500, 10]

    @pytest.mark.parametrize("name", ["", 5, None])
    def test_name_must_be_a_non_empty_str(self, name):
        with pytest.raises(TypeError, match="PolicyInfo: name must be a non-empty str"):
            PolicyInfo(name, (rule(1, 1),))

    def test_rule_infos_must_be_a_tuple_of_rule_info(self):
        with pytest.raises(TypeError, match="PolicyInfo: rule_infos must be a tuple of RuleInfo"):
            PolicyInfo("ip", [rule(1, 1)])

    def test_needs_a_rule_info(self):
        with pytest.raises(ValueError, match="PolicyInfo: needs at least one rule_info"):
            PolicyInfo("ip", ())


class TestRateLimitInfo:
    def make(self):
        return RateLimitInfo(
            (
                PolicyInfo("login-ip", (rule(6, 42, limit=8), rule(48, 3582, window=3600, limit=50))),
                PolicyInfo("login-ip-username", (rule(1, 42, limit=3),)),
            )
        )

    def test_policy_infos_are_sorted_by_their_tightest_rule(self):
        assert [policy.name for policy in self.make().policy_infos] == ["login-ip-username", "login-ip"]

    def test_tightest(self):
        tightest = self.make().tightest
        assert isinstance(tightest, Tightest)
        assert tightest == ("login-ip-username", RuleInfo(window=60, limit=3, remaining=1, reset=42))
        assert tightest.policy == "login-ip-username"
        assert tightest.rule.remaining == 1

    def test_tightest_unpacks(self):
        policy, tightest_rule = self.make().tightest
        assert (policy, tightest_rule.reset) == ("login-ip-username", 42)

    def test_policy_infos_must_be_a_tuple_of_policy_info(self):
        with pytest.raises(TypeError, match="RateLimitInfo: policy_infos must be a tuple of PolicyInfo"):
            RateLimitInfo([PolicyInfo("ip", (rule(1, 1),))])

    def test_needs_a_policy_info(self):
        with pytest.raises(ValueError, match="RateLimitInfo: needs at least one policy_info"):
            RateLimitInfo(())

    def test_is_frozen(self):
        with pytest.raises(AttributeError):
            self.make().policy_infos = ()


class TestFromCheckResult:
    def test_built_from_a_storage_result(self):
        result = CheckResult(
            True,
            (
                PolicyCheckResult("login-ip", (MinuteRuleCheckResult(8, 6, 42), HourRuleCheckResult(50, 48, 3582)), LockoutActionCheckResult()),
                PolicyCheckResult("login-ip-username", (MinuteRuleCheckResult(3, 1, 42),), RejectActionCheckResult()),
            ),
        )
        info = RateLimitInfo._from_check_result(result)
        assert info.tightest == ("login-ip-username", RuleInfo(window=60, limit=3, remaining=1, reset=42))
        assert [(policy.name, [r.window for r in policy.rule_infos]) for policy in info.policy_infos] == [
            ("login-ip-username", [60]),
            ("login-ip", [60, 3600]),
        ]


class DownStorage:
    async def check_and_record(self, checks, request_id):
        raise StorageUnavailableError("could not connect to cache.internal:6379")

    async def settle(self, checks, request_id, *, refund, reset): ...

    async def unlock(self, keys): ...

    async def flush(self, prefix): ...


class Body(BaseModel):
    x: int


def serve(storage=None, *, disabled=False, on_cache_failure=OnCacheFailure.FAIL_CLOSED):
    limiter = RateLimiter(
        storage or InMemoryStorage(),
        "h_rl",
        exempt=lambda ctx: ctx.request.headers.get("x-exempt") == "yes",
    )
    if disabled:
        limiter.disable()
    app = FastAPI()
    policies = (
        Policy(IP, MinuteRule(5), HourRule(20), name="ip", on_cache_failure=on_cache_failure),
        Policy(DEVICE, MinuteRule(3), name="device", on_cache_failure=on_cache_failure),
    )

    @app.get("/a")
    @limiter.rate_limit(*policies)
    async def a(info: RateLimitInfo | None):
        if info is None:
            return None
        return {
            "tightest": [info.tightest.policy, info.tightest.rule.remaining],
            "order": [[policy.name, [[r.window, r.remaining] for r in policy.rule_infos]] for policy in info.policy_infos],
        }

    @app.post("/sync")
    @limiter.rate_limit(Policy(IP, MinuteRule(5), name="sync"))
    def sync(body: Body, request: Request, info: Optional[RateLimitInfo] = None):
        return {"x": body.x, "path": request.url.path, "remaining": info.tightest.rule.remaining}

    @app.get("/plain")
    @limiter.rate_limit(Policy(IP, MinuteRule(5), name="plain"))
    async def plain():
        return {"ok": True}

    fastapi_heimdall.bind(app)
    return app


HEADERS = {"x-device": "d1"}


class TestInjection:
    def test_allowed_requests_receive_the_info(self):
        with make_client(serve()) as client:
            first = client.get("/a", headers=HEADERS).json()
            second = client.get("/a", headers=HEADERS).json()
        assert first == {"tightest": ["device", 2], "order": [["device", [[60, 2]]], ["ip", [[60, 4], [3600, 19]]]]}
        assert second == {"tightest": ["device", 1], "order": [["device", [[60, 1]]], ["ip", [[60, 3], [3600, 18]]]]}

    def test_exempt_requests_receive_none(self):
        with make_client(serve()) as client:
            response = client.get("/a", headers={**HEADERS, "x-exempt": "yes"})
        assert response.status_code == 200
        assert response.json() is None

    def test_a_disabled_limiter_gives_none(self):
        with make_client(serve(disabled=True)) as client:
            assert client.get("/a", headers=HEADERS).json() is None

    def test_fail_open_during_an_outage_gives_none(self):
        with make_client(serve(DownStorage(), on_cache_failure=OnCacheFailure.FAIL_OPEN)) as client:
            response = client.get("/a", headers=HEADERS)
        assert response.status_code == 200
        assert response.json() is None

    def test_a_rejected_request_never_reaches_the_endpoint(self):
        with make_client(serve()) as client:
            codes = [client.get("/a", headers=HEADERS).status_code for _ in range(4)]
        assert codes == [200, 200, 200, 429]

    def test_sync_endpoint_with_a_body_and_a_request(self):
        with make_client(serve()) as client:
            response = client.post("/sync", json={"x": 7})
        assert response.json() == {"x": 7, "path": "/sync", "remaining": 4}

    def test_the_parameter_is_hidden_from_fastapi(self):
        app = serve()
        endpoints = {route.path: route.endpoint for route in app.routes if hasattr(route, "endpoint")}
        assert "info" not in inspect.signature(endpoints["/a"]).parameters
        assert list(inspect.signature(endpoints["/sync"]).parameters) == ["body", "request"]
        schema = app.openapi()
        assert schema["paths"]["/a"]["get"].get("parameters", []) == []
        assert "RateLimitInfo" not in schema.get("components", {}).get("schemas", {})

    def test_endpoints_without_the_parameter_are_unchanged(self):
        with make_client(serve()) as client:
            assert client.get("/plain").json() == {"ok": True}


def decorate(func):
    limiter = RateLimiter(InMemoryStorage(), "h_rl")
    return limiter.rate_limit(Policy(IP, MinuteRule(5)))(func)


class TestAnnotations:
    @pytest.mark.parametrize("annotation", [RateLimitInfo | None, None | RateLimitInfo, Optional[RateLimitInfo]])
    def test_optional_spellings_are_accepted(self, annotation):
        async def endpoint(info): ...

        endpoint.__annotations__ = {"info": annotation}
        assert "info" not in inspect.signature(decorate(endpoint)).parameters

    def test_string_annotation_is_accepted(self):
        async def endpoint(info: "RateLimitInfo | None" = None): ...

        assert "info" not in inspect.signature(decorate(endpoint)).parameters

    def test_plain_annotation_is_refused(self):
        async def endpoint(info: RateLimitInfo): ...

        with pytest.raises(TypeError, match="parameter 'info' is annotated RateLimitInfo, but it is None .*annotate it as RateLimitInfo \\| None"):
            decorate(endpoint)

    def test_two_parameters_are_refused(self):
        async def endpoint(first: RateLimitInfo | None, second: RateLimitInfo | None): ...

        with pytest.raises(TypeError, match="only one parameter can receive RateLimitInfo, got 'first' and 'second'"):
            decorate(endpoint)

    def test_a_default_other_than_none_is_refused(self):
        async def endpoint(info: RateLimitInfo | None = 5): ...

        with pytest.raises(ValueError, match="parameter 'info': RateLimitInfo \\| None can only default to None, got 5"):
            decorate(endpoint)

    @pytest.mark.parametrize(
        "annotation",
        [RateLimitInfo | int | None, Annotated[RateLimitInfo | None, Query()], list[RateLimitInfo]],
    )
    def test_other_forms_are_refused(self, annotation):
        async def endpoint(info=None): ...

        endpoint.__annotations__ = {"info": annotation}
        with pytest.raises(TypeError, match="parameter 'info' must be annotated exactly RateLimitInfo \\| None, got "):
            decorate(endpoint)

    def test_keyword_only_is_accepted(self):
        async def endpoint(request: Request, *, info: RateLimitInfo | None): ...

        assert list(inspect.signature(decorate(endpoint)).parameters) == ["request"]

    def test_positional_only_is_refused(self):
        async def endpoint(info: RateLimitInfo | None, /): ...

        with pytest.raises(TypeError, match="parameter 'info' receives RateLimitInfo by keyword, so it cannot be positional-only"):
            decorate(endpoint)

    def test_var_positional_is_refused(self):
        async def endpoint(*info: RateLimitInfo | None): ...

        with pytest.raises(TypeError, match="cannot be positional-only, \\*args or \\*\\*kwargs"):
            decorate(endpoint)

    def test_var_keyword_is_refused(self):
        async def endpoint(**info: RateLimitInfo | None): ...

        with pytest.raises(TypeError, match="cannot be positional-only, \\*args or \\*\\*kwargs"):
            decorate(endpoint)

    def test_other_annotated_parameters_are_unaffected(self):
        async def endpoint(x: int, y: Annotated[str, Query()] = "a"): ...

        assert list(inspect.signature(decorate(endpoint)).parameters) == ["x", "y", "heimdall_request"]
