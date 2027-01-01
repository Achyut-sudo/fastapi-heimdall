import json
import re
import xml.dom.minidom

import pytest

from report import __main__ as cli
from report import compute, render, sessions, tables

ENVIRONMENT = {
    "python": "3.14.10", "machine": "x86_64", "cpus": 4, "uv_lock_sha256": "abc",
    "packages": {"fastapi-heimdall": "0.1.0", "redis": "8.2.1"},
    "redis": {"redis": {"version": "7.0.15", "url": "redis://10.0.0.3:6379/0"}},
    "tools": {"wrk": "wrk 4.2.0"}, "problems": [],
}
STATUSES = {"200": 0, "401": 0, "429": 0, "503": 0, "other": 0}
ERRORS = {"connect": 0, "read": 0, "write": 0, "status": 0, "timeout": 0}


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def _result(rps, p50, p99, statuses=None):
    return {"requests_per_second": rps, "duration_us": 10_000_000, "requests": int(rps * 10),
            "latency": {"p50_us": p50 * 1000, "p90_us": p50 * 1500, "p99_us": p99 * 1000, "p99.9_us": p99 * 1500, "max_us": p99 * 3000},
            "statuses": STATUSES | (statuses or {"200": int(rps * 10)}), "errors": dict(ERRORS)}


def _stats(cpu_app, cpu_redis=None):
    samples = [{"t": 0, "app": {"cpu_seconds": 0, "rss_kb": 100}}, {"t": 10, "app": {"cpu_seconds": cpu_app / 10, "rss_kb": 100}}]
    if cpu_redis is not None:
        samples[0]["redis"] = {"cpu_seconds": 0, "used_memory": 10, "keys": 5}
        samples[1]["redis"] = {"cpu_seconds": cpu_redis / 10, "used_memory": 10, "keys": 5}
    return {"samples": samples}


def _run(root, path, kind, storage, workers, load, checks=None, **extra):
    directory = root / path
    name = "/".join(path.split("/")[:3])
    _write(directory / "meta.json", {"name": name, "path": path, "kind": kind, "storage": storage, "workers": workers, "load": load,
                                     "phase": "steady", "socket_timeout": extra.get("socket_timeout"), "outage": extra.get("outage"),
                                     "timing": {}, "status": "complete", "checks": "PASS"})
    _write(directory / "checks.json", checks or [{"check": "no-unexpected-errors", "when": "after", "status": "PASS", "expected": "", "seen": ""}])
    if not (directory / "spec.json").exists():
        _write(directory / "spec.json", {"scenario": {"name": name, "checks": ["no-unexpected-errors"], "targets": ["limited", "baseline"]}, "prefix": "x"})
    return directory


def _steady(root, path, storage, workers, load, limited, baseline, kind="steady"):
    directory = _run(root, path, kind, storage, workers, load)
    for target, values in (("limited", limited), ("baseline", baseline)):
        for index, (rps, p50, p99) in enumerate(values, 1):
            _write(directory / target / f"run{index}.json", _result(rps, p50, p99))
            _write(directory / target / f"stats{index}.json", _stats(390, 20 if storage != "memory" else None))
    return directory


