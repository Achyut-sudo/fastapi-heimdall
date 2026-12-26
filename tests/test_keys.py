import re

import pytest
from fastapi.routing import APIRoute
from starlette.requests import Request

from fastapi_heimdall import RateLimiter
from fastapi_heimdall.actions import EscalatingLockout, ExponentialLockoutMode, Lockout
from fastapi_heimdall.budget import Budget
from fastapi_heimdall.checks import CheckResult
from fastapi_heimdall.identity import IP, Identity, IdentityContext
from fastapi_heimdall.keys import PolicyKeys, endpoint_scope_hash, identity_hash, validate_endpoint_scope
from fastapi_heimdall.limits import _EndpointLimit, _Route, _SharedLimit
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.policy_set import PolicySet
from fastapi_heimdall.rules import DayRule, HourRule, MinuteRule
from fastapi_heimdall.settings import KeySettings

ESCALATING = EscalatingLockout(base=60, mode=ExponentialLockoutMode(2), max=480, reset_after=3600)
USER = Identity.from_header("X-User", shared=False, claimed=False)
TEMPLATE = "/users/{user_id}"
SCOPE = f"GET[{TEMPLATE}]"
ROUTE = _Route(TEMPLATE, "GET")


class FakeStorage:
    async def check_and_record(self, checks, request_id):
        return CheckResult(True)

    async def settle(self, checks, request_id, *, refund, reset): ...

    async def unlock(self, keys): ...

    async def flush(self, prefix): ...


async def endpoint(): ...


def context(ip="1.2.3.4", user=b"alice", endpoint_kwargs=None):
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/users/7",
            "headers": [(b"x-user", user)],
            "client": (ip, 5000),
            "query_string": b"",
            "path_params": {},
        }
    )
    return IdentityContext(request=request, endpoint_kwargs=endpoint_kwargs or {}, route_path=TEMPLATE)


def endpoint_limit(policy):
    limit = _EndpointLimit(RateLimiter(FakeStorage(), prefix="h_rl"), endpoint, PolicySet(policy))
    limit.add_routes(TEMPLATE, APIRoute(TEMPLATE, endpoint, methods=["GET"]))
    return limit


def build(policy, key_settings=None, ctx=None, limit=None):
    return PolicyKeys.new(ROUTE, key_settings or KeySettings(prefix="h_rl"), policy, limit or endpoint_limit(policy), ctx or context())


class TestHashes:
    def test_endpoint_scope_hash_is_12_hex_and_stable(self):
        code = endpoint_scope_hash(SCOPE)
        assert re.fullmatch(r"[0-9a-f]{12}", code)
        assert endpoint_scope_hash(SCOPE) == code
        assert endpoint_scope_hash("GET[/users]") != code

    def test_the_method_is_part_of_the_scope(self):
        assert endpoint_scope_hash(f"POST[{TEMPLATE}]") != endpoint_scope_hash(SCOPE)

    @pytest.mark.parametrize("scope", ["users", "/users", "GET[users]", "get[/users]", "GET[/users]x", "GET POST[/users]"])
    def test_endpoint_scope_needs_method_and_path(self, scope):
        with pytest.raises(ValueError, match=r"^invalid endpoint scope .*: expected METHOD\[/path\]$"):
            endpoint_scope_hash(scope)

    @pytest.mark.parametrize("scope", [5, None])
    def test_endpoint_scope_must_be_a_str(self, scope):
        with pytest.raises(TypeError, match="must be a str"):
            endpoint_scope_hash(scope)

    def test_endpoint_scope_path_is_validated(self):
        with pytest.raises(ValueError, match="Path traversal not allowed"):
            validate_endpoint_scope("GET[/a/../b]")

    def test_identity_hash_is_16_hex(self):
        assert re.fullmatch(r"[0-9a-f]{16}", identity_hash("7[1.2.3.4]"))
        assert identity_hash("7[1.2.3.4]") != identity_hash("7[1.2.3.5]")


class TestLayout:
    def test_endpoint_key(self):
        keys = build(Policy(IP, MinuteRule(5)))
        code = endpoint_scope_hash(SCOPE)
        assert keys.rules == (f"h_rl:{{{code}}}:r[ip]:{identity_hash('7[1.2.3.4]')}:minute",)

    def test_template_braces_never_reach_the_key(self):
        key = build(Policy(IP, MinuteRule(5))).rules[0]
        assert "user_id" not in key
        assert key.count("{") == 1 and key.count("}") == 1
        assert key.startswith(f"h_rl:{{{endpoint_scope_hash(SCOPE)}}}:")

    def test_template_is_hashed_with_long_keys_too(self):
        key = build(Policy(IP, MinuteRule(5)), KeySettings(long_keys=True, prefix="h_rl")).rules[0]
        assert key.startswith(f"h_rl:{{{endpoint_scope_hash(SCOPE)}}}:request_based[ip]:")

    def test_budget_scope_is_readable(self):
        policy = Policy(IP, MinuteRule(5))
        limit = _SharedLimit(RateLimiter(FakeStorage(), prefix="h_rl"), endpoint, Budget("auth", policy))
        assert build(policy, limit=limit).rules[0].startswith("h_rl:{budget[auth]}:r[ip]:")

    def test_prefix_comes_from_the_settings(self):
        assert build(Policy(IP, MinuteRule(5)), KeySettings(prefix="app")).rules[0].startswith("app:")

    def test_composite_identity(self):
        key = build(Policy(IP | USER, MinuteRule(5))).rules[0]
        assert ":r[header.x-user]|r[ip]:" in key

    def test_same_display_name_different_kind_gives_different_keys(self):
        by_request = build(Policy(IP, MinuteRule(5))).rules[0]
        by_argument = build(
            Policy(IP.from_argument("ip"), MinuteRule(5)), ctx=context(endpoint_kwargs={"ip": "1.2.3.4"})
        ).rules[0]
        assert ":r[ip]:" in by_request and ":a[ip]:" in by_argument
        assert by_request != by_argument

    def test_different_callers_get_different_keys(self):
        policy = Policy(IP, MinuteRule(5))
        assert build(policy).rules != build(policy, ctx=context(ip="5.6.7.8")).rules
        assert build(policy).rules == build(policy, ctx=context()).rules


