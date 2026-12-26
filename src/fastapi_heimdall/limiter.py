from collections.abc import Callable
from functools import wraps 
import inspect
import types
from types import MappingProxyType
from typing import get_args
from typing import get_origin
from typing import Iterable
from typing import Union


from fastapi import Request
from starlette.concurrency import run_in_threadpool
from starlette.routing import Route

from fastapi_heimdall.budget import Budget
from fastapi_heimdall.checks import CheckResult
from fastapi_heimdall.checks import PolicyCheck
from fastapi_heimdall.contants import LimitterConstants
from fastapi_heimdall.enums import CountMode
from fastapi_heimdall.enums import OnCacheFailure
from fastapi_heimdall.errors import DuplicateBudgetNameError
from fastapi_heimdall.errors import ExemptResolverError
from fastapi_heimdall.errors import HeimdallRuntimeError
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError
from fastapi_heimdall.errors import RateLimitedError
from fastapi_heimdall.errors import StorageUnavailableError
from fastapi_heimdall.errors import UnknownBudgetError
from fastapi_heimdall.info import RateLimitInfo
from fastapi_heimdall.limits import EndpointExempt
from fastapi_heimdall.limits import _EndpointLimit
from fastapi_heimdall.limits import _Limit
from fastapi_heimdall.limits import _Route
from fastapi_heimdall.limits import _SharedLimit
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.policy_set import PolicySet
from fastapi_heimdall.settings import KeySettings
from fastapi_heimdall.settings import LogSettings
from fastapi_heimdall.identity import IdentityContext
from fastapi_heimdall.outcome import _OutcomeRecord
from fastapi_heimdall.storage import Storage
from fastapi_heimdall.storage import check_storage
from fastapi_heimdall.utils import check_exempt_value

__all__ = [
    "RateLimiter",
]


# def _action_check(action : Action, lockout_key : str | None, strikes_key : str | None) -> ActionCheck :
#     if isinstance(action, Reject) :
#         return ActionCheck(ActionKind.REJECT, report_retry_after=False)
#     if isinstance(action, EscalatingLockout) :
#         return ActionCheck(
#             ActionKind.ESCALATE,
#             lockout_key=lockout_key,
#             strikes_key=strikes_key,
#             durations=tuple(action.durations()),
#             report_retry_after=action.report_retry_after,
#             reset_after=action.reset_after,
#         )
#     if isinstance(action, LockoutAction) :
#         return ActionCheck(
#             ActionKind.LOCKOUT,
#             lockout_key=lockout_key,
#             durations=tuple(action.durations()),
#             report_retry_after=action.report_retry_after,
#         )
#     raise HeimdallTypeError(f"unsupported action {type(action).__name__}")


def _mentions_rate_limit_info(annotation) -> bool :
    if annotation is RateLimitInfo :
        return True
    return any(_mentions_rate_limit_info(arg) for arg in get_args(annotation))


# RateLimitInfo | None in any spelling; set comparison ignores member order
def _is_rate_limit_info_optional_annotation(annotation) -> bool :
    if get_origin(annotation) in (Union, types.UnionType) :
        return set(get_args(annotation)) == {RateLimitInfo, type(None)}
    return False


