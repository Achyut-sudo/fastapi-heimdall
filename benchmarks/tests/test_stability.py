import json

import pytest

import catalogue
from orchestrator import checks, runner
from orchestrator.burst import raw_request
from orchestrator.matrix import Options, expand
from orchestrator.probe import build_request

SCENARIOS = catalogue.load()


def _run(name, storage="redis", **match):
    runs, _ = expand(SCENARIOS, Options(scenarios=(name,), storages=(storage,)))
    return next(run for run in runs if all(getattr(run, key) == value for key, value in match.items()))


def _context(tmp_path, run):
    return {"run": run, "options": Options(), "directory": tmp_path, "prefix": "bench-x", "redis": None}


def _after(context, name):
    return checks._evaluate(name, "after", checks.AFTER[name], context)


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def test_each_run_has_its_kind_and_tools():
    assert _run("cost/check/allowed").kind == "steady"
    assert _run("load/rate/near-saturation").kind == "rate"
    assert _run("load/rate/near-saturation").tools == {"wrk", "wrk2"}
    assert _run("correctness/exactness/bursts").kind == "burst"
    assert _run("correctness/exactness/bursts").tools == set()
    assert _run("stability/soak/steady").kind == "soak"
    assert _run("stability/soak/steady").soak_segments == 9
    assert _run("stability/outage/fail-open").kind == "outage"


def test_the_files_a_complete_run_needs():
    assert runner._expected_files(_run("correctness/exactness/bursts"), Options()) == ["limited/bursts.json"]
    soak = runner._expected_files(_run("stability/soak/steady"), Options())
    assert soak[0] == "limited/run1.json" and soak[-1] == "soak.json" and len(soak) == 10
    assert "soak.json" not in runner._expected_files(_run("stability/soak/steady", "memory"), Options())
    outage = runner._expected_files(_run("stability/outage/fail-open"), Options())
    assert outage[:4] == ["limited/before.json", "limited/during.json", "limited/recovery.json", "limited/after.json"]
    assert outage[-1] == "outage.json"


def test_a_burst_is_one_raw_http_request():
    scenario = SCENARIOS["correctness/exactness/bursts"]
    payload = raw_request("127.0.0.1:8000", build_request(scenario, {"ip": "10.0.0.7"}))
    assert payload.startswith(b"GET /limited HTTP/1.1\r\n")
    assert b"x-forwarded-for: 10.0.0.7\r\n" in payload and b"connection: close\r\n" in payload and payload.endswith(b"\r\n\r\n")
    body = raw_request("h", build_request(SCENARIOS["configuration/identity-source/body-field"], {"body-field:key": "v"}))
    assert body.startswith(b"POST /limited HTTP/1.1\r\n") and b"content-length: 12\r\n" in body and body.endswith(b'{"key": "v"}')


@pytest.mark.parametrize(("allowed", "status"), [(100, "PASS"), (101, "FAIL"), (99, "FAIL")])
def test_bursts_must_allow_exactly_the_limit(tmp_path, allowed, status):
    run = _run("correctness/exactness/bursts")
    bursts = [{"size": 1000, "statuses": {"200": 100, "429": 900}, "send_spread_ms": 5}] * 19
    bursts.append({"size": 1000, "statuses": {"200": allowed, "429": 1000 - allowed}, "send_spread_ms": 5})
    _write(tmp_path / "limited" / "bursts.json", bursts)
    assert _after(_context(tmp_path, run), "exactly-limit-allowed-per-burst").status == status


def _soak(tmp_path, p99, rss, redis_memory, keys, after_expiry=0):
    for index, (latency, app, used, count) in enumerate(zip(p99, rss, redis_memory, keys), 1):
        _write(tmp_path / "limited" / f"run{index}.json", {"latency": {"p99_us": latency}})
        sample = {"t": 1, "app": {"rss_kb": app}, "redis": {"used_memory": used, "keys": count}}
        _write(tmp_path / "limited" / f"stats{index}.json", {"samples": [sample]})
    _write(tmp_path / "soak.json", {"keys_at_end": keys[-1], "keys_after_expiry": after_expiry, "waited_seconds": 65})


FLAT = [1000] * 9


def test_a_flat_soak_passes(tmp_path):
    _soak(tmp_path, [2000] * 9, FLAT, FLAT, FLAT)
    context = _context(tmp_path, _run("stability/soak/steady"))
    assert [_after(context, name).status for name in ("latency-flat", "memory-flat", "keys-expire")] == ["PASS", "PASS", "PASS"]


