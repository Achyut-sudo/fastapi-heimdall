import hashlib
import json
import os
import resource
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from app.main import REDIS_POOL, LibraryMismatchError
from loadgen import settings
from orchestrator import burst, checks, environment
from orchestrator.collect import Sampler, counter_change, tcp_counters
from orchestrator.matrix import EXPIRY_WAIT_SECONDS, FAILOVER_SLICE_SECONDS, RECOVERY_SECONDS, SOAK_SEGMENT_SECONDS, Options, Run
from orchestrator.probe import Callers, scenario_parts

RATE_CONNECTIONS = 200
BURST_PAUSE_SECONDS = 0.5
OUTAGE_SEGMENTS = ("before", "during", "recovery", "after")


@dataclass(slots=True)
class Outcome:
    completed : list[str] = field(default_factory=list)
    resumed : list[str] = field(default_factory=list)
    skipped : list[tuple[str, str]] = field(default_factory=list)
    failed : list[tuple[str, str]] = field(default_factory=list)
    checks_failed : list[tuple[str, str]] = field(default_factory=list)
    layers_failed : list[tuple[str, str]] = field(default_factory=list)


LOG = {"file": None}


def _log(message : str) -> None :
    line = f"{datetime.now().strftime('%H:%M:%S')}  {message}"
    print(line, flush=True)
    if LOG["file"] is not None :
        with LOG["file"].open("a") as log :
            log.write(line + "\n")


def write_status(results : Path, state : str, outcome : "Outcome", total : int, current : str | None = None) -> None :
    status = {
        "state": state,
        "total": total,
        "completed": len(outcome.completed),
        "resumed": len(outcome.resumed),
        "failed": len(outcome.failed),
        "skipped": len(outcome.skipped),
        "checks_failed": len(outcome.checks_failed),
        "layers_failed": len(outcome.layers_failed),
        "current": current,
        "updated": datetime.now(timezone.utc).isoformat(),
    }
    (results / "status.json").write_text(json.dumps(status, indent=2))


def _not_runnable(run : Run, target) -> str | None :
    reason = target.unavailable(run.storage)
    if reason :
        return reason
    for tool in sorted(run.tools) :
        reason = target.tool_missing(tool)
        if reason :
            return reason
    return None


def _expected_files(run : Run, options : Options) -> list[str] :
    uses_redis = run.storage != "memory"
    match run.kind :
        case "burst" :
            return ["limited/bursts.json"]
        case "soak" :
            return [f"limited/run{index}.json" for index in range(1, run.soak_segments + 1)] + (["soak.json"] if uses_redis else [])
        case "outage" :
            return [f"{name}/{segment}.json" for name in run.targets for segment in OUTAGE_SEGMENTS] + ["outage.json"]
    count = run.timing(options)["runs"]
    return [f"{name}/run{index}.json" for name in run.targets for index in range(1, count + 1)]


def is_complete(directory : Path, run : Run, options : Options) -> bool :
    meta = directory / "meta.json"
    if not meta.exists() :
        return False
    if json.loads(meta.read_text()).get("status") != "complete" :
        return False
    return all((directory / name).exists() for name in _expected_files(run, options) + ["checks.json"])


def run_spec(run : Run, target) -> dict :
    prefix = "bench-" + hashlib.sha256(run.path.encode()).hexdigest()[:10]
    return {
        "scenario": run.scenario,
        "storage": run.storage,
        "redis_url": target.redis_url(run.storage) if run.storage != "memory" else None,
        "prefix": prefix,
        "phase": run.phase,
        "socket_timeout": run.socket_timeout,
        "redis_pool": REDIS_POOL if run.storage != "memory" else None,
        "log_warnings": run.kind == "burst",
    }


def _load(target, run : Run, base_url : str, lua : Path, seconds : int, result : Path | None, tool : str | None = None, connections : int | None = None, rate : float | None = None) -> dict | None :
    kind, value = run.load
    if connections is None :
        connections = int(value) if kind == "concurrency" else RATE_CONNECTIONS
    command = target.load_command(tool or run.scenario["tool"], base_url, connections, seconds, rate)
    env = {**os.environ, "BENCH_LUA_SETTINGS": str(lua)}
    if result is not None :
        env["BENCH_RESULT"] = str(result)
    if result is None :
        completed = subprocess.run(command, env=env, capture_output=True, text=True)
    else :
        with Sampler(target, run.storage != "memory", storage=run.storage, path=result.with_name(result.name.replace("run", "stats", 1) if result.name.startswith("run") else f"stats-{result.name}")) :
            completed = subprocess.run(command, env=env, capture_output=True, text=True)
    if completed.returncode != 0 :
        raise RuntimeError(f"{command[0]} failed: {completed.stderr.strip()[-500:]}")
    if result is None :
        return None
    return json.loads(result.read_text())


