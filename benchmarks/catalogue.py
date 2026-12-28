import copy
import json
import re
from pathlib import Path

CATALOGUE_PATH = Path(__file__).with_name("scenarios.json")

OUTAGES = ("stop", "freeze", "failover")
TARGETS = ("limited", "baseline")
GROUPS = ("cost", "configuration", "features", "load", "correctness", "stability")
STORAGES = ("memory", "redis", "memorystore", "memorystore-tls")
TOOLS = ("wrk", "wrk2")
CALLERS = ("many", "one")
PHASES = ("steady", "idle", "triggered")
ENDPOINT_KINDS = ("plain", "path", "query", "body", "dependency", "failure", "info")
IDENTITY_SOURCES = ("ip", "header", "cookie", "authorization", "path", "query", "body-field", "dependency", "resolver")
RESOLVER_KINDS = ("trivial", "realistic")
ACTION_KINDS = ("reject", "lockout", "random-lockout", "escalating-lockout")
WINDOWS = ("minute", "hour", "day")
MERGED_SECTIONS = ("endpoint", "limiter", "count")

_NAME = re.compile(r"^[a-z]+/[a-z0-9-]+/[a-z0-9-]+$")

_SOURCE_NEEDS_ENDPOINT = {
    "path": "path",
    "query": "query",
    "body-field": "body",
    "dependency": "dependency",
}


class CatalogueError(ValueError):
    pass


def load(path : Path = CATALOGUE_PATH) -> dict[str, dict] :
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    defaults = data["defaults"]
    timing = data["timing"]
    _validate_timing(timing)
    scenarios = {}
    for name, entry in data["scenarios"].items() :
        scenario = _merge(defaults, entry)
        scenario["name"] = name
        scenario["group"] = name.split("/", 1)[0]
        scenario["library_version"] = data["library_version"]
        scenario["timing"] = {**timing["default"], **timing.get(scenario["group"], {})}
        _validate(name, scenario)
        scenarios[name] = scenario
    return scenarios


def select(scenarios : dict[str, dict], names : list[str] | None = None, groups : list[str] | None = None) -> list[dict] :
    for group in groups or () :
        if group not in GROUPS :
            raise CatalogueError(f"unknown group {group!r}; the groups are {', '.join(GROUPS)}")
    for pattern in names or () :
        if not any(_matches(name, pattern) for name in scenarios) :
            raise CatalogueError(f"no scenario named or starting with {pattern!r}")
    chosen = []
    for name, scenario in scenarios.items() :
        if groups and scenario["group"] not in groups :
            continue
        if names and not any(_matches(name, pattern) for pattern in names) :
            continue
        chosen.append(scenario)
    return chosen


def _matches(name : str, pattern : str) -> bool :
    return name == pattern or name.startswith(pattern.rstrip("/") + "/")


def _merge(defaults : dict, entry : dict) -> dict :
    scenario = copy.deepcopy(defaults)
    for key, value in copy.deepcopy(entry).items() :
        if key in MERGED_SECTIONS and isinstance(value, dict) and isinstance(scenario.get(key), dict) :
            scenario[key] = {**scenario[key], **value}
        else :
            scenario[key] = value
    return scenario


def _fail(name : str, problem : str) :
    raise CatalogueError(f"scenario {name!r}: {problem}")


def _validate_timing(timing : dict) -> None :
    if "default" not in timing :
        raise CatalogueError("timing needs a default entry")
    for key, entry in timing.items() :
        if key != "default" and key not in GROUPS :
            raise CatalogueError(f"timing: unknown group {key!r}")
        for field, value in entry.items() :
            if field not in ("warmup_seconds", "run_seconds", "runs") or type(value) is not int or value < (0 if field == "warmup_seconds" else 1) :
                raise CatalogueError(f"timing {key!r}: {field} must be a whole number of seconds or runs, got {value!r}")


