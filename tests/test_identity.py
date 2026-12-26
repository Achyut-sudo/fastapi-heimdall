import base64
import inspect
import uuid
from enum import Enum, IntEnum, StrEnum
from types import SimpleNamespace

import pytest
from pydantic import BaseModel
from starlette.requests import Request

from fastapi_heimdall.errors import (
    DuplicateComponentError,
    DuplicateComponentNameError,
    IdentityComponentCountError,
    IdentityResolverError,
    InvalidIdentityResolverError,
    MissingIdentity,
)
from fastapi_heimdall.identity import IP, Identity, IdentityContext
from fastapi_heimdall.identity.identity import IPIdentity


def make_request(*, headers=(), client=("1.2.3.4", 5000), path_params=None, query=b""):
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/items/1",
        "query_string": query,
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers],
        "path_params": path_params or {},
    }
    if client is not None:
        scope["client"] = client
    return Request(scope)


def framed(*values):
    return "|".join(f"{len(value)}[{value}]" for value in values)


def make_ctx(kwargs=None, route_path="/items/{item_id}", **request_kwargs):
    return IdentityContext(make_request(**request_kwargs), kwargs or {}, route_path)


class LoginRequest(BaseModel):
    username: str | None = None
    password: str = "x"


class AdminLoginRequest(LoginRequest):
    pass


def Body(username):
    return LoginRequest(username=username)


USERNAME = Identity.from_model("username", model=LoginRequest, shared=False)


class TestIdentityContext:
    def test_fields_are_derived_from_the_request(self):
        ctx = make_ctx({"x": 1}, headers=[("X-Api-Key", "k1")], path_params={"item_id": "042"})
        assert ctx.route_path == "/items/{item_id}"
        assert ctx.method == "POST"
        assert ctx.client_ip == "1.2.3.4"
        assert dict(ctx.path_params) == {"item_id": "042"}
        assert ctx.headers["x-api-key"] == "k1"
        assert dict(ctx.endpoint_kwargs) == {"x": 1}

    def test_no_client_gives_none(self):
        assert make_ctx(client=None).client_ip is None

    def test_derived_fields_cannot_be_passed(self):
        with pytest.raises(TypeError):
            IdentityContext(make_request(), {}, "/x", method="GET")

    def test_mappings_are_read_only_and_context_is_frozen(self):
        ctx = make_ctx({"x": 1})
        with pytest.raises(TypeError):
            ctx.endpoint_kwargs["x"] = 2
        with pytest.raises(TypeError):
            ctx.path_params["y"] = 1
        with pytest.raises(AttributeError):
            ctx.method = "GET"

    def test_request_must_be_a_request(self):
        with pytest.raises(TypeError):
            IdentityContext(object(), {}, "/x")

    def test_endpoint_kwargs_must_be_a_mapping(self):
        with pytest.raises(TypeError):
            IdentityContext(make_request(), None, "/x")

    @pytest.mark.parametrize("route_path", ["x", "", None])
    def test_route_path_must_be_a_template(self, route_path):
        with pytest.raises(ValueError):
            IdentityContext(make_request(), {}, route_path)


class TestIP:
    def test_defaults_and_resolve(self):
        assert (IP.name, IP.shared, IP.claimed) == ("ip", True, False)
        assert IP.resolve(make_ctx()) == framed("1.2.3.4")
        assert IP.arguments == ()

    def test_no_client_is_missing(self):
        with pytest.raises(MissingIdentity):
            IP.resolve(make_ctx(client=None))

    def test_from_argument(self):
        ip_arg = IP.from_argument("client_ip")
        assert isinstance(ip_arg, IPIdentity)
        assert (ip_arg.name, ip_arg.shared, ip_arg.claimed) == ("ip", True, False)
        assert ip_arg.arguments == ("client_ip",)
        assert ip_arg.resolve(make_ctx({"client_ip": "9.9.9.9"})) == framed("9.9.9.9")
        with pytest.raises(MissingIdentity):
            ip_arg.resolve(make_ctx({"client_ip": None}))

    def test_from_argument_is_a_different_identity_with_a_different_key_value(self):
        ip_arg = IP.from_argument("client_ip")
        assert ip_arg != IP
        assert ip_arg.name == IP.name == "ip"
        assert IP.resolve(make_ctx()) == ip_arg.resolve(make_ctx({"client_ip": "1.2.3.4"}))
        assert IP.key_name(True) == "r[ip]"
        assert ip_arg.key_name(True) == "a[ip]"
        assert IP.key_name(True) != ip_arg.key_name(True)

    def test_from_argument_rejects_bad_parameter_name(self):
        with pytest.raises(ValueError):
            IP.from_argument("client ip")

    def test_helpers_called_through_ip_return_plain_identity(self):
        assert type(IP.from_header("X")) is Identity


