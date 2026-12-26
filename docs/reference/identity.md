# `fastapi_heimdall.identity`

## `IP`

The client address as seen by the server (`request.client.host`). Shared and proven.
Behind a proxy, configure the server to resolve the real client address (for example
uvicorn's `--proxy-headers` with `--forwarded-allow-ips`); never trust
`X-Forwarded-For` yourself.

## `Identity` constructors

| Constructor | Value | `shared` default | `claimed` default |
|---|---|---|---|
| `Identity.from_header(header)` | a request header | `False` | `True` |
| `Identity.from_cookie(cookie)` | a cookie | `False` | `True` |
| `Identity.from_authorization(scheme)` | the credentials of `Authorization: <scheme> <credentials>` | `False` | `True` |
| `Identity.from_query(param)` | a query parameter | `True` | `True` |
| `Identity.from_path(param)` | a path parameter | `True` | `True` |
| `Identity.from_model(field_name, model, *, field_type=None)` | a field of a Pydantic body model the endpoint receives | `False` | `True` |
| `Identity.from_argument(argument, *, argument_type=None)` | any endpoint argument, after FastAPI resolved it (including dependencies) | `False` | `True` |
| `Identity(name, resolver)` | your function | `True` | `True` |

Every constructor takes `shared=` and `claimed=` keyword arguments.

- **shared**: several callers can have the same value.
- **claimed**: the caller only states the value; it proves nothing.

`from_model` and `from_argument` are checked against the endpoint's signature by
`bind`: the model, field or argument must exist, with the given type.

A missing value (absent header, cookie, parameter or field) answers 401
`identity_missing`.

## Combining identities

`a | b` counts per combination of values: `IP | EMAIL` keeps one counter per IP and
email pair. Up to 5 parts. The combination is shared only if **every** part is shared,
and claimed only if **every** part is claimed.

## Custom resolvers

```python title="Signature"
from collections.abc import Callable

from fastapi_heimdall.identity import IdentityContext


class Identity:
    def __init__(
        self,
        name: str,
        resolver: Callable[[IdentityContext], str | int],
        *,
        shared: bool = True,
        claimed: bool = True,
    ) -> None: ...
```

`resolver(ctx: IdentityContext)` is a plain function (not async) that returns the value
(a `str`, or a value convertible to one, such as an `int`). To report a missing value,
raise `fastapi_heimdall.errors.MissingIdentity(name)` (401). Returning `None` or an
empty string, or raising any other exception, is treated as a bug: the request fails
with `IdentityResolverError` (500).

## `IdentityContext`

Passed to resolvers and `exempt` functions. Built once per request.

| Field | Meaning |
|---|---|
| `request` | The Starlette `Request`. |
| `headers` | The request headers. |
| `client_ip` | `request.client.host`, or `None`. |
| `method` | The HTTP method. |
| `path_params` | The path parameters. |
| `route_path` | The route template, such as `/users/{user_id}`. |
| `endpoint_kwargs` | The endpoint's arguments, already validated by FastAPI (read-only). |
