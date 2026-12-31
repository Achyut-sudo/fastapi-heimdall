from dataclasses import dataclass, field

from report.compute import unreliable

STORAGE_ORDER = {"memory": 0, "redis": 1, "memorystore": 2, "memorystore-tls": 3}
STORAGE_NAMES = {"memory": "memory", "redis": "Redis VM", "memorystore": "Memorystore", "memorystore-tls": "Memorystore TLS"}
SPREAD_NOTE = "* the 3 runs differed by more than 10 % in requests per second: read that row with care."
PLACEMENT_NOTE = "Absolute times at concurrency 1 include the network time between the VMs, which depends on where Google placed them and differs between sessions: compare the Added columns across tables and sessions, not the absolute ones."


@dataclass
class Table :
    key : str
    title : str
    intro : str
    headers : list[str]
    rows : list[list[str]] = field(default_factory=list)
    notes : list[str] = field(default_factory=list)


def ms(value : float | None) -> str :
    if value is None :
        return "-"
    return f"{value:.2f}" if value < 10 else f"{value:.1f}"


def plus(value : float | None) -> str :
    if value is None :
        return "-"
    return ("+" if value >= 0 else "−") + ms(abs(value))


def rps(value : float | None) -> str :
    return "-" if value is None else f"{value:,.0f}"


def pct(value : float | None) -> str :
    if value is None :
        return "-"
    return ("+" if value >= 0 else "−") + f"{abs(value) * 100:.0f} %"


def storage(name : str) -> str :
    return STORAGE_NAMES.get(name, name)


def _order(summary : dict) -> tuple :
    return (summary["name"], STORAGE_ORDER.get(summary["storage"], 9), summary["workers"], summary["load"][1], summary["phase"], str(summary.get("socket_timeout")), summary.get("outage") or "")


def _status(summary : dict) -> str :
    return summary["status"]


def _mark(summary : dict) -> str :
    return "*" if unreliable(summary.get("limited")) or unreliable(summary.get("baseline")) else ""


def _passing(summaries : list[dict], **match) -> list[dict] :
    return sorted((summary for summary in summaries if all(summary.get(key) == value if not callable(value) else value(summary.get(key)) for key, value in match.items())), key=_order)


def headline(summaries : list[dict]) -> Table :
    table = Table(
        "headline", "The cost per request",
        "One request at a time (concurrency 1), so no request waits for another: the difference between the endpoint with the limiter and the same endpoint without it is the limiter's own cost. The reference policy: one IP limit, never reached.",
        ["Storage", "Workers", "p50 without (ms)", "p50 with (ms)", "Added p50 (ms)", "p99 without (ms)", "p99 with (ms)", "Added p99 (ms)", "Checks"],
    )
    for summary in _passing(summaries, name="cost/check/allowed", load=lambda load : load == ["concurrency", 1]) :
        limited, baseline, difference = summary["limited"], summary["baseline"], summary["difference"]
        table.rows.append([storage(summary["storage"]) + _mark(summary), str(summary["workers"]), ms(baseline["p50"]), ms(limited["p50"]), plus(difference["p50"]), ms(baseline["p99"]), ms(limited["p99"]), plus(difference["p99"]), _status(summary)])
    _spread_note(table)
    return table


def steady_table(summaries : list[dict], key : str, title : str, intro : str, group : str) -> Table :
    table = Table(key, title, intro, ["Scenario", "Storage", "Workers", "Concurrency", "Requests/s with", "Requests/s without", "Change", "p50 with (ms)", "Added p50 (ms)", "p99 with (ms)", "Added p99 (ms)", "Checks"])
    for summary in _passing(summaries, group=group, kind="steady") :
        limited, baseline, difference = summary["limited"], summary["baseline"], summary["difference"]
        if not limited or not baseline :
            continue
        name = summary["name"].split("/", 1)[1] + ("" if summary["phase"] == "steady" else f" ({summary['phase']})")
        table.rows.append([name + _mark(summary), storage(summary["storage"]), str(summary["workers"]), str(summary["load"][1]), rps(limited["rps"]), rps(baseline["rps"]), pct(difference["rps_change"]), ms(limited["p50"]), plus(difference["p50"]), ms(limited["p99"]), plus(difference["p99"]), _status(summary)])
    _spread_note(table)
    if any(row[3] == "1" for row in table.rows) :
        table.notes.append(PLACEMENT_NOTE)
    return table


