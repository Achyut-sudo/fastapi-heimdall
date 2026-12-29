import json

import pytest

import catalogue
from orchestrator import checks, runner
from orchestrator.matrix import Options, expand

SCENARIOS = catalogue.load()


class FakeTarget:
    name = "fake"

    def __init__(self, fail_on=None):
        self.fail_on = fail_on
        self.events = []

    def unavailable(self, storage):
        return "not here" if storage == "memorystore" else None

    def tool_missing(self, tool):
        return None

    def redis_url(self, storage="redis"):
        return "redis://fake"

    def redis_client(self, storage="redis"):
        raise AssertionError("no Redis in the fake target")

    def start_redis(self):
        self.events.append("start_redis")

    def flush_redis(self, storage="redis"):
        self.events.append("flush_redis")

    def start_app(self, spec_path, workers):
        spec = json.loads(spec_path.read_text())
        self.events.append(("start_app", spec["scenario"]["name"], spec["storage"], workers))
        return "http://fake"

    def health(self, base_url, expected):
        if expected["scenario"] == self.fail_on:
            raise RuntimeError("the app did not start")
        return expected

    def stop_app(self):
        self.events.append("stop_app")

    def close(self):
        self.events.append("close")


@pytest.fixture(autouse=True)
def no_layers(monkeypatch):
    monkeypatch.setattr(runner, "prepare", lambda runnable, target, directory, outcome: True)


@pytest.fixture(autouse=True)
def no_checks(monkeypatch):
    def after(context):
        (context["directory"] / "checks.json").write_text("[]")
        return []
    monkeypatch.setattr(checks, "run_before", lambda target, scenario, storage, directory: [])
    monkeypatch.setattr(checks, "run_after", after)


@pytest.fixture
def fake_load(monkeypatch):
    calls = []

    def load(target, run, base_url, lua, seconds, result, **options):
        calls.append((run.path, lua.name, seconds, result.name if result else None))
        if result is None:
            return None
        data = {"requests_per_second": 100.0, "latency": {"p99_us": 1000}, "statuses": {"200": 1}}
        result.write_text(json.dumps(data))
        return data

    monkeypatch.setattr(runner, "_load", load)
    return calls


def _runs(**options):
    runs, _ = expand(SCENARIOS, Options(**options))
    return runs


def test_a_run_writes_its_spec_meta_and_results(tmp_path, fake_load):
    options = Options(runs=2, duration=5)
    runs = _runs(scenarios=("cost/check/allowed",), storages=("redis",), workers=(1,), concurrency=(50,))
    target = FakeTarget()
    outcome = runner.execute(runs, options, target, tmp_path)
    assert outcome.completed == ["cost/check/allowed/redis/w1-c50"]
    directory = tmp_path / "cost/check/allowed/redis/w1-c50"
    assert json.loads((directory / "meta.json").read_text())["status"] == "complete"
    spec = json.loads((directory / "spec.json").read_text())
    assert spec["redis_url"] == "redis://fake" and spec["prefix"].startswith("bench-")
    assert sorted(p.relative_to(directory).as_posix() for p in directory.glob("*/run*.json")) == [
        "baseline/run1.json", "baseline/run2.json", "limited/run1.json", "limited/run2.json",
    ]
    assert [call[1:] for call in fake_load] == [
        ("limited.lua", 30, None), ("limited.lua", 5, "run1.json"), ("limited.lua", 5, "run2.json"),
        ("baseline.lua", 30, None), ("baseline.lua", 5, "run1.json"), ("baseline.lua", 5, "run2.json"),
    ]
    assert target.events == ["start_redis", "flush_redis", ("start_app", "cost/check/allowed", "redis", 1), "stop_app", "close"]


def test_memory_runs_need_no_redis(tmp_path, fake_load):
    target = FakeTarget()
    runner.execute(_runs(scenarios=("cost/check/allowed",), storages=("memory",), workers=(1,), concurrency=(1,)), Options(runs=1, duration=1), target, tmp_path)
    assert "start_redis" not in target.events and "flush_redis" not in target.events


def test_a_complete_run_is_resumed_not_repeated(tmp_path, fake_load):
    options = Options(runs=1, duration=1)
    runs = _runs(scenarios=("cost/check/allowed",), storages=("memory",), workers=(1,), concurrency=(1,))
    runner.execute(runs, options, FakeTarget(), tmp_path)
    fake_load.clear()
    outcome = runner.execute(runs, options, FakeTarget(), tmp_path)
    assert outcome.resumed == ["cost/check/allowed/memory/w1-c1"] and outcome.completed == []
    assert fake_load == []


def test_an_unfinished_run_is_repeated(tmp_path, fake_load):
    options = Options(runs=1, duration=1)
    runs = _runs(scenarios=("cost/check/allowed",), storages=("memory",), workers=(1,), concurrency=(1,))
    runner.execute(runs, options, FakeTarget(), tmp_path)
    (tmp_path / runs[0].path / "baseline" / "run1.json").unlink()
    outcome = runner.execute(runs, options, FakeTarget(), tmp_path)
    assert outcome.completed == [runs[0].path]


def test_more_runs_than_before_is_not_complete(tmp_path, fake_load):
    runs = _runs(scenarios=("cost/check/allowed",), storages=("memory",), workers=(1,), concurrency=(1,))
    runner.execute(runs, Options(runs=1, duration=1), FakeTarget(), tmp_path)
    outcome = runner.execute(runs, Options(runs=2, duration=1), FakeTarget(), tmp_path)
    assert outcome.completed == [runs[0].path]


