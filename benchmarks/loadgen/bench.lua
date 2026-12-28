local threads = {}
local next_thread_id = 0
local CALLERS_PER_THREAD = 4194304
local STATUSES = { 200, 401, 429, 503 }

function setup(thread)
  thread:set("thread_id", next_thread_id)
  next_thread_id = next_thread_id + 1
  table.insert(threads, thread)
end

local settings
local tokens = {}
local caller = 0
local endpoint_index = 0
local fail_next = false

local function load_settings()
  local path = os.getenv("BENCH_LUA_SETTINGS")
  if not path then
    error("BENCH_LUA_SETTINGS is not set")
  end
  return dofile(path)
end

function init(args)
  settings = load_settings()
  for _, status in ipairs(STATUSES) do
    _G["status_" .. status] = 0
  end
  status_other = 0
  if settings.tokens_file then
    for line in io.lines(settings.tokens_file) do
      table.insert(tokens, line)
    end
    if #tokens == 0 then
      error("the tokens file is empty: " .. settings.tokens_file)
    end
  end
  caller = thread_id * CALLERS_PER_THREAD
end

local function ip_for(n)
  local value = n % 16777216
  return string.format("10.%d.%d.%d", math.floor(value / 65536) % 256, math.floor(value / 256) % 256, value % 256)
end

local function padded(text, size)
  if size and size > #text then
    return text .. string.rep("x", size - #text)
  end
  return text
end

local function current_caller()
  if settings.callers == "one" then
    return 0
  end
  local n = caller
  caller = caller + 1
  return n
end

function request()
  local n = current_caller()
  local headers = {
    ["X-Forwarded-For"] = ip_for(n),
    ["x-bench-a"] = "a-" .. n,
    ["x-bench-b"] = "b-" .. n,
    ["x-bench-c"] = "c-" .. n,
    ["x-bench-d"] = "d-" .. n,
    ["x-bench-key"] = padded("k-" .. n, settings.value_size),
    ["x-bench-device"] = "device-" .. n,
    ["Authorization"] = "Bearer token-" .. n,
    ["Cookie"] = "bench_session=s-" .. n,
  }
  if #tokens > 0 then
    headers["x-bench-signed"] = tokens[(n % #tokens) + 1]
  end
  local path = settings.path
  if settings.copies and settings.copies > 1 then
    path = path .. "/" .. endpoint_index
    endpoint_index = (endpoint_index + 1) % settings.copies
  elseif settings.copies == 1 and settings.budget then
    path = path .. "/0"
  end
  local method = "GET"
  local body = nil
  local kind = settings.kind
  if kind == "path" then
    path = path .. "/v-" .. n
  elseif kind == "query" then
    path = path .. "?key=v-" .. n
  elseif kind == "body" then
    method = "POST"
    headers["Content-Type"] = "application/json"
    body = '{"key": "v-' .. n .. '"}'
  elseif kind == "failure" then
    method = "POST"
    fail_next = not fail_next
    headers["x-bench-fail"] = fail_next and "1" or "0"
  end
  return wrk.format(method, path, headers, body)
end

function response(status, headers, body)
  local name = "status_" .. status
  if _G[name] ~= nil then
    _G[name] = _G[name] + 1
  else
    status_other = status_other + 1
  end
end

local function json_number(value)
  if value ~= value or value == math.huge or value == -math.huge then
    return "null"
  end
  return string.format("%.17g", value)
end

function done(summary, latency, requests)
  local counts = {}
  for _, status in ipairs(STATUSES) do
    counts[status] = 0
  end
  local other = 0
  for _, thread in ipairs(threads) do
    for _, status in ipairs(STATUSES) do
      counts[status] = counts[status] + thread:get("status_" .. status)
    end
    other = other + thread:get("status_other")
  end
  local parts = {}
  table.insert(parts, '"duration_us": ' .. json_number(summary.duration))
  table.insert(parts, '"requests": ' .. json_number(summary.requests))
  table.insert(parts, '"bytes": ' .. json_number(summary.bytes))
  table.insert(parts, '"requests_per_second": ' .. json_number(summary.requests / (summary.duration / 1000000)))
  table.insert(parts, string.format('"errors": {"connect": %d, "read": %d, "write": %d, "status": %d, "timeout": %d}',
    summary.errors.connect, summary.errors.read, summary.errors.write, summary.errors.status, summary.errors.timeout))
  local latency_parts = {
    '"mean_us": ' .. json_number(latency.mean),
    '"stdev_us": ' .. json_number(latency.stdev),
    '"min_us": ' .. json_number(latency.min),
    '"max_us": ' .. json_number(latency.max),
  }
  for _, p in ipairs({ 50, 90, 99, 99.9 }) do
    table.insert(latency_parts, string.format('"p%s_us": %s', tostring(p), json_number(latency:percentile(p))))
  end
  table.insert(parts, '"latency": {' .. table.concat(latency_parts, ", ") .. "}")
  local status_parts = {}
  for _, status in ipairs(STATUSES) do
    table.insert(status_parts, string.format('"%d": %d', status, counts[status]))
  end
  table.insert(status_parts, string.format('"other": %d', other))
  table.insert(parts, '"statuses": {' .. table.concat(status_parts, ", ") .. "}")
  local json = "{" .. table.concat(parts, ", ") .. "}\n"
  local path = os.getenv("BENCH_RESULT")
  if path then
    local file = assert(io.open(path, "w"))
    file:write(json)
    file:close()
  else
    io.write(json)
  end
end
