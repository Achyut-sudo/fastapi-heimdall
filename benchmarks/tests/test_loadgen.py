import copy
import json
import shutil
import socket
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path

import pytest

import catalogue
from app import main
from loadgen import settings

SCENARIOS = catalogue.load()
SCRIPT = Path(settings.__file__).with_name("bench.lua")
BENCHMARKS = SCRIPT.parent.parent


def test_settings_for_a_plain_scenario():
    text = settings.lua_settings(SCENARIOS["cost/check/allowed"], "limited")
    assert 'path = "/limited"' in text
    assert 'kind = "plain"' in text
    assert 'callers = "many"' in text
    assert "copies = 1" in text
    assert "budget = false" in text
    assert "tokens_file" not in text


def test_settings_for_a_budget_and_a_size():
    budget = settings.lua_settings(SCENARIOS["configuration/budget/5-endpoints"], "limited")
    assert "copies = 5" in budget and "budget = true" in budget
    size = settings.lua_settings(SCENARIOS["configuration/identity-value-size/4kb"], "baseline")
    assert 'path = "/baseline"' in size and "value_size = 4096" in size


def test_the_info_baseline_is_a_plain_endpoint():
    scenario = SCENARIOS["features/rate-limit-info/with"]
    assert 'kind = "info"' in settings.lua_settings(scenario, "limited")
    assert 'kind = "plain"' in settings.lua_settings(scenario, "baseline")


def test_an_unknown_target_is_refused():
    with pytest.raises(ValueError, match="target must be one of limited, baseline"):
        settings.lua_settings(SCENARIOS["cost/check/allowed"], "elsewhere")


def test_only_the_realistic_resolver_needs_tokens():
    needing = [name for name, scenario in SCENARIOS.items() if settings.needs_tokens(scenario)]
    assert needing == ["configuration/identity-resolver/realistic"]


def test_the_tokens_are_valid_signatures(tmp_path):
    path = settings.write_tokens(tmp_path / "tokens", count=50)
    tokens = path.read_text().splitlines()
    assert len(tokens) == len(set(tokens)) == 50
    assert all(token == main.sign(token.rpartition(".")[0]) for token in tokens)


def test_strings_are_escaped_for_lua(tmp_path):
    text = settings.lua_settings(SCENARIOS["configuration/identity-resolver/realistic"], "limited", tmp_path / 'a"b\\c')
    assert 'tokens_file = "' in text and '\\"' in text and "\\\\" in text


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _run(tmp_path, scenario, target, threads=2, connections=10, seconds=2):
    spec = tmp_path / "run.json"
    spec.write_text(json.dumps({"scenario": scenario, "storage": "memory", "redis_url": None, "prefix": f"t-{uuid.uuid4().hex[:6]}", "phase": scenario["phases"][0]}))
    tokens = settings.write_tokens(tmp_path / "tokens", count=200) if settings.needs_tokens(scenario) else None
    lua = settings.write_settings(tmp_path / "settings.lua", scenario, target, tokens)
    result = tmp_path / "result.json"
    port = _free_port()
    server = subprocess.Popen(
        ["uvicorn", "--factory", "app.main:create_app_from_env", "--port", str(port), "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1", "--log-level", "warning"],
        cwd=BENCHMARKS, env={**__import__("os").environ, "BENCH_SPEC": str(spec)},
    )
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1)
                break
            except OSError:
                time.sleep(0.1)
        subprocess.run(
            ["wrk", f"-t{threads}", f"-c{connections}", f"-d{seconds}s", "-s", str(SCRIPT), f"http://127.0.0.1:{port}"],
            env={**__import__("os").environ, "BENCH_LUA_SETTINGS": str(lua), "BENCH_RESULT": str(result)},
            check=True, capture_output=True,
        )
    finally:
        server.terminate()
        server.wait(timeout=10)
    return json.loads(result.read_text())


needs_wrk = pytest.mark.skipif(shutil.which("wrk") is None, reason="wrk is not installed")


@needs_wrk
def test_wrk_one_caller_reaches_the_limit(tmp_path):
    result = _run(tmp_path, SCENARIOS["cost/check/rejected"], "limited")
    assert result["statuses"]["200"] == 1
    assert result["statuses"]["429"] == result["requests"] - 1


@needs_wrk
@pytest.mark.parametrize("name", ["configuration/identity-source/ip", "configuration/identity-source/header"])
def test_wrk_many_callers_are_all_different(tmp_path, name):
    scenario = copy.deepcopy(SCENARIOS[name])
    for policy in scenario["policies"]:
        policy["rules"] = {"minute": 1}
    result = _run(tmp_path, scenario, "limited", threads=4, connections=20)
    assert result["requests"] > 1000
    assert result["statuses"]["200"] == result["requests"]


@needs_wrk
def test_wrk_failure_counting_alternates(tmp_path):
    result = _run(tmp_path, SCENARIOS["features/failure-counting/mixed"], "limited", threads=1, connections=1)
    assert abs(result["statuses"]["200"] - result["statuses"]["401"]) <= 1


@needs_wrk
def test_wrk_signed_tokens_are_accepted(tmp_path):
    result = _run(tmp_path, SCENARIOS["configuration/identity-resolver/realistic"], "limited")
    assert result["statuses"]["401"] == 0 and result["statuses"]["200"] == result["requests"]


@needs_wrk
def test_wrk_result_has_every_field(tmp_path):
    result = _run(tmp_path, SCENARIOS["cost/check/allowed"], "baseline", seconds=1)
    assert set(result) == {"duration_us", "requests", "bytes", "requests_per_second", "errors", "latency", "statuses"}
    assert set(result["latency"]) == {"mean_us", "stdev_us", "min_us", "max_us", "p50_us", "p90_us", "p99_us", "p99.9_us"}
    assert sum(value for key, value in result["errors"].items() if key != "status") == 0
