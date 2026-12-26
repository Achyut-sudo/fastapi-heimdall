from collections import deque 
from collections.abc import Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from dataclasses import field
import inspect
import warnings
from weakref import WeakSet

from fastapi.routing import APIRoute
from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.routing import Route
from starlette.types import ASGIApp
from starlette.types import Receive
from starlette.types import Scope
from starlette.types import Send

from fastapi_heimdall.contants import LimitContants
from fastapi_heimdall.errors import HeimdallRuntimeError
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError
from fastapi_heimdall.errors import MissingIdentity
from fastapi_heimdall.errors import RateLimitedError
from fastapi_heimdall.errors import UnboundEndpointError
from fastapi_heimdall.handlers import install_default_handlers
from fastapi_heimdall.limiter import RateLimiter
from fastapi_heimdall.limits import _Limit
from fastapi_heimdall.outcome import _OutcomeMiddleware


__all__ = [
    "bind",
]



class _AppStates :

    def __init__(self) :
        self.__app_to_bind = WeakSet()
        self.__bound_apps = WeakSet()

    def complete_bind(self,app) :
        if self.is_bind_called(app) :
            self.__app_to_bind.remove(app)
        self.__bound_apps.add(app)

    def called_bind(self,app) :
        if self.is_bind_complete(app) :
            raise HeimdallRuntimeError(f"{app} already bound")
        self.__app_to_bind.add(app)

    def is_bind_complete(self,app) :
        return app in self.__bound_apps

    def is_bind_called(self,app) :
        return app in self.__app_to_bind


_app_states = _AppStates()

@dataclass(frozen=True, slots=True)
class _FoundEndpoint :

    limit : _Limit
    template : str
    Starlette_route : Route


    def add_route(self) :
        self.limit.add_routes(
            self.template, 
            self.Starlette_route 
        )

    @property
    def methods(self) :
        return frozenset(self.Starlette_route.methods or {})


@dataclass(slots=True)
class _BindReport :

    strict : bool
    problems : list[str] = field(default_factory=list)

    def add(self, problem : str) -> None :
        self.problems.append(problem)

    def finish(self) -> None :
        if not self.problems :
            return
        if self.strict :
            listed = "\n".join(f"  - {problem}" for problem in self.problems)
            raise HeimdallRuntimeError(
                f"fastapi_heimdall.bind found {len(self.problems)} problem(s):\n{listed}\n"
                f"fix them, or call bind(app, strict=False) to turn them into warnings"
            )
        for problem in self.problems :
            warnings.warn(f"fastapi_heimdall.bind: {problem}", RuntimeWarning, stacklevel=4)



def _execute_bind(app : Starlette, strict : bool = True) -> None :

    if _app_states.is_bind_complete(app) :
        return None 

    if not _app_states.is_bind_called(app) :
        _app_states.called_bind(app)

    found = tuple(_collect_decorated_endpoints(app))
    limiters = _limiters_of(found)
    report = _BindReport(strict=strict)

    _check_one_app_per_limiter(app, limiters)
    _attach_routes(found, report)
    _check_signatures(found, report)
    _check_unbound(limiters, found, report)
    _check_shadowed_routes(found, report)
    _check_budget_conflicts(limiters, report)
    mounted_apps = _mounted_apps(app)
    _check_handlers(app, found, mounted_apps, report)
    report.finish()

    _install_mounted_handlers(app, mounted_apps)
    _freeze(limiters)
    _log_disabled(limiters, found)

    _app_states.complete_bind(app)

def _flatten(app,prefix):
    routes = getattr(app,"routes",None) or ()
    prefix = prefix.rstrip("/")
    for  route in  routes:
        if hasattr(route, "effective_route_contexts"):
            for ctx in route.effective_route_contexts():
                resolved = ctx.starlette_route or ctx
                yield ctx.original_route, prefix+getattr(resolved, "path", "")
        else:
            yield route, prefix + getattr(route, "path", "")

