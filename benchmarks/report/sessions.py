import json
from dataclasses import dataclass, field
from pathlib import Path

FINGERPRINT_FIELDS = ("python", "machine", "cpus", "uv_lock_sha256")


@dataclass
class Session :
    run_id : str
    directory : Path
    source : dict
    environment : dict
    problems : list[str] = field(default_factory=list)

    @property
    def clean(self) -> bool :
        return self.source.get("kind") == "github" and self.source.get("dirty") is False


def _read(path : Path) -> dict | None :
    try :
        return json.loads(path.read_text())
    except (OSError, ValueError) :
        return None


def discover(results : Path, run_ids : list[str] | None = None) -> list[Session] :
    sessions = []
    if run_ids :
        directories = [results / run_id for run_id in run_ids]
    else :
        directories = sorted(path for path in results.iterdir() if path.is_dir()) if results.exists() else []
    for directory in directories :
        environments = sorted(directory.glob("sessions/*/environment.json"))
        source = _read(directory / "source.json") or {}
        environment = _read(environments[-1]) if environments else None
        session = Session(directory.name, directory, source, environment or {})
        if environment is None :
            session.problems.append("no environment record (layer 1 never ran)")
        if not source :
            session.problems.append("no source.json: where the code came from is unknown")
        sessions.append(session)
    return sessions


def fingerprint(environment : dict) -> dict :
    found = {name: environment.get(name) for name in FINGERPRINT_FIELDS}
    found["packages"] = environment.get("packages", {})
    found["redis"] = {storage: value.get("version") for storage, value in (environment.get("redis") or {}).items()}
    found["tools"] = environment.get("tools", {})
    return found


def _differences(reference : dict, other : dict) -> list[str] :
    found = []
    for key in FINGERPRINT_FIELDS :
        if reference.get(key) != other.get(key) :
            found.append(f"{key}: {other.get(key)!r} instead of {reference.get(key)!r}")
    for group in ("packages", "redis", "tools") :
        for name in sorted(set(reference[group]) & set(other[group])) :
            if reference[group][name] != other[group][name] :
                found.append(f"{group} {name}: {other[group][name]!r} instead of {reference[group][name]!r}")
    return found


def validate(sessions : list[Session], allow_unclean : bool = False) -> tuple[list[Session], list[Session]] :
    used, excluded = [], []
    reference = None
    for session in sessions :
        if not session.clean and not allow_unclean :
            kind = session.source.get("kind", "unknown")
            dirty = " with uncommitted changes" if session.source.get("dirty") else ""
            session.problems.append(f"the code came from {kind}{dirty}; published results need --source github and committed code")
        if session.environment.get("problems") :
            session.problems.extend(f"layer 1: {problem}" for problem in session.environment["problems"])
        if session.problems :
            excluded.append(session)
            continue
        current = fingerprint(session.environment)
        if reference is None :
            reference = current
        else :
            differences = _differences(reference, current)
            if differences :
                session.problems.extend(f"versions differ from the first session: {difference}" for difference in differences)
                excluded.append(session)
                continue
        used.append(session)
    return used, excluded
