from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable

from fastapi_heimdall.budget import Budget
from fastapi_heimdall.enums import CountMode
from fastapi_heimdall.enums import KeyScopes
from fastapi_heimdall.errors import UnboundEndpointError
from fastapi_heimdall.contants import KeyConstants, LimitContants
from fastapi_heimdall.policy_set import PolicySet
from fastapi_heimdall.statuses import validate_failure_statuses
from fastapi_heimdall.utils import validate_endpoint_url
from fastapi_heimdall.utils import validate_http_method
from fastapi_heimdall.errors import HeimdallRuntimeError
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError


type EndpointExempt = Callable[..., bool] | None | bool


class _Route :

    __slots__ = ("__endpoint_url","__method")

    def __init__(self,endpoint_url : str, method : str ) :

        if not isinstance(endpoint_url,str) :
            raise HeimdallTypeError(f"endpoint_url must be a str, got {type(endpoint_url).__name__}")

        if not isinstance(method, str) :
            raise HeimdallTypeError(f"method must be a str, got {method!r}")

        if not method  :
            raise HeimdallValueError(f"route {endpoint_url!r}: method must not be empty")

        validate_endpoint_url(endpoint_url)
             

        self.__endpoint_url = endpoint_url
        self.__method = validate_http_method(method)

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

class _Limit(ABC) :

    __slots__ = ("_function", "_qualname", "_exempt", "_routes", "_freezed")

    def __init__(self, function : Callable, exempt : EndpointExempt) -> None :
        if not callable(function) :
            raise HeimdallTypeError(f"a limit needs the endpoint function, got {function!r}")
        self._freezed = False
        self._function = function
        self._qualname = f"{function.__module__}.{function.__qualname__}"
        self._check_exempt(exempt, self.owner)
        self._exempt = exempt
        self._routes : set[_Route] = set()

    def freeze(self) -> None :
        if len(self._routes) == 0 :
            raise UnboundEndpointError(self.owner)
        self._freezed = True

    @classmethod
    def _check_exempt(cls,exempt : object, owner : str) -> None :
        if exempt is None or exempt is False or callable(exempt) :
            return
        if exempt is True :
            raise HeimdallTypeError(
                f"{owner}: exempt=True would switch the limit off; remove the decorator instead"
            )
        raise HeimdallTypeError(f"{owner}: exempt must be None, False or a callable, got {exempt!r}")

    @property
    def function(self) -> Callable :
        return self._function

    @property
    def qualname(self) -> str :
        return self._qualname

    @property
    def exempt(self) -> EndpointExempt :
        return self._exempt

    @property
    def freezed(self) -> bool :
        return self._freezed

    @property
    def routes(self) -> frozenset[_Route] :
        return frozenset(self._routes)

    def add_route(self, route_template : str, method : str) -> None :

        if self._freezed :
            raise HeimdallRuntimeError(f"{self.owner}: routes cannot be added after bind")

        self._routes.add(_Route(route_template, method))

    @property
    def templates(self) -> frozenset[str] :
        return frozenset(route.endpoint_url for route in self._routes)


    @property
    def owner(self) -> str :
        return f"endpoint {self._qualname!r}"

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


    def inject_self(self,) :

        if self._freezed :
            raise HeimdallRuntimeError(f"{self.owner}: cannot tag the endpoint after bind")

        existing = getattr(self._function, LimitContants.ENDPOITNT_METHOD_TAG_NAME, None)
        if existing is not None and existing is not self :
            raise HeimdallValueError(
                f"{self.owner}: already has a rate limit; an endpoint can have only one "
                f"@rate_limit or @shared_rate_limit decorator"
            )

        object.__setattr__(self._function,LimitContants.ENDPOITNT_METHOD_TAG_NAME,self) 

class _EndpointLimit(_Limit) :

    __slots__ = ("_policies", "_count", "_failure_statuses")

    def __init__(
        self,
        function : Callable,
        policies : PolicySet,
        count : CountMode = CountMode.ALL,
        failure_statuses : Iterable[int] = frozenset({401, 403}),
        exempt : EndpointExempt = None,
    ) -> None :
        super().__init__(function, exempt)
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
        if route not in self._routes :
            raise HeimdallValueError(f"{self.owner}: is not served at {route!r}")
        return route.endpoint_url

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


class _SharedLimit(_Limit) :

    __slots__ = ("_budget",)

    def __init__(self, function : Callable, budget : Budget, exempt : EndpointExempt = None) -> None :
        super().__init__(function, exempt)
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

    def __repr__(self) -> str :
        return f"_SharedLimit({self._qualname}, budget={self._budget.name!r})"
