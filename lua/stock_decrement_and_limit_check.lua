-- Atomic Seckill Pre-Check & Inventory Reservation Script (Redis Lua)
-- Ensures inventory check, per-user rate/quota limit, and stock decrement execute atomically.
--
-- KEYS[1]: Coupon template hash key (contains field "stock")
-- KEYS[2]: Per-user redemption counter key
-- ARGV[1]: Activity expiration epoch timestamp in milliseconds (for PEXPIREAT)
-- ARGV[2]: Per-user redemption quota limit
--
-- Return encoding (bit-packed integer):
--   high bits (>> 14): status code (0 = OK, 1 = SOLD_OUT, 2 = LIMIT_EXCEEDED)
--   low  14 bits:      user's current/new redemption count

local function packResult(status, count)
    return status * 16384 + count
end

local stock = tonumber(redis.call('HGET', KEYS[1], 'stock'))
if stock == nil or stock <= 0 then
    return packResult(1, 0)
end

local limit = tonumber(ARGV[2])
local userCount = tonumber(redis.call('GET', KEYS[2])) or 0
if userCount >= limit then
    return packResult(2, userCount)
end

if userCount == 0 then
    redis.call('SET', KEYS[2], 1)
    redis.call('PEXPIREAT', KEYS[2], tonumber(ARGV[1]))
else
    redis.call('INCR', KEYS[2])
end

redis.call('HINCRBY', KEYS[1], 'stock', -1)
return packResult(0, userCount + 1)
