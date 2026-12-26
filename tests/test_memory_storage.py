import asyncio

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.requests import Request

import fastapi_heimdall
from _client import make_client
from fastapi_heimdall import RateLimiter
from fastapi_heimdall.actions import EscalatingLockout, ExponentialLockoutMode, Lockout
from fastapi_heimdall.checks import (
    EscalateActionCheckResult,
    HourRuleCheckResult,
    LockoutActionCheckResult,
    MinuteRuleCheckResult,
    PolicyCheck,
    RejectActionCheckResult,
)
from fastapi_heimdall.enums import CountMode
from fastapi_heimdall.handlers import install_default_handlers
from fastapi_heimdall.identity import IP, Identity, IdentityContext
from fastapi_heimdall.limits import _EndpointLimit
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.policy_set import PolicySet
from fastapi_heimdall.rules import HourRule, MinuteRule
from fastapi_heimdall.settings import KeySettings
from fastapi_heimdall.storage import InMemoryStorage, Storage, check_storage

USER = Identity.from_header("X-User", shared=False, claimed=False)
ESCALATING = EscalatingLockout(base=60, mode=ExponentialLockoutMode(2), max=240, reset_after=3600)


class Clock:
    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def make_storage():
    storage, clock = InMemoryStorage(), Clock()
    storage._clock = clock
    return storage, clock


class Checks:
    def __init__(self, *policies, user=b"alice", ip="1.2.3.4"):
        limiter = RateLimiter(InMemoryStorage(), prefix="h_rl")

        async def endpoint(): ...

        self.limit = _EndpointLimit(limiter, endpoint, PolicySet(*policies))
        self.route_object = APIRoute("/x", endpoint, methods=["GET"])
        self.limit.add_routes("/x", self.route_object)
        self.route = self.limit.contains_route(self.route_object, "GET")
        self.set_caller(user, ip)
        self.counter = 0

    def set_caller(self, user=b"alice", ip="1.2.3.4"):
        request = Request(
            {
                "type": "http",
                "method": "GET",
                "path": "/x",
                "headers": [(b"x-user", user)],
                "client": (ip, 5000),
                "query_string": b"",
                "path_params": {},
            }
        )
        self.ctx = IdentityContext(request=request, endpoint_kwargs={}, route_path="/x")

    def build(self):
        return tuple(PolicyCheck.new(self.route, KeySettings(prefix="h_rl"), policy, self.limit, self.ctx) for policy in self.limit.policies)

    def request_id(self):
        self.counter += 1
        return f"request-{self.counter}"


def call(storage, checks, request_id=None):
    built = checks.build()
    result = asyncio.run(storage.check_and_record(built, request_id or checks.request_id()))
    return result, built


def allowed_sequence(storage, checks, count):
    return [call(storage, checks)[0].allowed for _ in range(count)]


class TestInterface:
    def test_is_a_storage(self):
        storage = InMemoryStorage()
        check_storage(storage)
        assert isinstance(storage, Storage)
        assert repr(storage) == "InMemoryStorage()"
        assert InMemoryStorage.__module__ == "fastapi_heimdall.storage"

    def test_clock_is_not_configurable(self):
        with pytest.raises(TypeError):
            InMemoryStorage(clock=lambda: 0.0)

    def test_uses_a_monotonic_clock(self):
        import time

        assert InMemoryStorage()._clock is time.monotonic


class TestSlidingWindow:
    def test_counts_up_to_the_limit(self):
        storage, _ = make_storage()
        checks = Checks(Policy(IP, MinuteRule(3)))
        assert allowed_sequence(storage, checks, 4) == [True, True, True, False]

    def test_window_slides(self):
        storage, clock = make_storage()
        checks = Checks(Policy(IP, MinuteRule(2)))
        allowed_sequence(storage, checks, 1)
        clock.advance(30)
        assert allowed_sequence(storage, checks, 2) == [True, False]
        clock.advance(31)
        assert allowed_sequence(storage, checks, 2) == [True, False]

    def test_every_rule_of_a_policy_is_checked(self):
        storage, clock = make_storage()
        checks = Checks(Policy(IP, MinuteRule(5), HourRule(3)))
        assert allowed_sequence(storage, checks, 3) == [True, True, True]
        clock.advance(61)
        assert allowed_sequence(storage, checks, 1) == [False]

    def test_callers_are_counted_separately(self):
        storage, _ = make_storage()
        checks = Checks(Policy(IP, MinuteRule(1)))
        assert allowed_sequence(storage, checks, 2) == [True, False]
        checks.set_caller(ip="5.6.7.8")
        assert allowed_sequence(storage, checks, 1) == [True]

    def test_rejected_requests_are_not_recorded(self):
        storage, clock = make_storage()
        checks = Checks(Policy(IP, MinuteRule(2)))
        allowed_sequence(storage, checks, 5)
        clock.advance(61)
        assert allowed_sequence(storage, checks, 3) == [True, True, False]


