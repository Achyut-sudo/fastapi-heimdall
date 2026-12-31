import copy
import json
import math
import re
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from app.main import REDIS_POOL
from orchestrator.probe import Callers, Prober, policy_parts, scenario_parts

LIMIT = 3
TOLERANCE = 0.3
CHECK_LOCKS = {
    "lockout": {"seconds": 2},
    "random-lockout": {"min": 2, "max": 4},
    "escalating-lockout": {"base": 2, "max": 8},
}
LATER = set()
LATENCY_GROWTH = 1.5
LATENCY_SLACK_US = 1000
MEMORY_GROWTH = 1.2
HANG_SHARE = 0.01
SOCKET_ERRORS = ("connect", "read", "write", "timeout")
WINDOW_SECONDS = {"minute": 60, "hour": 3600, "day": 86400}
_SHORT_IDENTITY = re.compile(r"^[a-z]\[.+\]$")
_LONG_IDENTITY = re.compile(r"^[a-z_]{2,}\[.+\]$")


@dataclass(frozen=True, slots=True)
class CheckResult :
    check : str
    when : str
    status : str
    expected : str
    seen : str


class Skip(Exception) :
    pass


def check_copy(scenario : dict, rules=None) -> dict :
    result = copy.deepcopy(scenario)
    for policy in result["policies"] :
        own = policy.pop("triggered_rules", None) or policy["rules"]
        policy["rules"] = rules(policy, own) if rules else {window: min(limit, LIMIT) for window, limit in own.items()}
        action = policy["action"]
        if action["kind"] in CHECK_LOCKS :
            action.update(CHECK_LOCKS[action["kind"]])
            if action.get("mode") == "linear" :
                action["step"] = 2
            if action.get("mode") == "exponential" :
                action["factor"] = 2
    result["phases"] = [scenario["phases"][0]]
    return result


def _smallest_limit(scenario : dict) -> int :
    return min(limit for policy in scenario["policies"] for limit in policy["rules"].values())


class Session :

    def __init__(self, target, scenario : dict, storage : str, directory : Path) :
        self.target = target
        self.scenario = scenario
        self.storage = storage
        self.directory = directory
        self._apps = 0

    @contextmanager
    def app(self, scenario : dict) :
        self._apps += 1
        if self.storage != "memory" :
            self.target.flush_redis(self.storage)
        spec = {
            "scenario": scenario,
            "storage": self.storage,
            "redis_url": self.target.redis_url(self.storage) if self.storage != "memory" else None,
            "prefix": "bench-check",
            "phase": scenario["phases"][0],
            "socket_timeout": None,
            "redis_pool": REDIS_POOL if self.storage != "memory" else None,
        }
        path = self.directory / f"spec-{self._apps}.json"
        path.write_text(json.dumps(spec, indent=2))
        base_url = self.target.start_app(path, 1)
        prober = None
        try :
            self.target.health(base_url, {"scenario": scenario["name"], "phase": spec["phase"], "storage": self.storage})
            prober = Prober(base_url, scenario)
            yield prober, Callers(scenario)
        finally :
            if prober is not None :
                prober.close()
            self.target.stop_app()


def _same(expected, seen) -> tuple[bool, str, str] :
    return expected == seen, json.dumps(expected), json.dumps(seen)


def _within(name : str, values : list[float], low : float, high : float) -> tuple[bool, str, str] :
    seen = [round(value, 2) for value in values]
    return all(low - TOLERANCE <= value <= high + TOLERANCE for value in values), f"{name} between {low} and {high} s (±{TOLERANCE})", json.dumps(seen)


def before_all_allowed(session : Session) :
    scenario = session.scenario
    with session.app(scenario) as (prober, callers) :
        seen = prober.statuses(callers.fresh(scenario_parts(scenario)), 20)
    return _same([200] * 20, seen)