class TestHelpers:
    @pytest.mark.parametrize(
        ("identity", "name", "shared", "claimed"),
        [
            (Identity.from_header("X-Api-Key"), "header.x-api-key", False, True),
            (Identity.from_cookie("session"), "cookie.session", False, True),
            (Identity.from_query("client_id"), "query.client_id", True, True),
            (Identity.from_path("item_id"), "path.item_id", True, True),
            (Identity.from_model("username", model=LoginRequest), "model.LoginRequest.username", False, True),
            (Identity.from_authorization("Bearer"), "authorization.bearer", False, True),
            (Identity.from_authorization("Basic"), "authorization.basic", False, True),
            (Identity.from_argument("user_id"), "argument.user_id", False, True),
        ],
    )
    def test_names_and_default_flags(self, identity, name, shared, claimed):
        assert (identity.name, identity.shared, identity.claimed) == (name, shared, claimed)

    def test_flags_can_be_overridden(self):
        ident = Identity.from_argument("user_id", claimed=False)
        assert (ident.shared, ident.claimed) == (False, False)

    def test_resolve_values(self):
        basic = base64.b64encode(b"alice:wrong").decode()
        ctx = make_ctx(
            {"body": Body("alice"), "user_id": 7},
            headers=[("X-Api-Key", "k1"), ("cookie", "session=s1"), ("Authorization", f"Basic {basic}")],
            path_params={"item_id": "042"},
            query=b"client_id=c1",
        )
        assert Identity.from_header("X-Api-Key").resolve(ctx) == framed("k1")
        assert Identity.from_cookie("session").resolve(ctx) == framed("s1")
        assert Identity.from_query("client_id").resolve(ctx) == framed("c1")
        assert Identity.from_path("item_id").resolve(ctx) == framed("042")
        assert USERNAME.resolve(ctx) == framed("alice")
        assert Identity.from_authorization("Basic").resolve(ctx) == framed("alice")
        assert (
            Identity.from_argument("user_id").resolve(ctx)
            == framed("7")
        )

    def test_bearer(self):
        ctx = make_ctx(headers=[("Authorization", "Bearer tok")])
        assert Identity.from_authorization("Bearer").resolve(ctx) == framed("tok")

    @pytest.mark.parametrize(
        "header",
        ["Basic tok", "Bearer ", "Bearer", "Basic !!!", "Basic " + base64.b64encode(b"nocolon").decode()],
    )
    def test_authorization_bad_or_other_scheme_is_missing(self, header):
        ctx = make_ctx(headers=[("Authorization", header)])
        bearer = Identity.from_authorization("Bearer")
        basic = Identity.from_authorization("Basic")
        target = basic if header.startswith("Basic") and header != "Basic tok" else bearer
        with pytest.raises(MissingIdentity):
            target.resolve(ctx)

    def test_unknown_authorization_scheme_refused(self):
        with pytest.raises(ValueError):
            Identity.from_authorization("Digest")

    @pytest.mark.parametrize(
        "identity",
        [
            Identity.from_header("X-Api-Key"),
            Identity.from_cookie("session"),
            Identity.from_query("client_id"),
            Identity.from_path("item_id"),
            USERNAME,
            Identity.from_argument("user_id"),
        ],
    )
    def test_missing_value_is_401(self, identity):
        with pytest.raises(MissingIdentity):
            identity.resolve(make_ctx({"current_user": None}))

    def test_empty_string_is_missing(self):
        with pytest.raises(MissingIdentity):
            Identity.from_argument("x").resolve(make_ctx({"x": ""}))

    def test_int_and_uuid_values_become_str(self):
        uid = uuid.UUID(int=1)
        ctx = make_ctx({"n": 42, "u": uid})
        assert Identity.from_argument("n").resolve(ctx) == framed("42")
        assert Identity.from_argument("u").resolve(ctx) == framed(str(uid))

    @pytest.mark.parametrize("value", [True, 1.5, object(), b"x"])
    def test_unsupported_value_type_is_500(self, value):
        with pytest.raises(IdentityResolverError):
            Identity.from_argument("x").resolve(make_ctx({"x": value}))

    def test_name_with_bad_characters_refused(self):
        with pytest.raises(ValueError):
            Identity.from_query("filter[id]")


