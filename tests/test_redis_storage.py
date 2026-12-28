import asyncio
import os
import re
import time
import uuid

import pytest
import redis
import redis.asyncio as aioredis
from fastapi import FastAPI
from fastapi.routing import APIRoute
from starlette.requests import Request

import fastapi_heimdall
from _client import make_client
from fastapi_heimdall import RateLimiter
from fastapi_heimdall.actions import EscalatingLockout, LinearLockoutMode, Lockout
from fastapi_heimdall.checks import EscalateActionCheckResult, LockoutActionCheckResult, PolicyCheck, RejectActionCheckResult
from fastapi_heimdall.errors import StorageUnavailableError
from fastapi_heimdall.identity import IP, Identity, IdentityContext
from fastapi_heimdall.limits import _EndpointLimit
from fastapi_heimdall.policy import OnCacheFailure, Policy
from fastapi_heimdall.policy_set import PolicySet
from fastapi_heimdall.rules import HourRule, MinuteRule
from fastapi_heimdall.settings import KeySettings
from fastapi_heimdall.storage import InMemoryStorage, RedisStorage, Storage, check_storage

REDIS_URL = os.environ.get("HEIMDALL_TEST_REDIS_URL", "redis://localhost:6379/15")
USER = Identity.from_header("X-User", shared=False, claimed=False)
ESCALATING = EscalatingLockout(base=1, mode=LinearLockoutMode(1), max=3, reset_after=60)


def redis_available():
    try:
        return redis.Redis.from_url(REDIS_URL, socket_connect_timeout=0.5).ping()
    except redis.exceptions.RedisError:
        return False


needs_redis = pytest.mark.skipif(not redis_available(), reason=f"no Redis at {REDIS_URL}")


@pytest.fixture
def prefix():
    name = f"t{uuid.uuid4().hex[:12]}"
    yield name
    if redis_available():
        client = redis.Redis.from_url(REDIS_URL)
        for key in client.scan_iter(match=f"{name}:*"):
            client.delete(key)


@pytest.fixture
def run():
    loop = asyncio.new_event_loop()
    yield loop.run_until_complete
    loop.close()


@pytest.fixture(params=["memory", pytest.param("redis", marks=needs_redis)])
def storage(request):
    if request.param == "memory":
        return InMemoryStorage()
    return RedisStorage(aioredis.Redis.from_url(REDIS_URL))


class Checks:
    def __init__(self, prefix, *policies, user=b"alice", ip="1.2.3.4"):
        async def endpoint(): ...

        self.prefix = prefix
        self.limit = _EndpointLimit(RateLimiter(InMemoryStorage(), prefix), endpoint, PolicySet(*policies))
        route = APIRoute("/x", endpoint, methods=["GET"])
        self.limit.add_routes("/x", route)
        self.route = self.limit.contains_route(route, "GET")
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
        settings = KeySettings(self.prefix)
        return tuple(PolicyCheck.new(self.route, settings, policy, self.limit, self.ctx) for policy in self.limit.policies)

    def request_id(self):
        self.counter += 1
        return f"request-{self.counter}"


def call(run, storage, checks, request_id=None):
    built = checks.build()
    return run(storage.check_and_record(built, request_id or checks.request_id())), built


def allowed(run, storage, checks, count):
    return [call(run, storage, checks)[0].allowed for _ in range(count)]


