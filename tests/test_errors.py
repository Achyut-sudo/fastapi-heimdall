import pytest

from fastapi_heimdall.contants import RateLimitedErrorConstants
from fastapi_heimdall.errors import (
    HeimdallError,
    HeimdallRuntimeError,
    HeimdallTypeError,
    HeimdallValueError,
    RateLimitedError,
    UnboundEndpointError,
)


class TestRoot:
    @pytest.mark.parametrize(
        ("error", "builtin"),
        [(HeimdallTypeError, TypeError), (HeimdallValueError, ValueError), (HeimdallRuntimeError, RuntimeError)],
    )
    def test_categories_are_library_and_builtin_errors(self, error, builtin):
        assert issubclass(error, HeimdallError)
        assert issubclass(error, builtin)

    def test_every_exported_error_has_the_root(self):
        import fastapi_heimdall.errors as errors

        for name in errors.__all__:
            assert issubclass(getattr(errors, name), HeimdallError), name

    def test_unbound_endpoint_error(self):
        error = UnboundEndpointError("endpoint 'x'")
        assert error.owner == "endpoint 'x'"
        assert isinstance(error, HeimdallRuntimeError)


class TestRateLimitedError:
    def test_without_retry_after(self):
        error = RateLimitedError()
        assert error.status_code == 429
        assert error.retry_after is None
        assert error.details == {
            "error": "rate_limited",
            "error_description": "Too many attempts. Please try again later.",
        }

    def test_with_retry_after(self):
        error = RateLimitedError(37)
        assert error.retry_after == 37
        assert error.details["retry_after"] == 37

    def test_message_is_the_description(self):
        assert str(RateLimitedError(5)) == RateLimitedErrorConstants.ERROR_DESCRIPTION

    def test_is_a_library_error(self):
        assert isinstance(RateLimitedError(), HeimdallError)
        assert not isinstance(RateLimitedError(), (TypeError, ValueError))

    def test_body_uses_the_constants(self):
        details = RateLimitedError(9).details
        assert details[RateLimitedErrorConstants.ERROR_KEY] == RateLimitedErrorConstants.ERROR
        assert details[RateLimitedErrorConstants.RETRY_AFTER_KEY] == 9

    def test_details_is_a_fresh_dict_every_time(self):
        error = RateLimitedError(37)
        details = error.details
        details["error"] = "changed"
        assert error.details["error"] == "rate_limited"

    def test_no_value_leaks_between_errors(self):
        RateLimitedError(37).details
        assert "retry_after" not in RateLimitedError().details
        changed = RateLimitedError().details
        changed["error"] = "changed"
        assert RateLimitedError(5).details["error"] == "rate_limited"

    @pytest.mark.parametrize("retry_after", [1.5, "37", True, False])
    def test_retry_after_must_be_an_int(self, retry_after):
        with pytest.raises(HeimdallTypeError, match="retry_after must be an int or None"):
            RateLimitedError(retry_after)

    @pytest.mark.parametrize("retry_after", [0, -1])
    def test_retry_after_must_be_positive(self, retry_after):
        with pytest.raises(HeimdallValueError, match="must be a positive number of seconds"):
            RateLimitedError(retry_after)
