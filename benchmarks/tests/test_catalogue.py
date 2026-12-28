import json
import re
from pathlib import Path

import pytest

import catalogue

PLAN = Path(catalogue.__file__).with_name("PLAN.md")


@pytest.fixture(scope="module")
def scenarios():
    return catalogue.load()


def test_every_name_is_group_scenario_variant(scenarios):
    for name in scenarios:
        assert re.fullmatch(r"[a-z]+/[a-z0-9-]+/[a-z0-9-]+", name), name


def test_every_scenario_is_in_one_of_the_six_groups(scenarios):
    assert {scenario["group"] for scenario in scenarios.values()} == set(catalogue.GROUPS)
    for name, scenario in scenarios.items():
        assert name.startswith(scenario["group"] + "/")


def test_the_catalogue_matches_the_plan(scenarios):
    planned = set(re.findall(r"^\| `([a-z]+/[a-z0-9-]+/[a-z0-9-]+)`", PLAN.read_text(encoding="utf-8"), flags=re.M))
    assert planned == set(scenarios), {
        "in the plan only": sorted(planned - set(scenarios)),
        "in scenarios.json only": sorted(set(scenarios) - planned),
    }


def test_the_plan_groups_match(scenarios):
    text = PLAN.read_text(encoding="utf-8")
    groups = text.split("### Groups", 1)[1].split("###", 1)[0]
    assert set(re.findall(r"^\| `([a-z]+)` \|", groups, flags=re.M)) == set(catalogue.GROUPS)


def test_defaults_are_merged(scenarios):
    reference = scenarios["configuration/policies-rules/1x1"]
    assert reference["storages"] == ["memory", "redis"]
    assert reference["endpoint"] == {"kind": "plain"}
    assert reference["limiter"] == {"long_keys": False, "exempt": None}
    long_keys = scenarios["configuration/key-format/long"]
    assert long_keys["limiter"] == {"long_keys": True, "exempt": None}


def test_select_by_prefix_and_group(scenarios):
    sources = catalogue.select(scenarios, names=["configuration/identity-source"])
    assert len(sources) == 8
    assert all(scenario["name"].startswith("configuration/identity-source/") for scenario in sources)
    exact = catalogue.select(scenarios, names=["cost/check/allowed"])
    assert [scenario["name"] for scenario in exact] == ["cost/check/allowed"]
    groups = catalogue.select(scenarios, groups=["cost", "correctness"])
    assert {scenario["group"] for scenario in groups} == {"cost", "correctness"}
    assert len(catalogue.select(scenarios)) == len(scenarios)


def test_select_refuses_unknown_names_and_groups(scenarios):
    with pytest.raises(catalogue.CatalogueError, match="no scenario named or starting with 'cost/nothing'"):
        catalogue.select(scenarios, names=["cost/nothing"])
    with pytest.raises(catalogue.CatalogueError, match="unknown group 'speed'"):
        catalogue.select(scenarios, groups=["speed"])


def test_a_prefix_does_not_match_a_longer_word(scenarios):
    with pytest.raises(catalogue.CatalogueError, match="no scenario named or starting with 'cost/check/allow'"):
        catalogue.select(scenarios, names=["cost/check/allow"])


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda s: s.update({"configuration/Bad/x": {}}), "a name must be group/scenario/variant"),
        (lambda s: s.update({"speed/x/y": {}}), "unknown group 'speed'"),
        (lambda s: s["cost/check/allowed"].update({"storages": ["disk"]}), "storages must be a non-empty list"),
        (lambda s: s["cost/check/allowed"].update({"workers": [0]}), "workers must be a non-empty list of positive ints"),
        (lambda s: s["cost/check/allowed"].update({"tool": "oha"}), "tool must be one of wrk, wrk2"),
        (lambda s: s["configuration/identity-source/path"].update({"endpoint": {"kind": "plain"}}), "needs endpoint kind 'path'"),
        (lambda s: s["cost/check/allowed"].update({"policies": []}), "needs 1 to 5 policies"),
        (lambda s: s["cost/check/allowed"].update({"exclude": [{"storage": "memory", "workers": 8, "reason": "x"}]}), "an exclude entry needs"),
        (lambda s: s["stability/outage/fail-open"]["outages"].update({"redis": ["unplug"]}), "outages must give each"),
        (lambda s: s["cost/check/allowed"].update({"targets": ["baseline"]}), "targets must be a list"),
        (lambda s: s["stability/outage/fail-open"]["outages"].pop("memorystore"), "outages must give each"),
        (lambda s: s["cost/check/allowed"].update({"exclude": [{"storage": "memory", "workers": 1, "reason": ""}]}), "an exclude entry needs"),
    ],
)
def test_mistakes_are_refused(tmp_path, change, message):
    data = json.loads(catalogue.CATALOGUE_PATH.read_text(encoding="utf-8"))
    change(data["scenarios"])
    path = tmp_path / "scenarios.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(catalogue.CatalogueError, match=message):
        catalogue.load(path)
