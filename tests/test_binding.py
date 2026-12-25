import logging
import warnings

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from _client import make_client
from starlette.applications import Starlette
from starlette.routing import Mount, Route, Router

from fastapi_heimdall import RateLimiter
from fastapi_heimdall.binding import _collect_decorated_endpoints, _execute_bind, bind
from fastapi_heimdall.budget import Budget
from fastapi_heimdall.checks import CheckResult, LockoutActionCheckResult, MinuteRuleCheckResult, PolicyCheckResult
from fastapi_heimdall.errors import HeimdallError, HeimdallRuntimeError, HeimdallTypeError
from fastapi_heimdall.handlers import install_default_handlers
from fastapi_heimdall.identity import IP, Identity
from fastapi_heimdall.keys import endpoint_route_hash
from fastapi_heimdall.outcome import _OutcomeMiddleware
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.rules import MinuteRule

POLICY = Policy(IP, MinuteRule(5))


class RecordingStorage:
    def __init__(self, allowed=True):
        self.allowed = allowed
        self.scopes = []

    async def check_and_record(self, checks, request_id):
        self.scopes.append(checks[0].rule_keys[0].split(":")[1])
        if self.allowed:
            return CheckResult(True)
        locked = PolicyCheckResult("policy", (MinuteRuleCheckResult(5, 0, 30),), LockoutActionCheckResult(locked_for=30))
        return CheckResult(False, (locked,))

    async def settle(self, checks, request_id, *, refund, reset): ...

    async def unlock(self, keys): ...

    async def flush(self, prefix): ...


def make_limiter(**kwargs):
    return RateLimiter(RecordingStorage(), **kwargs)


def templates(app):
    return sorted((found.template, method) for found in _collect_decorated_endpoints(app) for method in found.methods)


def client(app):
    return make_client(app, raise_server_exceptions=False)


class TestWalk:
    def test_direct_routes(self):
        limiter, app = make_limiter(), FastAPI()

        @app.get("/a")
        @limiter.rate_limit(POLICY)
        async def a(): ...

        @app.api_route("/b", methods=["GET", "POST"])
        @limiter.rate_limit(POLICY)
        def b(): ...

        @app.get("/free")
        async def free(): ...

        assert templates(app) == [("/a", "GET"), ("/b", "GET"), ("/b", "POST")]

    def test_converters_are_kept(self):
        limiter, app = make_limiter(), FastAPI()

        @app.get("/files/{file_path:path}")
        @limiter.rate_limit(POLICY)
        async def files(file_path: str): ...

        assert templates(app) == [("/files/{file_path:path}", "GET")]

    def test_included_routers_with_prefixes_and_nesting(self):
        limiter, app = make_limiter(), FastAPI()
        outer, inner = APIRouter(prefix="/r1"), APIRouter(prefix="/inner")

        @outer.get("/items/{item_id}")
        @limiter.rate_limit(POLICY)
        async def items(item_id: int): ...

        @inner.post("/deep")
        @limiter.rate_limit(POLICY)
        async def deep(): ...

        outer.include_router(inner, prefix="/lvl2")
        app.include_router(outer, prefix="/api")
        assert templates(app) == [("/api/r1/items/{item_id}", "GET"), ("/api/r1/lvl2/inner/deep", "POST")]

    def test_mounts_at_every_level(self):
        limiter, app, sub, deeper = make_limiter(), FastAPI(), FastAPI(), FastAPI()
        router = APIRouter(prefix="/sr")

        @router.get("/x")
        @limiter.rate_limit(POLICY)
        async def x(): ...

        @deeper.patch("/z")
        @limiter.rate_limit(POLICY)
        async def z(): ...

        sub.include_router(router)
        sub.mount("/deeper", deeper)
        app.mount("/sub", sub)
        assert templates(app) == [("/sub/deeper/z", "PATCH"), ("/sub/sr/x", "GET")]

    def test_plain_starlette_mounts_routers_and_apps(self):
        limiter, app = make_limiter(), FastAPI()

        @limiter.rate_limit(POLICY)
        async def ping(request): ...

        @limiter.rate_limit(POLICY)
        async def pong(request): ...

        @limiter.rate_limit(POLICY)
        async def star(request): ...

        app.router.routes.append(Mount("/plain", routes=[Route("/ping", ping, methods=["POST"])]))
        app.mount("/router", Router(routes=[Route("/pong", pong, methods=["POST"])]))
        app.mount("/starlette", Starlette(routes=[Route("/s", star, methods=["POST"])]))
        assert templates(app) == [("/plain/ping", "POST"), ("/router/pong", "POST"), ("/starlette/s", "POST")]

    def test_root_mount(self):
        limiter, app, catch_all = make_limiter(), FastAPI(), FastAPI()

        @catch_all.get("/root")
        @limiter.rate_limit(POLICY)
        async def root(): ...

        app.mount("/", catch_all)
        assert templates(app) == [("/root", "GET")]

    def test_custom_route_class(self):
        class CustomRoute(APIRoute):
            pass

        limiter, app = make_limiter(), FastAPI()
        router = APIRouter(prefix="/custom", route_class=CustomRoute)

        @router.get("/x")
        @limiter.rate_limit(POLICY)
        async def x(): ...

        app.include_router(router)
        assert templates(app) == [("/custom/x", "GET")]


