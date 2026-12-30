import functools
import hashlib
import hmac
import importlib.metadata
import json
import logging
import operator
import os
from pathlib import Path

import fastapi_heimdall
import redis.asyncio as redis
from fastapi import Depends, FastAPI, Header, Request
from fastapi.responses import JSONResponse
from fastapi_heimdall import RateLimiter
from fastapi_heimdall.actions import EscalatingLockout, ExponentialLockoutMode, LinearLockoutMode, Lockout, RandomLockout, Reject
from fastapi_heimdall.budget import Budget, CountMode
from fastapi_heimdall.errors import MissingIdentity
from fastapi_heimdall.identity import IP, Identity
from fastapi_heimdall.info import RateLimitInfo
from fastapi_heimdall.policy import OnCacheFailure, Policy
from fastapi_heimdall.rules import DayRule, HourRule, MinuteRule
from fastapi_heimdall.storage import InMemoryStorage, RedisStorage
from pydantic import BaseModel

SIGNING_KEY = b"heimdall-bench-signing-key"
DEVICE_HEADER = "x-bench-device"
SIGNED_HEADER = "x-bench-signed"
FAIL_HEADER = "x-bench-fail"
DEPENDENCY_HEADER = "x-bench-key"
RULES = {"minute": MinuteRule, "hour": HourRule, "day": DayRule}
REDIS_POOL = {"max_connections": 1000, "timeout": 5}


class LibraryMismatchError(RuntimeError):
    pass


class KeyBody(BaseModel):
    key: str


def check_library(expected_version : str) -> None :
    version = importlib.metadata.version("fastapi-heimdall")
    if version != expected_version :
        raise LibraryMismatchError(f"fastapi-heimdall {version} is installed, but the benchmark is for {expected_version}")
    location = Path(fastapi_heimdall.__file__).resolve()
    if "site-packages" not in location.parts :
        raise LibraryMismatchError(f"fastapi_heimdall is imported from {location}, not from an installed package")


