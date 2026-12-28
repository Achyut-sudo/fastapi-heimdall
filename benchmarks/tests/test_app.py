import uuid

import pytest
from fastapi.testclient import TestClient

import catalogue
from app import main

SCENARIOS = catalogue.load()


def spec_for(scenario, phase=None, storage="memory"):
    return {
        "scenario": scenario,
        "storage": storage,
        "redis_url": None,
        "prefix": f"test-{uuid.uuid4().hex[:8]}",
        "phase": phase or scenario["phases"][0],
    }


def request_for(scenario, path, caller):
    kind = scenario["endpoint"]["kind"]
    headers = {
        "x-bench-a": f"a-{caller}",
        "x-bench-b": f"b-{caller}",
        "x-bench-c": f"c-{caller}",
        "x-bench-d": f"d-{caller}",
        "x-bench-key": f"k-{caller}".ljust(scenario.get("value_size", 0), "x"),
        "x-bench-device": f"device-{caller}",
        "x-bench-signed": main.sign(f"user-{caller}"),
        "authorization": f"Bearer token-{caller}",
        "cookie": f"bench_session=s-{caller}",
    }
    request = {"method": "GET", "url": path, "headers": headers}
    if kind == "path":
        request["url"] = f"{path}/v-{caller}"
    elif kind == "query":
        request["url"] = f"{path}?key=v-{caller}"
    elif kind == "body":
        request["method"] = "POST"
        request["json"] = {"key": f"v-{caller}"}
    elif kind == "failure":
        request["method"] = "POST"
    return request


def paths(scenario, root):
    budget = scenario["budget"]
    return [f"{root}/{index}" for index in range(budget["endpoints"])] if budget else [root]


def send(client, scenario, path, caller):
    request = request_for(scenario, path, caller)
    return client.request(request.pop("method"), request.pop("url"), **request)


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_every_scenario_builds_and_answers(name):
    scenario = SCENARIOS[name]
    for phase in scenario["phases"]:
        app = main.create_app(spec_for(scenario, phase))
        with TestClient(app, client=("203.0.113.5", 1)) as client:
            health = client.get("/health").json()
            assert health == {"scenario": name, "phase": phase, "storage": "memory", "library_version": "0.1.0"}
            for root in ("/baseline", "/limited"):
                for path in paths(scenario, root):
                    assert send(client, scenario, path, caller=1).status_code == 200, (name, phase, path)


@pytest.mark.parametrize(
    "name",
    ["cost/check/rejected", "correctness/exactness/bursts", "configuration/action/lockout"],
)
def test_the_limit_applies_to_limited_and_never_to_baseline(name):
    scenario = SCENARIOS[name]
    phase = "triggered" if "triggered" in scenario["phases"] else scenario["phases"][0]
    limit = min(policy.get("triggered_rules" if phase == "triggered" else "rules", policy["rules"])["minute"] for policy in scenario["policies"])
    app = main.create_app(spec_for(scenario, phase))
    with TestClient(app, client=("203.0.113.5", 1)) as client:
        limited = [send(client, scenario, "/limited", caller=1).status_code for _ in range(limit + 3)]
        baseline = [send(client, scenario, "/baseline", caller=1).status_code for _ in range(limit + 3)]
    assert limited.count(200) == limit and limited[limit:] == [429] * 3
    assert baseline == [200] * (limit + 3)


def test_failure_endpoint_answers_401_on_request():
    scenario = SCENARIOS["features/failure-counting/mixed"]
    with TestClient(main.create_app(spec_for(scenario)), client=("203.0.113.5", 1)) as client:
        request = request_for(scenario, "/limited", caller=1)
        request["headers"]["x-bench-fail"] = "1"
        assert client.request(request.pop("method"), request.pop("url"), **request).status_code == 401


def test_info_endpoint_reports_the_usage():
    scenario = SCENARIOS["features/rate-limit-info/with"]
    with TestClient(main.create_app(spec_for(scenario)), client=("203.0.113.5", 1)) as client:
        first = send(client, scenario, "/limited", caller=1).json()
        second = send(client, scenario, "/limited", caller=1).json()
    assert first["policy"] == "ip"
    assert second["remaining"] == first["remaining"] - 1


def test_the_realistic_resolver_rejects_a_forged_token():
    scenario = SCENARIOS["configuration/identity-resolver/realistic"]
    with TestClient(main.create_app(spec_for(scenario)), client=("203.0.113.5", 1)) as client:
        request = request_for(scenario, "/limited", caller=1)
        request["headers"]["x-bench-signed"] = "user-1.forged"
        assert client.request(request.pop("method"), request.pop("url"), **request).status_code == 401


def test_the_library_check_refuses_another_version(monkeypatch):
    monkeypatch.setattr(main.importlib.metadata, "version", lambda name: "9.9.9")
    with pytest.raises(main.LibraryMismatchError, match="fastapi-heimdall 9.9.9 is installed, but the benchmark is for 0.1.0"):
        main.check_library("0.1.0")


def test_the_library_check_refuses_an_import_from_source(monkeypatch):
    monkeypatch.setattr(main.fastapi_heimdall, "__file__", "/home/me/fastapi-heimdall/src/fastapi_heimdall/__init__.py")
    with pytest.raises(main.LibraryMismatchError, match="not from an installed package"):
        main.check_library("0.1.0")


def test_the_installed_library_passes_the_check():
    main.check_library("0.1.0")


def test_create_app_from_env(tmp_path, monkeypatch):
    path = tmp_path / "run.json"
    path.write_text(__import__("json").dumps(spec_for(SCENARIOS["cost/check/allowed"])), encoding="utf-8")
    monkeypatch.setenv("BENCH_SPEC", str(path))
    with TestClient(main.create_app_from_env(), client=("203.0.113.5", 1)) as client:
        assert client.get("/health").json()["scenario"] == "cost/check/allowed"


def test_redis_uses_a_large_blocking_pool():
    import redis.asyncio as redis
    from app.main import REDIS_POOL, build_storage
    storage = build_storage({"storage": "redis", "redis_url": "redis://127.0.0.1:1/0", "socket_timeout": 0.5})
    pool = storage._client.connection_pool if hasattr(storage, "_client") else next(value for value in vars(storage).values() if isinstance(value, redis.Redis)).connection_pool
    assert isinstance(pool, redis.BlockingConnectionPool)
    assert pool.max_connections == REDIS_POOL["max_connections"] == 1000
    assert pool.timeout == 5
    assert pool.connection_kwargs["socket_timeout"] == 0.5
