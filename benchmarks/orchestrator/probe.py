import itertools
import time

import httpx

from app.main import DEPENDENCY_HEADER, DEVICE_HEADER, FAIL_HEADER, SIGNED_HEADER, sign

RESOLVER_HEADERS = {"trivial": DEVICE_HEADER, "realistic": SIGNED_HEADER}


def part_key(part : dict) -> str :
    if part["source"] in ("ip", "authorization") :
        return part["source"]
    if part["source"] == "resolver" :
        return f"resolver:{part['kind']}"
    return f"{part['source']}:{part['name']}"


def policy_parts(policy : dict) -> list[str] :
    return [part_key(part) for part in policy["identity"]]


def scenario_parts(scenario : dict) -> list[str] :
    return list(dict.fromkeys(key for policy in scenario["policies"] for key in policy_parts(policy)))


class Callers :

    def __init__(self, scenario : dict) :
        self._numbers = itertools.count(1)
        self._value_size = scenario.get("value_size")

    def value(self, key : str) -> str :
        number = next(self._numbers)
        if key == "ip" :
            return f"10.{number >> 16 & 255}.{number >> 8 & 255}.{number & 255}"
        value = f"c{number}"
        if key == f"header:{DEPENDENCY_HEADER}" and self._value_size :
            value = value.ljust(self._value_size, "x")
        return value

    def fresh(self, keys : list[str]) -> dict[str, str] :
        return {key: self.value(key) for key in keys}


def build_request(scenario : dict, values : dict[str, str], endpoint : int = 0, fail : bool | None = None) -> dict :
    kind = scenario["endpoint"]["kind"]
    path = "/limited" + (f"/{endpoint}" if scenario["budget"] else "")
    headers, cookies, params, body = {}, {}, {}, None
    for key, value in values.items() :
        source, _, name = key.partition(":")
        match source :
            case "ip" :
                headers["x-forwarded-for"] = value
            case "header" :
                headers[name] = value
            case "cookie" :
                cookies[name] = value
            case "authorization" :
                headers["authorization"] = f"Bearer {value}"
            case "path" :
                path += f"/{value}"
            case "query" :
                params[name] = value
            case "body-field" :
                body = {name: value}
            case "dependency" :
                headers[DEPENDENCY_HEADER] = value
            case "resolver" :
                headers[RESOLVER_HEADERS[name]] = sign(value) if name == "realistic" else value
    if cookies :
        headers["cookie"] = "; ".join(f"{name}={value}" for name, value in cookies.items())
    if fail is not None :
        headers[FAIL_HEADER] = "1" if fail else "0"
    method = "POST" if kind in ("body", "failure") else "GET"
    return {"method": method, "url": path, "headers": headers, "params": params, "json": body}


class Prober :

    def __init__(self, base_url : str, scenario : dict) :
        self.scenario = scenario
        self.client = httpx.Client(base_url=base_url, timeout=10)

    def send(self, values : dict[str, str], endpoint : int = 0, fail : bool | None = None) -> httpx.Response :
        return self.client.request(**build_request(self.scenario, values, endpoint, fail))

    def statuses(self, values : dict[str, str], count : int, **options) -> list[int] :
        return [self.send(values, **options).status_code for _ in range(count)]

    def lock_lengths(self, values : dict[str, str], limit : int, locks : int, poll : float = 0.1, give_up : float = 30.0) -> tuple[list[int], list[float]] :
        allowed = self.statuses(values, limit)
        if allowed != [200] * limit :
            raise AssertionError(f"the first {limit} requests should be allowed, got {allowed}")
        response = self.send(values)
        if response.status_code != 429 or "retry-after" not in response.headers :
            raise AssertionError(f"the request over the limit should be a 429 with Retry-After, got {response.status_code} {dict(response.headers)}")
        announced = [int(response.headers["retry-after"])]
        lengths = []
        started = time.monotonic()
        previous = announced[0]
        while len(lengths) < locks :
            time.sleep(poll)
            response = self.send(values)
            now = time.monotonic()
            if response.status_code != 429 :
                raise AssertionError(f"a locked caller got {response.status_code} after {now - started:.1f} s")
            current = int(response.headers["retry-after"])
            if current > previous :
                lengths.append(now - started)
                announced.append(current)
                started = now
            elif now - started > give_up :
                raise AssertionError(f"the lock did not end within {give_up:.0f} s")
            previous = current
        return announced[:locks], lengths

    def close(self) -> None :
        self.client.close()
