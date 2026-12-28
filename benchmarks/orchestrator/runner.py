import hashlib
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from loadgen import settings
from orchestrator import checks, environment
from orchestrator.collect import Sampler
from orchestrator.matrix import TARGETS, Options, Run

LATER_STEP = {
    "burst": "bursts are run by the exactness runner, not built yet",
    "duration_minutes": "the soak is run by the stability runner, not built yet",
    "socket_timeouts": "outages are run by the stability runner, not built yet",
}


@dataclass(slots=True)
class Outcome:
    completed : list[str] = field(default_factory=list)
    resumed : list[str] = field(default_factory=list)
    skipped : list[tuple[str, str]] = field(default_factory=list)
    failed : list[tuple[str, str]] = field(default_factory=list)
    checks_failed : list[tuple[str, str]] = field(default_factory=list)
    layers_failed : list[tuple[str, str]] = field(default_factory=list)


def _log(message : str) -> None :
    print(f"{datetime.now().strftime('%H:%M:%S')}  {message}", flush=True)


def _not_runnable(run : Run, target) -> str | None :
    for key, reason in LATER_STEP.items() :
        if key in run.scenario :
            return reason
    if run.load[0] == "rate" :
        return "rate runs need the maximum throughput from load/concurrency/levels; built with the stability runner"
    reason = target.unavailable(run.storage)
    if reason :
        return reason
    return target.tool_missing(run.scenario["tool"])


def _expected_files(run : Run, options : Options) -> list[str] :
    count = run.timing(options)["runs"]
    return [f"{name}/run{index}.json" for name in TARGETS for index in range(1, count + 1)]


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
        "redis_url": target.redis_url() if run.storage != "memory" else None,
        "prefix": prefix,
        "phase": run.phase,
        "socket_timeout": run.socket_timeout,
    }


def _load(target, run : Run, base_url : str, lua : Path, seconds : int, result : Path | None) -> dict | None :
    kind, value = run.load
    command = target.load_command(run.scenario["tool"], base_url, int(value) if kind == "concurrency" else 50, seconds)
    env = {**os.environ, "BENCH_LUA_SETTINGS": str(lua)}
    if result is not None :
        env["BENCH_RESULT"] = str(result)
    if result is None :
        completed = subprocess.run(command, env=env, capture_output=True, text=True)
    else :
        with Sampler(target, run.storage != "memory", result.with_name(result.name.replace("run", "stats", 1))) :
            completed = subprocess.run(command, env=env, capture_output=True, text=True)
    if completed.returncode != 0 :
        raise RuntimeError(f"{command[0]} failed: {completed.stderr.strip()[-500:]}")
    if result is None :
        return None
    return json.loads(result.read_text())


def execute_run(run : Run, options : Options, target, directory : Path, session : str | None = None) -> None :
    directory.mkdir(parents=True, exist_ok=True)
    timing = run.timing(options)
    spec = run_spec(run, target)
    spec_path = directory / "spec.json"
    spec_path.write_text(json.dumps(spec, indent=2))
    meta = {
        "name": run.name,
        "path": run.path,
        "target": target.name,
        "storage": run.storage,
        "workers": run.workers,
        "load": list(run.load),
        "phase": run.phase,
        "session": session,
        "timing": timing,
        "started": datetime.now(timezone.utc).isoformat(),
        "status": "running",
    }
    (directory / "meta.json").write_text(json.dumps(meta, indent=2))
    if run.storage != "memory" :
        target.flush_redis()
    tokens = settings.write_tokens(directory / "tokens.txt") if settings.needs_tokens(run.scenario) else None
    base_url = target.start_app(spec_path, run.workers)
    try :
        target.health(base_url, {"scenario": run.name, "phase": run.phase, "storage": run.storage})
        for name in TARGETS :
            lua = settings.write_settings(directory / f"{name}.lua", run.scenario, name, tokens)
            (directory / name).mkdir(exist_ok=True)
            if timing["warmup_seconds"] > 0 :
                _load(target, run, base_url, lua, timing["warmup_seconds"], None)
            for index in range(1, timing["runs"] + 1) :
                result = _load(target, run, base_url, lua, timing["run_seconds"], directory / name / f"run{index}.json")
                _log(f"    {name} run {index}: {result['requests_per_second']:.0f} requests/s, p99 {result['latency']['p99_us'] / 1000:.2f} ms, statuses {result['statuses']}")
    finally :
        target.stop_app()
    context = {"run": run, "options": options, "directory": directory, "prefix": spec["prefix"], "redis": target.redis_client}
    results = checks.run_after(context)
    for result in results :
        _log(f"    check {result.check}: {result.status}" + (f" (expected {result.expected}; seen {result.seen})" if result.status == "FAIL" else ""))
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
    found = environment.record(library_version, target, {run.scenario["tool"] for run in runnable}, uses_redis)
    (session_directory / "environment.json").write_text(json.dumps(found, indent=2))
    _log(f"  fastapi-heimdall {found['packages']['fastapi-heimdall']} from {found['library_location']}; Python {found['python']}; Redis {(found['redis'] or {}).get('version', 'not used')}")
    if found["problems"] :
        outcome.layers_failed += [("layer 1", problem) for problem in found["problems"]]
        return False
    _log(f"layer 2: the library's test suite from tag v{library_version}")
    suite = environment.run_suite(library_version, target, uses_redis, session_directory)
    (session_directory / "suite.json").write_text(json.dumps(suite, indent=2))
    _log(f"  commit {suite['commit'][:12]}: {suite['counts']} in {suite['seconds']} s; imported from {suite['imported_from']}")
    if suite["returncode"] != 0 or suite["imported_from"] is None :
        outcome.layers_failed.append(("layer 2", f"the test suite failed (exit {suite['returncode']}, {suite['counts']}); see suite.txt"))
        return False
    return True


def execute(runs : list[Run], options : Options, target, results : Path, verify_only : bool = False) -> Outcome :
    outcome = Outcome()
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
            started = time.monotonic()
            try :
                execute_run(run, options, target, directory, session)
            except Exception as error :
                outcome.failed.append((run.path, f"{type(error).__name__}: {error}"))
                _log(f"    FAILED: {type(error).__name__}: {error}")
                continue
            outcome.completed.append(run.path)
            if json.loads((directory / "meta.json").read_text())["checks"] == "FAIL" :
                outcome.checks_failed.append((run.path, "a check after the load failed; see checks.json"))
            _log(f"    done in {time.monotonic() - started:.0f} s")
    finally :
        target.close()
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
