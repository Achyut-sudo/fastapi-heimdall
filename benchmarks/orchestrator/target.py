import json
import os
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path

BENCHMARKS = Path(__file__).resolve().parent.parent
LOAD_TIMEOUT_SECONDS = 10


class TargetError(RuntimeError):
    pass


class Target :

    name = "target"

    def app_failed(self) -> str | None :
        return None

    def tool_missing(self, tool : str) -> str | None :
        if shutil.which(tool) is None :
            return f"{tool} is not installed on this machine"
        return None

    def round_trip_addresses(self, storages : set[str]) -> dict[str, tuple[str, int]] :
        from urllib.parse import urlsplit
        found = {}
        for storage in sorted(storages) :
            parts = urlsplit(self.redis_url(storage))
            found[storage] = (parts.hostname, parts.port or 6379)
        return found

    def redis_client(self, storage : str = "redis") :
        import redis
        return redis.Redis.from_url(self.redis_url(storage))

    def flush_redis(self, storage : str = "redis") -> None :
        self.redis_client(storage).flushall()

    def health(self, base_url : str, expected : dict, timeout : float = 30.0) -> dict :
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline :
            failure = self.app_failed()
            if failure is not None :
                raise TargetError(f"the app stopped while starting: {failure}")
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

    def load_command(self, tool : str, base_url : str, connections : int, seconds : int, rate : float | None = None) -> list[str] :
        threads = max(1, min(connections, os.cpu_count() or 1, 4))
        command = [tool, f"-t{threads}", f"-c{connections}", f"-d{seconds}s", "-s", str(BENCHMARKS / "loadgen" / "bench.lua")]
        if rate is not None :
            command += [f"-R{max(1, round(rate))}"]
        return command + ["--timeout", f"{LOAD_TIMEOUT_SECONDS}s", "--latency", base_url]