def before_at_most_limit_allowed(session : Session) :
    scenario = check_copy(session.scenario)
    limit = _smallest_limit(scenario)
    with session.app(scenario) as (prober, callers) :
        seen = prober.statuses(callers.fresh(scenario_parts(scenario)), limit + 2)
    return _same([200] * limit + [429, 429], seen)


def before_no_retry_after(session : Session) :
    scenario = check_copy(session.scenario)
    limit = _smallest_limit(scenario)
    with session.app(scenario) as (prober, callers) :
        values = callers.fresh(scenario_parts(scenario))
        prober.statuses(values, limit)
        response = prober.send(values)
    return _same({"status": 429, "retry-after": None}, {"status": response.status_code, "retry-after": response.headers.get("retry-after")})


def before_separate_count_per_value(session : Session) :
    scenario = check_copy(session.scenario)
    keys = scenario_parts(scenario)
    with session.app(scenario) as (prober, callers) :
        values = callers.fresh(keys)
        seen = {"the same caller": prober.statuses(values, LIMIT + 1)}
        expected = {"the same caller": [200] * LIMIT + [429]}
        for key in keys :
            seen[f"only {key} changed"] = prober.send({**values, key: callers.value(key)}).status_code
            expected[f"only {key} changed"] = 200
        seen["the same caller again"] = prober.send(values).status_code
        expected["the same caller again"] = 429
    return _same(expected, seen)


def before_every_policy_counts(session : Session) :
    scenario = check_copy(session.scenario)
    keys = scenario_parts(scenario)
    expected, seen = {}, {}
    with session.app(scenario) as (prober, callers) :
        for policy in scenario["policies"] :
            own = policy_parts(policy)
            fixed = callers.fresh(own)
            others = [key for key in keys if key not in own]
            seen[policy["name"]] = [prober.send({**callers.fresh(others), **fixed}).status_code for _ in range(LIMIT + 1)]
            expected[policy["name"]] = [200] * LIMIT + [429]
    return _same(expected, seen)


def before_every_rule_counts(session : Session) :
    expected, seen = {}, {}
    for window in check_copy(session.scenario)["policies"][0]["rules"] :
        scenario = check_copy(session.scenario, rules=lambda policy, own, window=window : {name: LIMIT if name == window else 1000 for name in own})
        with session.app(scenario) as (prober, callers) :
            seen[window] = prober.statuses(callers.fresh(scenario_parts(scenario)), LIMIT + 1)
        expected[window] = [200] * LIMIT + [429]
    return _same(expected, seen)


def before_exempt_never_limited(session : Session) :
    scenario = check_copy(session.scenario)
    with session.app(scenario) as (prober, callers) :
        seen = prober.statuses(callers.fresh(scenario_parts(scenario)), LIMIT + 5)
    return _same([200] * (LIMIT + 5), seen)


def before_budget_shared_count(session : Session) :
    scenario = check_copy(session.scenario)
    endpoints = scenario["budget"]["endpoints"]
    with session.app(scenario) as (prober, callers) :
        values = callers.fresh(scenario_parts(scenario))
        allowed = [prober.send(values, endpoint=index % endpoints).status_code for index in range(LIMIT)]
        after = [prober.send(values, endpoint=index).status_code for index in range(endpoints)]
    return _same({"spread over the endpoints": [200] * LIMIT, "then every endpoint": [429] * endpoints}, {"spread over the endpoints": allowed, "then every endpoint": after})


def before_failures_counted(session : Session) :
    scenario = check_copy(session.scenario)
    with session.app(scenario) as (prober, callers) :
        seen = prober.statuses(callers.fresh(scenario_parts(scenario)), LIMIT + 1, fail=True)
    return _same([401] * LIMIT + [429], seen)


def before_successes_refunded(session : Session) :
    scenario = check_copy(session.scenario)
    with session.app(scenario) as (prober, callers) :
        values = callers.fresh(scenario_parts(scenario))
        seen = {"successes": prober.statuses(values, 10, fail=False), "then failures": prober.statuses(values, LIMIT + 1, fail=True)}
    return _same({"successes": [200] * 10, "then failures": [401] * LIMIT + [429]}, seen)