class TestBothStorages:
    def test_counts_up_to_the_limit(self, run, storage, prefix):
        assert allowed(run, storage, Checks(prefix, Policy(IP, MinuteRule(3))), 4) == [True, True, True, False]

    def test_every_rule_is_checked(self, run, storage, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(5), HourRule(2)))
        assert allowed(run, storage, checks, 3) == [True, True, False]

    def test_callers_are_counted_separately(self, run, storage, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(1)))
        assert allowed(run, storage, checks, 2) == [True, False]
        checks.set_caller(ip="5.6.7.8")
        assert allowed(run, storage, checks, 1) == [True]

    def test_reject_reports_no_retry_after(self, run, storage, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(1)))
        call(run, storage, checks)
        result, _ = call(run, storage, checks)
        assert (result.allowed, result.retry_after) == (False, None)
        assert result.policy_check_results[0].action == RejectActionCheckResult()

    def test_lockout_reports_its_duration(self, run, storage, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(1), on_limit_exceeded=Lockout(900)))
        call(run, storage, checks)
        result, _ = call(run, storage, checks)
        assert result.retry_after == 900
        assert result.policy_check_results[0].action == LockoutActionCheckResult(locked_for=900)

    def test_requests_during_a_lock_are_rejected_without_new_action(self, run, storage, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(1), on_limit_exceeded=ESCALATING))
        call(run, storage, checks)
        call(run, storage, checks)
        result, _ = call(run, storage, checks)
        assert result.allowed is False
        assert result.policy_check_results[0].action.strikes == 1

    def test_hidden_lock_reports_nothing(self, run, storage, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(1), on_limit_exceeded=Lockout(900, report_retry_after=False)))
        call(run, storage, checks)
        result, _ = call(run, storage, checks)
        assert result.retry_after is None
        assert result.policy_check_results[0].action.locked_for == 900

    def test_only_the_full_policy_acts_and_nothing_is_recorded(self, run, storage, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(5), on_limit_exceeded=Lockout(900)), Policy(USER, MinuteRule(1), on_limit_exceeded=ESCALATING))
        call(run, storage, checks)
        result, _ = call(run, storage, checks)
        by_name = {policy.name: policy for policy in result.policy_check_results}
        assert result.allowed is False
        assert by_name["header.x-user"].action == EscalateActionCheckResult(strikes=1, locked_for=1)
        assert by_name["ip"].action == LockoutActionCheckResult(locked_for=0)
        assert by_name["ip"].rules[0].remaining == 4

    def test_retry_after_is_the_longest_reported_lock(self, run, storage, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(1), on_limit_exceeded=Lockout(900)), Policy(USER, MinuteRule(1), on_limit_exceeded=Lockout(60)))
        call(run, storage, checks)
        result, _ = call(run, storage, checks)
        assert result.retry_after == 900

    def test_allowed_request_reports_its_usage(self, run, storage, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(3), HourRule(10)))
        call(run, storage, checks)
        result, _ = call(run, storage, checks)
        minute, hour = result.policy_check_results[0].rules
        assert (minute.limit, minute.remaining, hour.limit, hour.remaining) == (3, 1, 10, 8)
        assert 59 <= minute.reset_after <= 60 and 3599 <= hour.reset_after <= 3600

    def test_refund_removes_the_request(self, run, storage, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(1)))
        _, built = call(run, storage, checks, "first")
        run(storage.settle(built, "first", refund=True, reset=()))
        assert call(run, storage, checks)[0].allowed is True

    def test_refund_of_an_unknown_request_is_harmless(self, run, storage, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(1)))
        _, built = call(run, storage, checks, "first")
        run(storage.settle(built, "never-recorded", refund=True, reset=()))
        assert call(run, storage, checks)[0].allowed is False

    def test_reset_clears_rules_and_strikes(self, run, storage, prefix):
        checks = Checks(prefix, Policy(USER, MinuteRule(5), on_limit_exceeded=ESCALATING, reset_on_success=True))
        _, built = call(run, storage, checks, "success")
        call(run, storage, checks)
        run(storage.settle(built, "success", refund=False, reset=built))
        assert allowed(run, storage, checks, 5) == [True] * 5

    def test_unlock_removes_lock_and_strikes(self, run, storage, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(1), on_limit_exceeded=ESCALATING))
        _, built = call(run, storage, checks, "first")
        call(run, storage, checks)
        run(storage.unlock((built[0].lockout_key, built[0].strikes_key)))
        run(storage.settle(built, "first", refund=True, reset=()))
        result, _ = call(run, storage, checks)
        assert result.allowed is True

    def test_flush_clears_only_its_prefix(self, run, storage, prefix):
        mine, other = Checks(prefix, Policy(IP, MinuteRule(1))), Checks(prefix + "x", Policy(IP, MinuteRule(1)))
        call(run, storage, mine)
        call(run, storage, other)
        run(storage.flush(prefix))
        assert call(run, storage, mine)[0].allowed is True
        assert call(run, storage, other)[0].allowed is False
        run(storage.flush(prefix + "x"))