class TestCustom:
    def test_defaults_and_resolve(self):
        tenant = Identity("tenant", lambda ctx: "acme")
        assert (tenant.name, tenant.shared, tenant.claimed) == ("tenant", True, True)
        assert tenant.resolve(make_ctx()) == framed("acme")
        assert tenant.arguments == ()

    def test_flags_are_keyword_only(self):
        with pytest.raises(TypeError):
            Identity("tenant", lambda ctx: "acme", False)
        assert Identity("tenant", lambda ctx: "acme", shared=False).shared is False

    @pytest.mark.parametrize("value", [None, ""])
    def test_empty_value_is_500(self, value):
        with pytest.raises(IdentityResolverError):
            Identity("tenant", lambda ctx: value).resolve(make_ctx())

    def test_exception_is_500(self):
        with pytest.raises(IdentityResolverError):
            Identity("tenant", lambda ctx: 1 / 0).resolve(make_ctx())

    def test_missing_identity_raised_on_purpose_is_401(self):
        def resolver(ctx):
            raise MissingIdentity("tenant")

        with pytest.raises(MissingIdentity):
            Identity("tenant", resolver).resolve(make_ctx())

    def test_int_value_is_accepted(self):
        assert Identity("tenant", lambda ctx: 42).resolve(make_ctx()) == framed("42")

    @pytest.mark.parametrize("name", ["ip", "IP", "Ip"])
    def test_reserved_names_refused(self, name):
        with pytest.raises(ValueError):
            Identity(name, lambda ctx: "x")

    @pytest.mark.parametrize("name", ["", "a:b", "a|b", "a{b}", "a b"])
    def test_bad_names_refused(self, name):
        with pytest.raises(ValueError):
            Identity(name, lambda ctx: "x")

    @pytest.mark.parametrize("resolver", [5, "x", lambda: "x", lambda a, b: "x"])
    def test_bad_resolver_refused(self, resolver):
        with pytest.raises(InvalidIdentityResolverError):
            Identity("tenant", resolver)

    @pytest.mark.parametrize("flags", [dict(shared=0), dict(claimed="no")])
    def test_flags_must_be_bool(self, flags):
        with pytest.raises(TypeError):
            Identity("tenant", lambda ctx: "x", **flags)

    def test_async_function_refused(self):
        async def resolver(ctx):
            return "acme"

        with pytest.raises(InvalidIdentityResolverError, match=r"must be a plain \(not async\) callable"):
            Identity("tenant", resolver)

    def test_object_with_async_call_refused(self):
        class Resolver:
            async def __call__(self, ctx):
                return "acme"

        with pytest.raises(InvalidIdentityResolverError, match=r"must be a plain \(not async\) callable"):
            Identity("tenant", Resolver())

    def test_object_with_sync_call_accepted(self):
        class Resolver:
            def __call__(self, ctx):
                return "acme"

        assert Identity("tenant", Resolver()).resolve(make_ctx()) == framed("acme")

    def test_returned_coroutine_is_500_and_closed(self):
        async def lookup():
            return "acme"

        coroutine = lookup()
        tenant = Identity("tenant", lambda ctx: coroutine)
        with pytest.raises(IdentityResolverError, match="returned an awaitable; identity resolvers must be sync") as info:
            tenant.resolve(make_ctx())
        assert str(info.value).count("failed") == 1
        assert inspect.getcoroutinestate(coroutine) == inspect.CORO_CLOSED

    def test_returned_future_is_500(self):
        asyncio = __import__("asyncio")
        loop = asyncio.new_event_loop()
        future = loop.create_future()
        loop.close()
        with pytest.raises(IdentityResolverError, match="returned an awaitable"):
            Identity("tenant", lambda ctx: future).resolve(make_ctx())