def before_success_resets(session : Session) :
    def rules(policy, own) :
        return {window: LIMIT if policy.get("reset_on_success") else 100 for window in own}
    scenario = check_copy(session.scenario, rules=rules)
    with session.app(scenario) as (prober, callers) :
        values = callers.fresh(scenario_parts(scenario))
        seen = prober.statuses(values, LIMIT - 1, fail=True) + [prober.send(values, fail=False).status_code] + prober.statuses(values, LIMIT + 1, fail=True)
    return _same([401] * (LIMIT - 1) + [200] + [401] * LIMIT + [429], seen)


def _remaining(prober : Prober, values : dict, count : int) -> list :
    seen = []
    for _ in range(count) :
        response = prober.send(values)
        seen.append(response.json()["remaining"] if response.status_code == 200 else response.status_code)
    return seen


def before_info_counts_down(session : Session) :
    scenario = check_copy(session.scenario)
    with session.app(scenario) as (prober, callers) :
        seen = _remaining(prober, callers.fresh(scenario_parts(scenario)), LIMIT + 1)
    return _same(list(range(LIMIT - 1, -1, -1)) + [429], seen)


def before_info_tightest_rule(session : Session) :
    expected, seen = {}, {}
    for rules in ({"minute": LIMIT + 2, "hour": LIMIT}, {"minute": LIMIT, "hour": LIMIT + 2}) :
        scenario = check_copy(session.scenario, rules=lambda policy, own, rules=rules : dict(rules))
        label = ", ".join(f"{window} {limit}" for window, limit in rules.items())
        with session.app(scenario) as (prober, callers) :
            seen[label] = _remaining(prober, callers.fresh(scenario_parts(scenario)), LIMIT)
        expected[label] = list(range(LIMIT - 1, -1, -1))
    return _same(expected, seen)


def _lock_action(scenario : dict) -> dict :
    return scenario["policies"][0]["action"]


def before_lock_lasts_its_duration(session : Session) :
    scenario = check_copy(session.scenario)
    seconds = _lock_action(scenario)["seconds"]
    with session.app(scenario) as (prober, callers) :
        announced, lengths = prober.lock_lengths(callers.fresh(scenario_parts(scenario)), _smallest_limit(scenario), 2)
    passed, expected, seen = _within("2 locks, each", lengths, seconds, seconds)
    return passed and announced == [seconds, seconds], f"{expected}, Retry-After {seconds}", f"{seen}, Retry-After {announced}"


def before_lock_within_its_bounds(session : Session) :
    scenario = check_copy(session.scenario)
    action = _lock_action(scenario)
    with session.app(scenario) as (prober, callers) :
        announced, lengths = prober.lock_lengths(callers.fresh(scenario_parts(scenario)), _smallest_limit(scenario), 4)
    passed, expected, seen = _within("4 locks, each", lengths, action["min"], action["max"])
    in_bounds = all(action["min"] <= value <= action["max"] for value in announced)
    return passed and in_bounds, f"{expected}, Retry-After within the bounds", f"{seen}, Retry-After {announced}"


def before_escalation_steps(session : Session) :
    scenario = check_copy(session.scenario)
    action = _lock_action(scenario)
    steps = []
    for index in range(4) :
        step = action["base"] * action["factor"] ** index if action["mode"] == "exponential" else action["base"] + action["step"] * index
        steps.append(min(step, action["max"]))
    with session.app(scenario) as (prober, callers) :
        announced, lengths = prober.lock_lengths(callers.fresh(scenario_parts(scenario)), _smallest_limit(scenario), len(steps))
    passed = announced == steps and all(abs(length - step) <= TOLERANCE for length, step in zip(lengths, steps))
    return passed, f"locks of {steps} s (±{TOLERANCE}), Retry-After {steps}", f"locks of {[round(length, 2) for length in lengths]} s, Retry-After {announced}"