class TestActions:
    def test_reject_reports_no_retry_after(self):
        storage, _ = make_storage()
        checks = Checks(Policy(IP, MinuteRule(1)))
        call(storage, checks)
        result, _ = call(storage, checks)
        assert result.allowed is False
        assert result.retry_after is None
        assert result.policy_check_results[0].action == RejectActionCheckResult()

    def test_lockout_locks_and_counts_down(self):
        storage, clock = make_storage()
        checks = Checks(Policy(IP, MinuteRule(1), on_limit_exceeded=Lockout(900)))
        call(storage, checks)
        result, _ = call(storage, checks)
        assert result.retry_after == 900
        clock.advance(100)
        result, _ = call(storage, checks)
        assert result.retry_after == 800
        clock.advance(800)
        assert call(storage, checks)[0].allowed is True

    def test_requests_during_a_lock_do_not_extend_it(self):
        storage, clock = make_storage()
        checks = Checks(Policy(IP, MinuteRule(1), on_limit_exceeded=Lockout(900)))
        call(storage, checks)
        call(storage, checks)
        for _ in range(5):
            clock.advance(10)
            call(storage, checks)
        assert call(storage, checks)[0].retry_after == 850

    def test_hidden_lock_reports_nothing(self):
        storage, _ = make_storage()
        checks = Checks(Policy(IP, MinuteRule(1), on_limit_exceeded=Lockout(900, report_retry_after=False)))
        call(storage, checks)
        result, _ = call(storage, checks)
        assert result.allowed is False
        assert result.retry_after is None
        assert result.policy_check_results[0].action.locked_for == 900

    def test_escalation_grows_then_stays_at_max(self):
        storage, clock = make_storage()
        checks = Checks(Policy(IP, MinuteRule(1), on_limit_exceeded=ESCALATING))
        seen = []
        for _ in range(4):
            call(storage, checks)
            result, _ = call(storage, checks)
            seen.append((result.retry_after, result.policy_check_results[0].action.strikes))
            clock.advance(241)
        assert seen == [(60, 1), (120, 2), (240, 3), (240, 3)]

    def test_no_strike_while_locked(self):
        storage, clock = make_storage()
        checks = Checks(Policy(IP, MinuteRule(1), on_limit_exceeded=ESCALATING))
        call(storage, checks)
        call(storage, checks)
        clock.advance(10)
        result, _ = call(storage, checks)
        assert result.policy_check_results[0].action == EscalateActionCheckResult(strikes=1, locked_for=50)

    def test_strikes_are_forgiven_after_reset_after(self):
        storage, clock = make_storage()
        checks = Checks(Policy(IP, MinuteRule(1), on_limit_exceeded=ESCALATING))
        call(storage, checks)
        call(storage, checks)
        clock.advance(60 + 3600)
        call(storage, checks)
        result, _ = call(storage, checks)
        assert result.retry_after == 60
        assert result.policy_check_results[0].action.strikes == 1


class TestSeveralPolicies:
    def test_only_the_full_policy_acts_and_nothing_is_recorded(self):
        storage, _ = make_storage()
        checks = Checks(
            Policy(IP, MinuteRule(5), on_limit_exceeded=Lockout(900)),
            Policy(USER, MinuteRule(1), on_limit_exceeded=ESCALATING),
        )
        call(storage, checks)
        result, _ = call(storage, checks)
        by_name = {policy.name: policy for policy in result.policy_check_results}
        assert result.allowed is False
        assert by_name["header.x-user"].action == EscalateActionCheckResult(strikes=1, locked_for=60)
        assert by_name["ip"].action == LockoutActionCheckResult(locked_for=0)
        assert by_name["ip"].rules[0].remaining == 4

    def test_retry_after_is_the_longest_reported_lock(self):
        storage, clock = make_storage()
        checks = Checks(
            Policy(IP, MinuteRule(1), on_limit_exceeded=Lockout(900)),
            Policy(USER, MinuteRule(2), on_limit_exceeded=ESCALATING),
        )
        call(storage, checks)
        call(storage, checks)
        result, _ = call(storage, checks)
        assert result.retry_after == 900

    def test_locked_policy_does_not_stop_the_others_acting(self):
        storage, clock = make_storage()
        checks = Checks(
            Policy(IP, MinuteRule(1), on_limit_exceeded=Lockout(900)),
            Policy(USER, MinuteRule(1), on_limit_exceeded=ESCALATING),
        )
        call(storage, checks)
        call(storage, checks)
        clock.advance(61)
        result, _ = call(storage, checks)
        by_name = {policy.name: policy.action for policy in result.policy_check_results}
        assert by_name["ip"].locked_for == 839
        assert by_name["header.x-user"].strikes == 1


