import json
import math

import redis.asyncio
import redis.exceptions

from fastapi_heimdall.checks import CheckResult
from fastapi_heimdall.checks import EscalateActionCheck
from fastapi_heimdall.checks import LockoutActionCheck
from fastapi_heimdall.checks import PolicyCheck
from fastapi_heimdall.checks import PolicyCheckResult
from fastapi_heimdall.checks import _action_check_result
from fastapi_heimdall.checks import _rule_check_result
from fastapi_heimdall.contants import KeyConstants
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import StorageUnavailableError

__all__ = [
    "RedisStorage",
]

_UNAVAILABLE = (redis.exceptions.ConnectionError, redis.exceptions.TimeoutError)
_MILLISECONDS = 1000
_FLUSH_BATCH = 500

_CHECK_AND_RECORD = """
local time = redis.call('TIME')
local now = tonumber(time[1]) * 1000 + math.floor(tonumber(time[2]) / 1000)
local request_id = ARGV[1]
local policies = cjson.decode(ARGV[2])
local index = 1
local rejected = false
local results = {}
local recorded = {}

for p = 1, #policies do
  local policy = policies[p]
  local rules = {}
  for r = 1, #policy.rules do
    rules[r] = {KEYS[index], policy.rules[r][1], policy.rules[r][2]}
    index = index + 1
  end
  local lockout_key = false
  local strikes_key = false
  if policy.kind ~= 'reject' then
    lockout_key = KEYS[index]
    index = index + 1
  end
  if policy.kind == 'escalate' then
    strikes_key = KEYS[index]
    index = index + 1
  end

  local counts = {}
  local oldest = {}
  local full = false
  for r = 1, #rules do
    local key, limit, window = rules[r][1], rules[r][2], rules[r][3]
    redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
    counts[r] = redis.call('ZCARD', key)
    local first = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    if first[2] then
      oldest[r] = tonumber(first[2])
    else
      oldest[r] = -1
    end
    if counts[r] >= limit then
      full = true
    end
    recorded[#recorded + 1] = {key, window}
  end

  local strikes = 0
  if strikes_key then
    strikes = tonumber(redis.call('GET', strikes_key) or '0')
  end

  local locked_for = 0
  local lock_ttl = -2
  if lockout_key then
    lock_ttl = redis.call('PTTL', lockout_key)
  end

  if lock_ttl > 0 then
    rejected = true
    locked_for = lock_ttl
  elseif full then
    rejected = true
    if policy.kind == 'lockout' then
      locked_for = policy.durations[1]
      redis.call('SET', lockout_key, '1', 'PX', locked_for)
    elseif policy.kind == 'escalate' then
      strikes = math.min(strikes + 1, #policy.durations)
      locked_for = policy.durations[strikes]
      redis.call('SET', lockout_key, '1', 'PX', locked_for)
      redis.call('SET', strikes_key, strikes, 'PX', locked_for + policy.reset_after)
    end
  end

  results[p] = {locked_for, strikes, counts, oldest}
end

if not rejected then
  for i = 1, #recorded do
    redis.call('ZADD', recorded[i][1], now, request_id)
    redis.call('PEXPIRE', recorded[i][1], recorded[i][2])
  end
end

return {rejected and 0 or 1, now, cjson.encode(results)}
"""

_SETTLE = """
local request_id = ARGV[1]
local refunded = tonumber(ARGV[2])
for i = 1, refunded do
  redis.call('ZREM', KEYS[i], request_id)
end
for i = refunded + 1, #KEYS do
  redis.call('DEL', KEYS[i])
end
return 1
"""


def _action_kind(check : PolicyCheck) -> str :
    if isinstance(check.action, EscalateActionCheck) :
        return "escalate"
    if isinstance(check.action, LockoutActionCheck) :
        return "lockout"
    return "reject"


def _policy_argument(check : PolicyCheck) -> dict :
    action = check.action
    argument = {
        "rules" : [[rule.limit, rule.window * _MILLISECONDS] for rule in check.rules],
        "kind" : _action_kind(check),
    }
    if argument["kind"] != "reject" :
        argument["durations"] = [duration * _MILLISECONDS for duration in action.durations]
    if argument["kind"] == "escalate" :
        argument["reset_after"] = action.reset_after * _MILLISECONDS
    return argument


