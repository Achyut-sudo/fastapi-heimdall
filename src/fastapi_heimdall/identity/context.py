import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from fastapi import Request
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError


@dataclass(frozen=True, slots=True)
class IdentityContext:
    request: Request
    endpoint_kwargs: Mapping[str, Any]
    route_path: str
    method: str = field(init=False)
    client_ip: str | None = field(init=False)
    path_params: Mapping[str, Any] = field(init=False)
    headers: Mapping[str, str] = field(init=False)

    def __post_init__(self) -> None:
        if not isinstance(self.request, Request):
            raise HeimdallTypeError(f"request must be a Request, got {type(self.request).__name__}")
        if not isinstance(self.endpoint_kwargs, Mapping):
            raise HeimdallTypeError(f"endpoint_kwargs must be a mapping, got {type(self.endpoint_kwargs).__name__}")

        if type(self.route_path) is not str or not self.route_path.startswith("/"):
            raise HeimdallValueError(f"route_path must be a URL template starting with '/', got {self.route_path!r}")

        request = self.request
        object.__setattr__(self, "method", request.method)
        object.__setattr__(self, "client_ip", request.client.host if request.client else None)
        object.__setattr__(self, "path_params", MappingProxyType(dict(request.path_params)))
        object.__setattr__(self, "headers", request.headers)
        object.__setattr__(self, "endpoint_kwargs", MappingProxyType(dict(self.endpoint_kwargs)))


type Resolver = Callable[[IdentityContext], Any]
type ResolverValue = str | int | uuid.UUID
