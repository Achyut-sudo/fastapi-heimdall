import json
from contextlib import contextmanager

import pytest

import catalogue
from app.main import sign
from orchestrator import checks
from orchestrator.local import LocalTarget
from orchestrator.matrix import Options, expand
from orchestrator.probe import build_request, scenario_parts

SCENARIOS = catalogue.load()


def test_every_check_name_is_implemented_or_left_for_later():
    assert checks.unknown_checks() == set()


def test_the_check_copy_has_small_limits_and_short_locks():
    copy = checks.check_copy(SCENARIOS["configuration/action/escalating-lockout"])
    policy = copy["policies"][0]
    assert policy["rules"] == {"minute": 1} and "triggered_rules" not in policy
    assert policy["action"] | {} == {"kind": "escalating-lockout", "base": 2, "mode": "exponential", "factor": 2, "max": 8, "reset_after": 600}
    assert checks.check_copy(SCENARIOS["configuration/policies-rules/1x3"])["policies"][0]["rules"] == {"minute": 3, "hour": 3, "day": 3}
    assert copy["phases"] == ["idle"]
    assert SCENARIOS["configuration/action/escalating-lockout"]["policies"][0]["rules"] == {"minute": 1000000}


def test_every_check_lock_is_at_least_two_seconds():
    assert checks.CHECK_LOCKS["lockout"]["seconds"] >= 2
    assert checks.CHECK_LOCKS["random-lockout"]["min"] >= 2
    assert checks.CHECK_LOCKS["escalating-lockout"]["base"] >= 2


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("configuration/identity-source/ip", {"headers": {"x-forwarded-for": "10.0.0.1"}}),
        ("configuration/identity-source/header", {"headers": {"x-bench-key": "v"}}),
        ("configuration/identity-source/cookie", {"headers": {"cookie": "bench_session=v"}}),
        ("configuration/identity-source/authorization", {"headers": {"authorization": "Bearer v"}}),
        ("configuration/identity-source/path", {"url": "/limited/v"}),
        ("configuration/identity-source/query", {"params": {"key": "v"}}),
        ("configuration/identity-source/body-field", {"method": "POST", "json": {"key": "v"}}),
        ("configuration/identity-source/dependency", {"headers": {"x-bench-key": "v"}}),
        ("configuration/identity-resolver/trivial", {"headers": {"x-bench-device": "v"}}),
        ("configuration/identity-resolver/realistic", {"headers": {"x-bench-signed": sign("v")}}),
    ],
)
def test_requests_carry_each_identity_source(name, expected):
    scenario = SCENARIOS[name]
    values = {key: "10.0.0.1" if key == "ip" else "v" for key in scenario_parts(scenario)}
    request = build_request(scenario, values)
    for field, value in expected.items():
        assert request[field] == value


def test_budget_requests_go_to_each_copy_and_failures_are_marked():
    assert build_request(SCENARIOS["configuration/budget/5-endpoints"], {}, endpoint=3)["url"] == "/limited/3"
    request = build_request(SCENARIOS["features/failure-counting/mixed"], {}, fail=True)
    assert request["method"] == "POST" and request["headers"]["x-bench-fail"] == "1"


def _write_results(directory, limited, baseline=None):
    for target, statuses in (("limited", limited), ("baseline", baseline or {"200": 10})):
        (directory / target).mkdir(parents=True, exist_ok=True)
        full = {"200": 0, "401": 0, "429": 0, "503": 0, "other": 0} | statuses
        errors = {"connect": 0, "read": 0, "write": 0, "status": 0, "timeout": 0}
        (directory / target / "run1.json").write_text(json.dumps({"errors": errors, "statuses": full}))


def _context(tmp_path, name, storage="redis"):
    runs, _ = expand(SCENARIOS, Options(scenarios=(name,), storages=(storage,)))
    return {"run": runs[0], "options": Options(duration=60), "directory": tmp_path, "prefix": "bench-x", "redis": None}


def _after(context, name):
    return checks._evaluate(name, "after", checks.AFTER[name], context)


def test_after_the_load_errors_and_rejections_are_caught(tmp_path):
    context = _context(tmp_path, "cost/check/allowed")
    _write_results(tmp_path, {"200": 10})
    assert _after(context, "no-unexpected-errors").status == "PASS"
    assert _after(context, "all-allowed").status == "PASS"
    _write_results(tmp_path, {"200": 10, "429": 2}, {"200": 10, "503": 1})
    assert _after(context, "all-allowed").status == "FAIL"
    result = _after(context, "no-unexpected-errors")
    assert result.status == "FAIL" and '"503": 1' in result.seen