def _describe(name : str, label : str, result : dict) -> None :
    _log(f"    {name} {label}: {result['requests_per_second']:.0f} requests/s, p99 {result['latency']['p99_us'] / 1000:.2f} ms, statuses {result['statuses']}")


def count_keys(target, prefix : str, storage : str = "redis") -> int :
    return sum(1 for _ in target.redis_client(storage).scan_iter(match=f"{prefix}:*", count=1000))


def maximum_throughput(context : dict) -> float :
    run = context["run"]
    path = context["calibration"] / run.name / run.storage / f"w{run.workers}.json"
    if path.exists() :
        found = json.loads(path.read_text())
        if found.get("session") == context["session"] :
            return found["requests_per_second"]
    path.parent.mkdir(parents=True, exist_ok=True)
    lua = settings.write_settings(context["directory"] / "calibration.lua", run.scenario, "limited", context["tokens"])
    _load(context["target"], run, context["base_url"], lua, 10, None, tool="wrk", connections=RATE_CONNECTIONS)
    measured = _load(context["target"], run, context["base_url"], lua, 20, context["directory"] / "calibration.json", tool="wrk", connections=RATE_CONNECTIONS)
    path.write_text(json.dumps({"session": context["session"], "requests_per_second": measured["requests_per_second"], "connections": RATE_CONNECTIONS}, indent=2))
    _log(f"    maximum throughput: {measured['requests_per_second']:.0f} requests/s")
    return measured["requests_per_second"]


def _steady(context : dict) -> None :
    run, timing, directory = context["run"], context["timing"], context["directory"]
    rate = run.load[1] * maximum_throughput(context) if run.kind == "rate" else None
    for name in run.targets :
        lua = settings.write_settings(directory / f"{name}.lua", run.scenario, name, context["tokens"])
        (directory / name).mkdir(exist_ok=True)
        if timing["warmup_seconds"] > 0 :
            _load(context["target"], run, context["base_url"], lua, timing["warmup_seconds"], None, rate=rate)
        for index in range(1, timing["runs"] + 1) :
            _describe(name, f"run {index}", _load(context["target"], run, context["base_url"], lua, timing["run_seconds"], directory / name / f"run{index}.json", rate=rate))
        if name == "limited" and run.storage != "memory" and checks.KEY_CHECKS & set(run.scenario["checks"]) :
            keys = checks.sample_keys(context["target"].redis_client(run.storage), context["prefix"])
            (directory / "keys.json").write_text(json.dumps(keys))
            _log(f"    {len(keys)} Redis keys sampled for the key checks, right after the last /limited run")


def _soak(context : dict) -> None :
    run, timing, directory, target = context["run"], context["timing"], context["directory"], context["target"]
    rate = run.load[1] * maximum_throughput(context)
    lua = settings.write_settings(directory / "limited.lua", run.scenario, "limited", context["tokens"])
    (directory / "limited").mkdir(exist_ok=True)
    if timing["warmup_seconds"] > 0 :
        _load(target, run, context["base_url"], lua, timing["warmup_seconds"], None, rate=rate)
    for index in range(1, run.soak_segments + 1) :
        _describe("limited", f"segment {index}/{run.soak_segments}", _load(target, run, context["base_url"], lua, SOAK_SEGMENT_SECONDS, directory / "limited" / f"run{index}.json", rate=rate))
    if run.storage != "memory" :
        at_end = count_keys(target, context["prefix"], run.storage)
        _log(f"    {at_end} keys at the end; waiting {EXPIRY_WAIT_SECONDS} s for them to expire")
        time.sleep(EXPIRY_WAIT_SECONDS)
        after = count_keys(target, context["prefix"], run.storage)
        (directory / "soak.json").write_text(json.dumps({"keys_at_end": at_end, "keys_after_expiry": after, "waited_seconds": EXPIRY_WAIT_SECONDS}, indent=2))


MAX_FAILOVER_SLICES = 180


