import pytest

from fastapi_heimdall.checks import CheckResult
from fastapi_heimdall.errors import HeimdallError
from fastapi_heimdall.storage import Storage, check_storage, is_storage


class CompleteStorage:
    async def check_and_record(self, checks, request_id):
        return CheckResult(True)

    async def settle(self, checks, request_id, *, refund, reset): ...

    async def unlock(self, keys): ...

    async def flush(self, prefix): ...


class PartialStorage:
    async def check_and_record(self, checks, request_id): ...


class NotCallable(CompleteStorage):
    flush = None


class OldInterface:
    async def check_and_record(self, checks, request_id): ...

    async def refund(self, checks, request_id): ...

    async def reset(self, checks): ...

    async def unlock(self, keys): ...

    async def flush(self, prefix): ...


class TestStorageCheck:
    def test_complete_storage(self):
        assert is_storage(CompleteStorage())
        assert isinstance(CompleteStorage(), Storage)
        check_storage(CompleteStorage())

    def test_partial_storage_names_the_missing_methods(self):
        assert not is_storage(PartialStorage())
        with pytest.raises(HeimdallError, match="missing settle, unlock, flush") as info:
            check_storage(PartialStorage())
        assert isinstance(info.value, TypeError)

    def test_refund_and_reset_alone_are_not_enough(self):
        with pytest.raises(TypeError, match="missing settle"):
            check_storage(OldInterface())

    def test_attribute_that_is_not_callable(self):
        assert not is_storage(NotCallable())
        with pytest.raises(TypeError, match="missing flush"):
            check_storage(NotCallable())

    @pytest.mark.parametrize("obj", [None, object(), "redis://localhost"])
    def test_other_objects(self, obj):
        assert not is_storage(obj)
        with pytest.raises(TypeError):
            check_storage(obj)
