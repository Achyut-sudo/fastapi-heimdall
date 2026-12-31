import json
import statistics
from pathlib import Path

from orchestrator.collect import summarise

LATENCY_KEYS = {"p50": "p50_us", "p90": "p90_us", "p99": "p99_us", "p99.9": "p99.9_us", "max": "max_us"}
SKIP_FOLDERS = {"checks", "sessions", "calibration"}
UNRELIABLE_SPREAD = 0.10


def _read(path : Path) :
    return json.loads(path.read_text())


def _median(values : list[float]) -> float | None :
    return statistics.median(values) if values else None


def target_summary(directory : Path) -> dict | None :
    runs = sorted(directory.glob("run[0-9]*.json"))
    if not runs :
        return None
    results = [_read(path) for path in runs]
    rps = [result["requests_per_second"] for result in results]
    summary = {"runs": len(results), "rps": _median(rps)}
    summary["spread"] = (max(rps) - min(rps)) / summary["rps"] if summary["rps"] else None
    for name, key in LATENCY_KEYS.items() :
        summary[name] = _median([result["latency"][key] / 1000 for result in results])
    summary["statuses"] = {key: sum(result["statuses"][key] for result in results) for key in results[0]["statuses"]}
    summary["socket_errors"] = sum(result["errors"][key] for result in results for key in ("connect", "read", "write", "timeout"))
    cpu = {"app": [], "redis": []}
    for path in sorted(directory.glob("stats[0-9]*.json")) :
        found = summarise(_read(path)["samples"])
        for name in cpu :
            if found.get(name, {}).get("cpu_percent") is not None :
                cpu[name].append(found[name]["cpu_percent"])
    summary["app_cpu"] = _median(cpu["app"])
    summary["redis_cpu"] = _median(cpu["redis"])
    return summary


def _difference(limited : dict | None, baseline : dict | None) -> dict | None :
    if not limited or not baseline :
        return None
    found = {name: limited[name] - baseline[name] for name in ("p50", "p90", "p99", "p99.9")}
    found["rps_change"] = (limited["rps"] - baseline["rps"]) / baseline["rps"] if baseline["rps"] else None
    return found


def _segment(directory : Path, name : str) -> dict | None :
    path = directory / "limited" / f"{name}.json"
    if not path.exists() :
        return None
    result = _read(path)
    return {
        "rps": result["requests_per_second"],
        "p50": result["latency"]["p50_us"] / 1000,
        "p99": result["latency"]["p99_us"] / 1000,
        "statuses": result["statuses"],
        "socket_errors": sum(result["errors"][key] for key in ("connect", "read", "write", "timeout")),
    }


def burst_summary(directory : Path, limit : int) -> dict :
    bursts = _read(directory / "limited" / "bursts.json")
    allowed = [burst["statuses"].get("200", 0) for burst in bursts]
    return {
        "bursts": len(bursts),
        "size": bursts[0]["size"] if bursts else None,
        "max_allowed": max(allowed) if allowed else None,
        "min_allowed": min(allowed) if allowed else None,
        "stalled": sum(burst.get("stalled", 0) for burst in bursts),
        "unanswered": sum(value for burst in bursts for key, value in burst["statuses"].items() if not key.isdigit()),
        "p50": _median([burst["latency"]["p50_ms"] for burst in bursts if burst.get("latency")]),
        "p99": max((burst["latency"]["p99_ms"] for burst in bursts if burst.get("latency")), default=None),
        "limit": limit,
        "exact": sum(1 for count in allowed if count == limit),
    }


def soak_summary(directory : Path) -> dict :
    segments = sorted((directory / "limited").glob("run[0-9]*.json"), key=lambda path : int(path.stem[3:]))
    p99 = [_read(path)["latency"]["p99_us"] / 1000 for path in segments]
    rps = [_read(path)["requests_per_second"] for path in segments]
    ends = {"app": [], "redis": [], "keys": []}
    for path in sorted((directory / "limited").glob("stats[0-9]*.json"), key=lambda path : int(path.stem[5:])) :
        samples = _read(path)["samples"]
        last = [sample for sample in samples if "app" in sample]
        if last :
            ends["app"].append(last[-1]["app"]["rss_kb"])
        redis = [sample for sample in samples if "redis" in sample]
        if redis :
            ends["redis"].append(redis[-1]["redis"]["used_memory"])
            ends["keys"].append(redis[-1]["redis"].get("keys"))
    soak = _read(directory / "soak.json") if (directory / "soak.json").exists() else {}
    growth = lambda values : values[-1] / values[1] if len(values) > 2 and values[1] else None
    return {
        "segments": len(segments),
        "p99_by_segment": p99,
        "rps_by_segment": rps,
        "app_memory_growth": growth(ends["app"]),
        "redis_memory_growth": growth(ends["redis"]),
        "keys_by_segment": ends["keys"],
        "keys_after_expiry": soak.get("keys_after_expiry"),
    }


