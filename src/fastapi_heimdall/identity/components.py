from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import inspect
from typing import Annotated, ClassVar, NoReturn, Union, get_args, get_origin
import types

from fastapi_heimdall.constants import IdentityConstants
from fastapi_heimdall.enums import IdentityComponentKind
from fastapi_heimdall.errors import IdentityResolverError, InvalidIdentityResolverError, MissingIdentity
from fastapi_heimdall.identity.context import IdentityContext, Resolver, ResolverValue
from fastapi_heimdall.utils import check_name
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError


dataclass_config = dataclass(frozen=True, slots=True ,eq=False)

@dataclass_config
class _IdentityComponent(ABC) :
    name: str
    resolver: Resolver = field(compare=False)
    shared: bool
    claimed: bool

    kind: ClassVar[IdentityComponentKind] 


    def __post_init__(self) :
        check_name(self.name, "identity name")
        self._verify_resolver(self.resolver)
        self._check_flag("shared", self.shared)
        self._check_flag("claimed", self.claimed)

    @property
    def error_name(self) -> str :
        return self.name

    
    def key_name(self, use_code: bool = False) :

        if not isinstance(use_code , bool) :
            raise HeimdallTypeError(f"use_code must be bool, got {use_code}")

        return IdentityConstants.COMPONENT_NAME_PATTERN.format(
            kind = self.kind.code if use_code else self.kind,
            name = self.name,
        )
    
    def resolve(self, ctx: IdentityContext) -> str:
        try:
            raw_value = self.resolver(ctx)
        except MissingIdentity:
            raise
        except Exception as exc:
            raise IdentityResolverError(self.error_name, repr(exc)) from exc

        if inspect.isawaitable(raw_value) :
            if inspect.iscoroutine(raw_value) :
                raw_value.close()
            raise IdentityResolverError(
                self.error_name,
                (
                    "returned an awaitable; identity resolvers must be sync "
                    "- do async lookups in a FastAPI dependency and read its result with Identity.from_argument"
                )
            )

        value = self._to_str(raw_value)

        return IdentityConstants.COMPONENT_VALUE_PATTERN.format(
            length = len(value),
            value=value 
        )



    def _to_str(self, value: ResolverValue | None) -> str:
        if value is None:
            self._missing(value)
        converter = _converter_for(type(value))
        if converter is None:
            raise IdentityResolverError(self.error_name, f"unsupported value type {type(value).__name__}")
        text = converter(value)
        if text == "":
            self._missing(value)
        return text

    def _missing(self, value):
        raise MissingIdentity(self.error_name)

    @staticmethod
    def _check_flag(flag: str, value: object) -> None:
        if type(value) is not bool:
            raise HeimdallTypeError(f"{flag} must be a bool, got {value!r}")

    @staticmethod
    def _verify_resolver(resolver: object) -> None:
        if not callable(resolver) :
            raise InvalidIdentityResolverError(resolver)

        is_async_resolver = False 
        if inspect.iscoroutinefunction(resolver) :
            is_async_resolver = True 
        if inspect.iscoroutinefunction(getattr(resolver,"__call__",None)) :
            is_async_resolver = True 

        if is_async_resolver :
            raise InvalidIdentityResolverError(resolver)

        try :
            signature = inspect.signature(resolver)
        except (TypeError, ValueError) :
            return

        if len(signature.parameters) != 1 :
            raise InvalidIdentityResolverError(resolver)

    def __eq__(self,other : _IdentityComponent) :

        if not isinstance(other,_IdentityComponent) :
            return NotImplemented

        match(
            self.__class__ == other.__class__, 
            self.name == other.name
        ) :
            case (True,True) :
                return True 
        return False 


    def __lt__(self,other) :

        if not isinstance(other,_IdentityComponent) :
            return NotImplemented

        if self.kind.order < other.kind.order :
            return True 
        if self.kind.order == other.kind.order :
            return self.name < other.name 
        return False 


    def __hash__(self):
        return hash((self.__class__,self.name))

@dataclass_config
class _RequestIdentityComponent(_IdentityComponent) :

    kind: ClassVar[IdentityComponentKind] = IdentityComponentKind.REQUEST_BASED


@dataclass_config
class _EndpointArgumentComponent(_IdentityComponent) :

    @abstractmethod
    def check_signature(self, signature: inspect.Signature, endpoint_name: str, identity_name: str) -> None :
        ...


@dataclass_config
class _ArgumentIdentityComponent(_EndpointArgumentComponent) :

    kind: ClassVar[IdentityComponentKind] = IdentityComponentKind.ARGUMENT_BASED

    argument : str
    argument_type : type | None = None

    def __post_init__(self) :
        super().__post_init__()
        if type(self.argument) is not str :
            raise HeimdallTypeError(f"argument must be a str, got {type(self.argument).__name__}")
        if not self.argument.isidentifier() :
            raise HeimdallValueError(f"argument must be a Python parameter name, got {self.argument!r}")
        if self.argument_type is not None :
            _check_value_type("argument_type", self.argument_type)

    @property
    def error_name(self) -> str :
        return f"{self.name}.from_argument({self.argument})"

    def check_signature(self, signature: inspect.Signature, endpoint_name: str, identity_name: str) -> None :
        parameter = signature.parameters.get(self.argument)
        if parameter is None :
            raise HeimdallValueError(
                f"identity {identity_name!r} reads argument {self.argument!r}, "
                f"but endpoint {endpoint_name!r} has no such parameter"
            )
        if parameter.annotation is inspect.Parameter.empty :
            if self.argument_type is not None :
                raise HeimdallValueError(
                    f"identity {identity_name!r} expects argument {self.argument!r} of type "
                    f"{self.argument_type.__name__}, but endpoint {endpoint_name!r} does not "
                    f"annotate it"
                )
            return
        annotation = _unwrap_annotation(parameter.annotation)
        if not _is_supported_type(annotation) :
            raise HeimdallValueError(
                f"identity {identity_name!r} reads argument {self.argument!r}, but endpoint "
                f"{endpoint_name!r} declares it as {parameter.annotation!r}, which is not a "
                f"supported identity value type"
            )
        if self.argument_type is not None and annotation is not self.argument_type :
            raise HeimdallValueError(
                f"identity {identity_name!r} expects argument {self.argument!r} of type "
                f"{self.argument_type.__name__}, but endpoint {endpoint_name!r} declares "
                f"{parameter.annotation!r}"
            )


