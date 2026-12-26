from typing import Protocol, runtime_checkable

from fastapi_heimdall.checks import CheckResult
from fastapi_heimdall.checks import PolicyCheck
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.memory_storage import InMemoryStorage
from fastapi_heimdall.redis_storage import RedisStorage

__all__ = [
    "InMemoryStorage",
    "RedisStorage",
    "Storage",
    "check_storage",
    "is_storage",
]


@runtime_checkable
class Storage(Protocol) :

    async def check_and_record(self, checks : tuple[PolicyCheck, ...], request_id : str) -> CheckResult : ...

    async def settle(
        self,
        checks : tuple[PolicyCheck, ...],
        request_id : str,
        *,
        refund : bool,
        reset : tuple[PolicyCheck, ...],
    ) -> None : ...

    async def unlock(self, keys : tuple[str, ...]) -> None : ...

    async def flush(self, prefix : str) -> None : ...


_STORAGE_METHODS = ("check_and_record", "settle", "unlock", "flush")


def _missing_members(obj : object) -> list[str] :
    return [method for method in _STORAGE_METHODS if not callable(getattr(obj, method, None))]


def is_storage(obj : object) -> bool :
    return not _missing_members(obj)


def check_storage(obj : object) -> None :
    missing = _missing_members(obj)
    if missing :
        raise HeimdallTypeError(
            f"storage must implement the Storage interface ({', '.join(_STORAGE_METHODS)}); "
            f"{type(obj).__name__} is missing {', '.join(missing)}"
        )


for _public in (InMemoryStorage, RedisStorage) :
    _public.__module__ = __name__
del _public
