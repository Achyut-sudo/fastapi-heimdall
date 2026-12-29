import pytest

import catalogue
from orchestrator import __main__ as cli
from orchestrator.matrix import Options, expand

SCENARIOS = catalogue.load()


def paths(options):
    runs, skipped = expand(SCENARIOS, options)
    return [run.path for run in runs], skipped


def test_one_scenario_expands_to_every_combination():
    found, skipped = paths(Options(scenarios=("cost/check/allowed",)))
    assert skipped == []
    assert len(found) == 4 * 2 * 2
    assert "cost/check/allowed/memorystore-tls/w4-c50" in found


def test_the_options_narrow_the_scenario():
    found, _ = paths(Options(scenarios=("cost/check/allowed",), storages=("redis",), workers=(1,), concurrency=(50,)))
    assert found == ["cost/check/allowed/redis/w1-c50"]


def test_an_option_never_widens_a_scenario():
    found, skipped = paths(Options(scenarios=("configuration/key-format/long",), storages=("memorystore",)))
    assert found == []
    assert skipped[0].name == "configuration/key-format/long"
    assert skipped[0].reason == "storages: the scenario runs with memory, redis; the selection asks for memorystore"


def test_a_prefix_selects_every_variant():
    found, _ = paths(Options(scenarios=("configuration/identity-source",), storages=("memory",), concurrency=(1,)))
    assert len(found) == 8
    assert all(path.startswith("configuration/identity-source/") for path in found)


def test_actions_run_both_phases():
    found, _ = paths(Options(scenarios=("configuration/action/lockout",), storages=("redis",), concurrency=(50,)))
    assert found == ["configuration/action/lockout/redis/w1-c50/idle", "configuration/action/lockout/redis/w1-c50/triggered"]


def test_outages_run_each_socket_timeout():
    found, _ = paths(Options(scenarios=("stability/outage/fail-open",), storages=("redis",)))
    assert found == [
        "stability/outage/fail-open/redis/w4-c50/timeout-0.5s/stop",
        "stability/outage/fail-open/redis/w4-c50/timeout-0.5s/freeze",
        "stability/outage/fail-open/redis/w4-c50/timeout-default/stop",
        "stability/outage/fail-open/redis/w4-c50/timeout-default/freeze",
    ]
    found, _ = paths(Options(scenarios=("stability/outage/fail-open",), storages=("memorystore",)))
    assert found == ["stability/outage/fail-open/memorystore/w4-c50/timeout-0.5s/failover", "stability/outage/fail-open/memorystore/w4-c50/timeout-default/failover"]


def test_wrk2_scenarios_use_rates_and_ignore_concurrency():
    found, skipped = paths(Options(scenarios=("load/rate/near-saturation",), storages=("redis",), workers=(1,), concurrency=(50,)))
    assert skipped == []
    assert found == [
        "load/rate/near-saturation/redis/w1-r50",
        "load/rate/near-saturation/redis/w1-r80",
        "load/rate/near-saturation/redis/w1-r95",
    ]


def test_every_result_path_is_unique():
    found, _ = paths(Options())
    assert len(found) == len(set(found))


def test_the_whole_catalogue():
    found, skipped = paths(Options())
    assert [item.name for item in skipped] == ["correctness/exactness/bursts/memory/w4"]
    assert len({path.split("/", 3)[0] for path in found}) == len(catalogue.GROUPS)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (dict(storages=("disk",)), "unknown storage 'disk'"),
        (dict(workers=(0,)), "positive whole numbers"),
        (dict(runs=0), "--runs must be a positive whole number"),
        (dict(duration=0), "--duration must be a positive number of seconds"),
    ],
)
def test_bad_options_are_refused(options, message):
    with pytest.raises(catalogue.CatalogueError, match=message):
        Options(**options)


def test_the_dry_run_lists_runs_and_skips(capsys):
    assert cli.main(["--scenarios", "cost/check/rejected,configuration/key-format", "--storages", "memorystore", "--dry-run"]) == 0
    output = capsys.readouterr().out
    assert output.startswith("2 runs, about")
    assert "cost/check/rejected/memorystore/w1-c1" in output and "cost/check/rejected/memorystore/w1-c50" in output
    assert "2 skipped:" in output and "configuration/key-format/short: storages:" in output


def test_the_cli_reports_mistakes(capsys):
    assert cli.main(["--scenarios", "cost/nothing", "--dry-run"]) == 2
    assert "error: no scenario named or starting with 'cost/nothing'" in capsys.readouterr().err


def test_configuration_runs_are_shorter_than_the_others():
    config = SCENARIOS["configuration/policies-rules/1x1"]["timing"]
    cost = SCENARIOS["cost/check/allowed"]["timing"]
    assert config == {"warmup_seconds": 10, "run_seconds": 30, "runs": 3}
    assert cost == {"warmup_seconds": 30, "run_seconds": 60, "runs": 3}


