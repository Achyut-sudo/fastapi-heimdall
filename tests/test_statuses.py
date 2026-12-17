import pytest

from fastapi_heimdall.enums import CountMode
from fastapi_heimdall.errors import InvalidFailureStatusError
from fastapi_heimdall.statuses import validate_failure_statuses
from fastapi_heimdall.utils import is_failure_status


class TestIsFailureStatus:
    @pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 499])
    def test_4xx(self, status):
        assert is_failure_status(status) is True

    @pytest.mark.parametrize("status", [200, 204, 302, 399, 500, 503, 600, 401.0, "401", True, None])
    def test_everything_else(self, status):
        assert is_failure_status(status) is False


class TestValidateFailureStatuses:
    def test_returns_a_frozenset(self):
        assert validate_failure_statuses([401, 403, 401], CountMode.FAILURES, "endpoint 'x'") == frozenset({401, 403})

    def test_empty_allowed_with_count_all(self):
        assert validate_failure_statuses(set(), CountMode.ALL, "endpoint 'x'") == frozenset()

    def test_empty_refused_with_count_failures(self):
        with pytest.raises(InvalidFailureStatusError) as info:
            validate_failure_statuses(set(), CountMode.FAILURES, "endpoint 'x'")
        assert info.value.owner == "endpoint 'x'"
        assert str(info.value).startswith("endpoint 'x': ")

    @pytest.mark.parametrize("status", [200, 302, 500])
    def test_non_4xx_refused(self, status):
        with pytest.raises(InvalidFailureStatusError) as info:
            validate_failure_statuses({401, status}, CountMode.FAILURES, "endpoint 'x'")
        assert info.value.statuses == {401, status}
        assert isinstance(info.value, ValueError)

    @pytest.mark.parametrize("statuses", ["401", b"401", 401, None])
    def test_must_be_a_collection(self, statuses):
        with pytest.raises(TypeError, match="^endpoint 'x': "):
            validate_failure_statuses(statuses, CountMode.FAILURES, "endpoint 'x'")

    @pytest.mark.parametrize("status", [401.0, "401", True])
    def test_items_must_be_ints(self, status):
        with pytest.raises(TypeError, match="^endpoint 'x': "):
            validate_failure_statuses({status}, CountMode.FAILURES, "endpoint 'x'")