@needs_redis
class TestRedisOnly:
    def make_storage(self):
        return RedisStorage(aioredis.Redis.from_url(REDIS_URL))

    def test_is_a_storage(self):
        storage = self.make_storage()
        check_storage(storage)
        assert isinstance(storage, Storage)
        assert RedisStorage.__module__ == "fastapi_heimdall.storage"

    def test_repr_hides_the_password(self):
        storage = RedisStorage(aioredis.Redis.from_url("redis://user:secret-password@cache.internal:6380/3"))
        assert repr(storage) == "RedisStorage(host='cache.internal', port=6380, db=3)"
        assert "secret" not in repr(storage)

    @pytest.mark.parametrize("client", [object(), "redis://localhost", None])
    def test_needs_an_asyncio_client(self, client):
        with pytest.raises(TypeError, match="RedisStorage needs an asyncio Redis client"):
            RedisStorage(client)

    def test_sync_client_is_refused(self):
        with pytest.raises(TypeError, match="RedisStorage needs an asyncio Redis client"):
            RedisStorage(redis.Redis())

    def test_all_keys_of_a_request_share_one_hash_tag(self, run, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(1), on_limit_exceeded=Lockout(900)), Policy(USER, MinuteRule(1), on_limit_exceeded=ESCALATING))
        storage = self.make_storage()
        call(run, storage, checks)
        call(run, storage, checks)
        stored = [key.decode() for key in redis.Redis.from_url(REDIS_URL).scan_iter(match=f"{prefix}:*")]
        assert len(stored) == 5
        assert len({re.search(r"\{[^}]*\}", key).group() for key in stored}) == 1

    def test_keys_expire_with_their_window_and_lock(self, run, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(1), on_limit_exceeded=Lockout(900)))
        storage = self.make_storage()
        _, built = call(run, storage, checks)
        call(run, storage, checks)
        client = redis.Redis.from_url(REDIS_URL)
        assert 59_000 <= client.pttl(built[0].rule_keys[0]) <= 60_000
        assert 899_000 <= client.pttl(built[0].lockout_key) <= 900_000

    def test_escalation_grows_then_stays_at_max(self, run, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(1), on_limit_exceeded=ESCALATING))
        storage = self.make_storage()
        call(run, storage, checks)
        seen = []
        for _ in range(4):
            result, _ = call(run, storage, checks)
            seen.append((result.retry_after, result.policy_check_results[0].action.strikes))
            time.sleep(result.retry_after + 0.1)
        assert seen == [(1, 1), (2, 2), (3, 3), (3, 3)]

    def test_a_lock_ends(self, run, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(5), on_limit_exceeded=Lockout(1)))
        storage = self.make_storage()
        for _ in range(5):
            call(run, storage, checks)
        assert call(run, storage, checks)[0].retry_after == 1
        redis.Redis.from_url(REDIS_URL).delete(*checks.build()[0].rule_keys)
        time.sleep(1.1)
        assert call(run, storage, checks)[0].allowed is True

    def test_old_entries_leave_the_window(self, run, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(2)))
        storage = self.make_storage()
        key = checks.build()[0].rule_keys[0]
        client = redis.Redis.from_url(REDIS_URL)
        seconds, micro = client.time()
        old = seconds * 1000 + micro // 1000 - 61_000
        client.zadd(key, {"old-1": old, "old-2": old})
        assert allowed(run, storage, checks, 3) == [True, True, False]

    def test_script_cache_flush_is_recovered(self, run, prefix):
        checks = Checks(prefix, Policy(IP, MinuteRule(5)))
        storage = self.make_storage()
        call(run, storage, checks)
        redis.Redis.from_url(REDIS_URL).script_flush()
        assert call(run, storage, checks)[0].allowed is True

    def test_server_down_raises_storage_unavailable(self, run, prefix):
        storage = RedisStorage(aioredis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.5))
        checks = Checks(prefix, Policy(IP, MinuteRule(5)))
        with pytest.raises(StorageUnavailableError, match="talking to RedisStorage\\(host='127.0.0.1', port=1, db=0\\)") as info:
            call(run, storage, checks)
        assert isinstance(info.value.__cause__, redis.exceptions.ConnectionError)
        for operation in (storage.settle(checks.build(), "x", refund=True, reset=()), storage.unlock(("k",)), storage.flush(prefix)):
            with pytest.raises(StorageUnavailableError):
                run(operation)

    @pytest.mark.parametrize(("mode", "status"), [(OnCacheFailure.FAIL_CLOSED, 503), (OnCacheFailure.FAIL_OPEN, 200)])
    def test_server_down_through_an_app(self, prefix, mode, status):
        storage = RedisStorage(aioredis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.5))
        limiter, app = RateLimiter(storage, prefix), FastAPI()

        @app.get("/x")
        @limiter.rate_limit(Policy(IP, MinuteRule(5), on_cache_failure=mode))
        async def x():
            return {}

        fastapi_heimdall.bind(app)
        assert make_client(app, raise_server_exceptions=False).get("/x").status_code == status

    def test_through_an_app(self, prefix):
        limiter, app = RateLimiter(self.make_storage(), prefix), FastAPI()

        @app.get("/x")
        @limiter.rate_limit(Policy(IP, MinuteRule(2), on_limit_exceeded=Lockout(300)))
        async def x():
            return {}

        fastapi_heimdall.bind(app)
        with make_client(app) as client:
            responses = [client.get("/x") for _ in range(3)]
        assert [response.status_code for response in responses] == [200, 200, 429]
        assert responses[2].headers["retry-after"] == "300"