def _validate(name : str, scenario : dict) -> None :
    if not _NAME.fullmatch(name) :
        _fail(name, "a name must be group/scenario/variant, in lowercase words joined by hyphens")
    if scenario["group"] not in GROUPS :
        _fail(name, f"unknown group {scenario['group']!r}; the groups are {', '.join(GROUPS)}")
    for key, allowed in (("storages", STORAGES), ("phases", PHASES)) :
        values = scenario[key]
        if not values or any(value not in allowed for value in values) :
            _fail(name, f"{key} must be a non-empty list of {', '.join(allowed)}, got {values!r}")
    if scenario["tool"] not in TOOLS :
        _fail(name, f"tool must be one of {', '.join(TOOLS)}, got {scenario['tool']!r}")
    if "targets" in scenario :
        targets = scenario["targets"]
        if type(targets) is not list or "limited" not in targets or any(target not in TARGETS for target in targets) or len(set(targets)) != len(targets) :
            _fail(name, f"targets must be a list of {', '.join(TARGETS)} that includes limited, got {targets!r}")
    if "outages" in scenario :
        outages = scenario["outages"]
        if type(outages) is not dict or set(outages) != set(scenario["storages"]) or any(not kinds or any(kind not in OUTAGES for kind in kinds) for kinds in outages.values()) :
            _fail(name, f"outages must give each of the scenario's storages a non-empty list of {', '.join(OUTAGES)}, got {outages!r}")
    for entry in scenario.get("exclude", []) :
        if set(entry) != {"storage", "workers", "reason"} or entry["storage"] not in scenario["storages"] or entry["workers"] not in scenario["workers"] or not entry["reason"] :
            _fail(name, f"an exclude entry needs a storage and a worker count of the scenario, and a reason, got {entry!r}")
    if scenario["callers"] not in CALLERS :
        _fail(name, f"callers must be one of {', '.join(CALLERS)}, got {scenario['callers']!r}")
    if not scenario["workers"] or any(type(worker) is not int or worker < 1 for worker in scenario["workers"]) :
        _fail(name, f"workers must be a non-empty list of positive ints, got {scenario['workers']!r}")
    if scenario["tool"] == "wrk" and not scenario["concurrency"] :
        _fail(name, "a wrk scenario needs at least one concurrency level")
    if scenario["tool"] == "wrk2" and not scenario.get("rates") :
        _fail(name, "a wrk2 scenario needs at least one rate")
    if not scenario["checks"] :
        _fail(name, "a scenario needs at least one check")
    kind = scenario["endpoint"]["kind"]
    if kind not in ENDPOINT_KINDS :
        _fail(name, f"unknown endpoint kind {kind!r}")
    policies = scenario["policies"]
    if not 1 <= len(policies) <= 5 :
        _fail(name, f"a scenario needs 1 to 5 policies, got {len(policies)}")
    policy_names = [policy["name"] for policy in policies]
    if len(set(policy_names)) != len(policy_names) :
        _fail(name, f"policy names must be different, got {policy_names!r}")
    for policy in policies :
        _validate_policy(name, policy, kind)
    budget = scenario["budget"]
    if budget is not None and (type(budget.get("endpoints")) is not int or budget["endpoints"] < 1) :
        _fail(name, "a budget needs a positive number of endpoints")
    if scenario["count"]["mode"] not in ("all", "failures") :
        _fail(name, f"count mode must be all or failures, got {scenario['count']['mode']!r}")
    if scenario["limiter"]["exempt"] not in (None, "sync-false", "sync-true", "async-false") :
        _fail(name, f"unknown exempt kind {scenario['limiter']['exempt']!r}")


def _validate_policy(name : str, policy : dict, endpoint_kind : str) -> None :
    if not policy["identity"] or len(policy["identity"]) > 5 :
        _fail(name, f"policy {policy['name']!r} needs 1 to 5 identity parts")
    for part in policy["identity"] :
        source = part["source"]
        if source not in IDENTITY_SOURCES :
            _fail(name, f"policy {policy['name']!r}: unknown identity source {source!r}")
        if source == "resolver" and part.get("kind") not in RESOLVER_KINDS :
            _fail(name, f"policy {policy['name']!r}: a resolver needs kind {' or '.join(RESOLVER_KINDS)}")
        needed = _SOURCE_NEEDS_ENDPOINT.get(source)
        if needed is not None and endpoint_kind != needed :
            _fail(name, f"policy {policy['name']!r}: identity source {source!r} needs endpoint kind {needed!r}, got {endpoint_kind!r}")
    for rules_key in ("rules", "triggered_rules") :
        rules = policy.get(rules_key)
        if rules is None :
            continue
        if not rules or any(window not in WINDOWS or type(limit) is not int or limit < 1 for window, limit in rules.items()) :
            _fail(name, f"policy {policy['name']!r}: {rules_key} must map minute, hour or day to positive ints")
    if policy["action"]["kind"] not in ACTION_KINDS :
        _fail(name, f"policy {policy['name']!r}: unknown action {policy['action']['kind']!r}")