def test_a_failure_is_recorded_and_the_session_continues(tmp_path, fake_load):
    runs = _runs(scenarios=("cost/check",), storages=("memory",), workers=(1,), concurrency=(1,))
    target = FakeTarget(fail_on="cost/check/allowed")
    outcome = runner.execute(runs, Options(runs=1, duration=1), target, tmp_path)
    assert outcome.failed == [("cost/check/allowed/memory/w1-c1", "RuntimeError: the app did not start")]
    assert outcome.completed == ["cost/check/rejected/memory/w1-c1"]
    assert json.loads((tmp_path / "cost/check/allowed/memory/w1-c1/meta.json").read_text())["status"] == "running"
    assert target.events.count("stop_app") == 2
    assert runner.exit_code(outcome) == 1


class NoWrk2Target(FakeTarget):
    def tool_missing(self, tool):
        return "wrk2 is not installed on this machine" if tool == "wrk2" else None


def test_runs_that_cannot_run_here_are_skipped_with_reasons(tmp_path, fake_load):
    runs = _runs(scenarios=("cost/check/allowed", "load/rate", "stability/soak"), storages=("memory", "redis", "memorystore"), workers=(1, 4))
    outcome = runner.execute(runs, Options(runs=1, duration=1), NoWrk2Target(), tmp_path)
    reasons = dict(outcome.skipped)
    assert reasons["cost/check/allowed/memorystore/w1-c1"] == "not here"
    assert reasons["load/rate/near-saturation/redis/w1-r50"] == "wrk2 is not installed on this machine"
    assert reasons["stability/soak/steady/redis/w4-r50"] == "wrk2 is not installed on this machine"
    assert all(path.startswith("cost/check/allowed/") for path in outcome.completed)


def test_the_cli_needs_a_target(capsys):
    from orchestrator import __main__ as cli
    assert cli.main(["--scenarios", "cost/check/allowed"]) == 2
    assert "choose where to run with --target local" in capsys.readouterr().err


def _result(name, status):
    return checks.CheckResult(name, "before", status, "expected", "seen")


def test_a_failed_check_before_the_load_stops_the_session(tmp_path, fake_load, monkeypatch):
    monkeypatch.setattr(checks, "run_before", lambda target, scenario, storage, directory: [_result("all-allowed", "FAIL")])
    runs = _runs(scenarios=("cost/check/allowed",), storages=("memory",), workers=(1,), concurrency=(1,))
    outcome = runner.execute(runs, Options(runs=1, duration=1), FakeTarget(), tmp_path)
    assert outcome.checks_failed == [("cost/check/allowed/memory", "all-allowed: expected expected; seen seen")]
    assert outcome.completed == [] and fake_load == []
    assert runner.exit_code(outcome) == 1


def test_verify_only_runs_no_load(tmp_path, fake_load, monkeypatch):
    seen = []
    monkeypatch.setattr(checks, "run_before", lambda target, scenario, storage, directory: seen.append((scenario["name"], storage)) or [_result("all-allowed", "PASS")])
    runs = _runs(scenarios=("cost/check/allowed",), storages=("memory", "redis"), workers=(1, 4), concurrency=(1, 50))
    outcome = runner.execute(runs, Options(runs=1, duration=1), FakeTarget(), tmp_path, verify_only=True)
    assert seen == [("cost/check/allowed", "memory"), ("cost/check/allowed", "redis")]
    assert fake_load == [] and runner.exit_code(outcome) == 0


def test_a_failed_check_after_the_load_marks_the_run(tmp_path, fake_load, monkeypatch):
    def after(context):
        (context["directory"] / "checks.json").write_text("[]")
        return [checks.CheckResult("all-allowed", "after", "FAIL", "0", "5")]
    monkeypatch.setattr(checks, "run_after", after)
    runs = _runs(scenarios=("cost/check/allowed",), storages=("memory",), workers=(1,), concurrency=(1,))
    outcome = runner.execute(runs, Options(runs=1, duration=1), FakeTarget(), tmp_path)
    assert outcome.completed == [runs[0].path]
    assert outcome.checks_failed == [(runs[0].path, "a check after the load failed; see checks.json")]
    assert json.loads((tmp_path / runs[0].path / "meta.json").read_text())["checks"] == "FAIL"


def test_a_run_without_its_checks_is_not_complete(tmp_path, fake_load):
    options = Options(runs=1, duration=1)
    runs = _runs(scenarios=("cost/check/allowed",), storages=("memory",), workers=(1,), concurrency=(1,))
    runner.execute(runs, options, FakeTarget(), tmp_path)
    (tmp_path / runs[0].path / "checks.json").unlink()
    assert not runner.is_complete(tmp_path / runs[0].path, runs[0], options)


def test_a_failed_layer_stops_the_session_before_the_checks(tmp_path, fake_load, monkeypatch):
    def prepare(runnable, target, directory, outcome):
        outcome.layers_failed.append(("layer 2", "the test suite failed"))
        return False
    verified = []
    monkeypatch.setattr(runner, "prepare", prepare)
    monkeypatch.setattr(runner, "verify", lambda *args: verified.append(args) or True)
    runs = _runs(scenarios=("cost/check/allowed",), storages=("memory",), workers=(1,), concurrency=(1,))
    outcome = runner.execute(runs, Options(runs=1, duration=1), FakeTarget(), tmp_path)
    assert verified == [] and fake_load == [] and outcome.completed == []
    assert runner.exit_code(outcome) == 1
    assert "LAYER 2 FAILED: the test suite failed" in runner.summary(outcome)
