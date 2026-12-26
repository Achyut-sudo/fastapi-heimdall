import inspect
from typing import Self

from fastapi_heimdall.constants import IdentityConstants
from fastapi_heimdall.enums import IdentityComponentKind
from fastapi_heimdall.errors import DuplicateComponentError, DuplicateComponentNameError, IdentityComponentCountError
from fastapi_heimdall.identity.components import (
    _ArgumentIdentityComponent,
    _CustomIdentityComponent,
    _EndpointArgumentComponent,
    _IdentityComponent,
    _ModelIdentityComponent,
    _RequestIdentityComponent,
)
from fastapi_heimdall.identity.context import IdentityContext, Resolver
from fastapi_heimdall.identity.resolvers import (
    _argument_value,
    _basic_username,
    _bearer_token,
    _model_field,
    _valid_ip,
)
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError

class Identity:
    __slots__ = ("_components",)

    def __init__(
        self,
        name: str,
        resolver: Resolver,
        *,
        shared: bool = True,
        claimed: bool = True,
    ) -> None:

        component = _CustomIdentityComponent(
            name,
            resolver,
            shared,
            claimed
        )
        self._components = (component,)

    @classmethod
    def _from_components(cls, components: tuple[_IdentityComponent, ...]) -> Self :

        if len(components) > IdentityConstants.MAX_COMPONENTS :
            raise IdentityComponentCountError(
                tuple(c.name for c in sorted(components)),
                IdentityConstants.MAX_COMPONENTS,
            )

        obj = object.__new__(cls)
        obj._components = tuple(sorted(components))
        return obj

    @classmethod
    def _helper(
        cls,
        name: str,
        resolver: Resolver,
        shared: bool,
        claimed: bool,
        argument: str | None = None,
        argument_type: type | None = None,
        source_model: type | None = None,
        field: str | None = None,
        field_type: type | None = None,
    ) -> Self:


        match(
            argument is not None , 
            argument_type is not None, 
            source_model is not None , 
            field is not None,
            field_type is not None , 

        ) :

            case(
                (True,_,False,False,False)
            ) :

                component = _ArgumentIdentityComponent(
                    name,
                    resolver,
                    shared,
                    claimed,
                    argument=argument,
                    argument_type=argument_type,
                )

            case(
                (False,False,True,True,_) 
            ) :
                component = _ModelIdentityComponent(
                    name,
                    resolver,
                    shared,
                    claimed,
                    field=field,
                    source_model=source_model,
                    field_type=field_type,
                )

            case(
                (False,False,False,False,False)
            ):

                component = _RequestIdentityComponent(name, resolver, shared, claimed)

            case _ :

                raise HeimdallValueError("Invalid structure  can not resolve the component type")
                

        return Identity._from_components((component,))

    @property
    def name(self) -> str:
        return IdentityConstants.COMPONENT_JOINER.join(c.name for c in self._components)
    
    @property
    def components(self) -> tuple[_IdentityComponent] :
        return self._components

    @property
    def component_names(self) -> tuple[str, ...]:
        return tuple(c.name for c in self._components)

    @property
    def shared(self) -> bool:
        return all(c.shared for c in self._components)

    @property
    def claimed(self) -> bool:
        return all(c.claimed for c in self._components)

    @property
    def arguments(self) -> tuple[str, ...] :
        return tuple(
            c.argument
            for c in self._components
            if isinstance(c, _ArgumentIdentityComponent)
        )

    @property
    def source_models(self) -> tuple[type, ...] :
        return tuple(
            c.source_model
            for c in self._components
            if isinstance(c, _ModelIdentityComponent)
        )

    @property
    def definitions(self) -> tuple[tuple, ...]:
        return tuple((c.name, c.kind, c.shared, c.claimed) for c in self._components)

    def kind_name_pairs(self, kind_as_order : bool = True) -> tuple[tuple[IdentityComponentKind | int ,str], ...] :

        if not isinstance(kind_as_order,bool) :
            raise HeimdallTypeError("Argument 'kind_as_order' must be bool ")

        if kind_as_order :
            return tuple((c.kind.order, c.name) for c in self._components)
    
        return tuple((c.kind,c.name) for c in self._components)

    def key_name(self,use_code : bool) -> str :
        return IdentityConstants.COMPONENT_JOINER.join(c.key_name(use_code) for c in self._components)

    def resolve(self, ctx: IdentityContext) -> str:
        return IdentityConstants.COMPONENT_JOINER.join(c.resolve(ctx) for c in self._components)
        
    def check_signature(self, signature: inspect.Signature, endpoint_name: str) -> None:
        for c in self._components:
            if isinstance(c, _EndpointArgumentComponent):
                c.check_signature(signature, endpoint_name, self.name)

    def __len__(self) :
        return len(self._components)

    def __or__(self, other: "Identity") -> "Identity":
        if not isinstance(other, Identity):
            return NotImplemented

        if len(self) + len(other) > IdentityConstants.MAX_COMPONENTS :
            raise IdentityComponentCountError(
                tuple(c.name for c in sorted(self._components + other._components)),
                IdentityConstants.MAX_COMPONENTS,
            )

        for self_component in self._components :
            for other_component in other._components :

                if self_component != other_component and self_component.name != other_component.name :
                    continue 

                if self_component == other_component :
                    raise DuplicateComponentError(self_component, other_component)
 
                raise DuplicateComponentNameError(self_component.name)

        return Identity._from_components(self._components + other._components)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Identity):
            return NotImplemented
        return self.__class__ == other.__class__ and self._components == other._components

    def __hash__(self) -> int:
        return hash((self.__class__,self._components))
    
    def __repr__(self) -> str:
        return f"Identity({self.name!r}, shared={self.shared}, claimed={self.claimed})"

    @classmethod
    def from_header(cls, header: str, *, shared: bool = False, claimed: bool = True) -> "Identity":
        key = header.lower()
        return cls._helper(
            f"header.{key}",
            lambda ctx: ctx.headers.get(key),
            shared=shared,
            claimed=claimed,
        )

    @classmethod
    def from_cookie(cls, cookie: str, *, shared: bool = False, claimed: bool = True) -> "Identity":
        return cls._helper(
            f"cookie.{cookie}",
            lambda ctx: ctx.request.cookies.get(cookie),
            shared=shared,
            claimed=claimed,
        )

    @classmethod
    def from_query(cls, param: str, *, shared: bool = True, claimed: bool = True) -> "Identity":
        return cls._helper(
            f"query.{param}",
            lambda ctx: ctx.request.query_params.get(param),
            shared=shared,
            claimed=claimed,
        )

    @classmethod
    def from_path(cls, param: str, *, shared: bool = True, claimed: bool = True) -> "Identity":
        return cls._helper(
            f"path.{param}",
            lambda ctx: ctx.path_params.get(param),
            shared=shared,
            claimed=claimed,
        )

    @classmethod
    def from_model(
        cls,
        field_name: str,
        model: type,
        *,
        field_type: type | None = None,
        shared: bool = False,
        claimed: bool = True,
    ) -> "Identity":
        if not isinstance(model, type):
            raise HeimdallTypeError(f"model must be a pydantic model class, got {model!r}")
        return cls._helper(
            f"model.{model.__name__}.{field_name}",
            lambda ctx: _model_field(ctx, model, field_name),
            shared=shared,
            claimed=claimed,
            source_model=model,
            field=field_name,
            field_type=field_type,
        )

    @classmethod
    def from_authorization(cls, scheme: str, *, shared: bool = False, claimed: bool = True) -> "Identity":
        normalized = scheme.lower()
        if normalized == "bearer":
            resolver = _bearer_token
        elif normalized == "basic":
            resolver = _basic_username
        else:
            raise HeimdallValueError(f"from_authorization supports 'Bearer' and 'Basic', got {scheme!r}")
        return cls._helper(
            f"authorization.{normalized}",
            resolver,
            shared=shared,
            claimed=claimed,
        )

    @classmethod
    def from_argument(
        cls,
        argument: str,
        *,
        argument_type: type | None = None,
        shared: bool = False,
        claimed: bool = True,
    ) -> "Identity":
        return cls._helper(
            f"argument.{argument}",
            lambda ctx: _argument_value(ctx, argument),
            shared=shared,
            claimed=claimed,
            argument=argument,
            argument_type=argument_type,
        )


class IPIdentity(Identity):
    __slots__ = ()

    @staticmethod
    def ip_resolver(ctx : IdentityContext) :
        return _valid_ip(ctx.client_ip)

    def __init__(self, argument: str | None = None) :

        if argument is None :
            component = _RequestIdentityComponent(IdentityConstants.IP_NAME, IPIdentity.ip_resolver, True, False)
        else :
            component = _ArgumentIdentityComponent(
                IdentityConstants.IP_NAME,
                lambda ctx: _valid_ip(_argument_value(ctx, argument)),
                True,
                False,
                argument=argument,
                argument_type=str,
            )
        self._components = (component,)

    @classmethod
    def from_argument(cls, argument: str) -> Self:
        return cls(argument)


IP = IPIdentity()