def before_nothing_counted_during_a_lock(session : Session) :
    scenario = check_copy(session.scenario)
    limit = _smallest_limit(scenario)
    seconds = _lock_action(scenario)["seconds"]
    with session.app(scenario) as (prober, callers) :
        values = callers.fresh(scenario_parts(scenario))
        allowed = prober.statuses(values, limit)
        last_allowed = time.monotonic()
        during = []
        while time.monotonic() - last_allowed < seconds - TOLERANCE :
            during.append(prober.send(values).status_code)
            time.sleep(0.05)
        time.sleep(max(0.0, last_allowed + 60.5 - time.monotonic()))
        after = prober.send(values).status_code
    seen = {"allowed": allowed, "during the lock": sorted(set(during)), "after the minute": after}
    expected = {"allowed": [200] * limit, "during the lock": [429], "after the minute": 200}
    return _same(expected, seen)


BEFORE = {
    "all-allowed": before_all_allowed,
    "at-most-limit-allowed": before_at_most_limit_allowed,
    "no-retry-after": before_no_retry_after,
    "separate-count-per-value": before_separate_count_per_value,
    "every-policy-counts": before_every_policy_counts,
    "every-rule-counts": before_every_rule_counts,
    "exempt-never-limited": before_exempt_never_limited,
    "budget-shared-count": before_budget_shared_count,
    "failures-counted": before_failures_counted,
    "successes-refunded": before_successes_refunded,
    "success-resets": before_success_resets,
    "info-counts-down": before_info_counts_down,
    "info-tightest-rule": before_info_tightest_rule,
    "lock-lasts-its-duration": before_lock_lasts_its_duration,
    "lock-within-its-bounds": before_lock_within_its_bounds,
    "escalation-steps": before_escalation_steps,
    "nothing-counted-during-a-lock": before_nothing_counted_during_a_lock,
}


def _results(directory : Path, target : str) -> list[dict] :
    return [json.loads(path.read_text()) for path in sorted((directory / target).glob("run[0-9]*.json"))]


def after_no_unexpected_errors(context : dict) :
    expected, seen = {}, {}
    for target in ("limited", "baseline") :
        for index, result in enumerate(_results(context["directory"], target), 1) :
            label = f"{target} run {index}"
            seen[label] = {**{name: result["errors"][name] for name in SOCKET_ERRORS}, "503": result["statuses"]["503"], "other": result["statuses"]["other"]}
            expected[label] = {name: 0 for name in seen[label]}
    return _same(expected, seen)


def after_all_allowed(context : dict) :
    seen = {f"limited run {index}": result["statuses"]["429"] for index, result in enumerate(_results(context["directory"], "limited"), 1)}
    return _same({label: 0 for label in seen}, seen)


def after_at_most_limit_allowed(context : dict) :
    run = context["run"]
    policy = run.scenario["policies"][0]
    window, limit = min(policy["rules"].items(), key=lambda item : item[1])
    seconds = run.timing(context["options"])["run_seconds"]
    processes = run.workers if run.storage == "memory" else 1
    bound = limit * (math.ceil(seconds / WINDOW_SECONDS[window]) + 1) * processes
    seen = {f"limited run {index}": result["statuses"]["200"] for index, result in enumerate(_results(context["directory"], "limited"), 1)}
    return all(value <= bound for value in seen.values()), f"at most {bound} allowed per run", json.dumps(seen)


KEY_CHECKS = {"keys-have-ttls", "short-key-form", "long-key-form", "budget-shared-count"}
KEY_SAMPLE = 2000


def sample_keys(client, prefix : str, sample : int = KEY_SAMPLE) -> list[list] :
    keys = []
    for key in client.scan_iter(match=f"{prefix}:*", count=1000) :
        keys.append(key.decode())
        if len(keys) >= sample :
            break
    return [[key, client.ttl(key)] for key in keys]


