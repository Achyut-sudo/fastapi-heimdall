local request_id = ARGV[1]
local refunded = tonumber(ARGV[2])
for i = 1, refunded do
  redis.call('ZREM', KEYS[i], request_id)
end
for i = refunded + 1, #KEYS do
  redis.call('DEL', KEYS[i])
end
return 1
