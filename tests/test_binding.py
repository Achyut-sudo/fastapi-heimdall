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
from fastapi.responses import JSONResponse

from fastapi_heimdall.errors import HeimdallError, HeimdallRuntimeError, HeimdallTypeError, RateLimitedError
from fastapi_heimdall.handlers import install_default_handlers
from fastapi_heimdall.identity import IP, Identity
from fastapi_heimdall.keys import endpoint_scope_hash
from fastapi_heimdall.outcome import _OutcomeMiddleware
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.rules import MinuteRule

POLICY = Policy(IP, MinuteRule(5))


class RecordingStorage:
    def __init__(self, allowed=True):
        self.allowed = allowed
        self.scopes = []

    async def check_and_record(self, checks, request_id):
        self.scopes.append(checks[0].rule_keys[0].split(":")[1].strip("{}"))
        if self.allowed:
            return CheckResult(True)
        locked = PolicyCheckResult("policy", (MinuteRuleCheckResult(5, 0, 30),), LockoutActionCheckResult(locked_for=30))
        return CheckResult(False, (locked,))

    async def settle(self, checks, request_id, *, refund, reset): ...

    async def unlock(self, keys): ...

    async def flush(self, prefix): ...


def handled_app():
    app = FastAPI()
    install_default_handlers(app)
    return app


def make_limiter(**kwargs):
    return RateLimiter(RecordingStorage(), **{"prefix": "h_rl", **kwargs})


def templates(app):
    return sorted((found.template, method) for found in _collect_decorated_endpoints(app) for method in found.methods)


def client(app):
    return make_client(app, raise_server_exceptions=False)


class TestWalk:
    def test_direct_routes(self):
        limiter, app = make_limiter(), handled_app()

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
        limiter, app = make_limiter(), handled_app()

        @app.get("/files/{file_path:path}")
        @limiter.rate_limit(POLICY)
        async def files(file_path: str): ...

        assert templates(app) == [("/files/{file_path:path}", "GET")]

    def test_included_routers_with_prefixes_and_nesting(self):
        limiter, app = make_limiter(), handled_app()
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
        limiter, app, sub, deeper = make_limiter(), handled_app(), handled_app(), handled_app()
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

    @pytest.mark.parametrize("kind", ["mount", "router", "starlette_app"])
    def test_plain_starlette_routes_are_refused(self, kind):
        limiter, app = make_limiter(), handled_app()

        @limiter.rate_limit(POLICY)
        async def ping(request): ...

        route = Route("/ping", ping, methods=["POST"])
        if kind == "mount":
            app.router.routes.append(Mount("/plain", routes=[route]))
        elif kind == "router":
            app.mount("/plain", Router(routes=[route]))
        else:
            app.mount("/plain", Starlette(routes=[route]))
        with pytest.raises(HeimdallTypeError, match=r"is served by a plain Starlette route at '/plain/ping'; rate limits support FastAPI routes only"):
            templates(app)

    def test_plain_starlette_route_is_refused_even_when_not_strict(self):
        limiter, app = make_limiter(), handled_app()

        @limiter.rate_limit(POLICY)
        async def ping(request): ...

        app.router.routes.append(Route("/ping", ping, methods=["POST"]))
        with pytest.raises(HeimdallTypeError, match="FastAPI routes only"):
            _execute_bind(app, strict=False)
        assert limiter.bound is False

    def test_untagged_plain_starlette_routes_are_allowed(self):
        limiter, app = make_limiter(), handled_app()

        async def health(request): ...

        @app.get("/x")
        @limiter.rate_limit(POLICY)
        async def x(): ...

        app.router.routes.append(Route("/health", health))
        app.mount("/static", Starlette(routes=[Route("/file", health)]))
        assert templates(app) == [("/x", "GET")]

    def test_root_mount(self):
        limiter, app, catch_all = make_limiter(), handled_app(), handled_app()

        @catch_all.get("/root")
        @limiter.rate_limit(POLICY)
        async def root(): ...

        app.mount("/", catch_all)
        assert templates(app) == [("/root", "GET")]

    def test_custom_route_class(self):
        class CustomRoute(APIRoute):
            pass

        limiter, app = make_limiter(), handled_app()
        router = APIRouter(prefix="/custom", route_class=CustomRoute)

        @router.get("/x")
        @limiter.rate_limit(POLICY)
        async def x(): ...

        app.include_router(router)
        assert templates(app) == [("/custom/x", "GET")]


