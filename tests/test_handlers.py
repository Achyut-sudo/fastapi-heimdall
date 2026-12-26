import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from fastapi_heimdall.constants import MissingIdentityErrorConstants, RateLimitedErrorConstants
from fastapi_heimdall.errors import MissingIdentity, RateLimitedError
from fastapi_heimdall.handlers import (
    install_default_handlers,
    missing_identity_handler,
    rate_limited_handler,
)


def make_app(install=True):
    app = FastAPI()

    @app.get("/limited")
    async def limited(retry_after: int | None = None):
        raise RateLimitedError(retry_after)

    @app.get("/missing")
    async def missing():
        raise MissingIdentity("header.x-api-key")

    @app.get("/ok")
    async def ok():
        return {"ok": True}

    if install:
        install_default_handlers(app)
    return app


@pytest.fixture
def client():
    return TestClient(make_app())


class TestRateLimitedResponse:
    def test_without_retry_after(self, client):
        response = client.get("/limited")
        assert response.status_code == 429
        assert response.json() == {
            "error": "rate_limited",
            "error_description": "Too many attempts. Please try again later.",
        }
        assert "retry-after" not in response.headers

    def test_with_retry_after(self, client):
        response = client.get("/limited", params={"retry_after": 37})
        assert response.status_code == 429
        assert response.json()["retry_after"] == 37
        assert response.headers["Retry-After"] == "37"

    @pytest.mark.parametrize("retry_after", [None, 1, 120])
    def test_header_and_body_field_are_both_present_or_both_absent(self, client, retry_after):
        params = {} if retry_after is None else {"retry_after": retry_after}
        response = client.get("/limited", params=params)
        in_body = RateLimitedErrorConstants.RETRY_AFTER_KEY in response.json()
        in_header = RateLimitedErrorConstants.RETRY_AFTER_HEADER.lower() in response.headers
        assert in_body is in_header

    def test_json_content_type(self, client):
        assert client.get("/limited").headers["content-type"] == "application/json"


class TestMissingIdentityResponse:
    def test_response(self, client):
        response = client.get("/missing")
        assert response.status_code == 401
        assert response.json() == {
            MissingIdentityErrorConstants.ERROR_KEY: MissingIdentityErrorConstants.ERROR,
            MissingIdentityErrorConstants.ERROR_DESCRIPTION_KEY: MissingIdentityErrorConstants.ERROR_DESCRIPTION,
        }

    def test_never_names_the_identity(self, client):
        assert "x-api-key" not in client.get("/missing").text


class TestInstall:
    def test_fresh_app_gets_both_defaults(self):
        app = make_app()
        assert app.exception_handlers[RateLimitedError] is rate_limited_handler
        assert app.exception_handlers[MissingIdentity] is missing_identity_handler

    def test_without_install_the_errors_are_500(self):
        client = TestClient(make_app(install=False), raise_server_exceptions=False)
        assert client.get("/limited").status_code == 500
        assert client.get("/missing").status_code == 500

    def test_an_existing_app_handler_is_kept(self):
        app = make_app(install=False)

        async def own(request, exc):
            return JSONResponse({"own": True}, status_code=429)

        app.add_exception_handler(RateLimitedError, own)
        install_default_handlers(app)
        assert app.exception_handlers[RateLimitedError] is own
        assert app.exception_handlers[MissingIdentity] is missing_identity_handler
        assert TestClient(app).get("/limited").json() == {"own": True}

    def test_an_app_handler_registered_later_replaces_the_default(self):
        app = make_app()

        async def own(request, exc):
            return JSONResponse({"own": True}, status_code=401)

        app.add_exception_handler(MissingIdentity, own)
        assert TestClient(app).get("/missing").json() == {"own": True}

    def test_installing_twice_is_harmless(self):
        app = make_app()
        install_default_handlers(app)
        assert app.exception_handlers[RateLimitedError] is rate_limited_handler

    def test_a_parent_class_handler_does_not_block_the_default(self):
        app = make_app(install=False)

        async def generic(request, exc):
            return JSONResponse({"generic": True}, status_code=500)

        app.add_exception_handler(Exception, generic)
        install_default_handlers(app)
        assert app.exception_handlers[RateLimitedError] is rate_limited_handler
        assert TestClient(app).get("/limited").status_code == 429

    def test_other_routes_are_unaffected(self, client):
        assert client.get("/ok").json() == {"ok": True}


class TestStorageUnavailableResponse:
    def test_503_with_the_generic_body(self):
        from fastapi_heimdall.errors import StorageUnavailableError
        from fastapi_heimdall.handlers import storage_unavailable_error_handler

        app = FastAPI()

        @app.get("/down")
        async def down():
            raise StorageUnavailableError("could not connect to cache.internal:6379")

        install_default_handlers(app)
        assert app.exception_handlers[StorageUnavailableError] is storage_unavailable_error_handler
        response = TestClient(app).get("/down")
        assert response.status_code == 503
        assert response.json() == {
            "error": "service_unavailable",
            "error_description": "The service is temporarily unavailable. Please try again later.",
        }
        assert "cache.internal" not in response.text