def _redis_keys(context : dict, sample : int = KEY_SAMPLE) -> list[tuple[str, int]] :
    if context["run"].storage == "memory" :
        raise Skip("in-memory storage has no keys to inspect from outside the app")
    snapshot = context["directory"] / "keys.json"
    if snapshot.exists() :
        keys = [tuple(entry) for entry in json.loads(snapshot.read_text())]
        where = "right after the last /limited run"
    else :
        keys = [tuple(entry) for entry in sample_keys(context["redis"](), context["prefix"], sample)]
        where = "after the run"
    if not keys :
        raise AssertionError(f"no keys found with the prefix {context['prefix']} {where}")
    return keys


def _identity_segment(key : str) -> str :
    return key.split(":")[2]


def after_keys_have_ttls(context : dict) :
    keys = _redis_keys(context)
    without = [key for key, ttl in keys if ttl < 0]
    return not without, f"every one of {len(keys)} sampled keys has a TTL", f"{len(without)} without a TTL" + (f", e.g. {without[0]}" if without else "")


def after_short_key_form(context : dict) :
    keys = _redis_keys(context)
    wrong = [key for key, _ in keys if not _SHORT_IDENTITY.match(_identity_segment(key))]
    return not wrong, f"the short identity form, e.g. r[ip], in {len(keys)} sampled keys", f"{len(wrong)} in another form" + (f", e.g. {wrong[0]}" if wrong else "")


def after_long_key_form(context : dict) :
    keys = _redis_keys(context)
    wrong = [key for key, _ in keys if not _LONG_IDENTITY.match(_identity_segment(key))]
    return not wrong, f"the long identity form, e.g. request_based[ip], in {len(keys)} sampled keys", f"{len(wrong)} in another form" + (f", e.g. {wrong[0]}" if wrong else "")


def after_budget_shared_count(context : dict) :
    keys = _redis_keys(context)
    scopes = sorted({key.split(":")[1] for key, _ in keys})
    expected = [f"{{budget[{context['run'].scenario['budget']['name']}]}}"]
    return _same(expected, scopes)


def after_exactly_limit_allowed_per_burst(context : dict) :
    shape = context["run"].scenario["burst"]
    bursts = json.loads((context["directory"] / "limited" / "bursts.json").read_text())
    seen = [burst["statuses"] for burst in bursts]
    repeat = context["run"].timing(context["options"])["burst_repeat"]
    expected = [{"200": shape["limit"], "429": shape["size"] - shape["limit"]}] * repeat
    stalled = sum(burst.get("stalled", 0) for burst in bursts)
    note = f"; {stalled} answers in {sum(1 for burst in bursts if burst.get('stalled'))} bursts stalled on the way back (their status was received)" if stalled else ""
    return expected == seen, f"{repeat} bursts of {shape['size']}, each with exactly {shape['limit']} allowed and the rest rejected", json.dumps(seen) + note


def _segments(context : dict) -> list[dict] :
    run = context["run"]
    return [json.loads((context["directory"] / "limited" / f"run{index}.json").read_text()) for index in range(1, run.soak_segments + 1)]


def _middle(values : list[float]) -> float :
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def _early_and_late(values : list[float]) -> tuple[float, float] :
    early = values[1:4] if len(values) > 4 else values[:1]
    return _middle(early), _middle(values[-3:])


def after_latency_flat(context : dict) :
    p99 = [segment["latency"]["p99_us"] for segment in _segments(context)]
    early, late = _early_and_late(p99)
    bound = early * LATENCY_GROWTH + LATENCY_SLACK_US
    return late <= bound, f"the p99 of the last segments at most {LATENCY_GROWTH} x the early one + {LATENCY_SLACK_US / 1000:.0f} ms ({bound / 1000:.2f} ms)", f"early {early / 1000:.2f} ms, late {late / 1000:.2f} ms; per segment {[round(value / 1000, 2) for value in p99]}"


def _segment_ends(context : dict, name : str, field : str) -> list[float] :
    ends = []
    for index in range(1, context["run"].soak_segments + 1) :
        samples = [sample for sample in json.loads((context["directory"] / "limited" / f"stats{index}.json").read_text())["samples"] if name in sample]
        if samples :
            ends.append(samples[-1][name][field])
    return ends