class TestComposite:
    def test_sorted_name_flags_and_resolve(self):
        combo = IP | USERNAME
        assert combo == USERNAME | IP
        assert type(combo) is Identity
        assert combo.name == "ip|model.LoginRequest.username"
        assert (combo.shared, combo.claimed) == (False, False)
        assert combo.resolve(make_ctx({"body": Body("alice")})) == framed("1.2.3.4", "alice")
        assert combo.key_name(True) == "r[ip]|m[model.LoginRequest.username]"

    def test_all_shared_and_all_claimed(self):
        combo = Identity.from_query("q") | Identity("tenant", lambda ctx: "t")
        assert (combo.shared, combo.claimed) == (True, True)

    def test_three_parts_any_grouping(self):
        device = Identity.from_cookie("device")
        assert (IP | USERNAME) | device == IP | (USERNAME | device)

    def test_duplicate_component_refused(self):
        with pytest.raises(ValueError):
            IP | IP.from_argument("client_ip")

    def test_missing_part_is_401(self):
        with pytest.raises(MissingIdentity):
            (IP | Identity.from_header("X-Device")).resolve(make_ctx())

    def test_only_identities_combine(self):
        with pytest.raises(TypeError):
            IP | 5


class TestEqualityAndArguments:
    def test_equality_by_component_names(self):
        assert Identity.from_header("X-Api-Key") == Identity.from_header("x-api-key")
        assert Identity.from_header("X-Api-Key") != Identity.from_cookie("session")
        assert IP != IP | USERNAME
        assert len({IP, IP.from_argument("x"), USERNAME}) == 3

    def test_arguments_collected_from_argument_components(self):
        user = Identity.from_argument("current_user")
        assert (IP.from_argument("client_ip") | user).arguments == ("current_user", "client_ip")
        assert (IP | USERNAME).arguments == ()
        assert (IP | USERNAME).source_models == (LoginRequest,)

    def test_check_signature(self):
        def endpoint(current_user, client_ip: str): ...

        sig = inspect.signature(endpoint)
        (IP.from_argument("client_ip") | Identity.from_argument("current_user")).check_signature(sig, "endpoint")
        with pytest.raises(ValueError):
            Identity.from_argument("curent_user").check_signature(sig, "endpoint")
        with pytest.raises(ValueError):
            IP.from_argument("ip_addr").check_signature(sig, "endpoint")

    def test_definitions(self):
        assert IP.definitions == (("ip", "request_based", True, False),)


class TestFromModel:
    def test_name_kind_and_flags(self):
        assert USERNAME.name == "model.LoginRequest.username"
        assert (USERNAME.shared, USERNAME.claimed) == (False, True)
        assert USERNAME.source_models == (LoginRequest,)
        assert USERNAME.arguments == ()

    def test_unknown_field_refused_at_creation(self):
        with pytest.raises(ValueError):
            Identity.from_model("usrname", model=LoginRequest)

    @pytest.mark.parametrize("model", [dict, "LoginRequest", None, SimpleNamespace])
    def test_model_must_be_a_pydantic_model(self, model):
        with pytest.raises(TypeError):
            Identity.from_model("username", model=model)

    def test_model_is_required(self):
        with pytest.raises(TypeError):
            Identity.from_model("username")

    def test_same_field_of_two_models_are_different_identities(self):
        assert Identity.from_model("username", model=LoginRequest) != Identity.from_model(
            "username", model=AdminLoginRequest
        )

    def test_found_by_exact_type_whatever_the_parameter_name(self):
        assert USERNAME.resolve(make_ctx({"payload": Body("bob")})) == framed("bob")

    def test_subclass_instance_does_not_match(self):
        with pytest.raises(MissingIdentity):
            USERNAME.resolve(make_ctx({"body": AdminLoginRequest(username="eve")}))

    def test_missing_or_empty_field_is_401(self):
        with pytest.raises(MissingIdentity):
            USERNAME.resolve(make_ctx({"body": Body(None)}))
        with pytest.raises(MissingIdentity):
            USERNAME.resolve(make_ctx({"body": Body("")}))
        with pytest.raises(MissingIdentity):
            USERNAME.resolve(make_ctx({"body": None}))

    def test_two_model_arguments_at_request_time_is_500(self):
        with pytest.raises(IdentityResolverError):
            USERNAME.resolve(make_ctx({"a": Body("x"), "b": Body("y")}))


