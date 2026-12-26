from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from functools import wraps 
from typing import TYPE_CHECKING

from starlette.routing import Route

from fastapi_heimdall.budget import Budget
from fastapi_heimdall.enums import CountMode
from fastapi_heimdall.enums import KeyScopes
from fastapi_heimdall.enums import OnCacheFailure
from fastapi_heimdall.errors import HeimdallRuntimeError
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError
from fastapi_heimdall.constants import KeyConstants, LimitConstants
from fastapi_heimdall.policy_set import PolicySet
from fastapi_heimdall.statuses import validate_failure_statuses
from fastapi_heimdall.utils import check_exempt_value
from fastapi_heimdall.utils import validate_endpoint_url
from fastapi_heimdall.utils import validate_http_method


if TYPE_CHECKING:

    from fastapi_heimdall.limiter import RateLimiter

type EndpointExempt = Callable[..., bool] | None | bool


class _Route :

    __slots__ = ("__endpoint_url","__method","__starlette_route")

    def __init__(self,endpoint_url : str, method : str ,starlette_route : Route | None = None   ) :

        if not isinstance(endpoint_url,str) :
            raise HeimdallTypeError(f"endpoint_url must be a str, got {type(endpoint_url).__name__}")

        if not isinstance(method, str) :
            raise HeimdallTypeError(f"method must be a str, got {method!r}")

        if not method  :
            raise HeimdallValueError(f"route {endpoint_url!r}: method must not be empty")

        validate_endpoint_url(endpoint_url)

        if starlette_route is not None and not isinstance(starlette_route,Route) :
            raise HeimdallTypeError(f"starlette_route must be a Starlette Route or None, got {type(starlette_route).__name__}")
             

        self.__endpoint_url = endpoint_url
        self.__method = validate_http_method(method)
        self.__starlette_route = starlette_route

    @property
    def endpoint_url(self) -> str :
        return self.__endpoint_url

    @property
    def method(self) -> str :
        return self.__method

    def __eq__(self, other : object) -> bool :
        if not isinstance(other, _Route) :
            return NotImplemented
        return self.__endpoint_url == other.__endpoint_url and self.__method == other.__method

    def __hash__(self) -> int :
        return hash((self.__endpoint_url, self.__method))

    def __repr__(self) -> str :
        return f"_Route({self.__endpoint_url!r}, {self.__method})"

    @property
    def starlette_route(self) :
        return self.__starlette_route

class _Limit(ABC) :

    __slots__ = ("_limiter","_function", "_qualname", "_exempt", "_routes", "_enabled")

    def __init__(self,limiter: RateLimiter, function : Callable, exempt : EndpointExempt) -> None :
        from fastapi_heimdall.limiter import RateLimiter
        if not isinstance(limiter,RateLimiter) :
            raise HeimdallTypeError(f"a limit needs the limiter of type {RateLimiter.__name__}, got {limiter!r}")
        if not callable(function) :
            raise HeimdallTypeError(f"a limit needs the endpoint function, got {function!r}")
        self._limiter = limiter
        self._function = function
        self._qualname = f"{function.__module__}.{function.__qualname__}"
        self._check_exempt(exempt)
        self._exempt = exempt
        # self._routes : set[_Route] = set()
        self._routes : dict[tuple[int,str],_Route] ={}
        self._enabled = True 

    def _check_exempt(self, exempt : object) -> None :
        if exempt is True :
            raise HeimdallValueError(
                f"{self.owner}: exempt=True would switch the limit off; remove the decorator instead"
            )
        check_exempt_value(exempt, self.owner)
        
    def _freeze_guard(exception_message) :

        def outer_wrapper(func) : 

            @wraps(func)
            def func_wrapper(self,*args,**kwargs) :

                if self.frozen :
                    raise HeimdallRuntimeError(f"{self.owner}: {exception_message}")

                return func(self,*args,**kwargs)
            
            return func_wrapper

        return outer_wrapper

    @_freeze_guard("cannot enable: the limit is frozen after bind")
    def enable(self) :
        self._enabled = True

    @_freeze_guard("cannot disable: the limit is frozen after bind")
    def disable(self) :
        self._enabled = False 

    @property
    def is_enabled(self) :
        return self._enabled and self._limiter.is_enabled
        
    @property
    def function(self) -> Callable :
        return self._function

    @property
    def qualname(self) -> str :
        return self._qualname

    @property
    def exempt(self) -> EndpointExempt :

        if self._exempt is None :
            return self._limiter.exempt 
        return self._exempt

    @property
    def frozen(self) -> bool :
        return self._limiter.bound

    @property
    def routes(self) -> frozenset[_Route] :
        return frozenset(self._routes.values())

    @property
    def templates(self) -> frozenset[str] :
        return frozenset(route.endpoint_url for route in self.routes)


    @property
    def owner(self) -> str :
        return f"endpoint {self._qualname!r}"

    @property
    def limiter(self) -> RateLimiter :
        return self._limiter

    @_freeze_guard("cannot add route: the limit is frozen after bind")
    def add_route(self, route_template : str, starlette_route : Route, method: str) -> None :

        if not isinstance(route_template,str)  :
            raise HeimdallTypeError(f"{self.owner}: route_template must be a str, got {type(route_template).__name__}")

        if not isinstance(starlette_route,Route) :
            raise HeimdallTypeError(f"{self.owner}: add_route needs a Starlette Route, got {type(starlette_route).__name__}")

        if not isinstance(method,str) :
            raise HeimdallTypeError(f"{self.owner}: method must be a str, got {method!r}")
        route_obj = _Route(route_template,method, starlette_route)
        key = (id(starlette_route),route_obj.method.upper())
        if key in self._routes and route_obj != self._routes[key] :
            raise HeimdallValueError(
                f"{self.owner}: {method} is reachable under two paths through one route "
                f"({self._routes[key].endpoint_url} and {route_template}); include the router once"
            )
        self._routes[key] = route_obj

    @_freeze_guard("cannot add routes: the limit is frozen after bind")
    def add_routes(self, route_template : str, starlette_route : Route) -> None :
        for method in starlette_route.methods or () :
            self.add_route(route_template,starlette_route,method)

    @property
    @abstractmethod
    def scope(self) -> KeyScopes :
        ...

    @abstractmethod
    def scope_value(self, route : _Route) -> str :
        ...

    @property
    @abstractmethod
    def policies(self) -> PolicySet :
        ...

    @property
    @abstractmethod
    def count(self) -> CountMode :
        ...

    @property
    @abstractmethod
    def failure_statuses(self) -> frozenset[int] :
        ...

    @property
    @abstractmethod
    def on_cache_failure(self) ->OnCacheFailure :
        ... 

    @_freeze_guard("cannot tag the endpoint: limit has been frozen after bind")
    def _inject(self) :

        existing = getattr(self._function, LimitConstants.ENDPOINT_METHOD_TAG_NAME, None)
        if existing is not None and existing is not self :
            raise HeimdallValueError(
                f"{self.owner}: already has a rate limit; an endpoint can have only one "
                f"@rate_limit or @shared_rate_limit decorator"
            )

        object.__setattr__(self._function,LimitConstants.ENDPOINT_METHOD_TAG_NAME,self) 

    def contains_route(self,starlette_route : Route , method : str) :

        if not isinstance(starlette_route , Route) :
            raise HeimdallTypeError(f"{self.owner}: contains_route needs a Starlette Route, got {type(starlette_route).__name__}")

        if not isinstance(method,str) : 
            raise HeimdallTypeError(f"{self.owner}: method must be a str, got {method!r}")

        return self._routes.get((id(starlette_route),method.upper()),None)
    
