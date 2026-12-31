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


NETSTAT = """TcpExt: SyncookiesSent ListenOverflows ListenDrops TCPBacklogDrop TCPAbortOnTimeout
TcpExt: 0 7 9 1 2
IpExt: InOctets
IpExt: 100
"""
SNMP = """Ip: Forwarding
Ip: 1
Tcp: RtoAlgorithm ActiveOpens PassiveOpens AttemptFails EstabResets CurrEstab InErrs RetransSegs OutRsts
Tcp: 1 10 2000 3 4 55 0 12 5
"""


def test_tcp_counters_are_read_from_proc(tmp_path):
    from orchestrator.collect import counter_change, tcp_counters
    (tmp_path / "netstat").write_text(NETSTAT)
    (tmp_path / "snmp").write_text(SNMP)
    found = tcp_counters(tmp_path)
    assert found == {"SyncookiesSent": 0, "ListenOverflows": 7, "ListenDrops": 9, "TCPBacklogDrop": 1, "TCPAbortOnTimeout": 2,
                     "ActiveOpens": 10, "PassiveOpens": 2000, "AttemptFails": 3, "EstabResets": 4, "CurrEstab": 55, "InErrs": 0, "RetransSegs": 12, "OutRsts": 5}
    later = found | {"ListenOverflows": 17, "PassiveOpens": 3000, "CurrEstab": 40}
    assert counter_change(found, later) == {"ListenOverflows": 10, "PassiveOpens": 1000, "CurrEstab": -15}
    assert tcp_counters(tmp_path / "missing") is None and counter_change(None, later) is None


def test_a_burst_names_the_step_where_requests_got_stuck():
    import asyncio
    from orchestrator import burst

    async def scenario():
        async def silent(reader, writer):
            await reader.read(100)
            await asyncio.sleep(5)
            writer.close()

        async def answer_then_close(reader, writer):
            await reader.read(100)
            writer.write(b"HTTP/1.1 429 Too Many Requests\r\ncontent-length: 0\r\n\r\n")
            await writer.drain()
            writer.close()

        quiet = await asyncio.start_server(silent, "127.0.0.1", 0)
        talker = await asyncio.start_server(answer_then_close, "127.0.0.1", 0)
        payload = b"GET / HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n"
        try:
            hung = await burst._fire(f"http://127.0.0.1:{quiet.sockets[0].getsockname()[1]}", payload, 3, 0.3)
            answered = await burst._fire(f"http://127.0.0.1:{talker.sockets[0].getsockname()[1]}", payload, 3, 2)
        finally:
            quiet.close()
            talker.close()
        return hung, answered

    hung, answered = asyncio.run(scenario())
    assert dict(hung[0]) == {"TimeoutError:no-answer": 3} and hung[2] == [] and hung[3] == 0
    assert dict(answered[0]) == {"429": 3} and len(answered[2]) == 3 and answered[3] == 0


def test_the_burst_repeat_option(tmp_path):
    run = _run("correctness/exactness/bursts")
    assert run.timing(Options())["burst_repeat"] == 20
    assert run.timing(Options(burst_repeat=50))["burst_repeat"] == 50
    with pytest.raises(catalogue.CatalogueError, match="--burst-repeat must be a whole number from 1 to 500"):
        Options(burst_repeat=0)
    bursts = [{"size": 1000, "statuses": {"200": 100, "429": 900}, "send_spread_ms": 5}] * 3
    _write(tmp_path / "limited" / "bursts.json", bursts)
    context = _context(tmp_path, run) | {"options": Options(burst_repeat=3)}
    assert _after(context, "exactly-limit-allowed-per-burst").status == "PASS"


def test_the_app_role_returns_its_log_from_an_offset(tmp_path):
    from control.service import AppRole, RequestError
    role = AppRole("127.0.0.1", 8000, "127.0.0.1", tmp_path)
    assert role.log({}) == {"size": 0, "text": ""}
    (tmp_path / "app.stderr").write_text("first line\nsecond line\n")
    assert role.log({"offset": 0}) == {"size": 23, "text": "first line\nsecond line\n"}
    assert role.log({"offset": 11}) == {"size": 23, "text": "second line\n"}
    with pytest.raises(RequestError, match="offset must be a whole number"):
        role.log({"offset": -1})


def test_burst_runs_log_the_library_warnings():
    run = _run("correctness/exactness/bursts")
    from orchestrator.local import LocalTarget
    assert runner.run_spec(run, LocalTarget())["log_warnings"] is True
    assert runner.run_spec(_run("cost/check/allowed"), LocalTarget())["log_warnings"] is False