def combine(results : list[dict]) -> dict :
    seconds = sum(result["duration_us"] for result in results) / 1_000_000
    requests = sum(result["requests"] for result in results)
    return {
        "duration_us": sum(result["duration_us"] for result in results),
        "requests": requests,
        "requests_per_second": requests / seconds if seconds else 0.0,
        "errors": {key: sum(result["errors"][key] for result in results) for key in results[0]["errors"]},
        "statuses": {key: sum(result["statuses"][key] for result in results) for key in results[0]["statuses"]},
        "latency": {key: max(result["latency"][key] for result in results) for key in results[0]["latency"]},
        "slices": len(results),
    }


def _during_failover(context : dict, name : str, lua : Path) -> dict :
    run, directory, target = context["run"], context["directory"], context["target"]
    slices = []
    for index in range(1, MAX_FAILOVER_SLICES + 1) :
        slices.append(_load(target, run, context["base_url"], lua, FAILOVER_SLICE_SECONDS, directory / name / f"during-{index:03d}.json"))
        if target.failover_done() :
            break
    timeline = [
        {"slice": index, "seconds": round(result["duration_us"] / 1_000_000, 1), "statuses": result["statuses"], "errors": result["errors"], "p99_us": result["latency"]["p99_us"]}
        for index, result in enumerate(slices, 1)
    ]
    (directory / name / "during-timeline.json").write_text(json.dumps(timeline, indent=2))
    combined = combine(slices)
    (directory / name / "during.json").write_text(json.dumps(combined, indent=2))
    return combined


def _outage(context : dict) -> None :
    run, timing, directory, target = context["run"], context["timing"], context["directory"], context["target"]
    pid_before = target.app_pid()
    keys_after_recovery = None
    for name in run.targets :
        lua = settings.write_settings(directory / f"{name}.lua", run.scenario, name, context["tokens"])
        (directory / name).mkdir(exist_ok=True)
        if timing["warmup_seconds"] > 0 :
            _load(target, run, context["base_url"], lua, timing["warmup_seconds"], None)
        _describe(name, "before", _load(target, run, context["base_url"], lua, timing["run_seconds"], directory / name / "before.json"))
        target.break_redis(run.outage, run.storage)
        try :
            if run.outage == "failover" :
                during = _during_failover(context, name, lua)
            else :
                during = _load(target, run, context["base_url"], lua, timing["run_seconds"], directory / name / "during.json")
            _describe(name, f"during ({run.outage})", during)
        finally :
            target.restore_redis(run.outage, run.storage)
        _describe(name, "recovery", _load(target, run, context["base_url"], lua, RECOVERY_SECONDS, directory / name / "recovery.json"))
        _describe(name, "after", _load(target, run, context["base_url"], lua, timing["run_seconds"], directory / name / "after.json"))
        if name == "limited" :
            keys_after_recovery = count_keys(target, context["prefix"], run.storage)
    found = {"app_pid_before": pid_before, "app_pid_after": target.app_pid(), "keys_after_recovery": keys_after_recovery}
    (directory / "outage.json").write_text(json.dumps(found, indent=2))


def _app_network(target) -> dict | None :
    try :
        return target.app_network()
    except Exception as error :
        return {"error": f"{type(error).__name__}: {error}"}


def _bursts(context : dict) -> None :
    run, directory, target = context["run"], context["directory"], context["target"]
    shape = run.scenario["burst"]
    repeat = context["timing"]["burst_repeat"]
    callers = Callers(run.scenario)
    (directory / "limited").mkdir(exist_ok=True)
    bursts = []
    log_offset = 0
    for index in range(1, repeat + 1) :
        app_before, load_before = _app_network(target), tcp_counters()
        found = burst.fire(context["base_url"], run.scenario, callers.fresh(scenario_parts(run.scenario)), shape["size"])
        app_after, load_after = _app_network(target), tcp_counters()
        found["app_tcp"] = counter_change((app_before or {}).get("tcp"), (app_after or {}).get("tcp"))
        found["load_tcp"] = counter_change(load_before, load_after)
        found["app_sockets"] = (app_after or {}).get("ss") or (app_after or {}).get("error")
        try :
            log = target.app_log(log_offset)
        except Exception as error :
            log = {"size": log_offset, "text": f"(the app's log could not be read: {type(error).__name__}: {error})"}
        if log is not None :
            found["app_log"] = log["text"][-8000:]
            log_offset = log["size"]
        bursts.append(found)
        note = "" if found["statuses"] == {"200": shape["limit"], "429": shape["size"] - shape["limit"]} else f"  NOT EXACT; app TCP {found['app_tcp']}; load TCP {found['load_tcp']}; app log: {found.get('app_log', '')[-300:]!r}"
        stalled = f"; {found['stalled']} answers stalled on the way back (status received, the rest delayed over 30 s)" if found.get("stalled") else ""
        _log(f"    burst {index}/{repeat}: {found['statuses']} (sent within {found['send_spread_ms']} ms){stalled}{note}")
        time.sleep(BURST_PAUSE_SECONDS)
    (directory / "limited" / "bursts.json").write_text(json.dumps(bursts, indent=2))


