import json
import subprocess
import threading
import time
from pathlib import Path

REDIS_FIELDS = ("used_memory", "connected_clients", "instantaneous_ops_per_sec")
TCP_COUNTERS = {
    "TcpExt": ("ListenOverflows", "ListenDrops", "TCPBacklogDrop", "TCPAbortOnTimeout", "TCPAbortOnData", "TCPReqQFullDrop", "TCPReqQFullDoCookies", "SyncookiesSent"),
    "Tcp": ("ActiveOpens", "PassiveOpens", "AttemptFails", "EstabResets", "CurrEstab", "RetransSegs", "InErrs", "OutRsts"),
}


def tcp_counters(root : Path = Path("/proc/net")) -> dict | None :
    found = {}
    for name in ("netstat", "snmp") :
        path = root / name
        if not path.exists() :
            return None
        lines = path.read_text().splitlines()
        for header, values in zip(lines[::2], lines[1::2]) :
            section, _, keys = header.partition(":")
            if section not in TCP_COUNTERS :
                continue
            row = dict(zip(keys.split(), values.partition(":")[2].split()))
            found.update({key: int(row[key]) for key in TCP_COUNTERS[section] if key in row})
    return found


def counter_change(before : dict | None, after : dict | None) -> dict | None :
    if before is None or after is None :
        return None
    return {key: after[key] - before.get(key, 0) for key in after if key == "CurrEstab" or after[key] != before.get(key, 0)}


def cpu_seconds(text : str) -> float :
    days, _, clock = text.strip().rpartition("-")
    parts = [float(part) for part in clock.split(":")]
    seconds = 0.0
    for part in parts :
        seconds = seconds * 60 + part
    return seconds + (int(days) * 86400 if days else 0)


def process_tree(root : int) -> dict :
    output = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,time=,rss="], capture_output=True, text=True, check=True).stdout
    rows = {}
    for line in output.splitlines() :
        pid, ppid, clock, rss = line.split()
        rows[int(pid)] = (int(ppid), cpu_seconds(clock), int(rss))
    tree, frontier = set(), {root}
    while frontier :
        tree |= frontier
        frontier = {pid for pid, (ppid, _, _) in rows.items() if ppid in frontier and pid not in tree}
    present = [rows[pid] for pid in tree if pid in rows]
    return {"processes": len(present), "cpu_seconds": sum(row[1] for row in present), "rss_kb": sum(row[2] for row in present)}


class Sampler :

    def __init__(self, target, uses_redis : bool, path : Path, interval : float = 1.0, storage : str = "redis") :
        self.target = target
        self.storage = storage
        self.uses_redis = uses_redis
        self.path = path
        self.interval = interval
        self.samples = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def _sample(self, started : float) -> dict :
        sample = {"t": round(time.monotonic() - started, 2)}
        try :
            sample["app"] = self.target.app_usage()
        except Exception as error :
            sample["app_error"] = f"{type(error).__name__}: {error}"
        if self.uses_redis :
            try :
                info = self._redis.info()
                sample["redis"] = {field: info[field] for field in REDIS_FIELDS} | {"cpu_seconds": info["used_cpu_sys"] + info["used_cpu_user"], "keys": self._redis.dbsize()}
            except Exception as error :
                sample["redis_error"] = f"{type(error).__name__}: {error}"
        return sample

    def _loop(self) :
        started = time.monotonic()
        while True :
            self.samples.append(self._sample(started))
            if self._stop.wait(self.interval) :
                break
        self.samples.append(self._sample(started))

    def __enter__(self) :
        self._redis = self.target.redis_client(self.storage) if self.uses_redis else None
        self._thread.start()
        return self

    def __exit__(self, *exc) :
        self._stop.set()
        self._thread.join()
        self.path.write_text(json.dumps({"interval_seconds": self.interval, "samples": self.samples}))
        return False


def summarise(samples : list[dict]) -> dict :
    summary = {}
    for name in ("app", "redis") :
        rows = [sample for sample in samples if name in sample]
        if len(rows) < 2 :
            continue
        wall = rows[-1]["t"] - rows[0]["t"]
        cpu = rows[-1][name]["cpu_seconds"] - rows[0][name]["cpu_seconds"]
        memory_field = "rss_kb" if name == "app" else "used_memory"
        summary[name] = {
            "cpu_percent": round(100 * cpu / wall, 1) if wall > 0 else None,
            "memory_start": rows[0][name][memory_field],
            "memory_end": rows[-1][name][memory_field],
            "memory_peak": max(row[name][memory_field] for row in rows),
        }
    return summary
