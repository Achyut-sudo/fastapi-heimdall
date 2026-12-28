from pathlib import Path

from app.main import sign

TARGETS = ("limited", "baseline")
TOKEN_POOL_SIZE = 10000


def _lua_string(value : str) -> str :
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def needs_tokens(scenario : dict) -> bool :
    return any(
        part["source"] == "resolver" and part.get("kind") == "realistic"
        for policy in scenario["policies"]
        for part in policy["identity"]
    )


def write_tokens(path : Path, count : int = TOKEN_POOL_SIZE) -> Path :
    path = Path(path)
    path.write_text("".join(sign(f"user-{n}") + "\n" for n in range(count)), encoding="utf-8")
    return path


def lua_settings(scenario : dict, target : str, tokens_file : Path | None = None) -> str :
    if target not in TARGETS :
        raise ValueError(f"target must be one of {', '.join(TARGETS)}, got {target!r}")
    kind = scenario["endpoint"]["kind"]
    if target == "baseline" and kind == "info" :
        kind = "plain"
    budget = scenario["budget"]
    fields = {
        "path": _lua_string(f"/{target}"),
        "kind": _lua_string(kind),
        "callers": _lua_string(scenario["callers"]),
        "value_size": str(scenario.get("value_size", 0)),
        "copies": str(budget["endpoints"] if budget else 1),
        "budget": "true" if budget else "false",
    }
    if tokens_file is not None :
        fields["tokens_file"] = _lua_string(str(tokens_file))
    body = ",\n".join(f"  {key} = {value}" for key, value in fields.items())
    return "return {\n" + body + "\n}\n"


def write_settings(path : Path, scenario : dict, target : str, tokens_file : Path | None = None) -> Path :
    path = Path(path)
    path.write_text(lua_settings(scenario, target, tokens_file), encoding="utf-8")
    return path