BODIES = {"steady": _steady, "rate": _steady, "soak": _soak, "outage": _outage, "burst": _bursts}


def execute_run(run : Run, options : Options, target, directory : Path, session : str | None = None, calibration : Path | None = None) -> None :
    directory.mkdir(parents=True, exist_ok=True)
    timing = run.timing(options)
    spec = run_spec(run, target)
    spec_path = directory / "spec.json"
    spec_path.write_text(json.dumps(spec, indent=2))
    meta = {
        "name": run.name,
        "path": run.path,
        "kind": run.kind,
        "target": target.name,
        "storage": run.storage,
        "workers": run.workers,
        "load": list(run.load),
        "phase": run.phase,
        "socket_timeout": run.socket_timeout,
        "outage": run.outage,
        "session": session,
        "timing": timing,
        "started": datetime.now(timezone.utc).isoformat(),
        "status": "running",
    }
    (directory / "meta.json").write_text(json.dumps(meta, indent=2))
    if run.storage != "memory" :
        target.flush_redis(run.storage)
    tokens = settings.write_tokens(directory / "tokens.txt") if settings.needs_tokens(run.scenario) else None
    base_url = target.start_app(spec_path, run.workers)
    context = {
        "run": run, "options": options, "directory": directory, "prefix": spec["prefix"], "redis": lambda : target.redis_client(run.storage),
        "target": target, "timing": timing, "tokens": tokens, "base_url": base_url, "session": session,
        "calibration": calibration or directory / "calibration",
    }
    try :
        target.health(base_url, {"scenario": run.name, "phase": run.phase, "storage": run.storage})
        BODIES[run.kind](context)
    finally :
        target.stop_app()
    results = checks.run_after(context)
    for result in results :
        _log(f"    check {result.check}: {result.status}" + (f" (expected {result.expected}; seen {result.seen})" if result.status in ("FAIL", "INFO") else ""))
    meta["checks"] = "FAIL" if checks.failed(results) else "PASS"
    meta["status"] = "complete"
    meta["finished"] = datetime.now(timezone.utc).isoformat()
    (directory / "meta.json").write_text(json.dumps(meta, indent=2))


def verify(runnable : list[Run], target, results : Path, outcome : Outcome) -> bool :
    pairs = list(dict.fromkeys((run.name, run.storage) for run in runnable))
    scenarios = {run.name: run.scenario for run in runnable}
    _log(f"layer 3: behaviour checks for {len(pairs)} scenario and storage pairs")
    for name, storage in pairs :
        found = checks.run_before(target, scenarios[name], storage, results / "checks" / name / storage)
        for result in found :
            _log(f"  {name} on {storage}: {result.check}: {result.status}" + (f" (expected {result.expected}; seen {result.seen})" if result.status != "PASS" else ""))
        for result in checks.failed(found) :
            outcome.checks_failed.append((f"{name}/{storage}", f"{result.check}: expected {result.expected}; seen {result.seen}"))
    return not outcome.checks_failed


