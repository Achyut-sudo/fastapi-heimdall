import importlib
import inspect

import pytest

NAMESPACES = [
    "fastapi_heimdall",
    "fastapi_heimdall.actions",
    "fastapi_heimdall.budget",
    "fastapi_heimdall.errors",
    "fastapi_heimdall.identity",
    "fastapi_heimdall.info",
    "fastapi_heimdall.policy",
    "fastapi_heimdall.rules",
    "fastapi_heimdall.storage",
]


def public_names():
    for namespace in NAMESPACES:
        module = importlib.import_module(namespace)
        for name in module.__all__:
            yield pytest.param(getattr(module, name), id=f"{namespace}.{name}")


def has_own_signature(obj):
    if not inspect.isclass(obj):
        return callable(obj)
    return any("__init__" in vars(cls) or "__new__" in vars(cls) for cls in obj.__mro__ if cls.__module__.startswith("fastapi_heimdall"))


@pytest.mark.parametrize("obj", list(public_names()))
def test_signature_can_be_read(obj):
    if has_own_signature(obj):
        inspect.signature(obj)


@pytest.mark.parametrize("obj", list(public_names()))
def test_help_works(obj):
    pydoc = importlib.import_module("pydoc")
    assert pydoc.render_doc(obj)