def test_a_stalled_answer_keeps_its_status_and_is_counted_apart():
    import asyncio
    from orchestrator import burst

    async def scenario():
        async def status_then_stall(reader, writer):
            await reader.read(100)
            writer.write(b"HTTP/1.1 200 OK\r\ncontent-length: 2\r\n")
            await writer.drain()
            await asyncio.sleep(5)
            writer.close()

        server = await asyncio.start_server(status_then_stall, "127.0.0.1", 0)
        try:
            return await burst._fire(f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}", b"GET / HTTP/1.1\r\n\r\n", 4, 0.3)
        finally:
            server.close()

    statuses, _, durations, stalled = asyncio.run(scenario())
    assert dict(statuses) == {"200": 4} and stalled == 4 and durations == []


def test_stalled_answers_do_not_fail_exactness_but_are_reported(tmp_path):
    run = _run("correctness/exactness/bursts")
    bursts = [{"size": 1000, "statuses": {"200": 100, "429": 900}, "stalled": 0, "send_spread_ms": 5}] * 2
    bursts.append({"size": 1000, "statuses": {"200": 100, "429": 900}, "stalled": 7, "send_spread_ms": 5})
    _write(tmp_path / "limited" / "bursts.json", bursts)
    result = _after(_context(tmp_path, run) | {"options": Options(burst_repeat=3)}, "exactly-limit-allowed-per-burst")
    assert result.status == "PASS" and result.seen.endswith("; 7 answers in 1 bursts stalled on the way back (their status was received)")
    bursts[2] = {"size": 1000, "statuses": {"200": 99, "429": 894, "TimeoutError:no-answer": 7}, "stalled": 0, "send_spread_ms": 5}
    _write(tmp_path / "limited" / "bursts.json", bursts)
    assert _after(_context(tmp_path, run) | {"options": Options(burst_repeat=3)}, "exactly-limit-allowed-per-burst").status == "FAIL"


def test_a_failover_is_measured_in_slices_until_it_is_done(tmp_path, monkeypatch):
    events = []
    results = iter([{"200": 1000}, {"200": 400, "503": 600}, {"200": 1000}])

    class Target:
        checks = iter([False, False, True])

        def app_pid(self):
            return 7

        def break_redis(self, kind, storage="redis"):
            events.append(("break", kind, storage))

        def restore_redis(self, kind, storage="redis"):
            events.append(("restore", kind, storage))

        def failover_done(self):
            return next(self.checks)

    def load(target, run, base_url, lua, seconds, result, **options):
        if result is None:
            return None
        statuses = {"200": 0, "401": 0, "429": 0, "503": 0, "other": 0} | (next(results) if result.name.startswith("during-") else {"200": 1000})
        data = {"duration_us": seconds * 1_000_000, "requests": sum(statuses.values()), "requests_per_second": 1.0,
                "errors": {"connect": 0, "read": 0, "write": 0, "status": 0, "timeout": 0}, "statuses": statuses,
                "latency": {"p50_us": 1, "p99_us": 2 if result.name != "during-002.json" else 9}}
        result.write_text(json.dumps(data))
        events.append(result.name)
        return data

    monkeypatch.setattr(runner, "_load", load)
    monkeypatch.setattr(runner, "count_keys", lambda target, prefix, storage="redis": 5)
    run = _run("stability/outage/fail-closed", "memorystore", socket_timeout=0.5, outage="failover")
    context = {"run": run, "timing": run.timing(Options(runs=1, duration=10)), "directory": tmp_path, "tokens": None, "base_url": "http://fake", "target": Target(), "prefix": "bench-x"}
    runner._outage(context)
    assert events == ["before.json", ("break", "failover", "memorystore"), "during-001.json", "during-002.json", "during-003.json", ("restore", "failover", "memorystore"), "recovery.json", "after.json"]
    during = json.loads((tmp_path / "limited" / "during.json").read_text())
    assert during["slices"] == 3 and during["statuses"]["503"] == 600 and during["statuses"]["200"] == 2400 and during["latency"]["p99_us"] == 9
    assert [entry["statuses"]["503"] for entry in json.loads((tmp_path / "limited" / "during-timeline.json").read_text())] == [0, 600, 0]
    result = _after(_context(tmp_path, run), "unavailable-during-outage")
    assert result.status == "PASS" and "503 in 1 slices (600 requests, about 5 s)" in result.seen
    assert _after(_context(tmp_path, _run("stability/outage/fail-open", "memorystore", socket_timeout=0.5, outage="failover")), "allowed-during-outage").status == "FAIL"


def _failover_results(tmp_path, slices):
    timeline = []
    for index, (statuses, errors) in enumerate(slices, 1):
        timeline.append({"slice": index, "seconds": 5.0, "statuses": statuses, "errors": errors, "p99_us": 1})
    total = {key: sum(entry["statuses"].get(key, 0) for entry in timeline) for key in ("200", "401", "429", "503", "other")}
    errors = {key: sum(entry["errors"].get(key, 0) for entry in timeline) for key in ("connect", "read", "write", "status", "timeout")}
    _write(tmp_path / "limited" / "during.json", {"statuses": total, "errors": errors})
    _write(tmp_path / "limited" / "during-timeline.json", timeline)
    _write(tmp_path / "limited" / "before.json", _segment({"200": 1000}))