def make_session(root, run_id, source=None, environment=None):
    session = root / run_id
    _write(session / "source.json", source or {"kind": "github", "commit": "40af4e3dad52", "dirty": False, "run_id": run_id})
    _write(session / "sessions" / "20261230T073525Z" / "environment.json", environment or ENVIRONMENT)
    _steady(session, "cost/check/allowed/redis/w1-c1", "redis", 1, ["concurrency", 1], [(1900, 0.50, 0.60), (2000, 0.48, 0.61), (1950, 0.52, 0.62)], [(6000, 0.15, 0.21)] * 3)
    for concurrency, rps in ((1, 1900), (10, 2600)):
        _steady(session, f"load/concurrency/levels/redis/w1-c{concurrency}", "redis", 1, ["concurrency", concurrency], [(rps, 1, 2)] * 3, [(rps * 3, 0.5, 1)] * 3)
    rate = _steady(session, "load/rate/near-saturation/redis/w1-r50", "redis", 1, ["rate", 0.5], [(1400, 1.2, 3.0)] * 3, [(1400, 0.4, 1.0)] * 3, kind="rate")
    _write(rate / "calibration.json", {"requests_per_second": 2800})
    burst = _run(session, "correctness/exactness/bursts/redis/w4-c1000", "burst", "redis", 4, ["concurrency", 1000])
    _write(burst / "spec.json", {"scenario": {"burst": {"size": 1000, "limit": 100, "repeat": 3}}})
    _write(burst / "limited" / "bursts.json", [
        {"size": 1000, "statuses": {"200": 100, "429": 900}, "stalled": 0, "latency": {"p50_ms": 120, "p99_ms": 130, "max_ms": 131}},
        {"size": 1000, "statuses": {"200": 100, "429": 900}, "stalled": 7, "latency": {"p50_ms": 150, "p99_ms": 220, "max_ms": 221}},
        {"size": 1000, "statuses": {"200": 99, "429": 894, "TimeoutError:no-answer": 7}, "stalled": 0, "latency": {"p50_ms": 125, "p99_ms": 140, "max_ms": 141}},
    ])
    soak = _run(session, "stability/soak/steady/redis/w4-r50", "soak", "redis", 4, ["rate", 0.5])
    for index in range(1, 10):
        _write(soak / "limited" / f"run{index}.json", _result(3000, 1.0, 2.0 + index / 10))
        _write(soak / "limited" / f"stats{index}.json", {"samples": [{"t": 0, "app": {"cpu_seconds": 0, "rss_kb": 1000 + index}, "redis": {"cpu_seconds": 0, "used_memory": 500, "keys": 180000}}]})
    _write(soak / "soak.json", {"keys_at_end": 180000, "keys_after_expiry": 0, "waited_seconds": 65})
    outage = _run(session, "stability/outage/fail-closed/memorystore/w4-c50/timeout-0.5s/failover", "outage", "memorystore", 4, ["concurrency", 50], socket_timeout=0.5, outage="failover")
    for segment in ("before", "recovery", "after"):
        _write(outage / "limited" / f"{segment}.json", _result(7500, 6, 9))
    _write(outage / "limited" / "during.json", _result(7000, 6, 9, {"200": 69000, "503": 1000}))
    _write(outage / "limited" / "during-timeline.json", [
        {"slice": 1, "seconds": 5.0, "statuses": STATUSES | {"200": 37000}, "errors": ERRORS, "p99_us": 9000},
        {"slice": 2, "seconds": 5.0, "statuses": STATUSES | {"200": 32000, "503": 1000}, "errors": ERRORS, "p99_us": 12000},
    ])
    _write(outage / "outage.json", {"app_pid_before": 7, "app_pid_after": 7, "keys_after_recovery": 40})
    _write(session / "checks" / "cost/check/allowed" / "redis" / "checks.json", [{"check": "all-allowed", "when": "before", "status": "PASS", "expected": "", "seen": ""}])
    return session


def _sessions(root):
    used, excluded = sessions.validate(sessions.discover(root))
    return used, excluded


def test_clean_sessions_are_used_and_others_excluded_with_the_reason(tmp_path):
    make_session(tmp_path, "r1")
    make_session(tmp_path, "r2", source={"kind": "local", "commit": "x", "dirty": True})
    make_session(tmp_path, "r3", environment=ENVIRONMENT | {"python": "3.15.0"})
    make_session(tmp_path, "r4", environment=ENVIRONMENT | {"problems": ["wrk2 is not installed"]})
    used, excluded = _sessions(tmp_path)
    assert [session.run_id for session in used] == ["r1"]
    reasons = {session.run_id: "; ".join(session.problems) for session in excluded}
    assert "the code came from local with uncommitted changes" in reasons["r2"]
    assert "python: '3.15.0' instead of '3.14.10'" in reasons["r3"]
    assert reasons["r4"] == "layer 1: wrk2 is not installed"