class _EndpointLimit(_Limit) :

    __slots__ = ("_policies", "_count", "_failure_statuses")

    def __init__(
        self,
        limiter : RateLimiter,
        function : Callable,
        policies : PolicySet,
        count : CountMode = CountMode.ALL,
        failure_statuses : Iterable[int] = frozenset({401, 403}),
        exempt : EndpointExempt = None,
    ) -> None :
        super().__init__(limiter,function, exempt)
        if not isinstance(policies, PolicySet) :
            raise HeimdallTypeError(f"{self.owner}: policies must be a PolicySet, got {type(policies).__name__}")
        if not isinstance(count, CountMode) :
            raise HeimdallTypeError(f"{self.owner}: count must be a CountMode, got {count!r}")
        self._policies = policies
        self._count = count
        self._failure_statuses = validate_failure_statuses(failure_statuses, count, self.owner)

    @property
    def scope(self) -> KeyScopes :
        return KeyScopes.ENDPOINT

    def scope_value(self, route : _Route) -> str :
        if not isinstance(route, _Route) :
            raise HeimdallTypeError(f"{self.owner}: scope_value needs a _Route, got {type(route).__name__}")
        if route not in self.routes :
            raise HeimdallValueError(f"{self.owner}: is not served at {route!r}")
        return LimitConstants.ENDPOINT_SCOPE_VALUE_PATTERN.format(
            endpoint=route.endpoint_url,
            method=route.method.upper()
        )

    @property
    def policies(self) -> PolicySet :
        return self._policies

    @property
    def count(self) -> CountMode :
        return self._count

    @property
    def failure_statuses(self) -> frozenset[int] :
        return self._failure_statuses

    def __repr__(self) -> str :
        return f"_EndpointLimit({self._qualname}, {self._policies!r})"

    @property
    def on_cache_failure(self) ->OnCacheFailure :
        return self._policies.on_cache_failure


class _SharedLimit(_Limit) :

    __slots__ = ("_budget",)

    def __init__(self,limiter : RateLimiter, function : Callable, budget : Budget, exempt : EndpointExempt = None) -> None :
        super().__init__(limiter,function, exempt)
        if not isinstance(budget, Budget) :
            raise HeimdallTypeError(f"{self.owner}: shared_rate_limit needs a Budget object, got {type(budget).__name__}")
        self._budget = budget

    @property
    def scope(self) -> KeyScopes :
        return KeyScopes.BUDGET

    def scope_value(self, route : _Route) -> str :
        return KeyConstants.BUDGET_SCOPE_PATTERN.format(scope=KeyConstants.BUDGET_SCOPE, name=self._budget.name)

    @property
    def budget(self) -> Budget :
        return self._budget

    @property
    def policies(self) -> PolicySet :
        return self._budget.policies

    @property
    def count(self) -> CountMode :
        return self._budget.count

    @property
    def failure_statuses(self) -> frozenset[int] :
        return self._budget.failure_statuses

    @property
    def on_cache_failure(self) ->OnCacheFailure :
        return self._budget.on_cache_failure

    def __repr__(self) -> str :
        return f"_SharedLimit({self._qualname}, budget={self._budget.name!r})"
