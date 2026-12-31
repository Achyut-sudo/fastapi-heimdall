import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from orchestrator import environment
from orchestrator.collect import Sampler, cpu_seconds, process_tree, summarise


class Target:
    name = "fake"

    def __init__(self, redis=None):
        self._redis = redis

    def redis_url(self, storage="redis"):
        return "redis://127.0.0.1:1/0"

    def redis_client(self, storage="redis"):
        if self._redis is None:
            raise ConnectionError("refused")
        return self._redis

    def round_trip_addresses(self, storages):
        return {}

    def app_usage(self):
        return {"processes": 1, "cpu_seconds": 1.0, "rss_kb": 100}


class Redis:
    def info(self, section=None):
        return {"redis_version": "7.4.0", "used_memory": 10, "connected_clients": 1, "instantaneous_ops_per_sec": 5, "used_cpu_sys": 1.0, "used_cpu_user": 2.0}

    def dbsize(self):
        return 3


def test_the_environment_records_versions_and_the_lock():
    found = environment.record("0.1.0", Target(Redis()), set(), True)
    assert found["problems"] == []
    assert found["packages"]["fastapi-heimdall"] == "0.1.0"
    assert "site-packages" in found["library_location"]
    assert found["redis"] == {"redis": {"version": "7.4.0", "url": "redis://127.0.0.1:1/0"}}
    assert len(found["uv_lock_sha256"]) == 64


def test_the_environment_refuses_another_library_version():
    found = environment.record("9.9.9", Target(), set(), False)
    assert found["problems"] == ["fastapi-heimdall 0.1.0 is installed, but the benchmark is for 9.9.9"]


def test_the_environment_refuses_an_unreachable_redis_and_a_missing_tool():
    found = environment.record("0.1.0", Target(), {"no-such-load-tool"}, True)
    assert "no-such-load-tool is needed by the selected runs, but is not installed" in found["problems"]
    assert any(problem.startswith("redis at redis://127.0.0.1:1/0 is not reachable") for problem in found["problems"])


def test_the_suite_uses_its_own_redis_database():
    assert environment._suite_redis_url(Target()) == "redis://127.0.0.1:1/14"


def test_the_location_plugin_stops_a_run_from_elsewhere(tmp_path):
    (tmp_path / "heimdall_location.py").write_text(environment.LOCATION_PLUGIN)
    (tmp_path / "test_nothing.py").write_text("def test_nothing():\n    pass\n")
    env = {**os.environ, "PYTHONPATH": str(tmp_path), "HEIMDALL_EXPECTED_SITE_PACKAGES": str(tmp_path)}
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "heimdall_location", str(tmp_path)],
        cwd=tmp_path, env=env, capture_output=True, text=True,
    )
    assert completed.returncode == 3
    assert "not the installed package" in completed.stdout + completed.stderr


@pytest.mark.parametrize(("text", "seconds"), [("0:01.25", 1.25), ("12:03.50", 723.5), ("01:02:03", 3723.0), ("2-01:00:00", 176400.0)])
def test_cpu_time_is_read_in_the_macos_and_linux_forms(text, seconds):
    assert cpu_seconds(text) == seconds


def test_the_process_tree_includes_children():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
    try:
        assert process_tree(os.getpid())["processes"] >= 2
    finally:
        child.kill()
        child.wait()


def test_the_sampler_writes_samples_and_summarises_them(tmp_path):
    path = tmp_path / "stats1.json"
    with Sampler(Target(Redis()), True, path, interval=0.05):
        pass
    samples = json.loads(path.read_text())["samples"]
    assert len(samples) >= 2 and "app" in samples[0] and "redis" in samples[0]
    rows = [
        {"t": 0, "app": {"cpu_seconds": 0, "rss_kb": 10}, "redis": {"cpu_seconds": 0, "used_memory": 5}},
        {"t": 2, "app": {"cpu_seconds": 3, "rss_kb": 30}, "redis": {"cpu_seconds": 1, "used_memory": 4}},
    ]
    assert summarise(rows) == {
        "app": {"cpu_percent": 150.0, "memory_start": 10, "memory_end": 30, "memory_peak": 30},
        "redis": {"cpu_percent": 50.0, "memory_start": 5, "memory_end": 4, "memory_peak": 5},
    }


def test_a_failed_reading_is_recorded_not_raised(tmp_path):
    path = tmp_path / "stats1.json"
    with Sampler(Target(), False, path, interval=0.05) as sampler:
        sampler.target.app_usage = lambda: 1 / 0
    samples = json.loads(path.read_text())["samples"]
    assert any("app_error" in sample for sample in samples)


def test_a_redis_password_is_never_recorded():
    assert environment._without_password("redis://:s3cret@10.0.0.3:6379/0") == "redis://:***@10.0.0.3:6379/0"
    assert environment._without_password("rediss://user:s3cret@host:6378/0") == "rediss://user:***@host:6378/0"
    assert environment._without_password("redis://10.0.0.3:6379/0") == "redis://10.0.0.3:6379/0"


def test_layer_2_refuses_a_tag_that_is_not_the_release(tmp_path, monkeypatch):
    from app.main import LibraryMismatchError
    assert environment.RELEASE_COMMITS["0.1.0"] == "01057ca8d13a3ee8da43abb6d5946b7b09415511"
    real_run = subprocess.run

    def fake_run(command, **options):
        if command[:2] == ["git", "clone"]:
            (Path(command[-1]) / "tests").mkdir(parents=True)
            return subprocess.CompletedProcess(command, 0, "", "")
        if command[:3] == ["git", "-C", command[2]] and command[3:] == ["rev-parse", "HEAD"]:
            return subprocess.CompletedProcess(command, 0, "1111111111111111111111111111111111111111\n", "")
        return real_run(command, **options)

    monkeypatch.setattr(environment.subprocess, "run", fake_run)
    with pytest.raises(LibraryMismatchError, match="tag v0.1.0 points to 1111111111111111111111111111111111111111, not the release commit 01057ca"):
        environment.fetch_tests("0.1.0", tmp_path)


def test_the_environment_refuses_another_python(monkeypatch):
    monkeypatch.setattr(environment.platform, "python_version", lambda: "3.15.1")
    found = environment.record("0.1.0", Target(), set(), False)
    assert "Python 3.15.1 is running, but the benchmark uses Python 3.14 (benchmarks/.python-version)" in found["problems"]


def test_the_vms_pin_the_same_python():
    assert environment.PYTHON == "3.14"
    assert f"UV_PYTHON={environment.PYTHON}" in (environment.BENCHMARKS / "infra" / "scripts" / "common.sh").read_text()


def test_a_round_trip_is_the_median_time_to_open_a_connection_and_none_when_refused():
    import socket
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(64)
    port = listener.getsockname()[1]
    try:
        measured = environment.connect_ms("127.0.0.1", port, count=5)
    finally:
        listener.close()
    assert measured is not None and 0 <= measured < 100
    assert environment.connect_ms("127.0.0.1", port, count=1) is None


def test_the_cloud_target_measures_the_app_and_every_storage():
    from orchestrator.cloud import CloudTarget
    target = CloudTarget({"app_control": "http://10.8.0.2:9000", "redis_control": "http://10.8.0.3:9000", "storages": {"redis": "redis://10.8.0.3:6379/0", "memorystore-tls": "rediss://:x@10.9.0.4:6378/0"}})
    assert target.round_trip_addresses({"redis", "memorystore-tls"}) == {"app": ("10.8.0.2", 9000), "memorystore-tls": ("10.9.0.4", 6378), "redis": ("10.8.0.3", 6379)}