OUTAGES = [
    name
    for name in (
        "ConnectionError",
        "TimeoutError",
        "BusyLoadingError",
        "MaxClientsReachedError",
        "MaxConnectionsError",
        "ExternalAuthProviderError",
        "ReadOnlyError",
        "ClusterDownError",
        "MasterDownError",
        "TryAgainError",
        "OutOfMemoryError",
        "RedisClusterUnreachableError",
        "SlotNotCoveredError",
    )
    if hasattr(redis.exceptions, name)
]
MISCONFIGURED = ["AuthenticationError", "AuthorizationError"]
NOT_OUTAGES = MISCONFIGURED + ["NoPermissionError", "ResponseError", "DataError"]


class TestErrorClassification:
    def failing_storage(self, error):
        storage = RedisStorage(aioredis.Redis(host="127.0.0.1", port=1))

        async def fail(*args, **kwargs):
            raise error("injected")

        async def fail_while_scanning(*args, **kwargs):
            raise error("injected")
            yield

        storage._check_and_record = fail
        storage._settle = fail
        storage._client.delete = fail
        storage._client.scan_iter = fail_while_scanning
        return storage

    def operations(self, storage, checks):
        return (
            storage.check_and_record(checks.build(), "id"),
            storage.settle(checks.build(), "id", refund=True, reset=()),
            storage.unlock(("k",)),
            storage.flush("p"),
        )

    @pytest.mark.parametrize("name", OUTAGES)
    def test_outages_become_storage_unavailable(self, run, name):
        error = getattr(redis.exceptions, name)
        storage = self.failing_storage(error)
        checks = Checks("p", Policy(IP, MinuteRule(5)))
        for operation in self.operations(storage, checks):
            with pytest.raises(StorageUnavailableError, match=f"{name} talking to RedisStorage") as info:
                run(operation)
            assert isinstance(info.value.__cause__, error)

    @pytest.mark.parametrize("name", NOT_OUTAGES)
    def test_other_errors_are_raised_unchanged(self, run, name):
        error = getattr(redis.exceptions, name)
        storage = self.failing_storage(error)
        checks = Checks("p", Policy(IP, MinuteRule(5)))
        for operation in self.operations(storage, checks):
            with pytest.raises(error) as info:
                run(operation)
            assert not isinstance(info.value, StorageUnavailableError)

    def serve(self, error, mode):
        storage = self.failing_storage(error)
        limiter, app = RateLimiter(storage, "p"), FastAPI()

        @app.get("/x")
        @limiter.rate_limit(Policy(IP, MinuteRule(5), on_cache_failure=mode))
        async def x():
            return {}

        fastapi_heimdall.bind(app)
        with make_client(app, raise_server_exceptions=False) as client:
            return client.get("/x").status_code

    @pytest.mark.parametrize(("mode", "status"), [(OnCacheFailure.FAIL_OPEN, 200), (OnCacheFailure.FAIL_CLOSED, 503)])
    def test_a_failover_follows_on_cache_failure(self, mode, status):
        assert self.serve(redis.exceptions.ReadOnlyError, mode) == status

    @pytest.mark.parametrize("name", MISCONFIGURED)
    @pytest.mark.parametrize("mode", [OnCacheFailure.FAIL_OPEN, OnCacheFailure.FAIL_CLOSED])
    def test_a_wrong_password_fails_loudly_whatever_the_policy(self, name, mode):
        assert self.serve(getattr(redis.exceptions, name), mode) == 500