class TestFromModelStartupCheck:
    @staticmethod
    def check(endpoint, identity=USERNAME):
        identity.check_signature(inspect.signature(endpoint), endpoint.__name__)

    def test_one_parameter_of_the_model(self):
        def login(body: LoginRequest): ...

        self.check(login)

    def test_annotated_and_optional_are_looked_through(self):
        from typing import Annotated, Optional

        from fastapi import Body as FastAPIBody

        def a(body: Annotated[LoginRequest, FastAPIBody()]): ...

        def b(body: LoginRequest | None = None): ...

        def c(body: Optional[Annotated[LoginRequest, FastAPIBody()]] = None): ...

        for endpoint in (a, b, c):
            self.check(endpoint)

    def test_no_parameter_of_the_model_refused(self):
        def login(body: dict): ...

        with pytest.raises(ValueError):
            self.check(login)

    def test_subclass_parameter_does_not_count(self):
        def login(body: AdminLoginRequest): ...

        with pytest.raises(ValueError):
            self.check(login)

    def test_two_parameters_of_the_model_refused(self):
        def login(a: LoginRequest, b: LoginRequest): ...

        with pytest.raises(ValueError):
            self.check(login)

    def test_union_with_another_type_does_not_count(self):
        def login(body: LoginRequest | dict): ...

        with pytest.raises(ValueError):
            self.check(login)

    def test_composite_checks_both_names_and_models(self):
        def login(body: LoginRequest, current_user): ...

        identity = USERNAME | Identity.from_argument("current_user")
        self.check(login, identity)

        def no_user(body: LoginRequest): ...

        with pytest.raises(ValueError):
            self.check(no_user, identity)


class TestArgumentType:
    def test_from_argument_with_argument_type(self):
        user = Identity.from_argument("user_id", argument_type=int, claimed=False)
        assert user.arguments == ("user_id",)
        assert user.source_models == ()

        def ok(user_id: int): ...

        def optional(user_id: int | None = None): ...

        def wrong(user_id: str): ...

        def missing_annotation(user_id): ...

        for endpoint in (ok, optional):
            user.check_signature(inspect.signature(endpoint), endpoint.__name__)
        for endpoint in (wrong, missing_annotation):
            with pytest.raises(ValueError):
                user.check_signature(inspect.signature(endpoint), endpoint.__name__)

    def test_without_argument_type_a_supported_annotation_is_fine(self):
        def endpoint(user_id: int): ...

        Identity.from_argument("user_id").check_signature(inspect.signature(endpoint), "endpoint")

    def test_without_argument_type_an_unannotated_parameter_is_fine(self):
        def endpoint(user_id): ...

        Identity.from_argument("user_id").check_signature(inspect.signature(endpoint), "endpoint")

    @pytest.mark.parametrize("annotation", [dict, float, bool, LoginRequest])
    def test_unsupported_annotation_refused_even_without_argument_type(self, annotation):
        def endpoint(user_id): ...

        endpoint.__annotations__ = {"user_id": annotation}
        with pytest.raises(ValueError):
            Identity.from_argument("user_id").check_signature(inspect.signature(endpoint), "endpoint")

    @pytest.mark.parametrize("argument_type", [dict, float, bool, LoginRequest])
    def test_unsupported_argument_type_refused_at_creation(self, argument_type):
        with pytest.raises(ValueError):
            Identity.from_argument("user_id", argument_type=argument_type)

    def test_argument_type_must_be_a_type(self):
        with pytest.raises(TypeError):
            Identity.from_argument("current_user", argument_type="User")


class TestArgumentComponentRules:
    @staticmethod
    def argument(**fields):
        from fastapi_heimdall.identity.components import _ArgumentIdentityComponent

        return _ArgumentIdentityComponent("argument.x", lambda ctx: 1, False, True, **fields)

    @staticmethod
    def model(**fields):
        from fastapi_heimdall.identity.components import _ModelIdentityComponent

        return _ModelIdentityComponent("model.x", lambda ctx: 1, False, True, **({"field": "username"} | fields))

    def test_argument_is_required(self):
        with pytest.raises(TypeError):
            self.argument()

    def test_source_model_is_required(self):
        with pytest.raises(TypeError):
            self.model()

    def test_source_model_must_be_a_pydantic_model(self):
        with pytest.raises(TypeError):
            self.model(source_model=dict)

    def test_kinds(self):
        assert self.argument(argument="x").kind == "argument_based"
        assert self.model(source_model=LoginRequest).kind == "model_based"

    def test_both_belong_to_the_endpoint_argument_family(self):
        from fastapi_heimdall.identity.components import _EndpointArgumentComponent

        assert isinstance(self.argument(argument="x"), _EndpointArgumentComponent)
        assert isinstance(self.model(source_model=LoginRequest), _EndpointArgumentComponent)

    def test_endpoint_argument_base_is_abstract(self):
        from fastapi_heimdall.identity.components import _EndpointArgumentComponent

        with pytest.raises(TypeError):
            _EndpointArgumentComponent("x", lambda ctx: 1, False, True)

    def test_error_names(self):
        assert self.argument(argument="x").error_name == "argument.x.from_argument(x)"
        assert self.model(source_model=LoginRequest).error_name == "model.x.from_model(LoginRequest.username)"

    def test_model_component_stores_field(self):
        component = self.model(source_model=LoginRequest, field_type=str)
        assert (component.field, component.source_model, component.field_type) == ("username", LoginRequest, str)

    def test_field_must_exist_on_the_model(self):
        with pytest.raises(ValueError):
            self.model(source_model=LoginRequest, field="usrname")

    def test_field_must_be_a_str(self):
        with pytest.raises(TypeError):
            self.model(source_model=LoginRequest, field=5)


