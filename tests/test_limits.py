from http import HTTPMethod

import pytest
from fastapi.routing import APIRoute
from starlette.routing import Route

from fastapi_heimdall import RateLimiter
from fastapi_heimdall.budget import Budget
from fastapi_heimdall.checks import CheckResult
from fastapi_heimdall.constants import LimitConstants
from fastapi_heimdall.enums import CountMode, KeyScopes
from fastapi_heimdall.errors import HeimdallError, HeimdallRuntimeError, InvalidFailureStatusError
from fastapi_heimdall.identity import IP
from fastapi_heimdall.limits import _EndpointLimit, _Route, _SharedLimit
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.policy_set import PolicySet
from fastapi_heimdall.rules import MinuteRule

TAG = LimitConstants.ENDPOINT_METHOD_TAG_NAME


class FakeStorage:
    async def check_and_record(self, checks, request_id):
        return CheckResult(True)

    async def settle(self, checks, request_id, *, refund, reset): ...

    async def unlock(self, keys): ...

    async def flush(self, prefix): ...


def make_limiter(**kwargs):
    return RateLimiter(FakeStorage(), **{"prefix": "h_rl", **kwargs})


def make_function(name="endpoint"):
    async def endpoint():
        ...

    endpoint.__qualname__ = name
    return endpoint


def endpoint_limit(function=None, limiter=None, **kwargs):
    return _EndpointLimit(
        limiter or make_limiter(), function or make_function(), PolicySet(Policy(IP, MinuteRule(5))), **kwargs
    )


def shared_limit(function=None, name="auth", limiter=None, **kwargs):
    return _SharedLimit(
        limiter or make_limiter(), function or make_function(), Budget(name, Policy(IP, MinuteRule(5))), **kwargs
    )


async def served(): ...


def api_route(template, *methods):
    return APIRoute(template, served, methods=list(methods))


_ALIVE = []


def serve(limit, template, *methods):
    route = api_route(template, *methods)
    _ALIVE.append(route)
    limit.add_routes(template, route)
    return route


def frozen_limit():
    limiter = make_limiter()
    limit = endpoint_limit(limiter=limiter)
    serve(limit, "/items", "GET")
    limiter.bind()
    return limit


class TestRoute:
    def test_stores_template_and_upper_case_method(self):
        route = _Route("/users/{user_id}", "get")
        assert route.endpoint_url == "/users/{user_id}"
        assert route.method == "GET"
        assert type(route.method) is str

    def test_http_method_enum_is_stored_as_plain_str(self):
        route = _Route("/x", HTTPMethod.POST)
        assert route.method == "POST"
        assert type(route.method) is str

    def test_custom_methods_are_allowed(self):
        assert _Route("/x", "purge").method == "PURGE"

    def test_equal_and_same_hash_by_template_and_method(self):
        assert _Route("/x", "get") == _Route("/x", HTTPMethod.GET)
        assert hash(_Route("/x", "get")) == hash(_Route("/x", "GET"))
        assert _Route("/x", "GET") != _Route("/x", "HEAD")
        assert _Route("/x", "GET") != _Route("/y", "GET")
        assert len({_Route("/x", "GET"), _Route("/x", "get")}) == 1

    def test_not_equal_to_other_types(self):
        assert _Route("/x", "GET") != ("/x", "GET")

    @pytest.mark.parametrize("method", ["GE T", "GET\n", "G/ET", "Ü"])
    def test_invalid_method_token(self, method):
        with pytest.raises(ValueError):
            _Route("/x", method)

    def test_empty_method(self):
        with pytest.raises(ValueError, match="must not be empty"):
            _Route("/x", "")

    @pytest.mark.parametrize("method", [0, None, ["GET"]])
    def test_method_must_be_a_str(self, method):
        with pytest.raises(TypeError):
            _Route("/x", method)

    @pytest.mark.parametrize("url", [5, None, b"/x"])
    def test_endpoint_url_must_be_a_str(self, url):
        with pytest.raises(TypeError):
            _Route(url, "GET")

    @pytest.mark.parametrize("url", ["http://host/x", "/a/../b", "x", "/x#frag"])
    def test_invalid_endpoint_url(self, url):
        with pytest.raises(ValueError):
            _Route(url, "GET")

    def test_errors_have_the_library_root(self):
        with pytest.raises(HeimdallError):
            _Route("/x", "")


