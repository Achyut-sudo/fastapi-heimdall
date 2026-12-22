import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.testclient import TestClient

from fastapi_heimdall.enums import CountMode
from fastapi_heimdall.errors import HeimdallRuntimeError
from fastapi_heimdall.identity import IP, Identity
from fastapi_heimdall.outcome import _OutcomeMiddleware, _OutcomeRecord, get_record, install_outcome_middleware
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.rules import MinuteRule
from fastapi_heimdall.storage import PolicyCheck

PLAIN = PolicyCheck(Policy(IP, MinuteRule(5)), ("ip-minute",))
RESETTING = PolicyCheck(
    Policy(Identity.from_header("X-User", shared=False), MinuteRule(5), reset_on_success=True), ("user-minute",)
)


class RecordingStorage:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    async def check_and_record(self, checks, request_id): ...

    async def refund(self, checks, request_id):
        if self.fail:
            raise ConnectionError("storage down")
        self.calls.append(("refund", request_id, tuple(c.rule_keys for c in checks)))

    async def reset(self, checks):
        if self.fail:
            raise ConnectionError("storage down")
        self.calls.append(("reset", tuple(c.rule_keys for c in checks)))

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


def make_app(storage, count=CountMode.ALL, failure_statuses=frozenset({401}), checks=(PLAIN,), logger=None):
    app = FastAPI()

    def fill(request):
        get_record(request.scope).fill("req-1", checks, count, failure_statuses, storage, logger or ListLogger())

    @app.get("/status/{code}")
    async def status(code: int, request: Request):
        fill(request)
        return JSONResponse({}, status_code=code)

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
    async def rejected(request: Request):
        return JSONResponse({}, status_code=429)

    @app.exception_handler(InvalidCredentials)
    async def invalid_credentials(request, exc):
        return JSONResponse({"error": "invalid"}, status_code=401)

    install_outcome_middleware(app)
    return app


def client(app):
    return TestClient(app, raise_server_exceptions=False)


class TestRecord:
    def test_empty_record_is_not_filled(self):
        assert not _OutcomeRecord().filled

    def test_fill_keeps_only_reset_policies_for_reset(self):
        record = _OutcomeRecord()
        record.fill("r", (PLAIN, RESETTING), CountMode.ALL, frozenset({401}), RecordingStorage(), ListLogger())
        assert record.filled
        assert record.reset_checks == (RESETTING,)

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
        record = _OutcomeRecord(count=count, failure_statuses=frozenset({401}))
        assert record.must_refund(status) is refund

    @pytest.mark.parametrize(("status", "success"), [(200, True), (302, True), (404, True), (401, False), (500, False)])
    def test_success_is_neither_failure_nor_5xx(self, status, success):
        assert _OutcomeRecord(failure_statuses=frozenset({401})).is_success(status) is success


class TestMiddleware:
    def test_count_all_keeps_a_success(self):
        storage = RecordingStorage()
        client(make_app(storage)).get("/status/200")
        assert storage.calls == []

    def test_count_failures_refunds_a_success(self):
        storage = RecordingStorage()
        client(make_app(storage, count=CountMode.FAILURES)).get("/status/200")
        assert storage.calls == [("refund", "req-1", (("ip-minute",),))]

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
        assert storage.calls == [("refund", "req-1", (("ip-minute",),))]

    def test_exception_is_re_raised(self):
        with pytest.raises(RuntimeError, match="database down"):
            TestClient(make_app(RecordingStorage())).get("/crash")

    def test_success_resets_policies_with_reset_on_success(self):
        storage = RecordingStorage()
        client(make_app(storage, checks=(PLAIN, RESETTING))).get("/status/200")
        assert storage.calls == [("reset", (("user-minute",),))]

    def test_failure_does_not_reset(self):
        storage = RecordingStorage()
        client(make_app(storage, checks=(PLAIN, RESETTING))).get("/status/401")
        assert storage.calls == []

    def test_count_failures_success_refunds_and_resets(self):
        storage = RecordingStorage()
        client(make_app(storage, count=CountMode.FAILURES, checks=(PLAIN, RESETTING))).get("/status/200")
        assert storage.calls == [
            ("refund", "req-1", (("ip-minute",), ("user-minute",))),
            ("reset", (("user-minute",),)),
        ]

    def test_unfilled_record_does_nothing(self):
        storage = RecordingStorage()
        test_client = client(make_app(storage))
        assert test_client.get("/not-limited").json() == {"ok": True}
        assert test_client.get("/rejected").status_code == 429
        assert storage.calls == []

    def test_storage_failure_is_logged_and_response_unchanged(self):
        logger = ListLogger()
        response = client(make_app(RecordingStorage(fail=True), count=CountMode.FAILURES, logger=logger)).get("/status/200")
        assert response.status_code == 200
        assert len(logger.warnings) == 1
        assert "after-phase failed" in logger.warnings[0]


class TestInstall:
    def test_installed_once(self):
        app = make_app(RecordingStorage())
        install_outcome_middleware(app)
        assert sum(m.cls is _OutcomeMiddleware for m in app.user_middleware) == 1

    def test_outermost_user_middleware(self):
        app = FastAPI()
        app.add_middleware(type("Other", (), {"__init__": lambda self, app: None}))
        install_outcome_middleware(app)
        assert app.user_middleware[0].cls is _OutcomeMiddleware

    def test_bind_last_starts_fine(self):
        app = FastAPI()
        app.add_middleware(GZipMiddleware)
        app.add_middleware(CORSMiddleware, allow_origins=["*"])
        install_outcome_middleware(app)

        @app.get("/ok")
        async def ok():
            return {"ok": True}

        with TestClient(app) as test_client:
            assert test_client.get("/ok").json() == {"ok": True}
        assert app.user_middleware[0].cls is _OutcomeMiddleware

    def test_middleware_added_after_bind_fails_at_startup(self):
        app = FastAPI()
        install_outcome_middleware(app)
        app.add_middleware(GZipMiddleware)
        with pytest.raises(HeimdallRuntimeError, match="middleware GZipMiddleware was added after"):
            with TestClient(app):
                pass

    def test_without_lifespan_the_check_runs_on_the_first_request(self):
        app = FastAPI()
        install_outcome_middleware(app)
        app.add_middleware(GZipMiddleware)
        with pytest.raises(HeimdallRuntimeError, match="so the rate limiter's outcome middleware is outermost"):
            TestClient(app).get("/")

    def test_after_the_app_started_is_refused(self):
        app = FastAPI()
        TestClient(app).get("/")
        with pytest.raises(HeimdallRuntimeError, match="called after the app started serving"):
            install_outcome_middleware(app)
