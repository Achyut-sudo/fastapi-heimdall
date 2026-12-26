# Identities

An identity says **who** is being counted. Every policy has exactly one.

## Built-in identities

```python
from fastapi_heimdall.identity import IP, Identity

IP                                               # the client address
API_KEY = Identity.from_header("X-Api-Key")      # a request header
SESSION = Identity.from_cookie("session_id")     # a cookie
TOKEN = Identity.from_authorization("Bearer")    # Authorization: Bearer <token>
TENANT = Identity.from_path("tenant_id")         # a path parameter
REGION = Identity.from_query("region")           # a query parameter
```

Use them in policies:

```python
@app.get("/tenants/{tenant_id}/reports")
@limiter.rate_limit(
    Policy(IP, MinuteRule(60)),
    Policy(TENANT, MinuteRule(600)),
)
async def reports(tenant_id: str):
    ...
```

Each policy counts on its own: one IP can make 60 requests a minute, and one tenant 600
in total, from all its users.

!!! note "Different identities per endpoint"
    The policies of one endpoint must use **different** identities, and different names:
    two policies on the same identity would share counters. This is checked when the
    decorator is applied.

## A field of the request body

```python
from pydantic import BaseModel


class SignIn(BaseModel):
    email: str
    password: str


EMAIL = Identity.from_model("email", SignIn)


@app.post("/sign-in")
@limiter.rate_limit(Policy(EMAIL, HourRule(20)))
async def sign_in(form: SignIn):
    ...
```

The value is read from the body **after FastAPI validated it**, so the limiter never
reads the request body itself. `bind` checks that the endpoint really receives a
`SignIn` and that it has an `email` field.

## The result of a dependency

`Identity.from_argument` reads any argument of the endpoint, after FastAPI resolved it.
That includes dependencies, which makes it the way to count per authenticated user:

```python
from fastapi import Depends


async def current_user_id(token: str = Depends(oauth2_scheme)) -> str:
    return decode(token).user_id


USER = Identity.from_argument("user_id", argument_type=str, claimed=False)


@app.get("/me/exports")
@limiter.rate_limit(Policy(USER, DayRule(10)))
async def exports(user_id: str = Depends(current_user_id)):
    ...
```

## Combining identities

`|` combines identities: the counter is kept per **combination** of values.

```python
IP_AND_EMAIL = IP | EMAIL
```

`Policy(IP | EMAIL, MinuteRule(5))` allows 5 attempts per minute for each IP and email
pair. Up to five identities can be combined.

## Shared and claimed

Two properties of an identity decide which actions are safe for it.

**`shared`**: several callers can have the same value. Many people sit behind one IP (an
office, a mobile network), and a query parameter is the same for everyone who sends it.

**`claimed`**: the caller only *states* the value, it proves nothing. Anyone can type
anyone's email into a form.

| Identity | shared | claimed |
|---|---|---|
| `IP` | yes | no |
| `from_header`, `from_cookie`, `from_authorization` | no | yes |
| `from_model`, `from_argument` | no | yes |
| `from_path`, `from_query` | yes | yes |
| `Identity(name, resolver)` | yes | yes |

Every constructor accepts `shared=` and `claimed=` to say what you know about your
values. For example, an API key the caller must actually possess is not claimed:
`Identity.from_header("X-Api-Key", claimed=False)`.

A combination is shared only if **all** its parts are shared, and claimed only if
**all** its parts are claimed. So `IP | EMAIL` is neither: the IP proves where the
request comes from, and the email splits the IP's crowd.

The library uses these properties to refuse two dangerous policies:

!!! danger "A lockout on a claimed identity"
    `Policy(EMAIL, MinuteRule(5), on_limit_exceeded=Lockout(3600))` would let anyone lock
    out the owner of any email, by sending five wrong passwords with it. It is refused
    with `ClaimedIdentityLockoutError`. Use `Reject` for that policy, or lock out
    `IP | EMAIL` instead.

!!! danger "A reset on a shared identity"
    `Policy(IP, MinuteRule(5), reset_on_success=True)` would let one person behind a
    shared IP clear the counter for everyone else, by signing in to their own account.
    It is refused with `SharedIdentityResetError`.

## A missing value

When a request doesn't carry the value (no header, no cookie, an empty field), it is
answered with:

```http
HTTP/1.1 401 Unauthorized

{"error": "identity_missing", "error_description": "The request is missing information required to process it."}
```

A request that can't be identified can't be counted, so it is refused rather than let
through. To change this response, see [Error responses](error-responses.md).

## Your own identity

`Identity(name, resolver)` takes a plain function that receives an `IdentityContext` and
returns the value:

```python
from fastapi_heimdall.errors import MissingIdentity


def device(ctx):
    value = ctx.headers.get("x-device-id")
    if not value:
        raise MissingIdentity("device")
    return value


DEVICE = Identity("device", device, shared=False)
```

- To report a missing value, **raise `MissingIdentity`**: the request gets the 401
  above.
- Returning `None` or an empty string is treated as a bug in your function and answered
  with a 500. Otherwise all such requests would silently share one counter.
- The function must be **sync**. For an async lookup, write a FastAPI dependency and read
  its result with `Identity.from_argument`, as shown above.

The context gives you `request`, `headers`, `client_ip`, `method`, `path_params`,
`route_path` (the template, such as `/users/{user_id}`) and `endpoint_kwargs` (the
endpoint's validated arguments).

## Next

[Actions and lockouts](actions.md): what happens when a limit is reached.
