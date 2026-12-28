import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BENCHMARKS = Path(__file__).resolve().parent.parent
REDIS_CONTAINER = "heimdall-bench-redis"
REDIS_PORT = 6399
REDIS_IMAGE = "redis:7.4"
UNAVAILABLE_STORAGES = {
    "memorystore": "Memorystore exists only in Google Cloud",
    "memorystore-tls": "Memorystore exists only in Google Cloud",
}


class TargetError(RuntimeError):
    pass


def _free_port() -> int :
    with socket.socket() as sock :
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _docker(*args : str, check : bool = True) -> subprocess.CompletedProcess :
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check)


class LocalTarget :

    name = "local"

    def __init__(self) :
        self._app = None
        self._port = None
        self._owns_redis = False

    def unavailable(self, storage : str) -> str | None :
        if storage in UNAVAILABLE_STORAGES :
            return UNAVAILABLE_STORAGES[storage]
        if storage == "redis" and shutil.which("docker") is None :
            return "docker is not installed, so there is no local Redis"
        return None

    def tool_missing(self, tool : str) -> str | None :
        if shutil.which(tool) is None :
            return f"{tool} is not installed on this machine"
        return None

    def redis_url(self) -> str :
        return f"redis://127.0.0.1:{REDIS_PORT}/0"

    def redis_client(self) :
        import redis
        return redis.Redis.from_url(self.redis_url())

    def start_redis(self) -> None :
        self._owns_redis = True
        running = _docker("ps", "--filter", f"name=^{REDIS_CONTAINER}$", "--format", "{{.Names}}").stdout.strip()
        if running != REDIS_CONTAINER :
            _docker("rm", "-f", REDIS_CONTAINER, check=False)
            _docker(
                "run", "-d", "--rm", "--name", REDIS_CONTAINER, "-p", f"127.0.0.1:{REDIS_PORT}:6379",
                REDIS_IMAGE, "redis-server", "--save", "", "--appendonly", "no",
            )
        self._wait_for_redis()

    def _wait_for_redis(self) -> None :
        for _ in range(100) :
            if _docker("exec", REDIS_CONTAINER, "redis-cli", "ping", check=False).stdout.strip() == "PONG" :
                return
            time.sleep(0.1)
        raise TargetError(f"the {REDIS_CONTAINER} container did not answer PING")

    def break_redis(self, kind : str) -> None :
        match kind :
            case "stop" :
                _docker("stop", "-t", "1", REDIS_CONTAINER)
            case "freeze" :
                _docker("pause", REDIS_CONTAINER)
            case _ :
                raise TargetError(f"the local target cannot cause a {kind!r} outage")

    def restore_redis(self, kind : str) -> None :
        match kind :
            case "stop" :
                self.start_redis()
            case "freeze" :
                _docker("unpause", REDIS_CONTAINER)
                self._wait_for_redis()
            case _ :
                raise TargetError(f"the local target cannot end a {kind!r} outage")

    def flush_redis(self) -> None :
        _docker("exec", REDIS_CONTAINER, "redis-cli", "FLUSHALL")

    def stop_redis(self) -> None :
        _docker("rm", "-f", REDIS_CONTAINER, check=False)

    def start_app(self, spec_path : Path, workers : int) -> str :
        self.stop_app()
        self._port = _free_port()
        self._app = subprocess.Popen(
            [
                sys.executable, "-m", "uvicorn", "--factory", "app.main:create_app_from_env",
                "--host", "127.0.0.1", "--port", str(self._port), "--workers", str(workers),
                "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1",
                "--log-level", "warning", "--no-access-log",
            ],
            cwd=BENCHMARKS,
            env={**os.environ, "BENCH_SPEC": str(spec_path)},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        return f"http://127.0.0.1:{self._port}"

    def health(self, base_url : str, expected : dict, timeout : float = 30.0) -> dict :
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline :
            if self._app is not None and self._app.poll() is not None :
                raise TargetError(f"the app stopped while starting: {self._app.stderr.read()[-2000:]}")
            try :
                with urllib.request.urlopen(f"{base_url}/health", timeout=1) as response :
                    health = json.loads(response.read())
            except (urllib.error.URLError, ConnectionError, TimeoutError) :
                time.sleep(0.1)
                continue
            wrong = {key: (value, health.get(key)) for key, value in expected.items() if health.get(key) != value}
            if wrong :
                raise TargetError(f"the app reports the wrong setup (expected, reported): {wrong}")
            return health
        raise TargetError(f"the app did not answer /health within {timeout:.0f} seconds")

    def app_pid(self) -> int :
        if self._app is None :
            raise TargetError("the app is not running")
        return self._app.pid

    def app_usage(self) -> dict :
        from orchestrator.collect import process_tree
        if self._app is None :
            raise TargetError("the app is not running")
        return process_tree(self._app.pid)

    def stop_app(self) -> None :
        if self._app is None :
            return
        self._app.terminate()
        try :
            self._app.wait(timeout=15)
        except subprocess.TimeoutExpired :
            self._app.kill()
            self._app.wait()
        self._app = None

    def load_command(self, tool : str, base_url : str, connections : int, seconds : int, rate : float | None = None) -> list[str] :
        threads = max(1, min(connections, os.cpu_count() or 1, 4))
        command = [tool, f"-t{threads}", f"-c{connections}", f"-d{seconds}s", "-s", str(BENCHMARKS / "loadgen" / "bench.lua")]
        if rate is not None :
            command += [f"-R{max(1, round(rate))}"]
        return command + ["--latency", base_url]

    def close(self) -> None :
        self.stop_app()
        if not self._owns_redis :
            return
        self._owns_redis = False
        if _docker("ps", "-a", "--filter", f"name=^{REDIS_CONTAINER}$", "--filter", "status=paused", "--format", "{{.Names}}", check=False).stdout.strip() :
            _docker("unpause", REDIS_CONTAINER, check=False)
        self.stop_redis()