@dataclass_config
class _ModelIdentityComponent(_EndpointArgumentComponent) :

    kind: ClassVar[IdentityComponentKind] = IdentityComponentKind.MODEL_BASED

    field : str
    source_model : type
    field_type : type | None = None

    def __post_init__(self) :
        super().__post_init__()
        if not isinstance(self.source_model, type) or not isinstance(getattr(self.source_model, "model_fields", None), dict) :
            raise HeimdallTypeError(f"source_model must be a pydantic model class, got {self.source_model!r}")
        if type(self.field) is not str :
            raise HeimdallTypeError(f"field must be a str, got {type(self.field).__name__}")
        if self.field not in self.source_model.model_fields :
            raise HeimdallValueError(f"{self.source_model.__name__} has no field {self.field!r}")
        declared = _unwrap_annotation(self.source_model.model_fields[self.field].annotation)
        if not _is_supported_type(declared) :
            raise HeimdallValueError(
                f"{self.source_model.__name__}.{self.field} is declared as {declared!r}, "
                f"which is not a supported identity value type"
            )
        if self.field_type is not None :
            _check_value_type("field_type", self.field_type)
            if declared is not self.field_type :
                raise HeimdallValueError(
                    f"{self.source_model.__name__}.{self.field} is declared as {declared!r}, "
                    f"not {self.field_type.__name__}"
                )

    @property
    def error_name(self) -> str :
        return f"{self.name}.from_model({self.source_model.__name__}.{self.field})"

    def check_signature(self, signature: inspect.Signature, endpoint_name: str, identity_name: str) -> None :
        matches = [
            name
            for name, parameter in signature.parameters.items()
            if _unwrap_annotation(parameter.annotation) is self.source_model
        ]
        if not matches :
            raise HeimdallValueError(
                f"identity {identity_name!r} reads a {self.source_model.__name__} argument, "
                f"but endpoint {endpoint_name!r} has no parameter of that type"
            )
        if len(matches) > 1 :
            raise HeimdallValueError(
                f"identity {identity_name!r} reads a {self.source_model.__name__} argument, "
                f"but endpoint {endpoint_name!r} has several: {matches}"
            )


@dataclass_config
class _CustomIdentityComponent(_IdentityComponent) :

    kind: ClassVar[IdentityComponentKind] = IdentityComponentKind.CUSTOM

    def __post_init__(self) :
        super().__post_init__()

        if self.name.lower() in IdentityConstants.RESERVED_NAMES :
            raise HeimdallValueError(f"identity name {self.name!r} is reserved by the library")

    def _missing(self, value: None | str) -> NoReturn :
        raise IdentityResolverError(self.error_name, f"custom resolver must return a non-empty value, got {value!r}")


    def __eq__(self, other : _CustomIdentityComponent) :

        if not isinstance(other,_IdentityComponent) :
            return NotImplemented

        if not super().__eq__(other) :
            return False 

        return self.resolver == other.resolver 

    def __hash__(self) :

        resolver_hash = None 

        try :
            resolver_hash = hash(self.resolver)
        except TypeError :
            resolver_hash = id(self.resolver)
        return hash(
            (
                self.__class__,
                resolver_hash 
            )
        )


def _unwrap_annotation(annotation: object) -> object :
    while True :
        origin = get_origin(annotation)
        if origin is Annotated :
            annotation = get_args(annotation)[0]
        elif origin is Union or origin is types.UnionType :
            members = [arg for arg in get_args(annotation) if arg is not type(None)]
            if len(members) != 1 :
                return annotation
            annotation = members[0]
        else :
            return annotation


def _converter_for(value_type: type) :
    if issubclass(value_type, IdentityConstants.UNSUPPORTED_VALUE_TYPES) :
        return None
    for cls in value_type.__mro__ :
        converter = IdentityConstants.VALUE_CONVERTERS.get(cls)
        if converter is not None :
            return converter
    return None


def _is_supported_type(value_type: object) -> bool :
    return isinstance(value_type, type) and _converter_for(value_type) is not None


def _check_value_type(label: str, value_type: object) -> None :
    if not isinstance(value_type, type) :
        raise HeimdallTypeError(f"{label} must be a type, got {value_type!r}")
    if not _is_supported_type(value_type) :
        supported = ", ".join(t.__name__ for t in IdentityConstants.SUPPORTED_VALUE_TYPES)
        raise HeimdallValueError(f"{label} {value_type.__name__} is not supported; use one of: {supported}")


