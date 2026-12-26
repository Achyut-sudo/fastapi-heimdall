import asyncio

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from fastapi_heimdall.enums import CountMode
from fastapi_heimdall.errors import HeimdallRuntimeError
from fastapi_heimdall.outcome import _OutcomeMiddleware, _OutcomeRecord
from types import MappingProxyType

from fastapi_heimdall.checks import MinuteRuleCheck, PolicyCheck, RejectActionCheck
from fastapi_heimdall.enums import _PolicyKeyOrders
from fastapi_heimdall.keys import PolicyKeys


def minute_check(key, reset_on_success=False):
    keys = PolicyKeys(MappingProxyType({_PolicyKeyOrders.MINUTE_RULE: key}))
    return PolicyCheck("policy", keys, (MinuteRuleCheck(5),), RejectActionCheck(), reset_on_success)


PLAIN = minute_check("ip-minute")
RESETTING = minute_check("user-minute", reset_on_success=True)


class RecordingStorage:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    async def check_and_record(self, checks, request_id): ...

    async def settle(self, checks, request_id, *, refund, reset):
        if self.fail:
            raise ConnectionError("storage down")
        self.calls.append(
            {
                "request_id": request_id,
                "checks": tuple(key for check in checks for key in check.rule_keys),
                "refund": refund,
                "reset": tuple(key for check in reset for key in check.rule_keys),
            }
        )

    async def unlock(self, keys): ...

    async def flush(self, prefix): ...


class ListLogger:
    def __init__(self):
        self.warnings = []

    def debug(self, msg): ...

    def info(self, msg): ...

    def warning(self, msg):
        self.warnings.append(msg)

    def error(self, msg): ...


class InvalidCredentials(Exception):
    pass


def record(count=CountMode.ALL, failure_statuses=frozenset({401})):
    item = _OutcomeRecord()
    item.count = count
    item.failure_statuses = failure_statuses
    return item


def make_app(storage, count=CountMode.ALL, failure_statuses=frozenset({401}), checks=(PLAIN,), logger=None):
    app = FastAPI()

    def fill(request):
        _OutcomeRecord.extract(request.scope).fill(checks, count, failure_statuses, storage, logger or ListLogger())

    @app.get("/status/{code}")
    async def status(code: int, request: Request):
        fill(request)
        return JSONResponse({"id": _OutcomeRecord.extract(request.scope).request_id}, status_code=code)

    @app.get("/http-exception")
    async def http_exception(request: Request):
        fill(request)
        raise HTTPException(status_code=401)

    @app.get("/handled")
    async def handled(request: Request):
        fill(request)
        raise InvalidCredentials()

    @app.get("/crash")
    async def crash(request: Request):
        fill(request)
        raise RuntimeError("database down")

    @app.get("/not-limited")
    async def not_limited():
        return {"ok": True}

    @app.get("/rejected")
    async def rejected():
        return JSONResponse({}, status_code=429)

    @app.exception_handler(InvalidCredentials)
    async def invalid_credentials(request, exc):
        return JSONResponse({"error": "invalid"}, status_code=401)

    _OutcomeMiddleware.install_outcome_middleware(app)
    return app


def client(app):
    return TestClient(app, raise_server_exceptions=False)


class TestRecord:
    def test_new_record_is_empty_but_has_an_id(self):
        item = _OutcomeRecord()
        assert not item.filled
        assert isinstance(item.request_id, str) and item.request_id
        assert _OutcomeRecord().request_id != item.request_id

    def test_fill(self):
        storage, logger = RecordingStorage(), ListLogger()
        item = _OutcomeRecord()
        item.fill((PLAIN, RESETTING), CountMode.FAILURES, frozenset({401}), storage, logger)
        assert item.filled
        assert item.checks == (PLAIN, RESETTING)
        assert item.reset_checks == (RESETTING,)
        assert (item.count, item.failure_statuses, item.storage, item.logger) == (
            CountMode.FAILURES,
            frozenset({401}),
            storage,
            logger,
        )

    @pytest.mark.parametrize(
        ("count", "status", "refund"),
        [
            (CountMode.ALL, 200, False),
            (CountMode.ALL, 401, False),
            (CountMode.ALL, 404, False),
            (CountMode.ALL, 500, True),
            (CountMode.ALL, 503, True),
            (CountMode.FAILURES, 401, False),
            (CountMode.FAILURES, 200, True),
            (CountMode.FAILURES, 404, True),
            (CountMode.FAILURES, 500, True),
        ],
    )
    def test_refund_rules(self, count, status, refund):
        assert record(count).must_refund(status) is refund

    @pytest.mark.parametrize(("status", "success"), [(200, True), (302, True), (404, True), (401, False), (500, False)])
    def test_success_is_neither_failure_nor_5xx(self, status, success):
        assert record().is_success(status) is success

    @pytest.mark.parametrize(("status", "server"), [(499, False), (500, True), (503, True)])
    def test_server_failure(self, status, server):
        assert record().is_server_failure(status) is server

    @pytest.mark.parametrize(("status", "failure"), [(401, True), (403, False), (500, False)])
    def test_request_failure(self, status, failure):
        assert record().is_request_failure(status) is failure


class TestScopeRecord:
    def test_attach_and_get(self):
        scope = {}
        item = _OutcomeRecord.attach(scope)
        assert isinstance(item, _OutcomeRecord)
        assert _OutcomeRecord.extract(scope) is item
        assert _OutcomeRecord.extract(scope, strict=False) is item

    def test_attach_twice(self):
        scope = {}
        _OutcomeRecord.attach(scope)
        with pytest.raises(HeimdallRuntimeError, match="already attached"):
            _OutcomeRecord.attach(scope)

    @pytest.mark.parametrize("scope", [{}, {"fastapi_heimdall": 5}])
    def test_strict_get_raises(self, scope):
        with pytest.raises(HeimdallRuntimeError):
            _OutcomeRecord.extract(scope)

    @pytest.mark.parametrize("scope", [{}, {"fastapi_heimdall": 5}])
    def test_non_strict_get_returns_none(self, scope):
        assert _OutcomeRecord.extract(scope, strict=False) is None