def test_package_and_redis_versions_must_match_across_sessions(tmp_path):
    make_session(tmp_path, "r1")
    make_session(tmp_path, "r2", environment=ENVIRONMENT | {"packages": {"fastapi-heimdall": "0.1.0", "redis": "8.3.0"}})
    make_session(tmp_path, "r3", environment=ENVIRONMENT | {"redis": {"redis": {"version": "7.2.4", "url": "x"}, "memorystore": {"version": "7.2.4", "url": "y"}}})
    used, excluded = _sessions(tmp_path)
    assert [session.run_id for session in used] == ["r1"]
    assert "packages redis: '8.3.0' instead of '8.2.1'" in excluded[0].problems[0]
    assert "redis redis: '7.2.4' instead of '7.0.15'" in excluded[1].problems[0]


def test_a_run_is_summarised_by_the_medians_of_its_runs(tmp_path):
    make_session(tmp_path, "r1")
    used, _ = _sessions(tmp_path)
    summaries = {summary["path"]: summary for summary in compute.run_summaries(used[0])}
    cost = summaries["cost/check/allowed/redis/w1-c1"]
    assert cost["limited"]["rps"] == 1950 and cost["limited"]["p50"] == pytest.approx(0.50) and cost["baseline"]["p50"] == pytest.approx(0.15)
    assert cost["difference"]["p50"] == pytest.approx(0.35) and cost["difference"]["p99"] == pytest.approx(0.40)
    assert cost["limited"]["spread"] == pytest.approx(100 / 1950)
    assert cost["limited"]["app_cpu"] == pytest.approx(390) and cost["limited"]["redis_cpu"] == pytest.approx(20)
    assert [check["check"] for check in cost["checks"]] == ["all-allowed", "no-unexpected-errors"]
    assert summaries["load/rate/near-saturation/redis/w1-r50"]["maximum_rps"] == 2800
    bursts = summaries["correctness/exactness/bursts/redis/w4-c1000"]["bursts"]
    assert (bursts["exact"], bursts["stalled"], bursts["unanswered"], bursts["max_allowed"]) == (2, 7, 7, 100)
    soak = summaries["stability/soak/steady/redis/w4-r50"]["soak"]
    assert soak["segments"] == 9 and soak["p99_by_segment"][0] == pytest.approx(2.1) and soak["keys_after_expiry"] == 0
    failover = summaries["stability/outage/fail-closed/memorystore/w4-c50/timeout-0.5s/failover"]["outage_result"]["failover"]
    assert (failover["refused_requests"], failover["refused_seconds"], failover["slices"]) == (1000, 5.0, 2)


def test_a_failed_check_before_the_load_marks_the_run(tmp_path):
    session = make_session(tmp_path, "r1")
    _write(session / "checks" / "cost/check/allowed" / "redis" / "checks.json", [{"check": "all-allowed", "when": "before", "status": "FAIL", "expected": "200", "seen": "429"}])
    used, _ = _sessions(tmp_path)
    summary = next(summary for summary in compute.run_summaries(used[0]) if summary["path"] == "cost/check/allowed/redis/w1-c1")
    assert summary["status"] == "FAIL"
    built = {table.key: table for table in tables.build([summary], used, [])}
    assert built["headline"].rows[0][-1] == "FAIL"
    assert built["checks"].rows == [["cost/check/allowed/redis/w1-c1", "all-allowed", "FAIL", "429"]]