class TestBindLifecycle:
    def make_app(self, limiter=None):
        limiter = limiter or make_limiter()
        app = FastAPI()

        @app.post("/login")
        @limiter.rate_limit(POLICY)
        async def login():
            return {"ok": True}

        return app, limiter

    def test_lifespan_binds_and_a_restart_does_not_rebind(self):
        app, limiter = self.make_app()
        bind(app)
        assert limiter.bound is False
        for _ in range(2):
            with make_client(app) as test_client:
                assert test_client.post("/login").status_code == 200
        assert limiter.bound is True

    def test_without_lifespan_the_first_request_binds(self):
        app, limiter = self.make_app()
        bind(app)
        test_client = client(app)
        assert [test_client.post("/login").status_code for _ in range(2)] == [200, 200]
        assert limiter.bound is True

    def test_bind_can_be_called_before_the_routes_exist(self):
        limiter, app = make_limiter(), FastAPI()
        bind(app)
        router = APIRouter(prefix="/late")

        @router.get("/x")
        @limiter.rate_limit(POLICY)
        async def x():
            return {}

        app.include_router(router)
        assert client(app).get("/late/x").status_code == 200

    def test_bind_twice_is_a_no_op(self):
        app, _ = self.make_app()
        bind(app)
        bind(app)
        assert sum(m.cls is _OutcomeMiddleware for m in app.user_middleware) == 1
        assert len(app.user_middleware) == 2
        assert client(app).post("/login").status_code == 200

    def test_outcome_middleware_is_outermost(self):
        app, _ = self.make_app()
        app.add_middleware(GZipMiddleware)
        bind(app)
        assert app.user_middleware[0].cls is _OutcomeMiddleware

    def test_bind_after_start_is_refused(self):
        app, _ = self.make_app()
        TestClient(app).get("/")
        with pytest.raises(HeimdallRuntimeError, match="must be called before the application starts"):
            bind(app)

    @pytest.mark.parametrize(("app", "strict", "message"), [("app", True, "needs a FastAPI / Starlette app"), (None, 1, "strict must be a bool")])
    def test_argument_types(self, app, strict, message):
        with pytest.raises(HeimdallTypeError, match=message):
            bind(FastAPI() if app is None else app, strict)

    def test_never_bound_endpoint_fails_loudly(self):
        app, _ = self.make_app()
        with pytest.raises(HeimdallRuntimeError, match="was never bound"):
            make_client(app).post("/login")


class TestRequests:
    def test_keys_use_the_full_path_everywhere(self):
        limiter = make_limiter()
        app, sub = FastAPI(), FastAPI()
        router, sub_router = APIRouter(prefix="/r"), APIRouter(prefix="/sr")

        @app.get("/direct")
        @limiter.rate_limit(POLICY)
        async def direct():
            return {}

        @router.get("/x")
        @limiter.rate_limit(POLICY)
        async def x():
            return {}

        @sub_router.get("/y/{item_id}")
        @limiter.rate_limit(POLICY)
        async def y(item_id: int):
            return {}

        app.include_router(router, prefix="/api")
        sub.include_router(sub_router)
        app.mount("/sub", sub)
        bind(app)
        test_client = client(app)
        assert [test_client.get(url).status_code for url in ("/direct", "/api/r/x", "/sub/sr/y/7")] == [200, 200, 200]
        expected = [endpoint_route_hash(t) for t in ("/direct", "/api/r/x", "/sub/sr/y/{item_id}")]
        assert limiter.storage.scopes == expected

    def test_rejected_request(self):
        limiter = RateLimiter(RecordingStorage(allowed=False))
        app = FastAPI()
        install_default_handlers(app)

        @app.get("/x")
        @limiter.rate_limit(POLICY)
        async def x():
            return {}

        bind(app)
        response = client(app).get("/x")
        assert response.status_code == 429
        assert response.headers["retry-after"] == "30"

    def test_exempt_request_is_not_counted(self):
        limiter = make_limiter(exempt=lambda ctx: True)
        app = FastAPI()

        @app.get("/x")
        @limiter.rate_limit(POLICY)
        async def x():
            return {}

        bind(app)
        assert client(app).get("/x").status_code == 200
        assert limiter.storage.scopes == []

    def test_disabled_limiter_does_not_count(self):
        limiter = make_limiter()
        limiter.disable()
        app = FastAPI()

        @app.get("/x")
        @limiter.rate_limit(POLICY)
        async def x():
            return {}

        bind(app)
        assert client(app).get("/x").status_code == 200
        assert limiter.storage.scopes == []