def _walk(app: Starlette) -> Iterator[tuple[Route,str]] :

    
    q = deque(_flatten(app,""))

    while len(q) != 0:

        route,prefix = q.popleft()

        if isinstance(route, Mount) :
            flattened = list(_flatten(route,prefix))
            q.extendleft(reversed(flattened))

        if isinstance(route, Route) :
            yield (route,prefix)


def _collect_decorated_endpoints(app: Starlette) ->Iterator[_FoundEndpoint] :

        for route,route_path in _walk(app) :
            limit = getattr(route.endpoint, LimitContants.ENDPOINT_METHOD_TAG_NAME, None)
            if limit is None :
                continue

            if not isinstance(route,APIRoute) :
                raise HeimdallTypeError(
                    f"{limit.owner}: is served by a plain Starlette route at {route_path!r}; rate limits support "
                    f"FastAPI routes only (@app.get, APIRouter, add_api_route), not starlette.routing.Route"
                )
            yield _FoundEndpoint(limit, route_path, route)


def _limiters_of(found : tuple[_FoundEndpoint, ...]) -> frozenset[RateLimiter] :

    return frozenset(
        map(
            lambda found_endpoint : found_endpoint.limit.limiter,
            found   
        )
    )


def _check_one_app_per_limiter(app : Starlette, limiters : tuple[RateLimiter, ...]) -> None :

    for limiter in limiters :
        if limiter.bound:
            raise HeimdallRuntimeError(
                f"limiter ({limiter}) is already bound to another app; a limiter and the endpoints "
                "it decorates belong to one app. Use separate limiters (and separately decorated "
                f"endpoints) per app. or bind has been called on this app ({app}) multiple times"
            )

def _attach_routes(found : tuple[_FoundEndpoint, ...], report : _BindReport) -> None :
    for found_endpoint in  found :
        try :
            found_endpoint.add_route()
        except HeimdallValueError as exc :
            report.add(str(exc)) 
            

def _distinct_limits(found : tuple[_FoundEndpoint, ...]) -> tuple[_Limit, ...] :
    return tuple(dict.fromkeys(found_endpoint.limit for found_endpoint in found))


def _check_signatures(found : tuple[_FoundEndpoint, ...], report : _BindReport) -> None :
    for limit in _distinct_limits(found) :
        signature = inspect.signature(limit.function, eval_str=True)
        try :
            limit.policies.check_signature(signature, limit.qualname)
        except HeimdallValueError as exc :
            report.add(str(exc))


def _check_unbound(limiters : tuple[RateLimiter, ...], found : tuple[_FoundEndpoint, ...], report : _BindReport) -> None :
    for limiter in limiters :
        for limit in limiter.limits :
            if not limit.routes :
                report.add(str(UnboundEndpointError(limit.owner)))


def _check_shadowed_routes(found : tuple[_FoundEndpoint, ...], report : _BindReport) -> None :
    served : dict[tuple[str, str], _FoundEndpoint] = {}
    for found_endpoint in found :
        for method in sorted(found_endpoint.methods) :
            route = (found_endpoint.template, method)
            first = served.setdefault(route, found_endpoint)
            if first is found_endpoint :
                continue
            if first.limit is found_endpoint.limit :
                report.add(f"{found_endpoint.limit.owner}: {method} {found_endpoint.template} is registered twice")
            else :
                report.add(
                    f"{method} {found_endpoint.template} is served by {first.limit.owner} and "
                    f"{found_endpoint.limit.owner}; only the first one ever receives requests"
                )


def _check_budget_conflicts(limiters : tuple[RateLimiter, ...], report : _BindReport) -> None :
    seen : dict[tuple[str, str], list[tuple[RateLimiter, object]]] = {}
    for limiter in limiters :
        for name, budget in limiter.budgets.items() :
            seen.setdefault((limiter.key_settings.prefix, name), []).append((limiter, budget))
    for (prefix, name), entries in seen.items() :
        if len({id(budget) for _, budget in entries}) < 2 :
            continue
        owners = " and ".join(repr(limiter) for limiter, _ in entries)
        report.add(
            f"budget {name!r} is defined twice with different Budget objects under the same prefix "
            f"{prefix!r} (limiters {owners}); if they are meant to be separate, give the limiters "
            f"different prefixes or the budgets different names; if they are meant to be shared, "
            f"pass the same Budget object to both"
        )

