import re

NAME_RE = re.compile(r"[A-Za-z0-9_.\-]+")


def is_number(val: object) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def check_name(name: str, label: str = "name") -> None:
    if type(name) is not str or not NAME_RE.fullmatch(name):
        raise ValueError(f"{label} must match {NAME_RE.pattern}, got {name!r}")


def is_failure_status(status: object) -> bool:
    return type(status) is int and 400 <= status <= 499