class RedisStorage :

    __slots__ = ("_client", "_check_and_record", "_settle")

    def __init__(self, client : redis.asyncio.Redis | redis.asyncio.RedisCluster) -> None :
        if not isinstance(client, (redis.asyncio.Redis, redis.asyncio.RedisCluster)) :
            raise HeimdallTypeError(
                f"RedisStorage needs an asyncio Redis client (redis.asyncio.Redis or "
                f"redis.asyncio.RedisCluster), got {type(client).__name__}"
            )
        self._client = client
        self._check_and_record = client.register_script(_CHECK_AND_RECORD)
        self._settle = client.register_script(_SETTLE)

    def __repr__(self) -> str :
        pool = getattr(self._client, "connection_pool", None)
        kwargs = getattr(pool, "connection_kwargs", None)
        if not kwargs :
            return f"RedisStorage({type(self._client).__name__})"
        if "path" in kwargs :
            return f"RedisStorage(path={kwargs['path']!r}, db={kwargs.get('db', 0)})"
        return f"RedisStorage(host={kwargs.get('host')!r}, port={kwargs.get('port')}, db={kwargs.get('db', 0)})"

    def _unavailable(self, exc : Exception) -> StorageUnavailableError :
        return StorageUnavailableError(f"{type(exc).__name__} talking to {self!r}")

    async def check_and_record(self, checks : tuple[PolicyCheck, ...], request_id : str) -> CheckResult :
        keys = [key for check in checks for key in check.script_keys]
        policies = json.dumps([_policy_argument(check) for check in checks])
        try :
            allowed, now, payload = await self._check_and_record(keys=keys, args=[request_id, policies])
        except _UNAVAILABLE as exc :
            raise self._unavailable(exc) from exc

        allowed = bool(allowed)
        results = json.loads(payload)
        policy_check_results = []
        for check, (locked_for, strikes, counts, oldest) in zip(checks, results, strict=True) :
            rule_check_results = []
            for rule, count, first in zip(check.rules, counts, oldest, strict=True) :
                if allowed :
                    count += 1
                    if first < 0 :
                        first = now
                window = rule.window * _MILLISECONDS
                reset_after = 0 if first < 0 else math.ceil((first + window - now) / _MILLISECONDS)
                rule_check_results.append(_rule_check_result(rule, count, reset_after))
            policy_check_results.append(
                PolicyCheckResult(
                    name=check.name,
                    rules=tuple(rule_check_results),
                    action=_action_check_result(check, math.ceil(locked_for / _MILLISECONDS), int(strikes)),
                    reset_on_success=check.reset_on_success,
                )
            )
        return CheckResult(allowed, tuple(policy_check_results))

    async def settle(
        self,
        checks : tuple[PolicyCheck, ...],
        request_id : str,
        *,
        refund : bool,
        reset : tuple[PolicyCheck, ...],
    ) -> None :
        refunded = [key for check in checks for key in check.rule_keys] if refund else []
        removed = [key for check in reset for key in check.rule_keys]
        removed += [check.strikes_key for check in reset if check.strikes_key is not None]
        if not refunded and not removed :
            return
        try :
            await self._settle(keys=refunded + removed, args=[request_id, len(refunded)])
        except _UNAVAILABLE as exc :
            raise self._unavailable(exc) from exc

    async def unlock(self, keys : tuple[str, ...]) -> None :
        if not keys :
            return
        try :
            await self._client.delete(*keys)
        except _UNAVAILABLE as exc :
            raise self._unavailable(exc) from exc

    async def flush(self, prefix : str) -> None :
        pattern = f"{prefix}{KeyConstants.JOINER}*"
        try :
            batch = []
            async for key in self._client.scan_iter(match=pattern, count=_FLUSH_BATCH) :
                batch.append(key)
                if len(batch) >= _FLUSH_BATCH :
                    await self._client.unlink(*batch)
                    batch = []
            if batch :
                await self._client.unlink(*batch)
        except _UNAVAILABLE as exc :
            raise self._unavailable(exc) from exc