class TestFieldType:
    def test_matching_field_type_accepted(self):
        identity = Identity.from_model("username", LoginRequest, field_type=str)
        assert identity.name == "model.LoginRequest.username"

    def test_optional_field_annotation_is_looked_through(self):
        assert LoginRequest.model_fields["username"].annotation == (str | None)
        Identity.from_model("username", LoginRequest, field_type=str)

    def test_wrong_field_type_refused_at_creation(self):
        with pytest.raises(ValueError):
            Identity.from_model("username", LoginRequest, field_type=int)

    def test_field_type_must_be_a_type(self):
        with pytest.raises(TypeError):
            Identity.from_model("username", LoginRequest, field_type="str")


class TestFromArgumentHasNoAttribute:
    def test_attribute_parameter_is_gone(self):
        with pytest.raises(TypeError):
            Identity.from_argument("current_user", "id")
        with pytest.raises(TypeError):
            Identity.from_argument("current_user", attribute="id")

    def test_reads_the_whole_argument(self):
        assert Identity.from_argument("user_id").resolve(make_ctx({"user_id": 7})) == framed("7")


class Colour(StrEnum):
    RED = "red"


class Level(IntEnum):
    HIGH = 3


class Plain(Enum):
    A = (1, 2)


class Scored(BaseModel):
    score: float = 0.0
    colour: Colour = Colour.RED


class TestSupportedValueTypes:
    def test_list_lives_in_constants(self):
        from fastapi_heimdall.constants import IdentityConstants

        assert set(IdentityConstants.SUPPORTED_VALUE_TYPES) == {str, int, uuid.UUID, StrEnum, IntEnum}
        assert IdentityConstants.SUPPORTED_VALUE_TYPES == tuple(IdentityConstants.VALUE_CONVERTERS)
        assert IdentityConstants.UNSUPPORTED_VALUE_TYPES == (bool,)

    def test_str_and_int_subclasses_give_their_plain_text(self):
        class Tag(str):
            def __str__(self):
                return "something else"

        class Count(int):
            def __repr__(self):
                return "something else"

        ctx = make_ctx({"t": Tag("abc"), "c": Count(7)})
        assert Identity.from_argument("t").resolve(ctx) == framed("abc")
        assert Identity.from_argument("c").resolve(ctx) == framed("7")

    def test_empty_str_enum_value_is_missing(self):
        class Empty(StrEnum):
            NONE = ""

        with pytest.raises(MissingIdentity):
            Identity.from_argument("e").resolve(make_ctx({"e": Empty.NONE}))

    @pytest.mark.parametrize(
        ("value", "text"),
        [("abc", "abc"), (42, "42"), (Colour.RED, "red"), (Level.HIGH, "3")],
    )
    def test_supported_values_are_converted(self, value, text):
        assert Identity.from_argument("x").resolve(make_ctx({"x": value})) == framed(text)

    @pytest.mark.parametrize("value", [Plain.A, True, 1.5, [1], {"a": 1}])
    def test_unsupported_values_are_500(self, value):
        with pytest.raises(IdentityResolverError):
            Identity.from_argument("x").resolve(make_ctx({"x": value}))

    def test_custom_resolver_values_follow_the_same_list(self):
        assert Identity("t", lambda ctx: Colour.RED).resolve(make_ctx()) == framed("red")
        with pytest.raises(IdentityResolverError):
            Identity("t", lambda ctx: 1.5).resolve(make_ctx())

    def test_enum_argument_types(self):
        Identity.from_argument("c", argument_type=Colour)
        Identity.from_argument("l", argument_type=Level)
        with pytest.raises(ValueError):
            Identity.from_argument("p", argument_type=Plain)

    def test_model_field_with_unsupported_declared_type_refused(self):
        with pytest.raises(ValueError):
            Identity.from_model("score", Scored)

    def test_model_field_with_enum_type(self):
        assert Identity.from_model("colour", Scored, field_type=Colour).name == "model.Scored.colour"

    @pytest.mark.parametrize("field_type", [float, bool, dict])
    def test_unsupported_field_type_refused(self, field_type):
        with pytest.raises(ValueError):
            Identity.from_model("username", LoginRequest, field_type=field_type)


