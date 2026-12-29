import json
import threading
import urllib.error
import urllib.request

import pytest

from control.service import AppRole, RedisRole, RequestError, serve
from orchestrator import runner
from orchestrator.cloud import CloudTarget
from orchestrator.sync import make_sync
from orchestrator.target import TargetError


class FakeRole:
    role = "fake"

    def __init__(self):
        self.calls = []

    def echo(self, body):
        self.calls.append(body)
        return {"got": body}

    def refuse(self, body):
        raise RequestError("not like that")

    def crash(self):
        raise RuntimeError("boom")

    def routes(self):
        return {("POST", "/echo"): self.echo, ("POST", "/refuse"): self.refuse, ("GET", "/crash"): self.crash}


@pytest.fixture
def server():
    role = FakeRole()
    httpd = serve(role, "127.0.0.1", 0, None)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield role, f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _request(url, body=None, raw=None):
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    request = urllib.request.Request(url, data=data, method="GET" if data is None else "POST")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_the_service_answers_its_routes_and_nothing_else(server):
    role, base = server
    assert _request(f"{base}/health") == (200, {"role": "fake"})
    assert _request(f"{base}/echo", {"a": 1}) == (200, {"got": {"a": 1}})
    assert _request(f"{base}/nothing")[0] == 404
    assert _request(f"{base}/echo")[0] == 404


def test_the_service_refuses_bad_bodies_and_reports_crashes(server):
    _, base = server
    assert _request(f"{base}/refuse", {}) == (400, {"error": "not like that"})
    assert _request(f"{base}/echo", raw=b"not json")[0] == 400
    assert _request(f"{base}/echo", raw=b"[1, 2]") == (400, {"error": "the body must be a JSON object"})
    assert _request(f"{base}/crash") == (500, {"error": "RuntimeError: boom"})


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"spec": "x", "workers": 1}, "spec must be a JSON object"),
        ({"spec": {}, "workers": 0}, "workers must be a whole number"),
        ({"spec": {}, "workers": 65}, "workers must be a whole number"),
        ({"spec": {}, "workers": "4"}, "workers must be a whole number"),
    ],
)
def test_the_app_role_checks_its_input(tmp_path, body, message):
    with pytest.raises(RequestError, match=message):
        AppRole("127.0.0.1", 8000, "127.0.0.1", tmp_path).start(body)


def test_the_app_role_reports_no_app_before_a_start(tmp_path):
    role = AppRole("127.0.0.1", 8000, "127.0.0.1", tmp_path)
    assert role.status() == {"running": False, "pid": None, "exit": None, "stderr": ""}
    with pytest.raises(RequestError, match="the app is not running"):
        role.usage()


def test_the_redis_role_checks_its_backend_and_its_outage_kinds():
    with pytest.raises(ValueError, match="systemd:<service> or docker:<container>"):
        RedisRole("kubernetes:redis", "redis://x")
    with pytest.raises(ValueError):
        RedisRole("systemd:", "redis://x")
    role = RedisRole("systemd:redis-server", "redis://x")
    with pytest.raises(RequestError, match="kind must be one of stop, freeze"):
        role.break_({"kind": "unplug"})


def test_the_redis_role_runs_the_right_commands(monkeypatch):
    commands = []
    role = RedisRole("systemd:redis-server", "redis://x")
    monkeypatch.setattr(role, "_run", lambda *command: commands.append(command) or "4242")
    monkeypatch.setattr(role, "_wait_for_redis", lambda: commands.append(("wait",)))
    role.break_({"kind": "stop"})
    role.restore({"kind": "stop"})
    role.break_({"kind": "freeze"})
    role.restore({"kind": "freeze"})
    show = ("/usr/bin/systemctl", "show", "--property", "MainPID", "--value", "redis-server")
    assert commands == [
        ("sudo", "-n", "/usr/bin/systemctl", "stop", "redis-server"),
        ("sudo", "-n", "/usr/bin/systemctl", "start", "redis-server"), ("wait",),
        show, ("sudo", "-n", "-u", "redis", "/usr/bin/kill", "-STOP", "4242"),
        show, ("sudo", "-n", "-u", "redis", "/usr/bin/kill", "-CONT", "4242"), ("wait",),
    ]


CONFIG = {"app_control": "http://127.0.0.1:1", "redis_control": "http://127.0.0.1:1", "storages": {"redis": "redis://10.0.0.3:6379/0"}}


def test_the_cloud_target_knows_its_storages():
    target = CloudTarget(CONFIG)
    assert target.unavailable("memory") is None and target.unavailable("redis") is None
    assert target.unavailable("memorystore") == "this cloud set-up has no memorystore"
    assert target.redis_url("redis") == "redis://10.0.0.3:6379/0"
    with pytest.raises(TargetError, match="no memorystore"):
        target.redis_url("memorystore")
    with pytest.raises(TargetError, match="lacks app_control, redis_control"):
        CloudTarget({"storages": {}})


