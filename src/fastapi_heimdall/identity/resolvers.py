import ipaddress
import base64
import binascii
from typing import Any

from fastapi_heimdall.identity.context import IdentityContext
from fastapi_heimdall.errors import HeimdallTypeError


def _model_field(ctx: IdentityContext, model: type, field_name: str) -> Any:
    matches = [value for value in ctx.endpoint_kwargs.values() if type(value) is model]
    if not matches:
        return None
    if len(matches) > 1:
        raise HeimdallTypeError(f"{len(matches)} endpoint arguments are of type {model.__name__}, expected one")
    return getattr(matches[0], field_name)


def _authorization(ctx: IdentityContext, scheme: str) -> str | None:
    header = ctx.headers.get("authorization")
    if not header:
        return None
    found, _, credentials = header.partition(" ")
    if found.lower() != scheme:
        return None
    return credentials.strip() or None


def _bearer_token(ctx: IdentityContext) -> str | None:
    return _authorization(ctx, "bearer")


def _basic_username(ctx: IdentityContext) -> str | None:
    credentials = _authorization(ctx, "basic")
    if credentials is None:
        return None
    try:
        decoded = base64.b64decode(credentials, validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return None
    username, sep, _ = decoded.partition(":")
    if not sep:
        return None
    return username or None


def _argument_value(ctx: IdentityContext, argument: str) -> Any:
    return ctx.endpoint_kwargs.get(argument)


def _valid_ip(value: Any) -> Any:
    if value is None or value == "":
        return value
    if type(value) is not str:
        raise HeimdallTypeError(f"an IP address must be a str, got {type(value).__name__}")
    ipaddress.ip_address(value)
    return value
