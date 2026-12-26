from collections.abc import Iterable

from fastapi_heimdall.enums import CountMode
from fastapi_heimdall.enums import OnCacheFailure
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.policy_set import PolicySet
from fastapi_heimdall.statuses import validate_failure_statuses
from fastapi_heimdall.utils import check_name
from fastapi_heimdall.errors import HeimdallTypeError

__all__ = [
    "Budget",
    "CountMode",
]


class Budget :

    def __init__(
        self,
        name : str,
        *policies : Policy,
        count : CountMode = CountMode.ALL,
        failure_statuses : Iterable[int] = frozenset({401, 403}),
    ) :

        check_name(name, "budget name")
        self.__name = name
        self.__policies = PolicySet(*policies)

        if not isinstance(count, CountMode) :
            raise HeimdallTypeError(f"budget {name!r}: count must be a CountMode, got {count!r}")

        self.__count = count
        self.__failure_statuses = validate_failure_statuses(failure_statuses, count, f"budget {name!r}")

    @property
    def name(self) -> str :
        return self.__name

    @property
    def policies(self) -> PolicySet :
        return self.__policies

    @property
    def count(self) -> CountMode :
        return self.__count

    @property
    def failure_statuses(self) -> frozenset[int] :
        return self.__failure_statuses

    @property
    def on_cache_failure(self) -> OnCacheFailure :
        return self.__policies.on_cache_failure

    def __repr__(self) -> str :
        return f"Budget({self.__name!r}, {', '.join(policy.name for policy in self.__policies)})"
