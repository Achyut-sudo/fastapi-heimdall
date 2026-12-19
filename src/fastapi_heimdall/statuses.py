from collections.abc import Iterable

from fastapi_heimdall.enums import CountMode
from fastapi_heimdall.errors import InvalidFailureStatusError
from fastapi_heimdall.utils import is_failure_status
from fastapi_heimdall.errors import HeimdallTypeError


def validate_failure_statuses(failure_statuses : Iterable[int], count : CountMode, owner : str) -> frozenset[int] :

    if isinstance(failure_statuses, (str, bytes)) or not isinstance(failure_statuses, Iterable) :
        raise HeimdallTypeError(f"{owner}: failure_statuses must be a collection of status codes, got {failure_statuses!r}")

    statuses = frozenset(failure_statuses)

    for status in statuses :
        if type(status) is not int :
            raise HeimdallTypeError(f"{owner}: every failure status must be an int, got {status!r}")
        if not is_failure_status(status) :
            raise InvalidFailureStatusError(
                owner,
                failure_statuses,
                f"{status} is not a 4xx status; only client errors can count as failures",
            )

    if not statuses and count is CountMode.FAILURES :
        raise InvalidFailureStatusError(
            owner,
            failure_statuses,
            "is empty while count is FAILURES, so no request would ever count",
        )

    return statuses