class TestResults:
    def test_allowed_request_reports_its_usage(self):
        storage, clock = make_storage()
        checks = Checks(Policy(IP, MinuteRule(3), HourRule(10)))
        call(storage, checks)
        clock.advance(10)
        result, _ = call(storage, checks)
        rules = result.policy_check_results[0].rules
        assert rules == (MinuteRuleCheckResult(3, 1, 50), HourRuleCheckResult(10, 8, 3590))

    def test_result_names_follow_the_policies(self):
        storage, _ = make_storage()
        checks = Checks(Policy(IP, MinuteRule(3)), Policy(IP | USER, MinuteRule(3)))
        result, built = call(storage, checks)
        assert [policy.name for policy in result.policy_check_results] == [check.name for check in built]


class TestSettle:
    def test_refund_removes_the_request(self):
        storage, _ = make_storage()
        checks = Checks(Policy(IP, MinuteRule(1)))
        result, built = call(storage, checks, "first")
        asyncio.run(storage.settle(built, "first", refund=True, reset=()))
        assert call(storage, checks)[0].allowed is True

    def test_refund_of_an_unknown_request_is_harmless(self):
        storage, _ = make_storage()
        checks = Checks(Policy(IP, MinuteRule(1)))
        _, built = call(storage, checks, "first")
        asyncio.run(storage.settle(built, "never-recorded", refund=True, reset=()))
        assert call(storage, checks)[0].allowed is False

    def test_reset_clears_rules_and_strikes(self):
        storage, clock = make_storage()
        checks = Checks(Policy(USER, MinuteRule(1), on_limit_exceeded=ESCALATING, reset_on_success=True))
        call(storage, checks)
        call(storage, checks)
        clock.advance(61)
        _, built = call(storage, checks, "success")
        asyncio.run(storage.settle(built, "success", refund=False, reset=built))
        call(storage, checks)
        result, _ = call(storage, checks)
        assert result.policy_check_results[0].action.strikes == 1


class TestUnlockAndFlush:
    def test_unlock_removes_the_lock(self):
        storage, _ = make_storage()
        checks = Checks(Policy(IP, MinuteRule(1), on_limit_exceeded=ESCALATING))
        call(storage, checks)
        _, built = call(storage, checks)
        asyncio.run(storage.unlock((built[0].lockout_key, built[0].strikes_key)))
        asyncio.run(storage.settle(built, "request-1", refund=True, reset=()))
        assert call(storage, checks)[0].allowed is True

    def test_flush_clears_only_its_prefix(self):
        storage, _ = make_storage()
        checks = Checks(Policy(IP, MinuteRule(1), on_limit_exceeded=Lockout(900)))
        call(storage, checks)
        call(storage, checks)
        storage._rules["other:key"] = {"x": 1.0}
        asyncio.run(storage.flush("h_rl"))
        assert list(storage._rules) == ["other:key"]
        assert storage._locks == {}
        assert call(storage, checks)[0].allowed is True

    def test_flush_does_not_match_a_longer_prefix(self):
        storage, _ = make_storage()
        storage._rules["h_rl2:key"] = {"x": 1.0}
        asyncio.run(storage.flush("h_rl"))
        assert list(storage._rules) == ["h_rl2:key"]


class TestThroughAnApp:
    def make_app(self):
        storage, clock = make_storage()
        limiter = RateLimiter(storage, prefix="h_rl")
        app = FastAPI()
        install_default_handlers(app)

        @app.get("/lockout")
        @limiter.rate_limit(Policy(IP, MinuteRule(2), on_limit_exceeded=Lockout(900)))
        async def lockout():
            return {}

        @app.get("/failures/{code}")
        @limiter.rate_limit(Policy(IP, MinuteRule(2)), count=CountMode.FAILURES, failure_statuses={401})
        async def failures(code: int):
            return JSONResponse({}, status_code=code)

        @app.get("/reset/{code}")
        @limiter.rate_limit(Policy(USER, MinuteRule(2), reset_on_success=True), failure_statuses={401})
        async def reset(code: int):
            return JSONResponse({}, status_code=code)

        fastapi_heimdall.bind(app)
        return make_client(app), clock

    def test_lockout_response(self):
        client, clock = self.make_app()
        responses = [client.get("/lockout") for _ in range(3)]
        assert [response.status_code for response in responses] == [200, 200, 429]
        assert responses[2].headers["retry-after"] == "900"
        clock.advance(900)
        assert client.get("/lockout").status_code == 200

    def test_count_failures_refunds_successes(self):
        client, _ = self.make_app()
        codes = [client.get(url).status_code for url in ["/failures/200"] * 3 + ["/failures/401"] * 3]
        assert codes == [200, 200, 200, 401, 401, 429]

    def test_reset_on_success(self):
        client, _ = self.make_app()
        headers = {"X-User": "alice"}
        codes = [client.get(f"/reset/{code}", headers=headers).status_code for code in (401, 200, 401, 401, 401)]
        assert codes == [401, 200, 401, 401, 429]