class RateLimiter :

    __slots__ = (
        "_storage",
        "_key_settings",
        "_log_settings",
        "_default_policy",
        "_default_budget",
        "_exempt",
        "_limits",
        "__budgets",
        "__bound",
        "__enabled"
    )

    def __init__(
        self,
        storage : Storage,
        prefix : str ,
        *,
        default_budget : Budget | None = None , 
        default_policy : Policy | None = None,
        exempt : Callable[..., bool] | None = None,
        hash_value : bool= True  , 
        long_keys : bool = False , 
        logger_name : str | None | bool = None,
        log_values : bool = False,
        log_hash_values : bool | None = None,
    ) -> None :
        
        check_storage(storage)

        if default_policy is not None and not isinstance(default_policy, Policy) :
            raise HeimdallTypeError(f"default_policy must be a Policy or None, got {type(default_policy).__name__}")

        if default_budget is not None and not isinstance(default_budget, Budget) :
            raise HeimdallTypeError(f"default_budget must be a Budget or None, got {type(default_budget).__name__}")

        check_exempt_value(exempt, "limiter")
        if exempt is False :
            raise HeimdallValueError(
                "limiter: exempt=False is only meaningful on a decorator (no exemption for that "
                "endpoint); on the limiter, leave exempt=None for no exemption"
            )

        key_settings = KeySettings(prefix=prefix, long_keys=long_keys, hash_value=hash_value)
        log_settings = LogSettings(logger_name=logger_name, log_values=log_values, log_hash_values=log_hash_values)

        self._storage = storage
        self._key_settings = key_settings
        self._log_settings = log_settings
        self._default_policy = default_policy
        self._default_budget = default_budget 
        self._exempt = exempt
        self._limits : list[_Limit] = []
        self.__budgets : dict[str, Budget] = {}
        self.__bound = False  
        self.__enabled = True  

        if self._default_budget is not None :
            self.add_budget(self._default_budget)

    def __repr__(self) -> str :
        return (
            f"RateLimiter(prefix={self._key_settings.prefix!r}, storage={self._storage!r}, "
            f"enabled={self.is_enabled}, bound={self.bound})"
        )

    def bind(self) :
        if self.bound :
            raise HeimdallRuntimeError(
                "the rate limiter is already bound; fastapi_heimdall.bind(app) can be called only once per limiter"
            )
        else :
            self.__bound=True

    def _bind_guard(func) :

        @wraps(func)
        def func_wrapper(self,*args,**kwargs) :
            if self.bound :
                raise HeimdallRuntimeError(f"cannot call {func.__name__}(): the rate limiter is frozen after bind")
            return func(self,*args,**kwargs)

        return func_wrapper

    @_bind_guard
    def enable(self) :
        self.__enabled = True

    @_bind_guard
    def disable(self) :
        self.__enabled = False 

    @property
    def is_enabled(self) :
        return self.__enabled

    @property
    def bound(self) :
        return self.__bound 

    @property
    def storage(self) -> Storage :
        return self._storage

    @property
    def key_settings(self) -> KeySettings :
        return self._key_settings

    @property
    def log_settings(self) -> LogSettings :
        return self._log_settings

    @property
    def default_policy(self) -> Policy | None :
        return self._default_policy

    @property
    def exempt(self) -> Callable[..., bool] | None :
        return self._exempt

    @property
    def limits(self) -> tuple[_Limit, ...] :
        return tuple(self._limits)

    @property
    def budgets(self) -> MappingProxyType :
        return MappingProxyType(self.__budgets)

    def __fetch_budget(self, name : str) -> Budget | None :

        return self.__budgets.get(name, None)

    @_bind_guard
    def add_limit(self, limit : _Limit) :
        if not isinstance(limit, _Limit) :
            raise HeimdallTypeError(f"add_limit needs a _Limit object, got {type(limit).__name__}")
        self._limits.append(limit)

    @_bind_guard
    def add_budget(self, budget : Budget) -> None :
        if not isinstance(budget, Budget) :
            raise HeimdallTypeError(f"add_budget needs a Budget object, got {type(budget).__name__}")
        existing = self.__fetch_budget(budget.name)
        if existing is None :
            self.__budgets[budget.name] = budget
            return
        if existing is not budget :
            raise DuplicateBudgetNameError(budget.name, existing, budget)
    
    def get_budget(self, name : str) -> Budget :
        if type(name) is not str :
            raise HeimdallTypeError(f"get_budget needs a budget name (str), got {type(name).__name__}")
        budget = self.__fetch_budget(name)
        if budget is None :
            raise UnknownBudgetError(name, tuple(sorted(self.__budgets)))
        return budget


    # decorators 

    def __build_checks(self, limit : _Limit, route : _Route, ctx : IdentityContext) -> tuple[PolicyCheck, ...] :
        return tuple(
            PolicyCheck.new(
                route=route, 
                key_settings = self.key_settings, 
                policy=policy, 
                limit=limit,
                ctx=ctx
            )
            for policy in limit.policies
        )
        
    async def __is_exempt(self, limit : _Limit, ctx : IdentityContext) -> bool :
        exempt = limit.exempt
        if exempt is None or exempt is False :
            return False
        try :
            result = exempt(ctx)
            if inspect.isawaitable(result) :
                result = await result
        except Exception as exc :
            raise ExemptResolverError(limit.owner, repr(exc)) from exc
        if type(result) is not bool :
            raise ExemptResolverError(limit.owner, f"must return True or False, got {type(result).__name__}")
        return result

    async def __enforce(self, limit : _Limit, request : Request, endpoint_kwargs : dict) -> CheckResult | None  :
        if not self.bound :
            raise HeimdallRuntimeError(
                f"{limit.owner}: is rate-limited but was never bound; call fastapi_heimdall.bind(app) "
                f"after including the routers"
            )

        # route = _Route(request.scope["route"].path, request.method)
        if not isinstance(request.scope.get("route"), Route) :
            raise HeimdallRuntimeError(
                f"{limit.owner}: the request has no Starlette route; rate limits work only on HTTP routes"
            )
        route = limit.contains_route(
            request.scope["route"],
            request.method
        )

        if route is None :
            raise HeimdallRuntimeError(
                f"{limit.owner}: this route was not seen by fastapi_heimdall.bind(app); bind must run after "
                f"every route is added"
            )

        ctx = IdentityContext(request=request, endpoint_kwargs=endpoint_kwargs, route_path=route.endpoint_url)

        record = _OutcomeRecord.extract(request.scope, strict=False)

        if record is None :
            raise HeimdallRuntimeError(
                f"{limit.owner}: the rate limiter's outcome middleware is missing from this app; "
                f"call fastapi_heimdall.bind(app) after including the routers"
            )

        record.set_exemption(exempted := await self.__is_exempt(limit, ctx))

        if exempted :
            return None 

        checks = self.__build_checks(limit, route, ctx)
        try :
            result = await self._storage.check_and_record(checks, record.request_id)
        except StorageUnavailableError as sexc :
            fail_closed = limit.on_cache_failure is OnCacheFailure.FAIL_CLOSED
            self._log_settings.logger.warning(
                f"{limit.owner}: {sexc}; "
                + ("FAIL_CLOSED: the request is rejected with 503" if fail_closed
                   else "FAIL_OPEN: the request is allowed without rate limiting")
            )
            if fail_closed :
                raise
            return None

        if not result.allowed :
            raise RateLimitedError(result.retry_after)

        record.fill(
            checks=checks,
            count=limit.count,
            failure_statuses=limit.failure_statuses,
            storage=self._storage,
            logger=self._log_settings.logger,
        )

        return result


    def __build_wrapper(self, func : Callable, limit : _Limit) -> Callable :

        signature = inspect.signature(func, eval_str=True)
        parameters = list(signature.parameters.values())

        request_param= None 
        rate_info_param = None 

        for parameter in parameters :

            if request_param is None :
                
                if inspect.isclass(parameter.annotation) and issubclass(parameter.annotation, Request) :
                    request_param = parameter

        
            if parameter.annotation  is RateLimitInfo :
                raise HeimdallTypeError(
                    f"{limit.owner}: parameter {parameter.name!r} is annotated RateLimitInfo, but it is None for exempt "
                    f"requests, FAIL_OPEN during a storage outage and a disabled limiter; annotate it as RateLimitInfo | None"
                )

            if _mentions_rate_limit_info(parameter.annotation) :

                if _is_rate_limit_info_optional_annotation(parameter.annotation):

                    if parameter.kind not in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY) :
                        raise HeimdallTypeError(
                            f"{limit.owner}: parameter {parameter.name!r} receives RateLimitInfo by keyword, so it "
                            f"cannot be positional-only, *args or **kwargs"
                        )

                    if rate_info_param is not None :
                        raise HeimdallTypeError(
                            f"{limit.owner}: only one parameter can receive RateLimitInfo, got "
                            f"{rate_info_param.name!r} and {parameter.name!r}"
                        )

                    if parameter.default is not inspect.Parameter.empty and parameter.default is not None :
                        raise HeimdallValueError(
                            f"{limit.owner}: parameter {parameter.name!r}: RateLimitInfo | None can only default to None, "
                            f"got {parameter.default!r}"
                        )
                    
                    rate_info_param = parameter

                else :

                    raise HeimdallTypeError(
                        f"{limit.owner}: parameter {parameter.name!r} must be annotated exactly RateLimitInfo | None, "
                        f"got {parameter.annotation!r}"
                    )
                
        
        request_name = request_param.name if request_param is not None else None
        hidden_request = request_name is None
        if hidden_request :
            request_name = LimitterConstants.ENDPOINT_HIDDEN_REQUEST_NAME
            if request_name in signature.parameters :
                raise HeimdallValueError(
                    f"{limit.owner}: the parameter name {request_name!r} is reserved by the rate limiter"
                )
            hidden = inspect.Parameter(request_name, inspect.Parameter.KEYWORD_ONLY, annotation=Request)
            position = next(
                (index for index, parameter in enumerate(parameters) if parameter.kind is inspect.Parameter.VAR_KEYWORD),
                len(parameters),
            )
            parameters.insert(position, hidden)

        is_async = inspect.iscoroutinefunction(func)

        if rate_info_param is not None :
            # FastAPI must not read it from the request; the wrapper fills it in
            parameters.remove(rate_info_param)

        @wraps(func)
        async def wrapper(*args, **kwargs) :
            if hidden_request :
                request = kwargs.pop(request_name)
            else :
                request = kwargs[request_name]

            check_result = None 
            if limit.is_enabled :
                check_result = await self.__enforce(limit, request, kwargs)

            if rate_info_param is not None :
                # added after __enforce, so identity resolvers never see it
                rate_limit_info = None
                if check_result is not None :
                    rate_limit_info = RateLimitInfo._from_check_result(check_result)
                kwargs[rate_info_param.name] = rate_limit_info

            if is_async :
                return await func(*args, **kwargs)
            return await run_in_threadpool(func, *args, **kwargs)
            

        wrapper.__signature__ = signature.replace(parameters=parameters)
        return wrapper

    def rate_limit(self, 
        *policy : Policy, 
        count : CountMode = CountMode.ALL,
        failure_statuses : Iterable[int] = frozenset({401, 403}),
        exempt : EndpointExempt = None,
        ) -> Callable :

        if len(policy) == 0 :
            if self._default_policy is None :
                raise HeimdallValueError("rate_limit() needs at least one policy, or a default_policy on the limiter")
            policy_set = PolicySet(self._default_policy)
        else:
            policy_set = PolicySet(
                *policy 
            )

        def decorator(func) :

            limit = _EndpointLimit(
                limiter=self , 
                function = func, 
                policies= policy_set, 
                count = count, 
                failure_statuses=failure_statuses, 
                exempt=exempt
            )
            limit._inject()
            self.add_limit(limit)
            return self.__build_wrapper(func, limit)

        return decorator 

    def shared_rate_limit(self,
        budget : Budget | None = None , 
        exempt : EndpointExempt = None,
        ) -> Callable :

            using_default_budget = False

            if  budget is None :
                if self._default_budget is None :
                    raise HeimdallValueError("shared_rate_limit() needs a budget, or a default_budget on the limiter")

                using_default_budget = True 
                budget = self._default_budget

            def decorator(func) :
    
                limit = _SharedLimit(
                    limiter=self , 
                    function = func, 
                    budget=budget, 
                    exempt=exempt
                )
                limit._inject()
                self.add_limit(limit)

                if not using_default_budget  :
                    self.add_budget(budget)

                return self.__build_wrapper(func, limit)
    
            return decorator 