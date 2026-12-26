import logging

import pytest
from fastapi import FastAPI

import fastapi_heimdall
from _client import make_client
from fastapi_heimdall import RateLimiter
from fastapi_heimdall.budget import Budget
from fastapi_heimdall.errors import StorageUnavailableError
from fastapi_heimdall.identity import IP, Identity
from fastapi_heimdall.policy import OnCacheFailure, Policy
from fastapi_heimdall.rules import MinuteRule

OPEN, CLOSED = OnCacheFailure.FAIL_OPEN, OnCacheFailure.FAIL_CLOSED
API_KEY = Identity.from_header("X-Api-Key", shared=False, claimed=False)
UNAVAILABLE_BODY = {
    "error": "service_unavailable",
    "error_description": "The service is temporarily unavailable. Please try again later.",
}


class DownStorage:
    def __init__(self, error=None):
        self.error = error or StorageUnavailableError("could not connect to cache.internal:6379")
        self.checks = 0
        self.settles = 0

    async def check_and_record(self, checks, request_id):
        self.checks += 1
        raise self.error

    async def settle(self, checks, request_id, *, refund, reset):
        self.settles += 1

    async def unlock(self, keys): ...

    async def flush(self, prefix): ...


def serve(storage, *policies, mount=False, budget=None):
    limiter = RateLimiter(storage, prefix="h_rl")
    app = FastAPI()
    host = app
    if mount:
        host = FastAPI()
        app.mount("/sub", host)
    decorator = limiter.shared_rate_limit(budget) if budget else limiter.rate_limit(*policies)

    @host.get("/x")
    @decorator
    async def x():
        return {"ok": True}

    fastapi_heimdall.bind(app)
    client = make_client(app, raise_server_exceptions=False)
    return client, "/sub/x" if mount else "/x"


def request(storage, *policies, **kwargs):
    client, url = serve(storage, *policies, **kwargs)
    return client.get(url, headers={"X-Api-Key": "k1"})


class TestFailClosed:
    def test_is_the_default(self):
        assert Policy(IP, MinuteRule(5)).on_cache_failure is CLOSED

    def test_rejects_with_503(self):
        response = request(DownStorage(), Policy(IP, MinuteRule(5)))
        assert response.status_code == 503
        assert response.json() == UNAVAILABLE_BODY

    def test_wins_over_fail_open(self):
        response = request(
            DownStorage(),
            Policy(IP, MinuteRule(5), on_cache_failure=OPEN),
            Policy(API_KEY, MinuteRule(5), on_cache_failure=CLOSED),
        )
        assert response.status_code == 503

    def test_inside_a_mounted_app_is_a_503(self):
        response = request(DownStorage(), Policy(IP, MinuteRule(5)), mount=True)
        assert response.status_code == 503
        assert response.json() == UNAVAILABLE_BODY

    def test_shared_budget(self):
        response = request(DownStorage(), budget=Budget("auth", Policy(IP, MinuteRule(5))))
        assert response.status_code == 503


class TestFailOpen:
    def test_allows_the_request(self):
        response = request(DownStorage(), Policy(IP, MinuteRule(5), on_cache_failure=OPEN))
        assert response.status_code == 200
        assert response.json() == {"ok": True}

    def test_nothing_is_settled_afterwards(self):
        storage = DownStorage()
        request(storage, Policy(IP, MinuteRule(5), on_cache_failure=OPEN))
        assert storage.checks == 1
        assert storage.settles == 0

    def test_all_policies_open(self):
        response = request(
            DownStorage(),
            Policy(IP, MinuteRule(5), on_cache_failure=OPEN),
            Policy(API_KEY, MinuteRule(5), on_cache_failure=OPEN),
        )
        assert response.status_code == 200

    def test_shared_budget(self):
        budget = Budget("auth", Policy(IP, MinuteRule(5), on_cache_failure=OPEN))
        assert request(DownStorage(), budget=budget).status_code == 200


class TestOtherErrors:
    @pytest.mark.parametrize("mode", [OPEN, CLOSED])
    def test_a_storage_bug_is_a_500_not_an_outage(self, mode):
        response = request(DownStorage(KeyError("a bug")), Policy(IP, MinuteRule(5), on_cache_failure=mode))
        assert response.status_code == 500


class TestWarning:
    @pytest.mark.parametrize(
        ("mode", "consequence"),
        [
            (CLOSED, "FAIL_CLOSED: the request is rejected with 503"),
            (OPEN, "FAIL_OPEN: the request is allowed without rate limiting"),
        ],
    )
    def test_names_the_endpoint_the_reason_and_the_consequence(self, caplog, mode, consequence):
        with caplog.at_level(logging.WARNING, logger="fastapi_heimdall"):
            request(DownStorage(), Policy(IP, MinuteRule(5), on_cache_failure=mode))
        messages = [record.getMessage() for record in caplog.records if "storage is unavailable" in record.getMessage()]
        assert len(messages) == 1
        assert "endpoint '" in messages[0]
        assert "could not connect to cache.internal:6379" in messages[0]
        assert messages[0].endswith(consequence)

    def test_no_identity_values_in_the_warning(self, caplog):
        with caplog.at_level(logging.WARNING, logger="fastapi_heimdall"):
            request(DownStorage(), Policy(IP, MinuteRule(5)))
        assert "1.2.3.4" not in caplog.text
