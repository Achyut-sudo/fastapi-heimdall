import hashlib

import pytest

from fastapi_heimdall.utils import (
    check_exempt_value,
    check_name,
    cover_strings,
    hash_sha256,
    is_failure_status,
    is_number,
    validate_endpoint_url,
    validate_http_method,
)


class TestIsNumber:
    @pytest.mark.parametrize(("value", "expected"), [(1, True), (1.5, True), (True, False), ("1", False), (None, False)])
    def test_values(self, value, expected):
        assert is_number(value) is expected


class TestCheckName:
    @pytest.mark.parametrize("name", ["auth", "a.b-c_d", "A1", "x" * 64])
    def test_valid(self, name):
        check_name(name)

    @pytest.mark.parametrize("name", ["", "a b", "a:b", "a{b", "a[b", "é", 5, None])
    def test_invalid_characters(self, name):
        with pytest.raises(ValueError, match="budget name must match"):
            check_name(name, "budget name")

    def test_too_long(self):
        with pytest.raises(ValueError, match="must be at most 64 characters, got 65"):
            check_name("x" * 65)


class TestFailureStatus:
    @pytest.mark.parametrize(("status", "expected"), [(400, True), (401, True), (499, True), (399, False), (500, False), (401.0, False), (True, False)])
    def test_values(self, status, expected):
        assert is_failure_status(status) is expected


class TestCoverStrings:
    def test_default_braces(self):
        assert cover_strings("r[ip]:abc") == "{r[ip]:abc}"

    def test_custom_delimiters(self):
        assert cover_strings("x", "[", "]") == "[x]"


class TestHash:
    def test_prefix_of_the_sha256_hex_digest(self):
        assert hash_sha256("abc", 12) == hashlib.sha256(b"abc").hexdigest()[:12]
        assert len(hash_sha256("abc", 64)) == 64

    def test_text_must_be_a_str(self):
        with pytest.raises(TypeError, match="text must be a str"):
            hash_sha256(b"abc", 12)

    @pytest.mark.parametrize(("length", "error", "message"), [("12", TypeError, "length must be an int"), (True, TypeError, "length must be an int"), (0, ValueError, "length must be positive"), (65, ValueError, "at most 64")])
    def test_length(self, length, error, message):
        with pytest.raises(error, match=message):
            hash_sha256("abc", length)


class TestHttpMethod:
    @pytest.mark.parametrize(("method", "expected"), [("get", "GET"), ("PURGE", "PURGE"), ("m-search", "M-SEARCH")])
    def test_valid_methods_are_upper_cased(self, method, expected):
        assert validate_http_method(method) == expected

    @pytest.mark.parametrize("method", ["", "GE T", "GET\n", "G/ET", "Ü"])
    def test_invalid_tokens(self, method):
        with pytest.raises(ValueError, match="invalid http method"):
            validate_http_method(method)

    def test_must_be_a_str(self):
        with pytest.raises(TypeError, match="http method must be a str"):
            validate_http_method(5)


class TestEndpointUrl:
    @pytest.mark.parametrize("url", ["/", "/items", "/users/{user_id}", "/files/{path:path}", "/a/b/"])
    def test_valid(self, url):
        assert validate_endpoint_url(url) == url

    @pytest.mark.parametrize("url", ["items", "http://host/x", "//host/x", "/x#frag", "/a b"])
    def test_invalid(self, url):
        with pytest.raises(ValueError, match="Invalid endpoint url"):
            validate_endpoint_url(url)

    def test_path_traversal(self):
        with pytest.raises(ValueError, match="Path traversal not allowed"):
            validate_endpoint_url("/api/../admin")


class TestExemptValue:
    @pytest.mark.parametrize("exempt", [None, False, lambda ctx: True])
    def test_allowed(self, exempt):
        check_exempt_value(exempt, "endpoint 'x'")

    def test_true_is_refused(self):
        with pytest.raises(ValueError, match="endpoint 'x': exempt=True would exempt every request"):
            check_exempt_value(True, "endpoint 'x'")

    @pytest.mark.parametrize("exempt", [1, "yes", 0])
    def test_other_types(self, exempt):
        with pytest.raises(TypeError, match="exempt must be None or a callable"):
            check_exempt_value(exempt, "endpoint 'x'")