class TestMiddleware:
    def test_count_all_keeps_a_success(self):
        storage = RecordingStorage()
        client(make_app(storage)).get("/status/200")
        assert storage.calls == []

    def test_count_failures_refunds_a_success(self):
        storage = RecordingStorage()
        response = client(make_app(storage, count=CountMode.FAILURES)).get("/status/200")
        assert storage.calls == [
            {"request_id": response.json()["id"], "checks": ("ip-minute",), "refund": True, "reset": ()}
        ]

    def test_count_failures_keeps_a_failure(self):
        storage = RecordingStorage()
        client(make_app(storage, count=CountMode.FAILURES)).get("/status/401")
        assert storage.calls == []

    def test_http_exception_status_is_read(self):
        storage = RecordingStorage()
        response = client(make_app(storage, count=CountMode.FAILURES)).get("/http-exception")
        assert response.status_code == 401
        assert storage.calls == []

    def test_status_from_the_apps_exception_handler_is_read(self):
        storage = RecordingStorage()
        response = client(make_app(storage, count=CountMode.FAILURES)).get("/handled")
        assert response.status_code == 401
        assert storage.calls == []

    def test_unhandled_exception_is_500_and_refunded_even_with_count_all(self):
        storage = RecordingStorage()
        response = client(make_app(storage)).get("/crash")
        assert response.status_code == 500
        assert [(call["refund"], call["reset"]) for call in storage.calls] == [(True, ())]

    def test_exception_is_re_raised(self):
        with pytest.raises(RuntimeError, match="database down"):
            TestClient(make_app(RecordingStorage())).get("/crash")

    def test_success_resets_only_reset_policies(self):
        storage = RecordingStorage()
        client(make_app(storage, checks=(PLAIN, RESETTING))).get("/status/200")
        assert [(call["refund"], call["reset"]) for call in storage.calls] == [(False, ("user-minute",))]

    def test_failure_does_not_reset(self):
        storage = RecordingStorage()
        client(make_app(storage, checks=(PLAIN, RESETTING))).get("/status/401")
        assert storage.calls == []

    def test_crash_does_not_reset(self):
        storage = RecordingStorage()
        client(make_app(storage, checks=(PLAIN, RESETTING))).get("/crash")
        assert [(call["refund"], call["reset"]) for call in storage.calls] == [(True, ())]

    def test_refund_and_reset_are_one_settle_call(self):
        storage = RecordingStorage()
        client(make_app(storage, count=CountMode.FAILURES, checks=(PLAIN, RESETTING))).get("/status/200")
        assert len(storage.calls) == 1
        assert storage.calls[0]["refund"] is True
        assert storage.calls[0]["checks"] == ("ip-minute", "user-minute")
        assert storage.calls[0]["reset"] == ("user-minute",)

    def test_exempted_record_does_nothing(self):
        storage = RecordingStorage()
        item = _OutcomeRecord()
        item.fill((PLAIN,), CountMode.FAILURES, frozenset({401}), storage, ListLogger())
        item.set_exemption(True)
        asyncio.run(item._after_phase(200))
        assert storage.calls == []

    def test_unfilled_record_does_nothing(self):
        storage = RecordingStorage()
        test_client = client(make_app(storage))
        assert test_client.get("/not-limited").json() == {"ok": True}
        assert test_client.get("/rejected").status_code == 429
        assert storage.calls == []

    def test_storage_failure_is_logged_and_response_unchanged(self):
        logger = ListLogger()
        response = client(make_app(RecordingStorage(fail=True), count=CountMode.FAILURES, logger=logger)).get(
            "/status/200"
        )
        assert response.status_code == 200
        assert len(logger.warnings) == 1
        assert "after-phase failed" in logger.warnings[0]


class TestInstall:
    def test_installed_once(self):
        app = make_app(RecordingStorage())
        _OutcomeMiddleware.install_outcome_middleware(app)
        assert sum(m.cls is _OutcomeMiddleware for m in app.user_middleware) == 1

    def test_bind_last_starts_fine(self):
        app = FastAPI()
        app.add_middleware(GZipMiddleware)
        app.add_middleware(CORSMiddleware, allow_origins=["*"])
        _OutcomeMiddleware.install_outcome_middleware(app)

        @app.get("/ok")
        async def ok():
            return {"ok": True}

        with TestClient(app) as test_client:
            assert test_client.get("/ok").json() == {"ok": True}
        assert app.user_middleware[0].cls is _OutcomeMiddleware

    def test_middleware_added_after_bind_fails_at_startup(self):
        app = FastAPI()
        _OutcomeMiddleware.install_outcome_middleware(app)
        app.add_middleware(GZipMiddleware)
        with pytest.raises(HeimdallRuntimeError, match="middleware GZipMiddleware was added after"):
            with TestClient(app):
                pass

    def test_without_lifespan_the_check_runs_on_the_first_request(self):
        app = FastAPI()
        _OutcomeMiddleware.install_outcome_middleware(app)
        app.add_middleware(GZipMiddleware)
        with pytest.raises(HeimdallRuntimeError, match="outcome middleware is outermost"):
            TestClient(app).get("/")

    def test_after_the_app_started_is_refused(self):
        app = FastAPI()
        TestClient(app).get("/")
        with pytest.raises(HeimdallRuntimeError, match="called after the app started serving"):
            _OutcomeMiddleware.install_outcome_middleware(app)