def test_both_pages_show_the_same_tables_and_the_html_draws_the_charts(tmp_path):
    make_session(tmp_path, "r1")
    used, excluded = _sessions(tmp_path)
    summaries = compute.run_summaries(used[0])
    built = tables.build(summaries, used, excluded)
    keys = [table.key for table in built]
    assert keys[:1] == ["headline"] and {"cost", "concurrency", "rate", "bursts", "soak", "outages", "checks", "sessions", "environment"} <= set(keys)
    page = render.markdown(built, "2026-12-30 09:00 UTC", draft=False)
    assert "| Redis VM | 1 | 0.15 | 0.50 | +0.35 |" in page
    assert "2 of 3" in page and "1,000 refused over about 5 s" in page
    html = render.html_page(built, summaries, "2026-12-30 09:00 UTC", draft=False)
    charts = re.findall(r"<svg.*?</svg>", html, re.S)
    assert len(charts) == 5
    for chart in charts:
        xml.dom.minidom.parseString(chart)
    for table in built:
        assert table.title in html and f"## {table.title}" in page


def test_a_failover_is_shown_every_5_seconds_with_the_requests_answered_and_refused(tmp_path):
    make_session(tmp_path, "r1")
    used, excluded = _sessions(tmp_path)
    summaries = compute.run_summaries(used[0])
    built = {table.key: table for table in tables.build(summaries, used, excluded)}
    failover = built["failover:stability/outage/fail-closed/memorystore/w4-c50/timeout-0.5s/failover"]
    assert failover.title == "Memorystore failover, FAIL_CLOSED, 0.5 s socket timeout: every 5 seconds"
    assert failover.rows == [["0–5", "37,000", "37,000", "0", "0.0 %"], ["5–10", "33,000", "32,000", "1,000", "3.0 %"]]
    chart = render.charts(summaries)[failover.key][0]
    assert "answered" in chart and "refused (503)" in chart and "requests per 5 s" in chart


def test_a_draft_is_never_written_to_the_published_folder(tmp_path, capsys):
    make_session(tmp_path / "cloud", "r1", source={"kind": "local", "commit": "x", "dirty": True})
    assert cli.main(["--from", str(tmp_path / "cloud"), "--out", str(cli.BENCHMARKS / "results" / cli.LIBRARY_VERSION), "--allow-unclean"]) == 2
    assert "a draft (with unclean sessions) is never written to" in capsys.readouterr().err
    assert cli.main(["--from", str(tmp_path / "cloud"), "--out", str(tmp_path / "draft"), "--allow-unclean"]) == 0
    assert "Draft:" in (tmp_path / "draft" / "performance.md").read_text()
    assert json.loads((tmp_path / "draft" / "summary.json").read_text())["draft"] is True


def test_the_format_flag_chooses_the_pages(tmp_path):
    make_session(tmp_path / "cloud", "r1")
    for choice, expected in (("markdown", {"performance.md", "performance-site.md", "summary.json"}), ("html", {"performance.html", "summary.json"}), ("both", {"performance.md", "performance-site.md", "performance.html", "summary.json"})):
        out = tmp_path / choice
        assert cli.main(["--from", str(tmp_path / "cloud"), "--out", str(out), "--format", choice]) == 0
        assert {path.name for path in out.iterdir()} == expected
    summary = json.loads((tmp_path / "both" / "summary.json").read_text())
    assert summary["draft"] is False and len(summary["runs"]) == 7 and summary["sessions"]["used"][0]["run_id"] == "r1"


def test_a_rerun_replaces_the_earlier_run_and_is_listed(tmp_path):
    make_session(tmp_path / "cloud", "r261230-073152")
    later = tmp_path / "cloud" / "r261231-090000"
    _write(later / "source.json", {"kind": "github", "commit": "abc", "dirty": False, "run_id": "r261231-090000"})
    _write(later / "sessions" / "20261231T090000Z" / "environment.json", ENVIRONMENT)
    _steady(later, "cost/check/allowed/redis/w1-c1", "redis", 1, ["concurrency", 1], [(2100, 0.45, 0.55)] * 3, [(6000, 0.15, 0.21)] * 3)
    out = tmp_path / "out"
    assert cli.main(["--from", str(tmp_path / "cloud"), "--out", str(out), "--format", "markdown"]) == 0
    summary = json.loads((out / "summary.json").read_text())
    cost = [run for run in summary["runs"] if run["path"] == "cost/check/allowed/redis/w1-c1"]
    assert len(cost) == 1 and cost[0]["session"] == "r261231-090000" and cost[0]["limited"]["rps"] == 2100
    assert summary["replaced"] == [{"path": "cost/check/allowed/redis/w1-c1", "session": "r261230-073152", "status": "PASS", "by": "r261231-090000"}]
    page = (out / "performance.md").read_text()
    assert "## Reruns" in page and "| cost/check/allowed/redis/w1-c1 | r261230-073152 | PASS | r261231-090000 |" in page


