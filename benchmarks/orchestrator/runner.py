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
    return all((directory / name).exists() for name in _expected_files(run, options))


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
    completed = subprocess.run(command, env=env, capture_output=True, text=True)
    if completed.returncode != 0 :
        raise RuntimeError(f"{command[0]} failed: {completed.stderr.strip()[-500:]}")
    if result is None :
        return None
    return json.loads(result.read_text())


def execute_run(run : Run, options : Options, target, directory : Path) -> None :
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
    meta["status"] = "complete"
    meta["finished"] = datetime.now(timezone.utc).isoformat()
    (directory / "meta.json").write_text(json.dumps(meta, indent=2))


def execute(runs : list[Run], options : Options, target, results : Path) -> Outcome :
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
    try :
        for number, run in enumerate(runnable, 1) :
            directory = results / run.path
            if is_complete(directory, run, options) :
                outcome.resumed.append(run.path)
                _log(f"[{number}/{len(runnable)}] {run.path}: already complete, skipped")
                continue
            _log(f"[{number}/{len(runnable)}] {run.path}")
            started = time.monotonic()
            try :
                execute_run(run, options, target, directory)
            except Exception as error :
                outcome.failed.append((run.path, f"{type(error).__name__}: {error}"))
                _log(f"    FAILED: {type(error).__name__}: {error}")
                continue
            outcome.completed.append(run.path)
            _log(f"    done in {time.monotonic() - started:.0f} s")
    finally :
        target.close()
    return outcome


def summary(outcome : Outcome) -> str :
    lines = [
        f"{len(outcome.completed)} completed, {len(outcome.resumed)} already complete, "
        f"{len(outcome.skipped)} skipped, {len(outcome.failed)} failed"
    ]
    lines += [f"  skipped {path}: {reason}" for path, reason in outcome.skipped]
    lines += [f"  FAILED {path}: {reason}" for path, reason in outcome.failed]
    return "\n".join(lines)


def exit_code(outcome : Outcome) -> int :
    return 1 if outcome.failed else 0


def print_summary(outcome : Outcome) -> None :
    print(summary(outcome), file=sys.stdout, flush=True)
