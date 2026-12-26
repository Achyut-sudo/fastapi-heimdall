from fastapi import FastAPI
from fastapi.requests import Request
from fastapi.responses import JSONResponse

from fastapi_heimdall.constants import MissingIdentityErrorConstants
from fastapi_heimdall.constants import RateLimitedErrorConstants
from fastapi_heimdall.constants import StorageUnavailableErrorConstants
from fastapi_heimdall.errors import MissingIdentity
from fastapi_heimdall.errors import RateLimitedError
from fastapi_heimdall.errors import StorageUnavailableError

async def rate_limited_handler(request : Request, exc : RateLimitedError) -> JSONResponse :

    headers = {}
    if exc.retry_after is not None :
        headers[RateLimitedErrorConstants.RETRY_AFTER_HEADER] = str(exc.retry_after)

    return JSONResponse(content=exc.details, status_code=exc.status_code, headers=headers)


async def missing_identity_handler(request : Request, exc : MissingIdentity) -> JSONResponse :

    return JSONResponse(
        content={
            MissingIdentityErrorConstants.ERROR_KEY : MissingIdentityErrorConstants.ERROR,
            MissingIdentityErrorConstants.ERROR_DESCRIPTION_KEY : MissingIdentityErrorConstants.ERROR_DESCRIPTION,
        },
        status_code=MissingIdentityErrorConstants.STATUS_CODE,
    )

async def storage_unavailable_error_handler(request : Request, exc : StorageUnavailableError) -> JSONResponse :

    return JSONResponse(
        content={
            StorageUnavailableErrorConstants.ERROR_KEY : StorageUnavailableErrorConstants.ERROR,
            StorageUnavailableErrorConstants.ERROR_DESCRIPTION_KEY : StorageUnavailableErrorConstants.ERROR_DESCRIPTION,
        },
        status_code=StorageUnavailableErrorConstants.STATUS_CODE,
    )




_DEFAULT_HANDLERS = (
    (RateLimitedError, rate_limited_handler),
    (MissingIdentity, missing_identity_handler),
    (StorageUnavailableError,storage_unavailable_error_handler)
)


def install_default_handlers(app : FastAPI) -> None :

    for exception_class, handler in _DEFAULT_HANDLERS :
        if exception_class not in app.exception_handlers :
            app.add_exception_handler(exception_class, handler)