def test_checks_after_the_load_are_judged_again_and_changes_are_shown(tmp_path):
    session = make_session(tmp_path, "r1")
    outage = session / "stability/outage/fail-closed/memorystore/w4-c50/timeout-0.5s/failover"
    _write(outage / "spec.json", {"scenario": {"name": "stability/outage/fail-closed", "checks": ["unavailable-during-outage"], "targets": ["limited"], "outages": {"memorystore": ["failover"]}, "socket_timeouts": [0.5, None]}, "prefix": "x"})
    _write(outage / "checks.json", [{"check": "unavailable-during-outage", "when": "after", "status": "FAIL", "expected": "old rule", "seen": "old"}])
    used, _ = _sessions(tmp_path)
    summary = next(item for item in compute.run_summaries(used[0]) if item["path"].endswith("/failover"))
    check = summary["checks"][0]
    assert check["status"] == "PASS" and check["recorded_status"] == "FAIL" and summary["status"] == "PASS"
    built = {table.key: table for table in tables.build([summary], used, [])}
    assert built["checks"].rows[0][2] == "FAIL \u2192 PASS (judged again)"


def test_a_counter_check_without_a_sample_is_not_checked(tmp_path):
    session = make_session(tmp_path, "r1")
    run = _steady(session, "configuration/key-format/short/redis/w1-c1", "redis", 1, ["concurrency", 1], [(1900, 0.5, 0.6)] * 3, [(6000, 0.15, 0.21)] * 3)
    _write(run / "spec.json", {"scenario": {"name": "configuration/key-format/short", "checks": ["short-key-form", "keys-have-ttls"], "targets": ["limited", "baseline"]}, "prefix": "x"})
    _write(run / "checks.json", [{"check": "short-key-form", "when": "after", "status": "FAIL", "expected": "", "seen": "no keys"}, {"check": "keys-have-ttls", "when": "after", "status": "FAIL", "expected": "", "seen": "no keys"}])
    used, _ = _sessions(tmp_path)
    summary = next(item for item in compute.run_summaries(used[0]) if item["path"] == "configuration/key-format/short/redis/w1-c1")
    assert [check["status"] for check in summary["checks"]] == ["NOT CHECKED", "NOT CHECKED"] and summary["status"] == "NOT CHECKED"
    _write(run / "keys.json", [["x:{a}:r[ip]:h:minute", 60]])
    summary = next(item for item in compute.run_summaries(used[0]) if item["path"] == "configuration/key-format/short/redis/w1-c1")
    assert [check["status"] for check in summary["checks"]] == ["PASS", "PASS"] and summary["status"] == "PASS"


def test_every_rate_run_shows_the_maximum_measured_for_its_set_up(tmp_path):
    session = make_session(tmp_path, "r1")
    second = _steady(session, "load/rate/near-saturation/redis/w1-r80", "redis", 1, ["rate", 0.8], [(2200, 1.5, 4.0)] * 3, [(2200, 0.4, 1.0)] * 3, kind="rate")
    _write(session / "calibration" / "load/rate/near-saturation" / "redis" / "w1.json", {"requests_per_second": 2800})
    used, _ = _sessions(tmp_path)
    found = {item["path"]: item for item in compute.run_summaries(used[0])}
    assert found["load/rate/near-saturation/redis/w1-r80"]["maximum_rps"] == 2800
    assert second.exists()