class TestEndpointLimit:
    def test_defaults(self):
        function = make_function("login")
        limit = endpoint_limit(function)
        assert limit.function is function
        assert limit.qualname.endswith(".login")
        assert limit.owner == f"endpoint {limit.qualname!r}"
        assert limit.count is CountMode.ALL
        assert limit.failure_statuses == frozenset({401, 403})
        assert limit.exempt is None
        assert limit.scope is KeyScopes.ENDPOINT
        assert limit.routes == frozenset()
        assert limit.templates == frozenset()
        assert limit.frozen is False
        assert limit.is_enabled is True

    @pytest.mark.parametrize("limiter", [None, "limiter", object()])
    def test_needs_a_rate_limiter(self, limiter):
        with pytest.raises(TypeError, match="a limit needs the limiter of type RateLimiter"):
            _EndpointLimit(limiter, make_function(), PolicySet(Policy(IP, MinuteRule(5))))

    def test_count_failures(self):
        limit = endpoint_limit(count=CountMode.FAILURES, failure_statuses={401})
        assert limit.count is CountMode.FAILURES
        assert limit.failure_statuses == frozenset({401})

    def test_policies_must_be_a_policy_set(self):
        with pytest.raises(TypeError, match="policies must be a PolicySet"):
            _EndpointLimit(make_limiter(), make_function(), [Policy(IP, MinuteRule(5))])

    @pytest.mark.parametrize("count", ["failures", 1, None])
    def test_count_must_be_count_mode(self, count):
        with pytest.raises(TypeError, match="count must be a CountMode"):
            endpoint_limit(count=count)

    def test_failure_statuses_are_validated_with_the_endpoint_as_owner(self):
        with pytest.raises(InvalidFailureStatusError) as info:
            endpoint_limit(function=make_function("x"), failure_statuses={500})
        assert info.value.owner.startswith("endpoint ")

    def test_function_must_be_callable(self):
        with pytest.raises(TypeError, match="needs the endpoint function"):
            _EndpointLimit(make_limiter(), "not a function", PolicySet(Policy(IP, MinuteRule(5))))

    def test_identity_equality(self):
        first, second = endpoint_limit(), endpoint_limit()
        assert first == first
        assert first != second
        assert len({first, first, second}) == 2


class TestExempt:
    @pytest.mark.parametrize("exempt", [False, lambda ctx: True])
    def test_allowed_values(self, exempt):
        assert endpoint_limit(exempt=exempt).exempt is exempt
        assert shared_limit(exempt=exempt).exempt is exempt

    def test_none_inherits_the_limiters_exempt(self):
        def staff(ctx):
            return True

        limiter = make_limiter(exempt=staff)
        assert endpoint_limit(limiter=limiter).exempt is staff
        assert shared_limit(limiter=limiter).exempt is staff

    def test_false_overrides_the_limiters_exempt(self):
        limiter = make_limiter(exempt=lambda ctx: True)
        assert endpoint_limit(limiter=limiter, exempt=False).exempt is False

    def test_true_is_a_wrong_value(self):
        with pytest.raises(ValueError, match="exempt=True would switch the limit off; remove the decorator instead"):
            endpoint_limit(exempt=True)
        with pytest.raises(HeimdallError):
            shared_limit(exempt=True)

    @pytest.mark.parametrize("exempt", [1, "yes", 0, 1.5])
    def test_other_types_are_refused(self, exempt):
        with pytest.raises(TypeError, match="exempt must be None or a callable"):
            shared_limit(exempt=exempt)


