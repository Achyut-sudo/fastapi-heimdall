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