class TestChecks:
    def problem_app(self):
        first, second = make_limiter(prefix="p"), make_limiter(prefix="p")
        app = FastAPI()

        @app.post("/a")
        @first.rate_limit(Policy(Identity.from_argument("username"), MinuteRule(5)))
        async def a(user_name: str): ...

        @first.rate_limit(POLICY)
        async def orphan(): ...

        @app.get("/dup")
        @first.rate_limit(POLICY)
        async def d1(): ...

        @app.get("/dup")
        @second.rate_limit(POLICY)
        async def d2(): ...

        @app.get("/b1")
        @first.shared_rate_limit(Budget("auth", POLICY))
        async def b1(): ...

        @app.get("/b2")
        @second.shared_rate_limit(Budget("auth", POLICY))
        async def b2(): ...

        return app, first, second

    def test_strict_lists_every_problem_and_freezes_nothing(self):
        app, first, second = self.problem_app()
        with pytest.raises(HeimdallRuntimeError) as info:
            _execute_bind(app, strict=True)
        message = str(info.value)
        assert "found 4 problem(s)" in message
        assert "reads argument 'username'" in message
        assert "orphan" in message and "no route" in message
        assert "GET /dup is served by" in message
        assert "budget 'auth' is defined twice" in message
        assert (first.bound, second.bound) == (False, False)

    def test_a_failed_bind_can_be_retried(self):
        app, _, _ = self.problem_app()
        for _ in range(2):
            with pytest.raises(HeimdallRuntimeError, match="found 4 problem"):
                _execute_bind(app, strict=True)

    def test_non_strict_warns_and_binds(self):
        app, first, second = self.problem_app()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            _execute_bind(app, strict=False)
        assert len(caught) == 4
        assert all(issubclass(item.category, RuntimeWarning) for item in caught)
        assert (first.bound, second.bound) == (True, True)

    def test_strict_problem_stops_startup(self):
        app, _, _ = self.problem_app()
        bind(app)
        with pytest.raises(HeimdallRuntimeError, match="found 4 problem"):
            with TestClient(app):
                pass

    def test_same_budget_object_is_allowed(self):
        shared = Budget("auth", POLICY)
        first, second, app = make_limiter(prefix="p"), make_limiter(prefix="p"), FastAPI()

        @app.get("/b1")
        @first.shared_rate_limit(shared)
        async def b1(): ...

        @app.get("/b2")
        @second.shared_rate_limit(shared)
        async def b2(): ...

        _execute_bind(app)
        assert first.bound and second.bound

    def test_limiter_bound_elsewhere_is_refused(self):
        limiter = make_limiter()
        router = APIRouter()

        @router.get("/x")
        @limiter.rate_limit(POLICY)
        async def x(): ...

        first, second = FastAPI(), FastAPI()
        first.include_router(router)
        second.include_router(router)
        _execute_bind(first)
        with pytest.raises(HeimdallError, match="already bound"):
            _execute_bind(second)

    def test_disabled_limiter_is_logged(self, caplog):
        limiter = make_limiter()
        limiter.disable()
        app = FastAPI()

        @app.get("/x")
        @limiter.rate_limit(POLICY)
        async def x(): ...

        with caplog.at_level(logging.WARNING, logger="fastapi_heimdall"):
            _execute_bind(app)
        assert "limiter disabled: 1 endpoint(s) run without limits" in caplog.text


class TestRouterIncludedTwice:
    def test_refused_when_one_route_object_serves_two_paths(self):
        limiter, app = make_limiter(), FastAPI()
        router = APIRouter()

        @router.get("/shared")
        @limiter.rate_limit(POLICY)
        async def shared(): ...

        app.include_router(router, prefix="/v1")
        app.include_router(router, prefix="/v2")
        one_route_object = len({id(found.Starlette_route) for found in _collect_decorated_endpoints(app)}) == 1
        if one_route_object:
            with pytest.raises(HeimdallError, match=r"reachable under two paths through one route"):
                _execute_bind(app)
        else:
            _execute_bind(app)
            assert templates(app) == [("/v1/shared", "GET"), ("/v2/shared", "GET")]