_LIBRARY_ERRORS = (RateLimitedError, MissingIdentity)


def _mounted_apps(app : Starlette) -> tuple[tuple[str, Starlette], ...] :
    mounted = []
    q = deque(_flatten(app, ""))
    while len(q) != 0 :
        route, path = q.popleft()
        if isinstance(route, Mount) :
            if isinstance(route.app, Starlette) :
                mounted.append((path, route.app))
            q.extend(_flatten(route, path))
    return tuple(mounted)


def _check_handlers(
    app : Starlette,
    found : tuple[_FoundEndpoint, ...],
    mounted_apps : tuple[tuple[str, Starlette], ...],
    report : _BindReport,
) -> None :
    if not found :
        return
    for error in _LIBRARY_ERRORS :
        if error not in app.exception_handlers :
            report.add(
                f"the app has no exception handler for {error.__name__}, so it would answer 500; call "
                f"fastapi_heimdall.handlers.install_default_handlers(app) or add your own handler"
            )
    for path, mounted in mounted_apps :
        if mounted.middleware_stack is not None :
            report.add(
                f"the app mounted at {path!r} already started before binding, so the rate-limit "
                f"handlers cannot be added to it"
            )


def _install_mounted_handlers(app : Starlette, mounted_apps : tuple[tuple[str, Starlette], ...]) -> None :
    for _, mounted in mounted_apps :
        for error in _LIBRARY_ERRORS :
            handler = app.exception_handlers.get(error)
            if handler is not None and error not in mounted.exception_handlers :
                mounted.add_exception_handler(error, handler)



def _freeze(limiters : tuple[RateLimiter, ...]) -> None :
    for limiter in limiters :
        limiter.bind()


def _log_disabled(limiters : tuple[RateLimiter, ...], found : tuple[_FoundEndpoint, ...]) -> None :
    limits = _distinct_limits(found)
    for limiter in limiters :
        own = [limit for limit in limits if limit.limiter is limiter]
        if not limiter.is_enabled :
            limiter.log_settings.logger.warning(
                f"limiter disabled: {len(own)} endpoint(s) run without limits ({limiter!r})"
            )
            continue
        for limit in own :
            if not limit.is_enabled :
                limiter.log_settings.logger.warning(f"{limit.owner}: limit disabled, runs without limits")









def bind(app: Starlette, strict : bool = True) -> None:

    if not isinstance(app,Starlette) :

        raise HeimdallTypeError(f"bind needs a FastAPI / Starlette app, got {type(app).__name__}")

    if not isinstance(strict,bool) :
        raise HeimdallTypeError(f"strict must be a bool, got {strict!r}")


    if app.middleware_stack is not None:
        raise HeimdallRuntimeError(
            "bind(app) must be called before the application starts "
            "(outside of lifespan or startup events)."
        )

    if _app_states.is_bind_complete(app) : return None 

    if _app_states.is_bind_called(app) : return None 

    _app_states.called_bind(app)

    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def wrapped_lifespan(app_instance: Starlette):
        _execute_bind(app,strict)
        async with original_lifespan(app_instance) as state:
            yield state

    app.router.lifespan_context = wrapped_lifespan

    class _LazyBindMiddleWare:
        def __init__(self,app : ASGIApp, owner : Starlette ) -> None:
            self._app = app
            self._owner = owner 

        async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:

            if not  _app_states.is_bind_complete(app) : 
                _execute_bind(app,strict)
            await self._app(scope, receive, send)

    install_default_handlers(app)
    
    app.add_middleware(
        middleware_class = _LazyBindMiddleWare,
        owner=app 
    )
    _OutcomeMiddleware.install_outcome_middleware(app)