@pytest.mark.parametrize(
    ("scenario", "slices", "status"),
    [
        ("stability/outage/fail-closed", [({"200": 900}, {}), ({"200": 900}, {})], "PASS"),
        ("stability/outage/fail-closed", [({"200": 500, "503": 400}, {}), ({"200": 900}, {})], "PASS"),
        ("stability/outage/fail-closed", [({"200": 500, "other": 3}, {}), ({"200": 900}, {})], "FAIL"),
        ("stability/outage/fail-closed", [({"200": 500}, {"timeout": 4}), ({"200": 900}, {})], "FAIL"),
        ("stability/outage/fail-open", [({"200": 900}, {}), ({"200": 900}, {})], "PASS"),
        ("stability/outage/fail-open", [({"200": 500, "503": 1}, {}), ({"200": 900}, {})], "FAIL"),
    ],
)
def test_failover_checks_judge_the_answers_not_the_blip(tmp_path, scenario, slices, status):
    _failover_results(tmp_path, slices)
    run = _run(scenario, "memorystore", socket_timeout=0.5, outage="failover")
    check = "unavailable-during-outage" if "closed" in scenario else "allowed-during-outage"
    assert _after(_context(tmp_path, run), check).status == status


def test_the_keys_are_sampled_right_after_the_limited_runs(tmp_path, monkeypatch):
    events = []

    class Redis:
        def scan_iter(self, match, count):
            events.append(("scan", match))
            return iter([b"bench-x:{budget[bench]}:r[ip]:h:minute"])

        def ttl(self, key):
            return 42

    class Target:
        def redis_client(self, storage="redis"):
            return Redis()

    def load(target, run, base_url, lua, seconds, result, **options):
        if result is not None:
            events.append(result.parent.name + "/" + result.name)
            data = {"requests_per_second": 1.0, "latency": {"p99_us": 1}, "statuses": {}}
            result.write_text(json.dumps(data))
            return data
        return None

    monkeypatch.setattr(runner, "_load", load)
    run = _run("configuration/budget/5-endpoints", "redis", load=("concurrency", 1))
    context = {"run": run, "timing": run.timing(Options(runs=2, duration=1)), "directory": tmp_path, "tokens": None, "base_url": "http://fake", "target": Target(), "prefix": "bench-x"}
    runner._steady(context)
    assert events == ["limited/run1.json", "limited/run2.json", ("scan", "bench-x:*"), "baseline/run1.json", "baseline/run2.json"]
    assert json.loads((tmp_path / "keys.json").read_text()) == [["bench-x:{budget[bench]}:r[ip]:h:minute", 42]]
    context = _context(tmp_path, run) | {"redis": lambda: (_ for _ in ()).throw(AssertionError("Redis was read again"))}
    assert _after(context, "budget-shared-count").status == "PASS"


def test_runs_without_key_checks_take_no_sample(tmp_path, monkeypatch):
    def load(target, run, base_url, lua, seconds, result, **options):
        if result is None:
            return None
        data = {"requests_per_second": 1.0, "latency": {"p99_us": 1}, "statuses": {}}
        result.write_text(json.dumps(data))
        return data

    monkeypatch.setattr(runner, "_load", load)
    run = _run("cost/check/allowed", "redis", load=("concurrency", 1), workers=1)
    context = {"run": run, "timing": run.timing(Options(runs=1, duration=1)), "directory": tmp_path, "tokens": None, "base_url": "http://fake", "target": None, "prefix": "bench-x"}
    runner._steady(context)
    assert not (tmp_path / "keys.json").exists()


def test_a_failover_without_a_socket_timeout_may_make_requests_wait(tmp_path):
    _failover_results(tmp_path, [({"200": 34000}, {}), ({"200": 129, "503": 1170}, {}), ({"200": 32476, "503": 8}, {"timeout": 8})])
    run = _run("stability/outage/fail-closed", "memorystore", socket_timeout=None, outage="failover")
    result = _after(_context(tmp_path, run), "unavailable-during-outage")
    assert result.status == "PASS" and "8 requests waited over the load tool's 2 s timeout, as there was no socket timeout" in result.seen
    with_timeout = _run("stability/outage/fail-closed", "memorystore", socket_timeout=0.5, outage="failover")
    assert _after(_context(tmp_path, with_timeout), "unavailable-during-outage").status == "FAIL"
    _failover_results(tmp_path, [({"200": 34000}, {}), ({"200": 129, "503": 1170}, {"read": 3})])
    assert _after(_context(tmp_path, run), "unavailable-during-outage").status == "FAIL"