class TestIPValidation:
    @pytest.mark.parametrize("address", ["1.2.3.4", "::1", "2001:db8::1"])
    def test_valid_client_ip(self, address):
        assert IP.resolve(make_ctx(client=(address, 1))) == framed(address)

    @pytest.mark.parametrize("address", ["testclient", "1.2.3", "not-an-ip"])
    def test_invalid_client_ip_is_500(self, address):
        with pytest.raises(IdentityResolverError):
            IP.resolve(make_ctx(client=(address, 1)))

    def test_from_argument_valid_and_invalid(self):
        ip_arg = IP.from_argument("client_ip")
        assert ip_arg.resolve(make_ctx({"client_ip": "::1"})) == framed("::1")
        with pytest.raises(IdentityResolverError):
            ip_arg.resolve(make_ctx({"client_ip": "999.1.1.1"}))
        with pytest.raises(IdentityResolverError):
            ip_arg.resolve(make_ctx({"client_ip": 123}))
        with pytest.raises(MissingIdentity):
            ip_arg.resolve(make_ctx({"client_ip": None}))

    def test_from_argument_parameter_must_be_annotated_str(self):
        ip_arg = IP.from_argument("client_ip")

        def ok(client_ip: str): ...

        def optional(client_ip: str | None = None): ...

        def wrong(client_ip: int): ...

        def unannotated(client_ip): ...

        for endpoint in (ok, optional):
            ip_arg.check_signature(inspect.signature(endpoint), endpoint.__name__)
        for endpoint in (wrong, unannotated):
            with pytest.raises(ValueError):
                ip_arg.check_signature(inspect.signature(endpoint), endpoint.__name__)


class Small(BaseModel):
    name: str = "x"


class TestHelperCombinations:
    @staticmethod
    def build(**kwargs):
        return Identity._helper("n", lambda ctx: "v", False, True, **kwargs)._components[0]

    @pytest.mark.parametrize(
        ("kwargs", "kind"),
        [
            ({}, "request_based"),
            ({"argument": "a"}, "argument_based"),
            ({"argument": "a", "argument_type": str}, "argument_based"),
            ({"source_model": Small, "field": "name"}, "model_based"),
            ({"source_model": Small, "field": "name", "field_type": str}, "model_based"),
        ],
    )
    def test_valid_combinations(self, kwargs, kind):
        assert self.build(**kwargs).kind == kind

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"source_model": Small},
            {"argument": "a", "source_model": Small, "field": "name"},
            {"argument": "a", "field": "name"},
            {"argument": "a", "field_type": str},
            {"source_model": Small, "field": "name", "argument_type": str},
            {"field": "name"},
            {"field_type": str},
            {"argument_type": str},
        ],
    )
    def test_invalid_combinations(self, kwargs):
        with pytest.raises(ValueError):
            self.build(**kwargs)


