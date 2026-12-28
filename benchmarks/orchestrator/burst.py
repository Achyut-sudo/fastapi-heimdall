import asyncio
import json
import time
from collections import Counter
from urllib.parse import urlencode, urlsplit

from orchestrator.probe import build_request

OPEN_AT_ONCE = 50
CONNECT_ATTEMPTS = 10


def raw_request(host : str, request : dict) -> bytes :
    url = request["url"] + (f"?{urlencode(request['params'])}" if request["params"] else "")
    body = json.dumps(request["json"]).encode() if request["json"] is not None else b""
    headers = {"host": host, "connection": "close", **request["headers"]}
    if request["method"] == "POST" :
        headers["content-type"] = "application/json"
        headers["content-length"] = str(len(body))
    head = f"{request['method']} {url} HTTP/1.1\r\n" + "".join(f"{name}: {value}\r\n" for name, value in headers.items()) + "\r\n"
    return head.encode() + body


async def _fire(base_url : str, payload : bytes, size : int, timeout : float) -> tuple[Counter, float] :
    address = urlsplit(base_url)
    opening = asyncio.Semaphore(OPEN_AT_ONCE)

    async def connect() :
        async with opening :
            for attempt in range(CONNECT_ATTEMPTS) :
                try :
                    return await asyncio.open_connection(address.hostname, address.port)
                except (ConnectionResetError, ConnectionRefusedError) :
                    if attempt == CONNECT_ATTEMPTS - 1 :
                        raise
                    await asyncio.sleep(0.05 * (attempt + 1))

    connections = await asyncio.gather(*(connect() for _ in range(size)))
    release = asyncio.Event()
    sent = []

    async def one(reader, writer) :
        await release.wait()
        writer.write(payload)
        await writer.drain()
        sent.append(time.monotonic())
        try :
            answer = await asyncio.wait_for(reader.read(), timeout)
            parts = answer.split(b"\r\n", 1)[0].split()
            return parts[1].decode() if len(parts) >= 2 else "no answer"
        except (TimeoutError, ConnectionError) as error :
            return type(error).__name__
        finally :
            writer.close()

    tasks = [asyncio.create_task(one(reader, writer)) for reader, writer in connections]
    await asyncio.sleep(0)
    release.set()
    answers = await asyncio.gather(*tasks)
    return Counter(answers), (max(sent) - min(sent)) if sent else 0.0


def fire(base_url : str, scenario : dict, values : dict[str, str], size : int, timeout : float = 30.0) -> dict :
    payload = raw_request(urlsplit(base_url).netloc, build_request(scenario, values))
    answers, spread = asyncio.run(_fire(base_url, payload, size, timeout))
    return {"size": size, "statuses": dict(sorted(answers.items())), "send_spread_ms": round(spread * 1000, 1)}