def sign(payload : str) -> str :
    digest = hmac.new(SIGNING_KEY, payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{digest}"


def _device(ctx) -> str :
    value = ctx.headers.get(DEVICE_HEADER)
    if not value :
        raise MissingIdentity("device")
    return value


def _signed(ctx) -> str :
    token = ctx.headers.get(SIGNED_HEADER, "")
    payload, _, digest = token.rpartition(".")
    expected = hmac.new(SIGNING_KEY, payload.encode(), hashlib.sha256).hexdigest()
    if not payload or not hmac.compare_digest(digest, expected) :
        raise MissingIdentity("signed")
    return payload


RESOLVERS = {"trivial": _device, "realistic": _signed}


def _exempt_sync_false(ctx) -> bool :
    return False


def _exempt_sync_true(ctx) -> bool :
    return True


async def _exempt_async_false(ctx) -> bool :
    return False


EXEMPTS = {None: None, "sync-false": _exempt_sync_false, "sync-true": _exempt_sync_true, "async-false": _exempt_async_false}


def build_identity(parts : list[dict]) -> Identity :
    return functools.reduce(operator.or_, (_build_part(part) for part in parts))


def _build_part(part : dict) -> Identity :
    flags = {flag: part[flag] for flag in ("shared", "claimed") if flag in part}
    match part["source"] :
        case "ip" :
            return IP
        case "header" :
            return Identity.from_header(part["name"], **flags)
        case "cookie" :
            return Identity.from_cookie(part["name"], **flags)
        case "authorization" :
            return Identity.from_authorization(part.get("scheme", "Bearer"), **flags)
        case "path" :
            return Identity.from_path(part["name"], **flags)
        case "query" :
            return Identity.from_query(part["name"], **flags)
        case "body-field" :
            return Identity.from_model(part["name"], KeyBody, **flags)
        case "dependency" :
            return Identity.from_argument(part["name"], argument_type=str, **flags)
        case "resolver" :
            return Identity(part["name"], RESOLVERS[part["kind"]], **flags)
    raise ValueError(f"unknown identity source {part['source']!r}")


def build_action(action : dict) :
    match action["kind"] :
        case "reject" :
            return Reject()
        case "lockout" :
            return Lockout(action["seconds"])
        case "random-lockout" :
            return RandomLockout(action["min"], action["max"])
        case "escalating-lockout" :
            mode = ExponentialLockoutMode(action["factor"]) if action["mode"] == "exponential" else LinearLockoutMode(action["step"])
            return EscalatingLockout(base=action["base"], mode=mode, max=action["max"], reset_after=action["reset_after"])
    raise ValueError(f"unknown action {action['kind']!r}")


def build_policy(policy : dict, phase : str) -> Policy :
    rules_spec = policy.get("triggered_rules") if phase == "triggered" and "triggered_rules" in policy else policy["rules"]
    rules = [RULES[window](limit) for window, limit in rules_spec.items()]
    return Policy(
        build_identity(policy["identity"]),
        *rules,
        on_limit_exceeded=build_action(policy["action"]),
        on_cache_failure=OnCacheFailure(policy.get("on_cache_failure", "fail_closed")),
        reset_on_success=policy.get("reset_on_success", False),
        name=policy["name"],
    )


def build_storage(spec : dict) :
    if spec["storage"] == "memory" :
        return InMemoryStorage()
    timeout = spec.get("socket_timeout")
    options = {} if timeout is None else {"socket_connect_timeout": timeout, "socket_timeout": timeout}
    pool = redis.BlockingConnectionPool.from_url(spec["redis_url"], **spec.get("redis_pool", REDIS_POOL), **options)
    return RedisStorage(redis.Redis(connection_pool=pool))


def _read_key(x_bench_key : str = Header()) -> str :
    return x_bench_key


def make_endpoint(kind : str) :
    match kind :
        case "plain" :
            async def endpoint() :
                return {}
        case "path" :
            async def endpoint(key : str) :
                return {}
        case "query" :
            async def endpoint(key : str) :
                return {}
        case "body" :
            async def endpoint(body : KeyBody) :
                return {}
        case "dependency" :
            async def endpoint(key : str = Depends(_read_key)) :
                return {}
        case "failure" :
            async def endpoint(request : Request) :
                if request.headers.get(FAIL_HEADER) == "1" :
                    return JSONResponse({"detail": "failed"}, status_code=401)
                return {}
        case "info" :
            async def endpoint(info : RateLimitInfo | None = None) :
                if info is None :
                    return {"policy": None, "remaining": None}
                policy, rule = info.tightest
                return {"policy": policy, "remaining": rule.remaining}
        case _ :
            raise ValueError(f"unknown endpoint kind {kind!r}")
    return endpoint


def _method_and_path(kind : str, prefix : str) -> tuple[str, str] :
    if kind == "path" :
        return "GET", f"{prefix}/{{key}}"
    if kind in ("body", "failure") :
        return "POST", prefix
    return "GET", prefix


def _log_warnings() -> None :
    logger = logging.getLogger("fastapi_heimdall")
    if not any(getattr(handler, "_heimdall_bench", False) for handler in logger.handlers) :
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s pid=%(process)d %(levelname)s %(name)s: %(message)s"))
        handler._heimdall_bench = True
        logger.addHandler(handler)
        logger.setLevel(logging.WARNING)


def create_app(spec : dict) -> FastAPI :
    scenario = spec["scenario"]
    check_library(scenario["library_version"])
    if spec.get("log_warnings") :
        _log_warnings()
    phase = spec.get("phase", scenario["phases"][0])
    kind = scenario["endpoint"]["kind"]
    baseline_kind = "plain" if kind == "info" else kind
    limiter = RateLimiter(
        build_storage(spec),
        spec["prefix"],
        long_keys=scenario["limiter"]["long_keys"],
        exempt=EXEMPTS[scenario["limiter"]["exempt"]],
    )
    policies = [build_policy(policy, phase) for policy in scenario["policies"]]
    count = CountMode.FAILURES if scenario["count"]["mode"] == "failures" else CountMode.ALL
    budget = scenario["budget"]
    app = FastAPI()

    @app.get("/health")
    async def health() :
        return {
            "scenario": scenario["name"],
            "phase": phase,
            "storage": spec["storage"],
            "library_version": importlib.metadata.version("fastapi-heimdall"),
        }

    copies = budget["endpoints"] if budget else 1
    shared = Budget(budget["name"], *policies, count=count, failure_statuses=scenario["count"]["failure_statuses"]) if budget else None
    for index in range(copies) :
        suffix = f"/{index}" if budget else ""
        method, path = _method_and_path(kind, f"/limited{suffix}")
        if shared is not None :
            decorator = limiter.shared_rate_limit(shared)
        else :
            decorator = limiter.rate_limit(*policies, count=count, failure_statuses=scenario["count"]["failure_statuses"])
        app.add_api_route(path, decorator(make_endpoint(kind)), methods=[method], name=f"limited{index}")
        baseline_method, baseline_path = _method_and_path(baseline_kind, f"/baseline{suffix}")
        app.add_api_route(baseline_path, make_endpoint(baseline_kind), methods=[baseline_method], name=f"baseline{index}")

    fastapi_heimdall.bind(app)
    return app


def load_spec(path : str | Path) -> dict :
    return json.loads(Path(path).read_text(encoding="utf-8"))


def create_app_from_env() -> FastAPI :
    return create_app(load_spec(os.environ["BENCH_SPEC"]))