class TestEnable:
    def test_disable_and_enable_the_limit(self):
        limit = endpoint_limit()
        limit.disable()
        assert limit.is_enabled is False
        limit.enable()
        assert limit.is_enabled is True

    def test_disabled_limiter_disables_its_limits(self):
        limiter = make_limiter()
        limit = endpoint_limit(limiter=limiter)
        limiter.disable()
        assert limit.is_enabled is False

    def test_no_switching_after_bind(self):
        limit = frozen_limit()
        with pytest.raises(HeimdallRuntimeError, match="cannot enable: the limit is frozen after bind"):
            limit.enable()
        with pytest.raises(HeimdallRuntimeError, match="cannot disable: the limit is frozen after bind"):
            limit.disable()


class TestRoutes:
    def test_add_routes_adds_every_method_of_the_route(self):
        limit = endpoint_limit()
        serve(limit, "/items", "GET", "POST")
        assert limit.routes == frozenset({_Route("/items", "GET"), _Route("/items", "POST")})
        assert limit.templates == frozenset({"/items"})

    def test_several_routes_and_templates(self):
        limit = endpoint_limit()
        serve(limit, "/items", "GET")
        serve(limit, "/products", "GET")
        serve(limit, "/v2/items", "POST")
        assert limit.templates == frozenset({"/items", "/products", "/v2/items"})
        assert len(limit.routes) == 3

    def test_the_full_path_is_stored_not_the_route_path(self):
        limit = endpoint_limit()
        route = api_route("/users/{user_id}", "GET")
        limit.add_routes("/admin/users/{user_id}", route)
        assert limit.routes == frozenset({_Route("/admin/users/{user_id}", "GET")})

    def test_contains_route_finds_the_route_by_object_and_method(self):
        limit = endpoint_limit()
        route = serve(limit, "/items", "GET", "POST")
        assert limit.contains_route(route, "GET") == _Route("/items", "GET")
        assert limit.contains_route(route, "POST") == _Route("/items", "POST")
        assert limit.contains_route(route, "DELETE") is None
        assert limit.contains_route(api_route("/items", "GET"), "GET") is None

    def test_plain_starlette_routes_work_too(self):
        limit = endpoint_limit()
        route = Route("/ping", served, methods=["GET"])
        limit.add_routes("/plain/ping", route)
        assert limit.contains_route(route, "HEAD") == _Route("/plain/ping", "HEAD")

    def test_the_same_route_and_path_twice_is_harmless(self):
        limit = endpoint_limit()
        route = serve(limit, "/items", "GET")
        limit.add_routes("/items", route)
        assert limit.routes == frozenset({_Route("/items", "GET")})

    def test_one_route_under_two_paths_is_refused(self):
        limit = endpoint_limit()
        route = serve(limit, "/v1/shared", "GET")
        with pytest.raises(ValueError, match=r"reachable under two paths through one route \(/v1/shared and /v2/shared\)"):
            limit.add_routes("/v2/shared", route)

    def test_routes_is_a_frozen_copy(self):
        limit = endpoint_limit()
        serve(limit, "/items", "GET")
        routes = limit.routes
        assert isinstance(routes, frozenset)
        serve(limit, "/products", "GET")
        assert len(routes) == 1

    def test_invalid_template_is_refused(self):
        with pytest.raises(ValueError):
            endpoint_limit().add_routes("items", api_route("/items", "GET"))

    @pytest.mark.parametrize(
        ("arguments", "message"),
        [
            ((5, None, "GET"), "route_template must be a str, got int"),
            (("/items", "route", "GET"), "add_route needs a Starlette Route, got str"),
            (("/items", None, 5), "method must be a str, got 5"),
        ],
    )
    def test_add_route_argument_types(self, arguments, message):
        template, route, method = arguments
        route = api_route("/items", "GET") if route is None else route
        with pytest.raises(TypeError, match=message):
            endpoint_limit().add_route(template, route, method)

    @pytest.mark.parametrize(
        ("route", "method", "message"),
        [("route", "GET", "contains_route needs a Starlette Route, got str"), (None, 5, "method must be a str, got 5")],
    )
    def test_contains_route_argument_types(self, route, method, message):
        route = api_route("/items", "GET") if route is None else route
        with pytest.raises(TypeError, match=message):
            endpoint_limit().contains_route(route, method)

    def test_no_routes_after_bind(self):
        limit = frozen_limit()
        assert limit.frozen is True
        with pytest.raises(HeimdallRuntimeError, match="the limit is frozen after bind"):
            serve(limit, "/items", "POST")