def test_the_options_override_the_timing():
    runs, _ = expand(SCENARIOS, Options(scenarios=("cost/check/allowed",), storages=("redis",), workers=(1,), concurrency=(1,), runs=1, duration=5))
    assert runs[0].timing(Options(runs=1, duration=5)) == {"warmup_seconds": 30, "run_seconds": 5, "runs": 1}


def test_the_full_run_and_the_sessions():
    runs, _ = expand(SCENARIOS, Options())
    hours = sum(run.estimated_seconds(Options()) for run in runs) / 3600
    assert 20 <= hours <= 21
    per_group = {}
    for run in runs:
        per_group[run.scenario["group"]] = per_group.get(run.scenario["group"], 0) + run.estimated_seconds(Options()) / 3600
    assert max(per_group.values()) < 10


def _timing(name, **options):
    runs, _ = expand(SCENARIOS, Options(scenarios=(name,), **options))
    return runs[0].timing(Options(**options))


def test_the_full_profile_is_the_catalogue_timing():
    assert _timing("cost/check/allowed") == {"warmup_seconds": 30, "run_seconds": 60, "runs": 3}
    assert _timing("configuration/policies-rules/1x1") == {"warmup_seconds": 10, "run_seconds": 30, "runs": 3}


def test_the_half_profile_halves_every_group():
    assert _timing("cost/check/allowed", profile="half") == {"warmup_seconds": 15, "run_seconds": 30, "runs": 3}
    assert _timing("configuration/policies-rules/1x1", profile="half") == {"warmup_seconds": 5, "run_seconds": 15, "runs": 3}


def test_duration_sets_exact_seconds_for_every_group():
    assert _timing("cost/check/allowed", duration=45)["run_seconds"] == 45
    assert _timing("configuration/policies-rules/1x1", duration=45)["run_seconds"] == 45


def test_duration_and_profile_cannot_be_combined():
    with pytest.raises(catalogue.CatalogueError, match="--duration and --profile cannot be combined"):
        Options(duration=45, profile="half")


def test_an_unknown_profile_is_refused():
    with pytest.raises(catalogue.CatalogueError, match="unknown profile 'quarter'"):
        Options(profile="quarter")


def test_an_excluded_combination_is_skipped_with_its_reason():
    found, skipped = paths(Options(scenarios=("correctness/exactness/bursts",)))
    assert "correctness/exactness/bursts/memory/w1-c1000" in found
    assert not any(path.startswith("correctness/exactness/bursts/memory/w4") for path in found)
    assert "correctness/exactness/bursts/redis/w4-c1000" in found
    assert skipped[0].reason.startswith("in-memory storage counts in each worker separately")


def test_the_soak_measures_limited_only():
    runs, _ = expand(SCENARIOS, Options(scenarios=("stability/soak/steady",), storages=("redis",)))
    assert runs[0].targets == ("limited",)
    assert runs[0].estimated_seconds(Options()) == 5 + 30 + 30 + 9 * 300 + 65
    other, _ = expand(SCENARIOS, Options(scenarios=("cost/check/allowed",), storages=("redis",), workers=(1,), concurrency=(1,)))
    assert other[0].targets == ("limited", "baseline")


def test_the_dry_run_as_json(capsys):
    import json
    assert cli.main(["--scenarios", "cost/check/rejected", "--storages", "redis,memorystore", "--dry-run", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["storages"] == ["memorystore", "redis"]
    assert found["runs"] == ["cost/check/rejected/redis/w1-c1", "cost/check/rejected/redis/w1-c50", "cost/check/rejected/memorystore/w1-c1", "cost/check/rejected/memorystore/w1-c50"]
    assert found["seconds"] > 0 and found["skipped"] == []


def test_short_rate_runs_are_skipped_with_the_reason():
    found, skipped = paths(Options(scenarios=("load/rate/near-saturation",), storages=("redis",), workers=(1,), duration=10))
    assert found == []
    assert skipped[0].reason == "rate runs need at least 30 s each (wrk2 calibrates for its first ~10 s); the selection gives 10 s"
    found, skipped = paths(Options(scenarios=("load/rate/near-saturation",), storages=("redis",), workers=(1,), duration=30))
    assert len(found) == 3 and skipped == []
    found, _ = paths(Options(scenarios=("load/rate/near-saturation",), storages=("redis",), workers=(1,), profile="half"))
    assert len(found) == 3


def test_the_soak_is_not_affected_by_the_rate_minimum():
    found, skipped = paths(Options(scenarios=("stability/soak/steady",), storages=("redis",), duration=10))
    assert found == ["stability/soak/steady/redis/w4-r50"] and skipped == []