def outage_summary(directory : Path) -> dict :
    found = {name: _segment(directory, name) for name in ("before", "during", "recovery", "after")}
    timeline_path = directory / "limited" / "during-timeline.json"
    if timeline_path.exists() :
        timeline = _read(timeline_path)
        refused = [entry for entry in timeline if entry["statuses"].get("503")]
        found["failover"] = {
            "slices": len(timeline),
            "seconds": sum(entry["seconds"] for entry in timeline),
            "refused_requests": sum(entry["statuses"]["503"] for entry in refused),
            "refused_seconds": sum(entry["seconds"] for entry in refused),
            "timeline": [{"slice": entry["slice"], "statuses": entry["statuses"], "p99": entry["p99_us"] / 1000} for entry in timeline],
        }
    outage = directory / "outage.json"
    found["recovery_record"] = _read(outage) if outage.exists() else None
    return found


def _checks(path : Path) -> list[dict] :
    return _read(path) if path.exists() else []


NOT_CHECKED = "NOT CHECKED"
EXPIRED_REASON = "the counters had expired before this check looked at them (the check now samples them right after /limited); rerun this run to verify"


def rejudge(directory : Path, meta : dict, recorded : list[dict]) -> list[dict] :
    from orchestrator import checks
    from orchestrator.matrix import Options, Run
    if not (directory / "spec.json").exists() :
        return recorded
    spec = _read(directory / "spec.json")
    timing = meta.get("timing", {})
    run = Run(spec["scenario"], meta["name"], meta["storage"], meta["workers"], tuple(meta["load"]), meta["phase"], meta.get("socket_timeout"), meta.get("outage"))
    options = Options(runs=timing.get("runs"), duration=timing.get("run_seconds"), burst_repeat=timing.get("burst_repeat"))
    context = {"run": run, "options": options, "directory": directory, "prefix": spec.get("prefix", ""), "redis": None}
    found = []
    for check in recorded :
        name = check["check"]
        if name in checks.KEY_CHECKS and meta["storage"] != "memory" and not (directory / "keys.json").exists() :
            now = {**check, "status": NOT_CHECKED, "seen": EXPIRED_REASON}
        elif name in checks.AFTER :
            result = checks._evaluate(name, "after", checks.AFTER[name], context)
            now = {"check": name, "when": "after", "status": result.status, "expected": result.expected, "seen": result.seen}
        else :
            now = dict(check)
        if now["status"] != check["status"] :
            now["recorded_status"] = check["status"]
        found.append(now)
    return found


def _maximum(session_directory : Path, directory : Path, meta : dict) -> float | None :
    for path in (directory / "calibration.json", session_directory / "calibration" / meta["name"] / meta["storage"] / f"w{meta['workers']}.json") :
        if path.exists() :
            return _read(path)["requests_per_second"]
    return None


def run_summaries(session) -> list[dict] :
    summaries = []
    for meta_path in sorted(session.directory.rglob("meta.json")) :
        relative = meta_path.parent.relative_to(session.directory)
        if relative.parts and relative.parts[0] in SKIP_FOLDERS :
            continue
        meta = _read(meta_path)
        if meta.get("status") != "complete" :
            continue
        directory = meta_path.parent
        after = rejudge(directory, meta, _checks(directory / "checks.json"))
        before = _checks(session.directory / "checks" / meta["name"] / meta["storage"] / "checks.json")
        statuses = {check["status"] for check in before + after}
        summary = {
            "session": session.run_id,
            "path": meta["path"],
            "name": meta["name"],
            "group": meta["name"].split("/")[0],
            "kind": meta["kind"],
            "storage": meta["storage"],
            "workers": meta["workers"],
            "load": meta["load"],
            "phase": meta["phase"],
            "socket_timeout": meta.get("socket_timeout"),
            "outage": meta.get("outage"),
            "timing": meta.get("timing", {}),
            "checks": before + after,
            "status": "FAIL" if "FAIL" in statuses else NOT_CHECKED if NOT_CHECKED in statuses else "PASS",
        }
        match meta["kind"] :
            case "steady" | "rate" :
                summary["limited"] = target_summary(directory / "limited")
                summary["baseline"] = target_summary(directory / "baseline")
                summary["difference"] = _difference(summary["limited"], summary["baseline"])
                if meta["kind"] == "rate" :
                    summary["maximum_rps"] = _maximum(session.directory, directory, meta)
            case "burst" :
                summary["bursts"] = burst_summary(directory, _read(directory / "spec.json")["scenario"]["burst"]["limit"])
            case "soak" :
                summary["soak"] = soak_summary(directory)
            case "outage" :
                summary["outage_result"] = outage_summary(directory)
        summaries.append(summary)
    return summaries


def unreliable(target : dict | None) -> bool :
    return bool(target and target.get("spread") is not None and target["spread"] > UNRELIABLE_SPREAD)