def test_a_soak_that_slows_down_fails(tmp_path):
    _soak(tmp_path, [2000, 2000, 2000, 2000, 3000, 4000, 5000, 6000, 7000], FLAT, FLAT, FLAT)
    assert _after(_context(tmp_path, _run("stability/soak/steady")), "latency-flat").status == "FAIL"


def test_a_soak_that_leaks_memory_fails_on_redis_and_is_reported_on_memory(tmp_path):
    growing = [1000, 1000, 1100, 1200, 1300, 1400, 1500, 1600, 1700]
    _soak(tmp_path, [2000] * 9, growing, FLAT, FLAT)
    assert _after(_context(tmp_path, _run("stability/soak/steady")), "memory-flat").status == "FAIL"
    result = _after(_context(tmp_path, _run("stability/soak/steady", "memory")), "memory-flat")
    assert result.status == "INFO" and "1.7" in result.seen


def test_keys_that_build_up_or_stay_fail(tmp_path):
    _soak(tmp_path, [2000] * 9, FLAT, FLAT, [100, 100, 150, 200, 250, 300, 350, 400, 450])
    assert _after(_context(tmp_path, _run("stability/soak/steady")), "keys-expire").status == "FAIL"
    _soak(tmp_path, [2000] * 9, FLAT, FLAT, FLAT, after_expiry=5)
    assert _after(_context(tmp_path, _run("stability/soak/steady")), "keys-expire").status == "FAIL"
    assert _after(_context(tmp_path, _run("stability/soak/steady", "memory")), "keys-expire").status == "SKIP"


def _segment(statuses, **errors):
    full = {"200": 0, "401": 0, "429": 0, "503": 0, "other": 0} | statuses
    return {"statuses": full, "errors": {"connect": 0, "read": 0, "write": 0, "status": 0, "timeout": 0} | errors}


def _outage(tmp_path, during, after=None, pid_after=1, keys=5):
    _write(tmp_path / "limited" / "before.json", _segment({"200": 1000}))
    _write(tmp_path / "limited" / "during.json", during)
    _write(tmp_path / "limited" / "after.json", after or _segment({"200": 1000}))
    _write(tmp_path / "outage.json", {"app_pid_before": 1, "app_pid_after": pid_after, "keys_after_recovery": keys})


def test_fail_open_must_allow_and_fail_closed_must_refuse_during_an_outage(tmp_path):
    open_run = _run("stability/outage/fail-open", socket_timeout=0.5, outage="stop")
    closed_run = _run("stability/outage/fail-closed", socket_timeout=0.5, outage="stop")
    _outage(tmp_path, _segment({"200": 900}))
    assert _after(_context(tmp_path, open_run), "allowed-during-outage").status == "PASS"
    assert _after(_context(tmp_path, closed_run), "unavailable-during-outage").status == "FAIL"
    _outage(tmp_path, _segment({"503": 900}))
    assert _after(_context(tmp_path, closed_run), "unavailable-during-outage").status == "PASS"
    assert _after(_context(tmp_path, open_run), "allowed-during-outage").status == "FAIL"
    _outage(tmp_path, _segment({"200": 890, "503": 10}))
    assert _after(_context(tmp_path, open_run), "allowed-during-outage").status == "FAIL"


def test_a_freeze_without_a_timeout_is_expected_to_hang(tmp_path):
    hanging = _run("stability/outage/fail-open", socket_timeout=None, outage="freeze")
    _outage(tmp_path, _segment({}, timeout=50))
    assert _after(_context(tmp_path, hanging), "allowed-during-outage").status == "PASS"
    _outage(tmp_path, _segment({"200": 96}, timeout=96))
    result = _after(_context(tmp_path, hanging), "allowed-during-outage")
    assert result.status == "PASS" and result.seen.startswith("0 answered")
    _outage(tmp_path, _segment({"200": 900}))
    assert _after(_context(tmp_path, hanging), "allowed-during-outage").status == "FAIL"


