import hashlib
import importlib.metadata
import os
import platform
import re
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from app.main import LibraryMismatchError, check_library

BENCHMARKS = Path(__file__).resolve().parent.parent
REPOSITORY = "https://github.com/Achyut-sudo/fastapi-heimdall.git"
PYTHON = "3.14"
PACKAGES = ("fastapi-heimdall", "fastapi", "starlette", "pydantic", "redis", "uvicorn", "httpx", "pytest")
SUITE_REDIS_DB = 14
ROUND_TRIPS = 50
RELEASE_COMMITS = {"0.1.0": "01057ca8d13a3ee8da43abb6d5946b7b09415511"}
_SUMMARY = re.compile(r"(\d+) (passed|failed|skipped|errors?|xfailed|xpassed|deselected)")

LOCATION_PLUGIN = '''import os

import pytest

import fastapi_heimdall


def pytest_sessionstart(session):
    path = os.path.realpath(fastapi_heimdall.__file__)
    expected = os.path.realpath(os.environ["HEIMDALL_EXPECTED_SITE_PACKAGES"]) + os.sep
    if not path.startswith(expected):
        pytest.exit(f"fastapi_heimdall imported from {path}, not the installed package", returncode=3)
    session.config.pluginmanager.get_plugin("terminalreporter").write_line(f"tests import fastapi_heimdall from {path}")
'''


def _first_line(command : list[str]) -> str | None :
    if shutil.which(command[0]) is None :
        return None
    completed = subprocess.run(command, capture_output=True, text=True)
    output = (completed.stdout or completed.stderr).strip()
    return output.splitlines()[0] if output else None


def record(library_version : str, target, tools : set[str], uses_redis : bool, storages : set[str] | None = None) -> dict :
    problems = []
    if not platform.python_version().startswith(f"{PYTHON}.") :
        problems.append(f"Python {platform.python_version()} is running, but the benchmark uses Python {PYTHON} (benchmarks/.python-version)")
    try :
        check_library(library_version)
    except LibraryMismatchError as error :
        problems.append(str(error))
    import fastapi_heimdall
    environment = {
        "target": target.name,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpus": os.cpu_count(),
        "packages": {name: importlib.metadata.version(name) for name in PACKAGES},
        "library_location": str(Path(fastapi_heimdall.__file__).resolve().parent),
        "uv_lock_sha256": hashlib.sha256((BENCHMARKS / "uv.lock").read_bytes()).hexdigest(),
        "tools": {},
        "redis": None,
    }
    for tool in sorted(tools) :
        version = _first_line([tool, "-v"])
        if version is None :
            problems.append(f"{tool} is needed by the selected runs, but is not installed")
        environment["tools"][tool] = version
    if uses_redis :
        environment["redis"] = {}
        for storage in sorted(storages or {"redis"}) :
            try :
                info = target.redis_client(storage).info("server")
                environment["redis"][storage] = {"version": info["redis_version"], "url": _without_password(target.redis_url(storage))}
            except Exception as error :
                problems.append(f"{storage} at {_without_password(target.redis_url(storage))} is not reachable: {type(error).__name__}: {error}")
    environment["round_trip_ms"] = round_trips(target, set(storages or {"redis"}) if uses_redis else set())
    environment["problems"] = problems
    return environment


def connect_ms(host : str, port : int, count : int = ROUND_TRIPS) -> float | None :
    times = []
    for _ in range(count) :
        start = time.perf_counter()
        try :
            with socket.create_connection((host, port), timeout=2) :
                pass
        except OSError :
            return None
        times.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(times), 3)


def round_trips(target, storages : set[str]) -> dict[str, float | None] :
    return {name: connect_ms(host, port) for name, (host, port) in target.round_trip_addresses(storages).items()}


def _without_password(url : str) -> str :
    from urllib.parse import urlsplit, urlunsplit
    parts = urlsplit(url)
    if parts.password is None :
        return url
    return urlunsplit(parts._replace(netloc=f"{parts.username or ''}:***@{parts.hostname}" + (f":{parts.port}" if parts.port else "")))


def _suite_redis_url(target) -> str :
    return target.redis_url().rsplit("/", 1)[0] + f"/{SUITE_REDIS_DB}"


def fetch_tests(library_version : str, destination : Path) -> str :
    with tempfile.TemporaryDirectory() as clone :
        subprocess.run(
            ["git", "clone", "--quiet", "--depth", "1", "--branch", f"v{library_version}", REPOSITORY, clone],
            check=True, capture_output=True, text=True,
        )
        commit = subprocess.run(["git", "-C", clone, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
        expected = RELEASE_COMMITS.get(library_version)
        if commit != expected :
            raise LibraryMismatchError(f"tag v{library_version} points to {commit}, not the release commit {expected}")
        shutil.copytree(Path(clone) / "tests", destination / "tests")
    return commit


def run_suite(library_version : str, target, uses_redis : bool, directory : Path) -> dict :
    directory.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as work :
        work = Path(work).resolve()
        commit = fetch_tests(library_version, work)
        (work / "heimdall_location.py").write_text(LOCATION_PLUGIN)
        site_packages = subprocess.run(
            [sys.executable, "-P", "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        env = {**os.environ, "PYTHONPATH": str(work), "HEIMDALL_EXPECTED_SITE_PACKAGES": site_packages}
        env.pop("HEIMDALL_TEST_REDIS_URL", None)
        if uses_redis :
            env["HEIMDALL_TEST_REDIS_URL"] = _suite_redis_url(target)
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "heimdall_location", str(work / "tests")],
            cwd=work, env=env, capture_output=True, text=True,
        )
    output = completed.stdout + completed.stderr
    (directory / "suite.txt").write_text(output)
    counts = {}
    summary = [line for line in output.splitlines() if " in " in line and _SUMMARY.search(line)]
    if summary :
        for number, kind in _SUMMARY.findall(summary[-1]) :
            counts[kind.rstrip("s") if kind.startswith("error") else kind] = int(number)
    location = next((line for line in output.splitlines() if line.startswith("tests import fastapi_heimdall from ")), None)
    return {
        "tag": f"v{library_version}",
        "commit": commit,
        "returncode": completed.returncode,
        "counts": counts,
        "imported_from": location.removeprefix("tests import fastapi_heimdall from ") if location else None,
        "redis": _suite_redis_url(target) if uses_redis else None,
        "seconds": round(time.monotonic() - started, 1),
    }