def after_memory_flat(context : dict) :
    run = context["run"]
    measured = {"app": _segment_ends(context, "app", "rss_kb")}
    if run.storage != "memory" :
        measured["redis"] = _segment_ends(context, "redis", "used_memory")
    growth = {}
    for name, values in measured.items() :
        if len(values) < 2 :
            raise AssertionError(f"too few {name} memory samples: {values}")
        start = values[1] if len(values) > 2 else values[0]
        growth[name] = round(values[-1] / start, 3)
    seen = f"growth from the end of segment 2 to the end: {growth}"
    if run.storage == "memory" :
        return "INFO", "reported only: in-memory storage removes an entry only when its key is used again, so distinct callers make it grow", seen
    return all(value <= MEMORY_GROWTH for value in growth.values()), f"at most {MEMORY_GROWTH} x for the app and for Redis", seen


def after_keys_expire(context : dict) :
    if context["run"].storage == "memory" :
        raise Skip("in-memory storage has no keys to inspect from outside the app")
    found = json.loads((context["directory"] / "soak.json").read_text())
    keys = _segment_ends(context, "redis", "keys")
    start = keys[1] if len(keys) > 2 else keys[0]
    steady = keys[-1] <= start * MEMORY_GROWTH
    seen = f"keys at the end of each segment {keys}; {found['keys_at_end']} at the end, {found['keys_after_expiry']} after {found['waited_seconds']} s"
    return steady and found["keys_after_expiry"] == 0, f"a steady key count (at most {MEMORY_GROWTH} x), and none left {found['waited_seconds']} s after the load", seen


def _segment(context : dict, name : str) -> dict :
    return json.loads((context["directory"] / "limited" / f"{name}.json").read_text())


def _answered(result : dict) -> int :
    return max(0, sum(result["statuses"].values()) - result["errors"]["timeout"])


def _hangs(run) -> bool :
    return run.outage == "freeze" and run.socket_timeout is None


def _during_failover(context : dict, status : str, behaviour : str) :
    during = _segment(context, "during")
    timeline = json.loads((context["directory"] / "limited" / "during-timeline.json").read_text())
    no_timeout = context["run"].socket_timeout is None
    judged = [name for name in SOCKET_ERRORS if not (no_timeout and name == "timeout")]
    clean = all(during["errors"][name] == 0 for name in judged)
    allowed = {"200", status}
    unexpected = {key: value for key, value in during["statuses"].items() if key not in allowed and value}
    refused = [entry for entry in timeline if entry["statuses"].get("503")]
    hung = during["errors"]["timeout"] if no_timeout else 0
    measured = (
        f"{_answered(during)} answered over {len(timeline)} slices ({sum(entry['seconds'] for entry in timeline):.0f} s): {during['statuses']}, errors {during['errors']}; "
        + (f"503 in {len(refused)} slices ({sum(entry['statuses']['503'] for entry in refused)} requests, about {sum(entry['seconds'] for entry in refused):.0f} s)" if refused else "no request refused")
        + (f"; {hung} requests waited over the load tool's 2 s timeout, as there was no socket timeout" if hung else "")
    )
    waits = "; with no socket timeout, requests may wait for the switch, and how many did is measured" if no_timeout else ""
    if status == "503" :
        return clean and not unexpected, "during the failover every answer is 200 or 503 (FAIL_CLOSED), with no connection, read or write errors" + ("" if no_timeout else " or timeouts") + "; how many 503s, and for how long, is measured" + waits, measured
    return clean and not unexpected, "during the failover every answer is 200 (FAIL_OPEN), with no connection, read or write errors" + ("" if no_timeout else " or timeouts") + waits, measured