class TestScopeValue:
    def test_endpoint_scope_value_is_the_method_and_full_template_per_route(self):
        limit = endpoint_limit()
        serve(limit, "/items", "GET")
        serve(limit, "/products", "GET")
        assert limit.scope_value(_Route("/items", "GET")) == "GET[/items]"
        assert limit.scope_value(_Route("/products", "get")) == "GET[/products]"

    def test_endpoint_route_must_be_served(self):
        limit = endpoint_limit()
        serve(limit, "/items", "GET")
        with pytest.raises(ValueError, match="is not served at"):
            limit.scope_value(_Route("/items", "POST"))

    def test_endpoint_scope_value_needs_a_route(self):
        limit = endpoint_limit()
        serve(limit, "/items", "GET")
        with pytest.raises(TypeError, match="scope_value needs a _Route"):
            limit.scope_value("/items")

    def test_shared_scope(self):
        limit = shared_limit(name="auth")
        assert limit.scope is KeyScopes.BUDGET
        assert limit.scope_value(_Route("/login", "POST")) == "budget[auth]"
        assert limit.scope_value(_Route("/v2/login", "POST")) == "budget[auth]"

    def test_shared_scope_has_no_colon(self):
        assert ":" not in shared_limit().scope_value(_Route("/login", "POST"))


class TestSharedLimit:
    def test_counting_comes_from_the_budget(self):
        budget = Budget("auth", Policy(IP, MinuteRule(5)), count=CountMode.FAILURES, failure_statuses={401})
        limit = _SharedLimit(make_limiter(), make_function(), budget)
        assert limit.budget is budget
        assert limit.policies is budget.policies
        assert limit.count is CountMode.FAILURES
        assert limit.failure_statuses == frozenset({401})

    @pytest.mark.parametrize("budget", ["auth", None, PolicySet(Policy(IP, MinuteRule(5)))])
    def test_needs_a_budget_object(self, budget):
        with pytest.raises(TypeError, match="needs a Budget object"):
            _SharedLimit(make_limiter(), make_function(), budget)


class TestInject:
    def test_tag_name(self):
        assert TAG == "__heimdall_tag__"

    def test_tags_the_function(self):
        function = make_function()
        limit = endpoint_limit(function)
        assert not hasattr(function, TAG)
        limit._inject()
        assert getattr(function, TAG) is limit

    def test_same_limit_twice_is_harmless(self):
        function = make_function()
        limit = shared_limit(function)
        limit._inject()
        limit._inject()
        assert getattr(function, TAG) is limit

    def test_failed_validation_leaves_no_tag(self):
        function = make_function()
        with pytest.raises(TypeError):
            endpoint_limit(function, count="bad")
        with pytest.raises(TypeError):
            _SharedLimit(make_limiter(), function, "auth")
        assert not hasattr(function, TAG)

    def test_second_limit_on_one_function_is_refused(self):
        function = make_function()
        first = endpoint_limit(function)
        first._inject()
        with pytest.raises(ValueError, match="already has a rate limit"):
            shared_limit(function)._inject()
        assert getattr(function, TAG) is first

    def test_no_tagging_after_bind(self):
        with pytest.raises(HeimdallRuntimeError, match="cannot tag the endpoint: limit has been frozen after bind"):
            frozen_limit()._inject()
