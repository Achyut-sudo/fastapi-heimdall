import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from orchestrator.target import Target, TargetError

REQUEST_TIMEOUT = 60
METADATA_TOKEN = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
REDIS_API = "https://redis.googleapis.com/v1"
FAILOVER_TIMEOUT = 900


def _call(url : str, body : dict | None = None, headers : dict | None = None) -> dict :
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method="GET" if body is None else "POST", headers={"content-type": "application/json", **(headers or {})})
    try :
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response :
            return json.loads(response.read())
    except urllib.error.HTTPError as error :
        detail = json.loads(error.read() or b"{}").get("error", "")
        raise TargetError(f"{request.method} {url} answered {error.code}: {detail}") from None
    except (urllib.error.URLError, ConnectionError, TimeoutError) as error :
        raise TargetError(f"{request.method} {url} failed: {error}") from None


class CloudTarget(Target) :

    name = "cloud"

    def __init__(self, config : dict) :
        missing = {"app_control", "redis_control", "storages"} - set(config)
        if missing :
            raise TargetError(f"the cloud configuration lacks {', '.join(sorted(missing))}")
        self.app_control = config["app_control"].rstrip("/")
        self.redis_control = config["redis_control"].rstrip("/")
        self.storages = dict(config["storages"])
        self.memorystore_instances = dict(config.get("memorystore_instances", {}))
        self._control_headers = {"authorization": f"Bearer {config['control_token']}"} if config.get("control_token") else {}
        self._started = False
        self._failover = None
        self._failover_result = None

    @classmethod
    def from_file(cls, path : Path) -> "CloudTarget" :
        return cls(json.loads(Path(path).read_text()))

    def unavailable(self, storage : str) -> str | None :
        if storage != "memory" and storage not in self.storages :
            return f"this cloud set-up has no {storage}"
        return None

    def redis_url(self, storage : str = "redis") -> str :
        if storage not in self.storages :
            raise TargetError(f"this cloud set-up has no {storage}")
        return self.storages[storage]

    def round_trip_addresses(self, storages : set[str]) -> dict[str, tuple[str, int]] :
        from urllib.parse import urlsplit
        parts = urlsplit(self.app_control)
        return {"app": (parts.hostname, parts.port)} | super().round_trip_addresses(storages)

    def start_redis(self, timeout : float = 120.0) -> None :
        for storage in self.storages :
            deadline = time.monotonic() + timeout
            while True :
                try :
                    if self.redis_client(storage).ping() :
                        break
                except Exception as error :
                    if time.monotonic() > deadline :
                        raise TargetError(f"{storage} did not answer PING within {timeout:.0f} seconds: {error}") from None
                    time.sleep(1)
        for control in (self.app_control, self.redis_control) :
            self._control(f"{control}/health")

    def _control(self, url : str, body : dict | None = None) -> dict :
        return _call(url, body, self._control_headers)

    def _google(self, path : str, body : dict | None = None) -> dict :
        request = urllib.request.Request(METADATA_TOKEN, headers={"Metadata-Flavor": "Google"})
        try :
            with urllib.request.urlopen(request, timeout=10) as response :
                token = json.loads(response.read())["access_token"]
        except (urllib.error.URLError, ConnectionError, TimeoutError) as error :
            raise TargetError(f"no Google credentials on this machine: {error}") from None
        return _call(f"{REDIS_API}/{path}", body, {"authorization": f"Bearer {token}"})

    def break_redis(self, kind : str, storage : str = "redis") -> None :
        if kind in ("stop", "freeze") :
            if storage != "redis" :
                raise TargetError(f"a {kind} outage needs our own Redis, not {storage}")
            self._control(f"{self.redis_control}/redis/break", {"kind": kind})
            return
        if kind != "failover" :
            raise TargetError(f"the cloud target cannot cause a {kind!r} outage")
        instance = self.memorystore_instances.get(storage)
        if instance is None :
            raise TargetError(f"this cloud set-up has no Memorystore instance for {storage}")
        operation = self._google(f"{instance}:failover", {"dataProtectionMode": "LIMITED_DATA_LOSS"})
        self._failover = operation["name"]
        self._failover_result = None

    def failover_done(self) -> bool :
        if self._failover is None :
            raise TargetError("no failover is in progress")
        if self._failover_result is None :
            operation = self._google(self._failover)
            if operation.get("done") :
                self._failover_result = operation
        return self._failover_result is not None

    def restore_redis(self, kind : str, storage : str = "redis", timeout : float = FAILOVER_TIMEOUT) -> None :
        if kind != "failover" :
            self._control(f"{self.redis_control}/redis/restore", {"kind": kind})
            return
        if self._failover is None :
            raise TargetError("no failover is in progress")
        deadline = time.monotonic() + timeout
        while not self.failover_done() :
            if time.monotonic() > deadline :
                raise TargetError(f"the failover did not finish within {timeout:.0f} seconds")
            time.sleep(5)
        operation = self._failover_result
        self._failover = None
        self._failover_result = None
        if "error" in operation :
            raise TargetError(f"the failover failed: {operation['error']}")
        while self._google(self.memorystore_instances[storage]).get("state") != "READY" :
            if time.monotonic() > deadline :
                raise TargetError(f"{storage} was not READY within {timeout:.0f} seconds after the failover")
            time.sleep(5)

    def start_app(self, spec_path : Path, workers : int) -> str :
        answer = self._control(f"{self.app_control}/app/start", {"spec": json.loads(Path(spec_path).read_text()), "workers": workers})
        self._started = True
        return answer["base_url"]

    def app_failed(self) -> str | None :
        if not self._started :
            return None
        status = self._control(f"{self.app_control}/app/status")
        if status["pid"] is not None and not status["running"] :
            return f"exit {status['exit']}: {status['stderr']}"
        return None

    def app_pid(self) -> int :
        status = self._control(f"{self.app_control}/app/status")
        if not status["running"] :
            raise TargetError("the app is not running")
        return status["pid"]

    def app_usage(self) -> dict :
        return self._control(f"{self.app_control}/app/usage")

    def app_log(self, offset : int) -> dict :
        return self._control(f"{self.app_control}/app/log", {"offset": offset})

    def app_network(self) -> dict :
        return self._control(f"{self.app_control}/app/network")

    def stop_app(self) -> None :
        if self._started :
            self._control(f"{self.app_control}/app/stop", {})
            self._started = False

    def close(self) -> None :
        try :
            self.stop_app()
        except TargetError :
            pass