def test_recovery_needs_clean_answers_the_same_process_and_keys(tmp_path):
    run = _run("stability/outage/fail-closed", socket_timeout=0.5, outage="stop")
    _outage(tmp_path, _segment({"503": 900}))
    assert _after(_context(tmp_path, run), "recovers-without-restart").status == "PASS"
    _outage(tmp_path, _segment({"503": 900}), after=_segment({"200": 990, "503": 10}))
    assert _after(_context(tmp_path, run), "recovers-without-restart").status == "FAIL"
    _outage(tmp_path, _segment({"503": 900}), pid_after=2)
    assert _after(_context(tmp_path, run), "recovers-without-restart").status == "FAIL"
    _outage(tmp_path, _segment({"503": 900}), keys=0)
    assert _after(_context(tmp_path, run), "recovers-without-restart").status == "FAIL"


def test_the_maximum_is_measured_once_per_session_and_reused(tmp_path, monkeypatch):
    calls = []

    def load(target, run, base_url, lua, seconds, result, **options):
        calls.append((seconds, options))
        if result is not None:
            result.write_text(json.dumps({"requests_per_second": 1000.0}))
            return {"requests_per_second": 1000.0}
        return None

    monkeypatch.setattr(runner, "_load", load)
    run = _run("load/rate/near-saturation", workers=1)
    context = {"run": run, "directory": tmp_path / "run", "tokens": None, "base_url": "http://fake", "target": None, "session": "s1", "calibration": tmp_path / "calibration"}
    context["directory"].mkdir()
    assert runner.maximum_throughput(context) == 1000.0
    assert calls == [(10, {"tool": "wrk", "connections": 200}), (20, {"tool": "wrk", "connections": 200})]
    calls.clear()
    assert runner.maximum_throughput(context) == 1000.0 and calls == []
    assert runner.maximum_throughput(context | {"session": "s2"}) == 1000.0 and len(calls) == 2


def test_rate_runs_send_a_share_of_the_maximum_with_wrk2(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(runner, "maximum_throughput", lambda context: 1000.0)

    def load(target, run, base_url, lua, seconds, result, **options):
        calls.append(options)
        if result is not None:
            data = {"requests_per_second": 1.0, "latency": {"p99_us": 1}, "statuses": {}}
            result.write_text(json.dumps(data))
            return data
        return None

    monkeypatch.setattr(runner, "_load", load)
    run = _run("load/rate/near-saturation", workers=1)
    context = {"run": run, "timing": run.timing(Options(runs=1, duration=1)), "directory": tmp_path, "tokens": None, "base_url": "http://fake", "target": None}
    runner._steady(context)
    assert {options["rate"] for options in calls} == {500.0}
    assert run.scenario["tool"] == "wrk2"


def test_a_target_removes_only_a_redis_it_started(monkeypatch):
    from orchestrator import local
    calls = []
    monkeypatch.setattr(local, "_docker", lambda *args, check=True: calls.append(args) or type("Done", (), {"stdout": "PONG"})())
    target = local.LocalTarget()
    target.close()
    assert calls == []
    target.start_redis()
    target.close()
    assert ("rm", "-f", local.REDIS_CONTAINER) in calls


def test_the_keys_are_counted_right_after_the_limited_target(tmp_path, monkeypatch):
    events = []

    class Target:
        def app_pid(self):
            return 7

        def break_redis(self, kind, storage="redis"):
            events.append("break")

        def restore_redis(self, kind, storage="redis"):
            events.append("restore")

    def load(target, run, base_url, lua, seconds, result, **options):
        if result is not None:
            events.append(result.stem)
            data = {"requests_per_second": 1.0, "latency": {"p99_us": 1}, "statuses": {}}
            result.write_text(json.dumps(data))
            return data
        return None

    monkeypatch.setattr(runner, "_load", load)
    monkeypatch.setattr(runner, "count_keys", lambda target, prefix, storage="redis": events.append("count") or 42)
    run = _run("stability/outage/fail-open", socket_timeout=0.5, outage="stop")
    assert run.targets == ("limited",)
    context = {"run": run, "timing": run.timing(Options(runs=1, duration=1)), "directory": tmp_path, "tokens": None, "base_url": "http://fake", "target": Target(), "prefix": "bench-x"}
    runner._outage(context)
    assert events == ["before", "break", "during", "restore", "recovery", "after", "count"]
    assert json.loads((tmp_path / "outage.json").read_text()) == {"app_pid_before": 7, "app_pid_after": 7, "keys_after_recovery": 42}


def test_burst_latency_percentiles():
    from orchestrator.burst import percentile
    values = [float(index) for index in range(1, 1001)]
    assert (percentile(values, 0.5), percentile(values, 0.99), percentile(values, 1.0)) == (500.0, 990.0, 1000.0)
    assert percentile([7.0], 0.99) == 7.0