def test_the_sessions_can_be_chosen_by_run_id(tmp_path, capsys):
    for run_id in ("r1", "r2", "r3"):
        make_session(tmp_path / "cloud", run_id)
    out = tmp_path / "out"
    assert cli.main(["r1", "r3", "--from", str(tmp_path / "cloud"), "--out", str(out), "--format", "markdown"]) == 0
    used = [item["run_id"] for item in json.loads((out / "summary.json").read_text())["sessions"]["used"]]
    assert used == ["r1", "r3"]
    assert cli.main(["r1", "r9", "--from", str(tmp_path / "cloud"), "--out", str(out)]) == 2
    assert "no session folder for r9" in capsys.readouterr().err
    assert cli.main(["--from", str(tmp_path / "cloud"), "--out", str(out), "--format", "markdown"]) == 0
    assert len(json.loads((out / "summary.json").read_text())["sessions"]["used"]) == 3


def test_the_report_explains_its_terms_and_every_table_that_needs_it(tmp_path):
    make_session(tmp_path, "r1")
    used, excluded = _sessions(tmp_path)
    summaries = compute.run_summaries(used[0])
    built = {table.key: table for table in tables.build(summaries, used, excluded)}
    page = render.markdown(list(built.values()), "2026-12-30 09:00 UTC", draft=False)
    assert "## How to read this report" in page and "- **p50, p99:**" in page
    assert tables.RATE_NOTE in built["rate"].notes and tables.BURST_NOTE in built["bursts"].notes and tables.OUTAGE_NOTE in built["outages"].notes
    assert "How to read this report" in render.html_page(list(built.values()), summaries, "2026-12-30 09:00 UTC", draft=False)


def test_a_group_on_machines_further_apart_is_named_with_its_figures():
    def run(group, p50):
        return {"kind": "steady", "group": group, "load": ["concurrency", 1], "baseline": {"p50": p50}}
    summaries = [run("configuration", 0.85), run("configuration", 0.86), run("cost", 0.15), run("load", 0.16)]
    assert "about 0.86 ms here, against 0.16 ms" in tables.placement_gap(summaries, "configuration")
    assert tables.placement_gap(summaries, "cost") is None


def test_a_report_rebuilt_from_its_summary_is_the_same_report(tmp_path):
    make_session(tmp_path / "cloud", "r1")
    assert cli.main(["--from", str(tmp_path / "cloud"), "--out", str(tmp_path / "first")]) == 0
    assert cli.main(["--from-summary", str(tmp_path / "first" / "summary.json"), "--out", str(tmp_path / "again")]) == 0
    for name in ("performance.md", "performance-site.md", "performance.html"):
        first, again = ((tmp_path / folder / name).read_text().split("\n") for folder in ("first", "again"))
        assert [line for line in first if "Generated" not in line] == [line for line in again if "Generated" not in line]


def test_the_site_page_carries_the_charts_and_the_plain_page_does_not(tmp_path):
    make_session(tmp_path / "cloud", "r1")
    assert cli.main(["--from", str(tmp_path / "cloud"), "--out", str(tmp_path / "out")]) == 0
    site, plain = ((tmp_path / "out" / name).read_text() for name in ("performance-site.md", "performance.md"))
    assert site.count('<div class="heimdall-chart"><svg') == 5 and "<svg" not in plain
    assert cli.main(["--from-summary", str(tmp_path / "missing.json")]) == 2


def test_each_session_shows_its_measured_round_trip_and_older_ones_a_dash():
    found = tables.round_trip({"memorystore": 0.41, "app": 0.05, "redis": 0.06})
    assert found == "app 0.05, Redis VM 0.06, Memorystore 0.41"
    assert tables.round_trip(None) == "-"


def test_the_outage_note_states_the_app_pool_wait():
    from app.main import REDIS_POOL
    assert f"at most {REDIS_POOL['timeout']} s for a free connection" in tables.OUTAGE_NOTE
