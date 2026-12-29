import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from orchestrator.target import Target, TargetError

REQUEST_TIMEOUT = 60


def _call(url : str, body : dict | None = None) -> dict :
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method="GET" if body is None else "POST", headers={"content-type": "application/json"})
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
        self._started = False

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
            _call(f"{control}/health")

    def break_redis(self, kind : str) -> None :
        if kind not in ("stop", "freeze") :
            raise TargetError(f"the cloud target cannot cause a {kind!r} outage yet")
        _call(f"{self.redis_control}/redis/break", {"kind": kind})

    def restore_redis(self, kind : str) -> None :
        _call(f"{self.redis_control}/redis/restore", {"kind": kind})

    def start_app(self, spec_path : Path, workers : int) -> str :
        answer = _call(f"{self.app_control}/app/start", {"spec": json.loads(Path(spec_path).read_text()), "workers": workers})
        self._started = True
        return answer["base_url"]

    def app_failed(self) -> str | None :
        if not self._started :
            return None
        status = _call(f"{self.app_control}/app/status")
        if status["pid"] is not None and not status["running"] :
            return f"exit {status['exit']}: {status['stderr']}"
        return None

    def app_pid(self) -> int :
        status = _call(f"{self.app_control}/app/status")
        if not status["running"] :
            raise TargetError("the app is not running")
        return status["pid"]

    def app_usage(self) -> dict :
        return _call(f"{self.app_control}/app/usage")

    def stop_app(self) -> None :
        if self._started :
            _call(f"{self.app_control}/app/stop", {})
            self._started = False

    def close(self) -> None :
        try :
            self.stop_app()
        except TargetError :
            pass
