import hmac
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from orchestrator.collect import process_tree, tcp_counters

BENCHMARKS = Path(__file__).resolve().parent.parent
MAX_BODY = 1_000_000
MAX_WORKERS = 64
OUTAGES = ("stop", "freeze")


class RequestError(ValueError) :
    pass


class AppRole :

    role = "app"

    def __init__(self, host : str, port : int, trusted_proxy : str, work : Path) :
        self.host = host
        self.port = port
        self.trusted_proxy = trusted_proxy
        self.work = work
        self._process = None
        self._stderr = None
        self._lock = threading.Lock()

    def _stop(self) -> None :
        if self._stderr is not None :
            self._stderr.close()
            self._stderr = None
        if self._process is None :
            return
        if self._process.poll() is None :
            self._process.terminate()
            try :
                self._process.wait(timeout=15)
            except subprocess.TimeoutExpired :
                self._process.kill()
                self._process.wait()
        self._process = None

    def start(self, body : dict) -> dict :
        spec, workers = body.get("spec"), body.get("workers")
        if type(spec) is not dict :
            raise RequestError("spec must be a JSON object")
        if type(workers) is not int or not 1 <= workers <= MAX_WORKERS :
            raise RequestError(f"workers must be a whole number from 1 to {MAX_WORKERS}")
        with self._lock :
            self._stop()
            self.work.mkdir(parents=True, exist_ok=True)
            spec_path = self.work / "spec.json"
            spec_path.write_text(json.dumps(spec))
            self._stderr = (self.work / "app.stderr").open("w")
            self._process = subprocess.Popen(
                [
                    sys.executable, "-m", "uvicorn", "--factory", "app.main:create_app_from_env",
                    "--host", self.host, "--port", str(self.port), "--workers", str(workers),
                    "--proxy-headers", "--forwarded-allow-ips", self.trusted_proxy,
                    "--log-level", "warning", "--no-access-log",
                ],
                cwd=BENCHMARKS,
                env={"PATH": "/usr/local/bin:/usr/bin:/bin", "BENCH_SPEC": str(spec_path)},
                stdout=subprocess.DEVNULL,
                stderr=self._stderr,
            )
            return {"pid": self._process.pid, "base_url": f"http://{self.host}:{self.port}"}

    def stop(self, body : dict) -> dict :
        with self._lock :
            self._stop()
        return {"stopped": True}

    def status(self) -> dict :
        process = self._process
        if process is None :
            return {"running": False, "pid": None, "exit": None, "stderr": ""}
        code = process.poll()
        stderr = (self.work / "app.stderr").read_text()[-2000:] if code is not None else ""
        return {"running": code is None, "pid": process.pid, "exit": code, "stderr": stderr}

    def log(self, body : dict) -> dict :
        offset = body.get("offset", 0)
        if type(offset) is not int or offset < 0 :
            raise RequestError("offset must be a whole number of bytes")
        path = self.work / "app.stderr"
        data = path.read_bytes() if path.exists() else b""
        return {"size": len(data), "text": data[offset:][-65536:].decode(errors="replace")}

    def network(self) -> dict :
        completed = subprocess.run(["ss", "-s"], capture_output=True, text=True)
        return {"tcp": tcp_counters(), "ss": completed.stdout.strip()}

    def usage(self) -> dict :
        process = self._process
        if process is None or process.poll() is not None :
            raise RequestError("the app is not running")
        return process_tree(process.pid)

    def routes(self) :
        return {
            ("POST", "/app/start"): self.start, ("POST", "/app/stop"): self.stop, ("GET", "/app/status"): self.status,
            ("GET", "/app/usage"): self.usage, ("POST", "/app/log"): self.log, ("GET", "/app/network"): self.network,
        }