class TestBindLifecycle:
    def make_app(self, limiter=None):
        limiter = limiter or make_limiter()
        app = handled_app()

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
        limiter, app = make_limiter(), handled_app()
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
            bind(handled_app() if app is None else app, strict)

    def test_never_bound_endpoint_fails_loudly(self):
        app, _ = self.make_app()
        with pytest.raises(HeimdallRuntimeError, match="was never bound"):
            make_client(app).post("/login")


class TestRequests:
    def test_keys_use_the_full_path_everywhere(self):
        limiter = make_limiter()
        app, sub = handled_app(), handled_app()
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
        expected = [endpoint_scope_hash(f"GET[{t}]") for t in ("/direct", "/api/r/x", "/sub/sr/y/{item_id}")]
        assert limiter.storage.scopes == expected

    def test_rejected_request(self):
        limiter = RateLimiter(RecordingStorage(allowed=False), prefix="h_rl")
        app = handled_app()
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
        app = handled_app()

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
        app = handled_app()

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
        app = handled_app()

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
        first, second, app = make_limiter(prefix="p"), make_limiter(prefix="p"), handled_app()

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

        first, second = handled_app(), handled_app()
        first.include_router(router)
        second.include_router(router)
        _execute_bind(first)
        with pytest.raises(HeimdallError, match="already bound"):
            _execute_bind(second)

    def test_disabled_limiter_is_logged(self, caplog):
        limiter = make_limiter()
        limiter.disable()
        app = handled_app()

        @app.get("/x")
        @limiter.rate_limit(POLICY)
        async def x(): ...

        with caplog.at_level(logging.WARNING, logger="fastapi_heimdall"):
            _execute_bind(app)
        assert "limiter disabled: 1 endpoint(s) run without limits" in caplog.text


class TestRouterIncludedTwice:
    def test_refused_when_one_route_object_serves_two_paths(self):
        limiter, app = make_limiter(), handled_app()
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