class TestCompositeCollisions:
    def test_same_resolver_under_two_names_is_allowed(self):
        def tenant(ctx):
            return "acme"

        both = Identity("id1", tenant) | Identity("id2", tenant)
        assert both.component_names == ("id1", "id2")

    def test_identical_component_on_both_sides(self):
        with pytest.raises(DuplicateComponentError) as info:
            Identity.from_header("X") | Identity.from_header("x")
        assert info.value.first.name == info.value.second.name == "header.x"
        assert isinstance(info.value, ValueError)

    def test_identical_custom_component_on_both_sides(self):
        def tenant(ctx):
            return "acme"

        with pytest.raises(DuplicateComponentError):
            Identity("tenant", tenant) | Identity("tenant", tenant)

    def test_same_name_different_source_is_a_name_collision(self):
        def from_header(ctx):
            return "a"

        def from_body(ctx):
            return "b"

        with pytest.raises(DuplicateComponentNameError) as info:
            Identity("tenant", from_header) | Identity("tenant", from_body)
        assert info.value.name == "tenant"

    def test_identical_component_inside_a_composite(self):
        with pytest.raises(DuplicateComponentError):
            (IP | Identity.from_header("X")) | Identity.from_header("X")

    def test_ip_and_ip_from_argument_cannot_be_combined(self):
        with pytest.raises(DuplicateComponentNameError):
            IP | IP.from_argument("client_ip")

    def test_component_count_cap(self):
        from fastapi_heimdall.constants import IdentityConstants

        identity = IP
        for index in range(IdentityConstants.MAX_COMPONENTS - 1):
            identity = identity | Identity.from_header(f"h{index}")
        assert len(identity) == IdentityConstants.MAX_COMPONENTS
        with pytest.raises(IdentityComponentCountError) as info:
            identity | Identity.from_cookie("one-too-many")
        assert info.value.maximum == IdentityConstants.MAX_COMPONENTS

    def test_cap_checked_in_from_components(self):
        from fastapi_heimdall.constants import IdentityConstants

        components = tuple(
            Identity.from_header(f"h{index}").components[0]
            for index in range(IdentityConstants.MAX_COMPONENTS + 1)
        )
        with pytest.raises(IdentityComponentCountError):
            Identity._from_components(components)


class TestKeyName:
    def test_short_and_long(self):
        assert IP.key_name(True) == "r[ip]"
        assert IP.key_name(False) == "request_based[ip]"

    @pytest.mark.parametrize(
        ("identity", "short", "long"),
        [
            (Identity.from_header("X-Api-Key"), "r[header.x-api-key]", "request_based[header.x-api-key]"),
            (Identity.from_argument("user_id"), "a[argument.user_id]", "argument_based[argument.user_id]"),
            (USERNAME, "m[model.LoginRequest.username]", "model_based[model.LoginRequest.username]"),
            (Identity("tenant", lambda ctx: "t"), "c[tenant]", "custom[tenant]"),
        ],
    )
    def test_every_kind(self, identity, short, long):
        assert identity.key_name(True) == short
        assert identity.key_name(False) == long

    def test_composite_in_key_order(self):
        combo = Identity("tenant", lambda ctx: "t") | Identity.from_argument("user_id") | IP
        assert combo.key_name(True) == "r[ip]|a[argument.user_id]|c[tenant]"

    def test_ip_and_ip_from_argument_differ_only_in_the_key_name(self):
        ip_arg = IP.from_argument("client_ip")
        assert IP.name == ip_arg.name
        assert IP.key_name(True) != ip_arg.key_name(True)
        assert IP.key_name(False) != ip_arg.key_name(False)

    @pytest.mark.parametrize("use_code", [1, None, "yes"])
    def test_use_code_must_be_a_bool(self, use_code):
        with pytest.raises(TypeError):
            IP.key_name(use_code)


class TestFraming:
    def test_one_value(self):
        assert IP.resolve(make_ctx()) == "7[1.2.3.4]"

    def test_composite_joined_by_bar_in_key_order(self):
        combo = USERNAME | IP
        assert combo.resolve(make_ctx({"body": Body("alice")})) == "7[1.2.3.4]|5[alice]"

    def test_length_counts_the_converted_text(self):
        assert Identity.from_argument("n").resolve(make_ctx({"n": 12345})) == "5[12345]"

    def test_length_counts_characters_not_bytes(self):
        assert Identity("t", lambda ctx: "é漢").resolve(make_ctx()) == "2[é漢]"

    @pytest.mark.parametrize("value", ["a]b", "[x]", "a|b", "1[2]", "9:x", "]|[", "{}"])
    def test_structural_characters_inside_a_value_are_counted(self, value):
        assert Identity("t", lambda ctx: value).resolve(make_ctx()) == f"{len(value)}[{value}]"

    def test_moving_text_between_values_never_gives_the_same_string(self):
        a = Identity.from_header("X-A")
        b = Identity.from_header("X-B")
        combo = a | b
        first = make_ctx(headers=[("X-A", "a]|1[b"), ("X-B", "c")])
        second = make_ctx(headers=[("X-A", "a"), ("X-B", "b]|1[c")])
        assert combo.resolve(first) != combo.resolve(second)

    def test_same_values_give_the_same_string(self):
        combo = USERNAME | IP
        ctx = make_ctx({"body": Body("alice")})
        assert combo.resolve(ctx) == combo.resolve(make_ctx({"body": Body("alice")}))