def test_the_cloud_target_reports_what_the_service_answered(server):
    _, base = server
    target = CloudTarget(CONFIG | {"redis_control": base})
    with pytest.raises(TargetError, match="answered 404"):
        target.break_redis("stop")
    with pytest.raises(TargetError, match="no Memorystore instance for memorystore"):
        target.break_redis("failover", "memorystore")
    with pytest.raises(TargetError, match="a stop outage needs our own Redis"):
        target.break_redis("stop", "memorystore")
    with pytest.raises(TargetError, match="failed"):
        CloudTarget(CONFIG).restore_redis("stop")


def test_the_results_are_copied_to_a_folder(tmp_path):
    results = tmp_path / "results"
    (results / "a").mkdir(parents=True)
    (results / "a" / "run1.json").write_text("{}")
    sync = make_sync(str(tmp_path / "bucket"))
    assert sync(results) is None
    assert (tmp_path / "bucket" / "a" / "run1.json").read_text() == "{}"
    assert make_sync(None) is None


def test_the_results_go_to_a_bucket_with_gcloud(tmp_path, monkeypatch):
    import subprocess
    seen = []
    monkeypatch.setattr(subprocess, "run", lambda command, **options: seen.append(command) or subprocess.CompletedProcess(command, 1, "", "denied"))
    problem = make_sync("gs://bench-bucket/results")(tmp_path)
    assert seen == [["gcloud", "storage", "rsync", "--recursive", str(tmp_path), "gs://bench-bucket/results"]]
    assert problem == "gcloud storage rsync failed: denied"


def test_the_status_file_shows_progress(tmp_path):
    outcome = runner.Outcome(completed=["a"], failed=[("b", "x")])
    runner.write_status(tmp_path, "running", outcome, 5, "c")
    status = json.loads((tmp_path / "status.json").read_text())
    assert {key: status[key] for key in ("state", "total", "completed", "failed", "current")} == {"state": "running", "total": 5, "completed": 1, "failed": 1, "current": "c"}


def test_a_failover_is_started_then_waited_for(monkeypatch):
    calls = []
    answers = iter([
        {"name": "projects/p/locations/r/operations/op1"},
        {"done": False},
        {"done": True},
        {"state": "UPDATING"},
        {"state": "READY"},
    ])

    def google(self, path, body=None):
        calls.append((path, body))
        return next(answers)

    monkeypatch.setattr(CloudTarget, "_google", google)
    monkeypatch.setattr("orchestrator.cloud.time.sleep", lambda seconds: None)
    target = CloudTarget(CONFIG | {"memorystore_instances": {"memorystore": "projects/p/locations/r/instances/i"}})
    target.break_redis("failover", "memorystore")
    target.restore_redis("failover", "memorystore")
    assert calls == [
        ("projects/p/locations/r/instances/i:failover", {"dataProtectionMode": "LIMITED_DATA_LOSS"}),
        ("projects/p/locations/r/operations/op1", None),
        ("projects/p/locations/r/operations/op1", None),
        ("projects/p/locations/r/instances/i", None),
        ("projects/p/locations/r/instances/i", None),
    ]


def test_a_failed_failover_is_reported(monkeypatch):
    answers = iter([{"name": "op"}, {"done": True, "error": {"message": "nope"}}])
    monkeypatch.setattr(CloudTarget, "_google", lambda self, path, body=None: next(answers))
    target = CloudTarget(CONFIG | {"memorystore_instances": {"memorystore": "i"}})
    target.break_redis("failover", "memorystore")
    with pytest.raises(TargetError, match="the failover failed"):
        target.restore_redis("failover", "memorystore")


def test_with_a_token_every_call_needs_it():
    role = FakeRole()
    httpd = serve(role, "127.0.0.1", 0, "s3cret-token")
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        assert _request(f"{base}/health") == (401, {"error": "a valid token is required"})
        assert _request(f"{base}/echo", {"a": 1})[0] == 401 and role.calls == []
        target = CloudTarget(CONFIG | {"app_control": base, "redis_control": base, "control_token": "wrong"})
        with pytest.raises(TargetError, match="answered 401"):
            target._control(f"{base}/health")
        target = CloudTarget(CONFIG | {"app_control": base, "redis_control": base, "control_token": "s3cret-token"})
        assert target._control(f"{base}/health") == {"role": "fake"}
        assert target._control(f"{base}/echo", {"a": 1}) == {"got": {"a": 1}} and role.calls == [{"a": 1}]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_the_control_service_refuses_to_start_without_a_token(monkeypatch):
    from control import __main__ as control_main
    monkeypatch.delenv("HEIMDALL_CONTROL_TOKEN", raising=False)
    with pytest.raises(SystemExit):
        control_main.main(["--role", "app", "--listen", "127.0.0.1:0", "--app-host", "127.0.0.1", "--trusted-proxy", "127.0.0.1"])
