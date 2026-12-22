from dataclasses import dataclass
from dataclasses import field
from uuid import uuid7

from fastapi import FastAPI
from starlette.applications import Starlette
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from fastapi_heimdall.contants import LimitContants
from fastapi_heimdall.enums import CountMode
from fastapi_heimdall.errors import HeimdallRuntimeError
from fastapi_heimdall.settings import LoggerLike
from fastapi_heimdall.storage import PolicyCheck, Storage
_SERVER_ERROR = 500


@dataclass(slots=True)
class _OutcomeRecord :

    request_id : str  = field(init =False,default_factory= lambda : uuid7().hex)
    checks : tuple[PolicyCheck, ...] =  field(init =False,default_factory=tuple)
    reset_checks : tuple[PolicyCheck, ...] = field(init =False,default_factory=tuple)
    count : CountMode = field(init =False,default=CountMode.ALL)
    failure_statuses : frozenset[int] = field(init =False,default_factory=frozenset)
    storage : Storage | None  = field(init =False,default=None)        # must update later 
    logger : LoggerLike | None = field(init =False,default=None)
    _filled : bool = field(init =False,default=False)

    @property
    def filled(self) -> bool :
        return self._filled

    def fill(
        self,
        checks : tuple[PolicyCheck, ...],
        count : CountMode,
        failure_statuses : frozenset[int],
        storage : Storage,
        logger : LoggerLike,
    ) -> None :
        self.checks = checks
        self.reset_checks = tuple(check for check in checks if check.policy.reset_on_success)
        self.count = count
        self.failure_statuses = failure_statuses
        self.storage = storage
        self.logger = logger
        self._filled = True 

    def must_refund(self, status : int) -> bool :
        if self.is_success() :
            return self.count is CountMode.ALL 
        return True 
        
    
    def is_success(self, status : int) -> bool :
        return status < _SERVER_ERROR and status not in self.failure_statuses


    async def _after_phase(self, status : int) -> None :
        try :

            self.storage.settle(
                refund= self.must_refund(status),
                reset = self.reset_checks
            )

        except Exception as exc :
            if self.logger is not None :
                self.logger.warning(
                    f"rate limit after-phase failed for request {self.request_id} (status {status}): {exc!r}; "
                    f"the response was not affected"
                )


def get_record(scope : Scope) -> _OutcomeRecord | None :
    record = scope.get(LimitContants.SCOPE_RECORD_KEY)
    return record if isinstance(record, _OutcomeRecord) else None

def attach_record(scope : Scope) -> None :
    if LimitContants.SCOPE_RECORD_KEY in scope :
        raise 
    record = _OutcomeRecord()
    scope[LimitContants.SCOPE_RECORD_KEY] = record
    return record 


class _OutcomeMiddleware :

    def __init__(self, app : ASGIApp, owner : FastAPI) -> None :
        self._app = app
        self._owner = owner 

        if self._owner.user_middleware[0].cls is not _OutcomeMiddleware:
            outer = owner.user_middleware[0].cls.__name__
            raise HeimdallRuntimeError(
                f"middleware {outer} was added after fastapi_heimdall.bind(app); bind must be "
                f"called after every app.add_middleware(...) so the rate limiter's outcome "
                f"middleware is outermost"
            )

    async def __call__(self, scope : Scope, receive : Receive, send : Send) -> None :
        if scope["type"] != "http" :
            await self._app(scope, receive, send)
            return

        record = attach_record(scope)
        status = _SERVER_ERROR

        async def send_wrapper(message : Message) -> None :
            nonlocal status
            if message["type"] == "http.response.start" :
                status = message["status"]
            await send(message)

        try :
            await self._app(scope, receive, send_wrapper)
        finally :
            if record.filled :
                await record._after_phase(status)


def install_outcome_middleware(app : Starlette) -> None :
    if any(middleware.cls is _OutcomeMiddleware for middleware in app.user_middleware) :
        return
    if app.middleware_stack is not None :
        raise HeimdallRuntimeError(
            "fastapi_heimdall.bind(app) was called after the app started serving; call bind at module "
            "level after all include_router calls, not inside lifespan or a startup handler"
        )
    app.add_middleware(
        middleware_class = _OutcomeMiddleware,
        owner=app 
    )
