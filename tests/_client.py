from fastapi.testclient import TestClient

CLIENT = ("1.2.3.4", 5000)


def with_client_address(app, address=CLIENT):
    async def asgi(scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            scope = {**scope, "client": address}
        await app(scope, receive, send)

    return asgi


def make_client(app, address=CLIENT, **kwargs):
    try:
        return TestClient(app, client=address, **kwargs)
    except TypeError:
        return TestClient(with_client_address(app, address), **kwargs)