def rate_table(summaries : list[dict]) -> Table :
    table = Table(
        "rate", "Latency at a fixed rate",
        "`wrk2` sends a fixed number of requests per second, a share of the maximum measured just before, the same rate to both endpoints: this is the latency at a normal load, without queueing at saturation.",
        ["Storage", "Workers", "Share of the maximum", "Maximum (req/s)", "Sent (req/s)", "p50 with (ms)", "p50 without (ms)", "p99 with (ms)", "p99 without (ms)", "Added p99 (ms)", "Checks"],
    )
    for summary in _passing(summaries, kind="rate") :
        limited, baseline, difference = summary["limited"], summary["baseline"], summary["difference"]
        if not limited or not baseline :
            continue
        table.rows.append([storage(summary["storage"]) + _mark(summary), str(summary["workers"]), f"{summary['load'][1] * 100:.0f} %", rps(summary.get("maximum_rps")), rps(limited["rps"]), ms(limited["p50"]), ms(baseline["p50"]), ms(limited["p99"]), ms(baseline["p99"]), plus(difference["p99"]), _status(summary)])
    _spread_note(table)
    return table


def burst_table(summaries : list[dict]) -> Table :
    table = Table(
        "bursts", "Exactness under 1000 simultaneous requests",
        "Each burst releases 1000 requests from one caller at the same instant, against a limit of 100; every burst comes from a new caller.",
        ["Storage", "Workers", "Bursts", "Exactly the limit", "Most allowed in one burst", "Stalled answers", "Unanswered", "p50 (ms)", "Slowest p99 (ms)", "Checks"],
    )
    for summary in _passing(summaries, kind="burst") :
        bursts = summary["bursts"]
        table.rows.append([storage(summary["storage"]), str(summary["workers"]), str(bursts["bursts"]), f"{bursts['exact']} of {bursts['bursts']}", str(bursts["max_allowed"]), str(bursts["stalled"]), str(bursts["unanswered"]), ms(bursts["p50"]), ms(bursts["p99"]), _status(summary)])
    table.notes.append("A stalled answer is one whose status arrived but whose rest was delayed over 30 s on the network; it is counted by its status, and reported apart.")
    return table


def soak_table(summaries : list[dict]) -> Table :
    table = Table(
        "soak", "Stability over 45 minutes",
        "A steady rate (50 % of the maximum) for 45 minutes, in nine 5-minute segments, with every request from a new caller.",
        ["Storage", "p99, first segment (ms)", "p99, last segment (ms)", "App memory growth", "Redis memory growth", "Keys left 65 s after", "Checks"],
    )
    for summary in _passing(summaries, kind="soak") :
        soak = summary["soak"]
        growth = lambda value : "-" if value is None else f"× {value:.2f}"
        p99 = soak["p99_by_segment"]
        table.rows.append([storage(summary["storage"]), ms(p99[0] if p99 else None), ms(p99[-1] if p99 else None), growth(soak["app_memory_growth"]), growth(soak["redis_memory_growth"]), "-" if soak["keys_after_expiry"] is None else str(soak["keys_after_expiry"]), _status(summary)])
    table.notes.append("Memory growth compares the end of the second segment with the end of the last one. In-memory storage removes an entry only when its key is used again, so with distinct callers its growth is expected and reported, not judged.")
    return table


def _during(summary : dict) -> str :
    result = summary["outage_result"]
    during = result.get("during")
    if not during :
        return "-"
    answered = {key: value for key, value in during["statuses"].items() if value}
    words = ", ".join(f"{value:,} × {key}" for key, value in answered.items()) or "no answers"
    if "failover" in result :
        failover = result["failover"]
        refused = f"{failover['refused_requests']:,} refused over about {failover['refused_seconds']:.0f} s" if failover["refused_requests"] else "none refused"
        return f"{words} in {failover['seconds']:.0f} s; {refused}"
    return f"{words}; {rps(during['rps'])} req/s, p99 {ms(during['p99'])} ms"


def outage_table(summaries : list[dict]) -> Table :
    table = Table(
        "outages", "Redis outages under load",
        "Redis is stopped (connections refused), frozen (nothing answers), or Memorystore fails over, while 50 requests stay in flight; then it comes back.",
        ["Policy", "Storage", "Socket timeout", "Outage", "Before (req/s)", "During", "After (req/s)", "Same process, keys again", "Checks"],
    )
    for summary in _passing(summaries, kind="outage") :
        result = summary["outage_result"]
        record = result.get("recovery_record") or {}
        recovered = "yes" if record.get("app_pid_before") == record.get("app_pid_after") and (record.get("keys_after_recovery") or 0) > 0 else "no"
        timeout = "none" if summary["socket_timeout"] is None else f"{summary['socket_timeout']} s"
        policy = "FAIL_OPEN" if summary["name"].endswith("fail-open") else "FAIL_CLOSED"
        table.rows.append([policy, storage(summary["storage"]), timeout, summary["outage"], rps((result.get("before") or {}).get("rps")), _during(summary), rps((result.get("after") or {}).get("rps")), recovered, _status(summary)])
    return table