class TestParts:
    def test_reject_has_only_rule_keys(self):
        keys = build(Policy(IP, HourRule(20), MinuteRule(5)))
        assert [key.rsplit(":", 1)[1] for key in keys.rules] == ["minute", "hour"]
        assert keys.day_rule_key is None
        assert keys.lockout is None
        assert keys.strikes is None

    def test_lockout_has_a_lockout_key(self):
        keys = build(Policy(IP, DayRule(100), on_limit_exceeded=Lockout(900)))
        assert [key.rsplit(":", 1)[1] for key in keys.rules] == ["day"]
        assert keys.lockout.endswith(":lockout")
        assert keys.strikes is None

    def test_escalate_has_lockout_and_strikes_keys(self):
        keys = build(Policy(IP, MinuteRule(5), on_limit_exceeded=ESCALATING))
        assert keys.lockout.endswith(":lockout")
        assert keys.strikes.endswith(":strikes")

    def test_all_keys_share_one_hash_tag(self):
        keys = build(Policy(IP, MinuteRule(5), HourRule(20), on_limit_exceeded=ESCALATING))
        tags = {re.search(r"\{[^}]*\}", key).group() for key in keys.keys.values()}
        assert tags == {f"{{{endpoint_scope_hash(SCOPE)}}}"}

    def test_all_policies_of_one_request_share_the_hash_tag(self):
        first = build(Policy(IP, MinuteRule(5)))
        second = build(Policy(IP | USER, MinuteRule(3), on_limit_exceeded=ESCALATING))
        tags = {re.search(r"\{[^}]*\}", key).group() for keys in (first, second) for key in keys.keys.values()}
        assert len(tags) == 1

    def test_budget_hash_tag_is_the_budget(self):
        policy = Policy(IP, MinuteRule(5))
        limit = _SharedLimit(RateLimiter(FakeStorage(), prefix="h_rl"), endpoint, Budget("auth", policy))
        assert re.search(r"\{[^}]*\}", build(policy, limit=limit).rules[0]).group() == "{budget[auth]}"

    def test_keys_are_read_only(self):
        keys = build(Policy(IP, MinuteRule(5)))
        with pytest.raises(TypeError):
            keys.keys["x"] = "y"


class TestArguments:
    def test_route_must_be_served_by_the_endpoint(self):
        policy = Policy(IP, MinuteRule(5))
        with pytest.raises(ValueError, match="is not served at"):
            PolicyKeys.new(_Route("/other", "GET"), KeySettings(prefix="h_rl"), policy, endpoint_limit(policy), context())

    @pytest.mark.parametrize(
        ("argument", "message"),
        [
            ("route", "route must be a _Route, got str"),
            ("key_settings", "key_settings must be a KeySettings, got str"),
            ("policy", "policy must be a Policy, got str"),
            ("limit", "limit must be a _Limit, got str"),
            ("ctx", "ctx must be an IdentityContext, got str"),
        ],
    )
    def test_argument_types(self, argument, message):
        policy = Policy(IP, MinuteRule(5))
        arguments = {
            "route": ROUTE,
            "key_settings": KeySettings(prefix="h_rl"),
            "policy": policy,
            "limit": endpoint_limit(policy),
            "ctx": context(),
        }
        arguments[argument] = "wrong"
        with pytest.raises(TypeError, match=message):
            PolicyKeys.new(**arguments)


class TestMethodsInTheScope:
    def serve(self, *, budget=None):
        from fastapi import FastAPI

        import fastapi_heimdall
        from _client import make_client
        from fastapi_heimdall.storage import InMemoryStorage

        limiter = RateLimiter(InMemoryStorage(), "h_rl")
        app = FastAPI()
        limit = (lambda: limiter.shared_rate_limit(budget)) if budget else (lambda: limiter.rate_limit(Policy(IP, MinuteRule(2))))

        @app.get("/items")
        @limit()
        async def read():
            return {}

        @app.post("/items")
        @limit()
        async def write():
            return {}

        @app.api_route("/search", methods=["GET", "POST"])
        @limiter.rate_limit(Policy(IP, MinuteRule(2)))
        async def search():
            return {}

        fastapi_heimdall.bind(app)
        return make_client(app)

    def test_get_and_post_on_one_path_count_separately(self):
        with self.serve() as client:
            reads = [client.get("/items").status_code for _ in range(3)]
            writes = [client.post("/items").status_code for _ in range(3)]
        assert reads == [200, 200, 429]
        assert writes == [200, 200, 429]

    def test_one_route_with_two_methods_counts_each_method(self):
        with self.serve() as client:
            gets = [client.get("/search").status_code for _ in range(3)]
            posts = [client.post("/search").status_code for _ in range(3)]
        assert gets == [200, 200, 429]
        assert posts == [200, 200, 429]

    def test_a_budget_still_shares_one_count_across_methods(self):
        with self.serve(budget=Budget("items", Policy(IP, MinuteRule(2)))) as client:
            codes = [client.get("/items").status_code, client.post("/items").status_code, client.get("/items").status_code]
        assert codes == [200, 200, 429]