def test_after_the_load_too_many_allowed_is_caught(tmp_path):
    context = _context(tmp_path, "cost/check/rejected")
    _write_results(tmp_path, {"200": 2, "429": 100})
    assert _after(context, "at-most-limit-allowed").status == "PASS"
    _write_results(tmp_path, {"200": 3, "429": 100})
    assert _after(context, "at-most-limit-allowed").status == "FAIL"


def test_storage_checks_are_skipped_on_memory(tmp_path):
    result = _after(_context(tmp_path, "configuration/key-format/short", "memory"), "keys-have-ttls")
    assert result.status == "SKIP" and "in-memory" in result.seen


class FakeRedis:
    def __init__(self, keys):
        self.keys = keys

    def scan_iter(self, match, count):
        return iter(key.encode() for key in self.keys)

    def ttl(self, key):
        return self.keys[key]


@pytest.mark.parametrize(
    ("check", "keys", "status"),
    [
        ("keys-have-ttls", {"bench-x:{a}:r[ip]:h:minute": 60}, "PASS"),
        ("keys-have-ttls", {"bench-x:{a}:r[ip]:h:minute": -1}, "FAIL"),
        ("short-key-form", {"bench-x:{a}:r[ip]:h:minute": 60}, "PASS"),
        ("short-key-form", {"bench-x:{a}:request_based[ip]:h:minute": 60}, "FAIL"),
        ("long-key-form", {"bench-x:{a}:request_based[ip]:h:minute": 60}, "PASS"),
        ("long-key-form", {"bench-x:{a}:r[ip]:h:minute": 60}, "FAIL"),
        ("budget-shared-count", {"bench-x:{budget[bench]}:r[ip]:h:minute": 60}, "PASS"),
        ("budget-shared-count", {"bench-x:{budget[bench]}:r[ip]:h:minute": 60, "bench-x:{c94c}:r[ip]:h:minute": 60}, "FAIL"),
        ("keys-have-ttls", {}, "FAIL"),
    ],
)
def test_storage_checks_catch_wrong_keys(tmp_path, check, keys, status):
    name = "configuration/budget/5-endpoints" if check == "budget-shared-count" else "configuration/key-format/short"
    context = _context(tmp_path, name) | {"redis": lambda: FakeRedis(keys)}
    assert _after(context, check).status == status


def _mutated_session(tmp_path, monkeypatch, name, change):
    session = checks.Session(LocalTarget(), SCENARIOS[name], "memory", tmp_path)
    original = checks.Session.app

    @contextmanager
    def app(self, scenario):
        changed = json.loads(json.dumps(scenario))
        change(changed)
        with original(self, changed) as pair:
            yield pair

    monkeypatch.setattr(checks.Session, "app", app)
    return session


def _raise_limits(scenario):
    for policy in scenario["policies"]:
        policy["rules"] = {window: limit + 1 for window, limit in policy["rules"].items()}


def _forget_part(scenario):
    scenario["policies"][0]["identity"] = scenario["policies"][0]["identity"][:1]


@pytest.mark.parametrize(
    ("name", "check", "change"),
    [
        ("configuration/identity-source/header", "separate-count-per-value", _raise_limits),
        ("configuration/identity-combination/3-parts", "separate-count-per-value", _forget_part),
        ("configuration/policies-rules/3x1", "every-policy-counts", _raise_limits),
        ("features/rate-limit-info/with", "info-counts-down", _raise_limits),
        ("features/failure-counting/mixed", "failures-counted", _raise_limits),
        ("configuration/policies-rules/1x3", "every-rule-counts", _raise_limits),
        ("configuration/exempt/sync-true", "exempt-never-limited", lambda scenario: scenario["limiter"].update(exempt=None)),
        ("configuration/action/lockout", "lock-lasts-its-duration", lambda scenario: scenario["policies"][0]["action"].update(seconds=3)),
    ],
)
def test_checks_catch_an_app_that_behaves_differently(tmp_path, monkeypatch, name, check, change):
    session = _mutated_session(tmp_path, monkeypatch, name, change)
    try:
        result = checks._evaluate(check, "before", checks.BEFORE[check], session)
    finally:
        session.target.close()
    assert result.status == "FAIL", result


def test_checks_pass_on_the_app_as_it_is(tmp_path):
    target = LocalTarget()
    try:
        results = checks.run_before(target, SCENARIOS["features/failure-counting/mixed"], "memory", tmp_path)
    finally:
        target.close()
    assert [(result.check, result.status) for result in results] == [
        ("failures-counted", "PASS"), ("successes-refunded", "PASS"), ("success-resets", "PASS"),
    ]
    assert len(json.loads((tmp_path / "checks.json").read_text())) == 3