def _during(context : dict, status : str, behaviour : str) :
    run = context["run"]
    if run.outage == "failover" :
        return _during_failover(context, status, behaviour)
    before, during = _segment(context, "before"), _segment(context, "during")
    answered = _answered(during)
    seen = f"{answered} answered ({during['statuses']}), errors {during['errors']}; {_answered(before)} answered before"
    if _hangs(run) :
        return answered <= _answered(before) * HANG_SHARE, f"with no socket timeout, requests wait for the frozen Redis: at most {HANG_SHARE:.0%} as many answers as before", seen
    clean = all(during["errors"][name] == 0 for name in SOCKET_ERRORS)
    return answered > 0 and during["statuses"][status] == answered and clean, f"every request answered {status} ({behaviour}), with no socket errors", seen


def after_allowed_during_outage(context : dict) :
    return _during(context, "200", "FAIL_OPEN")


def after_unavailable_during_outage(context : dict) :
    return _during(context, "503", "FAIL_CLOSED")


def after_recovers_without_restart(context : dict) :
    after = _segment(context, "after")
    found = json.loads((context["directory"] / "outage.json").read_text())
    answered = _answered(after)
    clean = all(after["errors"][name] == 0 for name in SOCKET_ERRORS)
    passed = answered > 0 and after["statuses"]["200"] == answered and clean and found["app_pid_before"] == found["app_pid_after"] and found["keys_after_recovery"] > 0
    seen = f"after: {after['statuses']}, errors {after['errors']}; app process {found['app_pid_before']} -> {found['app_pid_after']}; {found['keys_after_recovery']} keys in Redis"
    return passed, "after recovery every request is answered 200, by the same app process, and Redis holds keys again", seen


AFTER = {
    "no-unexpected-errors": after_no_unexpected_errors,
    "all-allowed": after_all_allowed,
    "exempt-never-limited": after_all_allowed,
    "at-most-limit-allowed": after_at_most_limit_allowed,
    "keys-have-ttls": after_keys_have_ttls,
    "short-key-form": after_short_key_form,
    "long-key-form": after_long_key_form,
    "budget-shared-count": after_budget_shared_count,
    "exactly-limit-allowed-per-burst": after_exactly_limit_allowed_per_burst,
    "latency-flat": after_latency_flat,
    "memory-flat": after_memory_flat,
    "keys-expire": after_keys_expire,
    "allowed-during-outage": after_allowed_during_outage,
    "unavailable-during-outage": after_unavailable_during_outage,
    "recovers-without-restart": after_recovers_without_restart,
}


def _evaluate(name : str, when : str, function, argument) -> CheckResult :
    try :
        passed, expected, seen = function(argument)
    except Skip as reason :
        return CheckResult(name, when, "SKIP", "", str(reason))
    except Exception as error :
        return CheckResult(name, when, "FAIL", "the check to complete", f"{type(error).__name__}: {error}")
    if passed == "INFO" :
        return CheckResult(name, when, "INFO", expected, seen)
    return CheckResult(name, when, "PASS" if passed else "FAIL", expected, seen)


def run_before(target, scenario : dict, storage : str, directory : Path) -> list[CheckResult] :
    directory.mkdir(parents=True, exist_ok=True)
    session = Session(target, scenario, storage, directory)
    results = [_evaluate(name, "before", BEFORE[name], session) for name in scenario["checks"] if name in BEFORE]
    (directory / "checks.json").write_text(json.dumps([asdict(result) for result in results], indent=2))
    return results


def run_after(context : dict) -> list[CheckResult] :
    results = [_evaluate(name, "after", AFTER[name], context) for name in context["run"].scenario["checks"] if name in AFTER]
    (context["directory"] / "checks.json").write_text(json.dumps([asdict(result) for result in results], indent=2))
    return results


def failed(results : list[CheckResult]) -> list[CheckResult] :
    return [result for result in results if result.status == "FAIL"]


def unknown_checks() -> set[str] :
    import catalogue
    names = {name for scenario in catalogue.load().values() for name in scenario["checks"]}
    return names - set(BEFORE) - set(AFTER) - LATER