class TestMountedHandlers:
    def rejecting_limiter(self):
        return RateLimiter(RecordingStorage(allowed=False), prefix="h_rl")

    def mounted_endpoint(self, limiter, sub_app, policy=POLICY):
        @sub_app.get("/x")
        @limiter.rate_limit(policy)
        async def x():
            return {}

    def test_limit_hit_inside_a_mounted_app_is_a_429(self):
        limiter, app, sub = self.rejecting_limiter(), handled_app(), FastAPI()
        self.mounted_endpoint(limiter, sub)
        app.mount("/sub", sub)
        bind(app)
        response = client(app).get("/sub/x")
        assert response.status_code == 429
        assert response.headers["retry-after"] == "30"

    def test_nested_mounts(self):
        limiter, app, outer, inner = self.rejecting_limiter(), handled_app(), FastAPI(), FastAPI()
        self.mounted_endpoint(limiter, inner)
        outer.mount("/inner", inner)
        app.mount("/outer", outer)
        bind(app)
        assert client(app).get("/outer/inner/x").status_code == 429

    def test_missing_identity_inside_a_mounted_app_is_a_401(self):
        limiter, app, sub = make_limiter(), handled_app(), FastAPI()
        self.mounted_endpoint(limiter, sub, Policy(Identity.from_header("X-Api-Key", shared=False, claimed=False), MinuteRule(5)))
        app.mount("/sub", sub)
        bind(app)
        response = client(app).get("/sub/x")
        assert response.status_code == 401
        assert response.json()["error"] == "identity_missing"

    def test_the_root_apps_custom_handler_is_used_inside_mounts(self):
        limiter, app, sub = self.rejecting_limiter(), handled_app(), FastAPI()

        @app.exception_handler(RateLimitedError)
        async def custom(request, exc):
            return JSONResponse({"custom": True}, status_code=503)

        self.mounted_endpoint(limiter, sub)
        app.mount("/sub", sub)
        bind(app)
        response = client(app).get("/sub/x")
        assert (response.status_code, response.json()) == (503, {"custom": True})

    def test_a_mounted_apps_own_handler_is_kept(self):
        limiter, app, sub = self.rejecting_limiter(), handled_app(), FastAPI()

        @sub.exception_handler(RateLimitedError)
        async def own(request, exc):
            return JSONResponse({"own": True}, status_code=429)

        self.mounted_endpoint(limiter, sub)
        app.mount("/sub", sub)
        bind(app)
        assert client(app).get("/sub/x").json() == {"own": True}

    def test_mounted_router_needs_no_handlers(self):
        limiter, app, router = self.rejecting_limiter(), handled_app(), APIRouter()

        @router.get("/ping")
        @limiter.rate_limit(POLICY)
        async def ping():
            return {}

        app.mount("/router", router)
        bind(app)
        assert client(app).get("/router/ping").status_code == 429

    def test_bind_installs_the_default_handlers_on_the_main_app(self):
        limiter, app, sub = self.rejecting_limiter(), FastAPI(), FastAPI()

        @app.get("/x")
        @limiter.rate_limit(POLICY)
        async def x():
            return {}

        self.mounted_endpoint(limiter, sub)
        app.mount("/sub", sub)
        bind(app)
        assert RateLimitedError in app.exception_handlers
        assert [client(app).get(url).status_code for url in ("/x", "/sub/x")] == [429, 429]

    def test_a_custom_handler_added_after_bind_still_wins(self):
        limiter, app, sub = self.rejecting_limiter(), FastAPI(), FastAPI()

        @app.get("/x")
        @limiter.rate_limit(POLICY)
        async def x():
            return {}

        self.mounted_endpoint(limiter, sub)
        app.mount("/sub", sub)
        bind(app)

        @app.exception_handler(RateLimitedError)
        async def custom(request, exc):
            return JSONResponse({"custom": True}, status_code=503)

        test_client = client(app)
        assert [test_client.get(url).status_code for url in ("/x", "/sub/x")] == [503, 503]

    def test_root_without_handlers_is_a_strict_problem(self):
        limiter, app = make_limiter(), FastAPI()

        @app.get("/x")
        @limiter.rate_limit(POLICY)
        async def x(): ...

        with pytest.raises(HeimdallRuntimeError) as info:
            _execute_bind(app, strict=True)
        assert "no exception handler for RateLimitedError" in str(info.value)
        assert "no exception handler for MissingIdentity" in str(info.value)
        assert "no exception handler for StorageUnavailableError" in str(info.value)

    def test_root_without_handlers_warns_when_not_strict(self):
        limiter, app = make_limiter(), FastAPI()

        @app.get("/x")
        @limiter.rate_limit(POLICY)
        async def x(): ...

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            _execute_bind(app, strict=False)
        assert sum("no exception handler" in str(item.message) for item in caught) == 3
        assert limiter.bound

    def test_app_without_rate_limits_needs_no_handlers(self):
        app = FastAPI()

        @app.get("/free")
        async def free(): ...

        _execute_bind(app, strict=True)

    def test_a_failed_strict_bind_does_not_change_mounted_apps(self):
        limiter, app, sub = make_limiter(), handled_app(), FastAPI()
        self.mounted_endpoint(limiter, sub)

        @limiter.rate_limit(POLICY)
        async def orphan(): ...

        app.mount("/sub", sub)
        with pytest.raises(HeimdallRuntimeError):
            _execute_bind(app, strict=True)
        assert RateLimitedError not in sub.exception_handlers

    def test_mounted_app_that_already_started_is_reported(self):
        limiter, app, sub = make_limiter(), handled_app(), FastAPI()
        self.mounted_endpoint(limiter, sub)
        app.mount("/sub", sub)
        TestClient(sub).get("/")
        with pytest.raises(HeimdallRuntimeError, match="mounted at '/sub' already started before binding"):
            _execute_bind(app, strict=True)