def prepare(runnable : list[Run], target, session_directory : Path, outcome : Outcome) -> bool :
    library_version = runnable[0].scenario["library_version"]
    uses_redis = any(run.storage != "memory" for run in runnable)
    session_directory.mkdir(parents=True, exist_ok=True)
    _log("layer 1: the environment")
    found = environment.record(library_version, target, set().union(*(run.tools for run in runnable)), uses_redis, {run.storage for run in runnable if run.storage != "memory"})
    (session_directory / "environment.json").write_text(json.dumps(found, indent=2))
    _log(f"  fastapi-heimdall {found['packages']['fastapi-heimdall']} from {found['library_location']}; Python {found['python']}; Redis {', '.join(f'{name} {value["version"]}' for name, value in (found['redis'] or {}).items()) or 'not used'}")
    if found["problems"] :
        outcome.layers_failed += [("layer 1", problem) for problem in found["problems"]]
        return False
    _log(f"layer 2: the library's test suite from tag v{library_version}")
    try :
        suite = environment.run_suite(library_version, target, uses_redis, session_directory)
    except LibraryMismatchError as error :
        outcome.layers_failed.append(("layer 2", str(error)))
        return False
    (session_directory / "suite.json").write_text(json.dumps(suite, indent=2))
    _log(f"  commit {suite['commit'][:12]}: {suite['counts']} in {suite['seconds']} s; imported from {suite['imported_from']}")
    if suite["returncode"] != 0 or suite["imported_from"] is None :
        outcome.layers_failed.append(("layer 2", f"the test suite failed (exit {suite['returncode']}, {suite['counts']}); see suite.txt"))
        return False
    return True


def raise_open_file_limit(wanted : int = 65536) -> None :
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    limit = wanted if hard == resource.RLIM_INFINITY else min(wanted, hard)
    if soft != resource.RLIM_INFINITY and soft < limit :
        resource.setrlimit(resource.RLIMIT_NOFILE, (limit, hard))


def execute(runs : list[Run], options : Options, target, results : Path, verify_only : bool = False, sync=None) -> Outcome :
    raise_open_file_limit()
    results.mkdir(parents=True, exist_ok=True)
    LOG["file"] = results / "progress.log"
    outcome = Outcome()

    def publish(state : str, current : str | None = None) -> None :
        write_status(results, state, outcome, len(runs), current)
        if sync is not None :
            problem = sync(results)
            if problem :
                _log(f"  could not copy the results: {problem}")

    runnable = []
    for run in runs :
        reason = _not_runnable(run, target)
        if reason :
            outcome.skipped.append((run.path, reason))
        else :
            runnable.append(run)
    if any(run.storage != "memory" for run in runnable) :
        target.start_redis()
    session = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    publish("preparing")
    try :
        if not runnable :
            return outcome
        if not prepare(runnable, target, results / "sessions" / session, outcome) :
            _log("the session stopped before the load tests")
            return outcome
        if not verify(runnable, target, results, outcome) :
            _log("layer 3 failed: no load tests are run")
            return outcome
        if verify_only :
            return outcome
        for number, run in enumerate(runnable, 1) :
            directory = results / run.path
            if is_complete(directory, run, options) :
                outcome.resumed.append(run.path)
                _log(f"[{number}/{len(runnable)}] {run.path}: already complete, skipped")
                continue
            _log(f"[{number}/{len(runnable)}] {run.path}")
            write_status(results, "running", outcome, len(runs), run.path)
            started = time.monotonic()
            try :
                execute_run(run, options, target, directory, session, results / "calibration")
            except Exception as error :
                outcome.failed.append((run.path, f"{type(error).__name__}: {error}"))
                _log(f"    FAILED: {type(error).__name__}: {error}")
                publish("running")
                continue
            outcome.completed.append(run.path)
            if json.loads((directory / "meta.json").read_text())["checks"] == "FAIL" :
                outcome.checks_failed.append((run.path, "a check after the load failed; see checks.json"))
            _log(f"    done in {time.monotonic() - started:.0f} s")
            publish("running")
    finally :
        target.close()
        publish("failed" if exit_code(outcome) else "finished")
        LOG["file"] = None
    return outcome


def summary(outcome : Outcome) -> str :
    lines = [
        f"{len(outcome.completed)} completed, {len(outcome.resumed)} already complete, "
        f"{len(outcome.skipped)} skipped, {len(outcome.failed)} failed, {len(outcome.checks_failed)} with failed checks"
    ]
    lines += [f"  skipped {path}: {reason}" for path, reason in outcome.skipped]
    lines += [f"  FAILED {path}: {reason}" for path, reason in outcome.failed]
    lines += [f"  CHECK FAILED {path}: {reason}" for path, reason in outcome.checks_failed]
    lines += [f"  {layer.upper()} FAILED: {reason}" for layer, reason in outcome.layers_failed]
    return "\n".join(lines)


def exit_code(outcome : Outcome) -> int :
    return 1 if outcome.failed or outcome.checks_failed or outcome.layers_failed else 0


def print_summary(outcome : Outcome) -> None :
    print(summary(outcome), file=sys.stdout, flush=True)