def checks_table(summaries : list[dict]) -> Table :
    counts = {}
    for summary in summaries :
        for check in summary["checks"] :
            counts[check["status"]] = counts.get(check["status"], 0) + 1
    words = ", ".join(f"{counts[status]} {status}" for status in ("PASS", "FAIL", "NOT CHECKED", "SKIP", "INFO") if status in counts) or "none"
    table = Table(
        "checks", "Behaviour checks",
        f"Every run's checks, before and after the load: {words}. The checks after the load are judged again from the saved results with the current rules; a verdict that changed is listed below. A run with a failed check is marked FAIL in every table above, and its numbers should not be quoted.",
        ["Run", "Check", "Verdict", "Seen"],
    )
    for summary in sorted(summaries, key=_order) :
        for check in summary["checks"] :
            if check["status"] in ("FAIL", "NOT CHECKED") or "recorded_status" in check :
                verdict = check["status"] if "recorded_status" not in check else f"{check['recorded_status']} \u2192 {check['status']} (judged again)"
                table.rows.append([summary["path"], check["check"], verdict, check["seen"][:300]])
    if not table.rows :
        table.notes.append("No check failed, and none was judged differently from its recorded verdict.")
    return table


def sessions_table(used : list, excluded : list) -> Table :
    table = Table("sessions", "Sessions", "Every session found, and whether its results are used.", ["Session", "Used", "Code", "Reason"])
    for session in used :
        table.rows.append([session.run_id, "yes", f"{session.source.get('kind')} {session.source.get('commit', '')[:12]}", ""])
    for session in excluded :
        table.rows.append([session.run_id, "no", f"{session.source.get('kind', '?')} {session.source.get('commit', '')[:12]}", "; ".join(session.problems)])
    return table


def environment_table(used : list) -> Table | None :
    if not used :
        return None
    environment = used[0].environment
    table = Table("environment", "Environment", "The same in every session used (the report refuses sessions whose versions differ).", ["What", "Version"])
    table.rows.append(["Machines", f"3 × c3-standard-4 ({environment.get('cpus')} CPUs), us-central1-a"])
    table.rows.append(["Python", str(environment.get("python"))])
    for name, version in sorted(environment.get("packages", {}).items()) :
        table.rows.append([name, version])
    versions = {}
    for session in used :
        for name, value in (session.environment.get("redis") or {}).items() :
            versions[name] = value.get("version")
    for name, version in sorted(versions.items(), key=lambda item : STORAGE_ORDER.get(item[0], 9)) :
        table.rows.append([f"Redis server ({storage(name)})", str(version)])
    tools = {}
    for session in used :
        tools.update(session.environment.get("tools", {}))
    for name, version in sorted(tools.items()) :
        table.rows.append([name, str(version)])
    return table


def _spread_note(table : Table) -> None :
    if any("*" in row[0] for row in table.rows) :
        table.notes.append(SPREAD_NOTE)


def replaced_table(replaced : list[dict]) -> Table :
    table = Table("replaced", "Reruns", "Runs measured again in a later session (after a fix to the benchmark's own checks); only the later run is used above.", ["Run", "First session", "Its checks", "Replaced by"])
    for item in sorted(replaced, key=lambda item : item["path"]) :
        table.rows.append([item["path"], item["session"], item["status"], item["by"]])
    return table


def build(summaries : list[dict], used : list, excluded : list, replaced : list[dict] | None = None) -> list[Table] :
    tables = [
        headline(summaries),
        steady_table(summaries, "cost", "Allowed and rejected", "The reference policy, never reached (allowed), and a limit of 1 a minute, always exceeded (rejected).", "cost"),
        steady_table(summaries, "configuration", "Configuration", "How the cost changes with the number of policies and rules, the identity source, the action, a budget, an exempt function and the key format.", "configuration"),
        steady_table(summaries, "features", "Features", "Failure counting with `count=FAILURES`, and an endpoint that reads `RateLimitInfo`.", "features"),
        steady_table(summaries, "concurrency", "Throughput and latency against concurrency", "The reference policy from 1 to 200 requests in flight.", "load"),
        rate_table(summaries),
        burst_table(summaries),
        soak_table(summaries),
        outage_table(summaries),
        checks_table(summaries),
        sessions_table(used, excluded),
        replaced_table(replaced or []),
    ]
    environment = environment_table(used)
    if environment :
        tables.append(environment)
    return [table for table in tables if table.rows or table.key in ("checks", "sessions")]