class RedisRole :

    role = "redis"

    def __init__(self, backend : str, redis_url : str) :
        kind, _, name = backend.partition(":")
        if kind not in ("systemd", "docker") or not name :
            raise ValueError(f"the Redis backend must be systemd:<service> or docker:<container>, got {backend!r}")
        self.kind = kind
        self.name = name
        self.redis_url = redis_url
        self._lock = threading.Lock()

    def _run(self, *command : str) -> str :
        completed = subprocess.run(list(command), capture_output=True, text=True)
        if completed.returncode != 0 :
            raise RuntimeError(f"{command[0]} failed: {completed.stderr.strip()[-500:]}")
        return completed.stdout.strip()

    def _main_pid(self) -> str :
        pid = self._run("/usr/bin/systemctl", "show", "--property", "MainPID", "--value", self.name)
        if not pid.isdigit() or pid == "0" :
            raise RuntimeError(f"{self.name} has no running process")
        return pid

    def _wait_for_redis(self, timeout : float = 30.0) -> None :
        import redis
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline :
            try :
                if redis.Redis.from_url(self.redis_url, socket_timeout=1, socket_connect_timeout=1).ping() :
                    return
            except redis.RedisError :
                time.sleep(0.1)
        raise RuntimeError(f"Redis did not answer PING within {timeout:.0f} seconds")

    def _kind(self, body : dict) -> str :
        kind = body.get("kind")
        if kind not in OUTAGES :
            raise RequestError(f"kind must be one of {', '.join(OUTAGES)}, got {kind!r}")
        return kind

    def break_(self, body : dict) -> dict :
        kind = self._kind(body)
        with self._lock :
            if self.kind == "systemd" :
                if kind == "stop" :
                    self._run("sudo", "-n", "/usr/bin/systemctl", "stop", self.name)
                else :
                    self._run("sudo", "-n", "-u", "redis", "/usr/bin/kill", "-STOP", self._main_pid())
            else :
                self._run("docker", "stop", "-t", "1", self.name) if kind == "stop" else self._run("docker", "pause", self.name)
        return {"broken": kind}

    def restore(self, body : dict) -> dict :
        kind = self._kind(body)
        with self._lock :
            if self.kind == "systemd" :
                if kind == "stop" :
                    self._run("sudo", "-n", "/usr/bin/systemctl", "start", self.name)
                else :
                    self._run("sudo", "-n", "-u", "redis", "/usr/bin/kill", "-CONT", self._main_pid())
            else :
                self._run("docker", "start", self.name) if kind == "stop" else self._run("docker", "unpause", self.name)
            self._wait_for_redis()
        return {"restored": kind}

    def routes(self) :
        return {("POST", "/redis/break"): self.break_, ("POST", "/redis/restore"): self.restore}


def make_handler(role, token : str | None) :
    routes = {("GET", "/health"): lambda : {"role": role.role}, **role.routes()}
    expected = f"Bearer {token}".encode() if token else None

    class Handler(BaseHTTPRequestHandler) :

        def _answer(self, status : int, data : dict) -> None :
            body = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _handle(self, method : str) -> None :
            if expected is not None and not hmac.compare_digest(self.headers.get("authorization", "").encode(), expected) :
                self._answer(401, {"error": "a valid token is required"})
                return
            route = routes.get((method, self.path))
            if route is None :
                self._answer(404, {"error": f"no {method} {self.path}"})
                return
            try :
                if method == "POST" :
                    length = int(self.headers.get("content-length") or 0)
                    if length > MAX_BODY :
                        raise RequestError(f"the body is larger than {MAX_BODY} bytes")
                    body = json.loads(self.rfile.read(length) or b"{}")
                    if type(body) is not dict :
                        raise RequestError("the body must be a JSON object")
                    self._answer(200, route(body))
                else :
                    self._answer(200, route())
            except (RequestError, json.JSONDecodeError) as error :
                self._answer(400, {"error": str(error)})
            except Exception as error :
                self._answer(500, {"error": f"{type(error).__name__}: {error}"})

        def do_GET(self) :
            self._handle("GET")

        def do_POST(self) :
            self._handle("POST")

        def log_message(self, format, *args) :
            pass

    return Handler


def serve(role, host : str, port : int, token : str | None) -> ThreadingHTTPServer :
    return ThreadingHTTPServer((host, port), make_handler(role, token))
