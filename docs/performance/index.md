# fastapi-heimdall 0.1.0 performance analysis

1 January 2027

fastapi-heimdall 0.1.0 adds about 0.12 ms per request with in-memory storage, 0.33 ms with Redis in the same zone and 0.63 ms with Memorystore; it allowed exactly the limit in every burst of 1000 simultaneous requests, stayed flat over 45 minutes on Redis, and handled every Redis outage as documented. All 253 runs passed their behaviour checks. The figures come from Google Cloud (app, Redis and load generator on separate c3-standard-4 machines, placed close together) with an endpoint that does no work, so they show the limiter's cost at its largest share.

## How to read this document

- **p50, p99:** half of the requests were answered faster than p50, and 99 % faster than p99: p99 is the slowest 1 %.
- **with, without:** the same endpoint with the limiter and without it, measured in the same run; **added** is with minus without, the limiter's own cost.
- **Concurrency:** the requests in flight at once. At 1 nothing waits, so the times are the limiter's cost; at 50 or 200 the app is full and the times include queueing.
- **Workers:** the uvicorn worker processes, on the app's machine with 4 CPUs.
- **Storage:** memory (inside the app's process), Redis VM (Redis on its own machine in the same zone), Memorystore (Google's managed Redis), with or without TLS.
- **FAIL_OPEN, FAIL_CLOSED:** what the limiter does when Redis cannot be reached: allow the request, or refuse it with 503.

## At a glance

| Question | Answer |
| --- | --- |
| How much latency does the limiter add per request? | memory +0.12 ms, Redis VM +0.33 ms, Memorystore +0.63 ms (p50, one request at a time); p99 adds +0.14, +0.37 to 0.39 and +0.81 to 0.95 ms |
| Does TLS to Memorystore cost more? | no: +0.62 to 0.66 ms with and without TLS |
| How much capacity does it take? | on an empty endpoint, 4 workers: about 21,700 req/s without, about 11,200 with memory, about 7,200 with Redis or Memorystore |
| What limits throughput? | the app's CPU: 400 % (all 4 cores) at saturation, while the Redis VM uses 17 % |
| How much CPU per request? | 0.17 ms in the app with memory, 0.37 ms with Redis or Memorystore |
| Does it scale with workers? | yes: 1 to 4 workers gives x2.4 to x2.5, the same as without the limiter |
| What makes it more expensive? | only the number of policies and rules: +0.34 ms for 1 x 1 up to +0.69 ms for 5 x 3 (Redis) |
| What does not matter? | the identity source, the number of identity parts, the value size up to 4 KB, the action, budgets, exempt functions, the key format: all within +0.30 to 0.38 ms on Redis |
| Latency at a realistic load? | at 80 % of the limited maximum: p99 about 4 to 6 ms on every storage but one (memory with 4 workers: 36 ms); at 95 % it is unstable |
| Is it exact under contention? | yes: 100 of 100 bursts of 1000 simultaneous requests allowed exactly 100 |
| Is it stable over time? | with Redis, yes: memory and keys flat over 45 minutes; in-memory storage grew x1.88 with distinct callers |
| What happens when Redis fails? | as documented: FAIL_OPEN allows, FAIL_CLOSED refuses with 503; recovery immediate, without a restart; a Memorystore failover stalls the app for up to about 5 s |
| What should users set? | a short socket timeout (a frozen Redis without one makes every request wait until the connection pool gives up) and a larger or blocking connection pool |

## Correctness

Every one of the 253 runs passed its behaviour checks: 551 checks passed, 11 were skipped (the Redis key checks on in-memory storage, which has no keys to inspect) and 1 is informational (in-memory storage's memory growth over the soak). The library's own 1182 tests passed in both sessions, against the installed package.

| What was checked | Result |
| --- | --- |
| A limit of 100 under 1000 simultaneous requests | exactly 100 allowed in all 100 bursts, on every storage, with 1 and 4 workers |
| Every identity source (IP, header, cookie, Bearer token, path, query, body field, dependency, custom resolvers) | each value counts on its own; a caller differing in any one part starts a new count |
| Several policies and rules | every policy and every rule counts on its own |
| Actions | a lock lasts its duration, a random lock stays within its bounds, an escalating lock grows 2, 4, 8 s, nothing is counted during a lock |
| Budgets | one shared count across 5 endpoints, one shared Redis key scope |
| Failure counting | only failures count, successes are refunded, a success resets the count |
| `RateLimitInfo` | counts down, and reports the tightest rule |
| Redis keys | every key has an expiry; the short and long key forms are as configured |
| Exempt functions | an exempt caller is never limited |

## Cost per request

With one request at a time (concurrency 1), nothing waits in a queue, so the difference between the endpoint with the limiter and the same endpoint without it is the limiter's own cost. The policy is the reference one: one IP limit, never reached.

| Storage | Workers | p50 without (ms) | p50 with (ms) | Added p50 (ms) | p99 without (ms) | p99 with (ms) | Added p99 (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| memory | 1 | 0.15 | 0.27 | +0.12 | 0.18 | 0.33 | +0.14 |
| memory | 4 | 0.15 | 0.26 | +0.12 | 0.20 | 0.33 | +0.13 |
| Redis VM | 1 | 0.15 | 0.48 | +0.33 | 0.20 | 0.57 | +0.37 |
| Redis VM | 4 | 0.14 | 0.49 | +0.34 | 0.19 | 0.58 | +0.39 |
| Memorystore | 1 | 0.15 | 0.78 | +0.63 | 0.20 | 1.01 | +0.81 |
| Memorystore | 4 | 0.15 | 0.80 | +0.66 | 0.18 | 1.06 | +0.88 |
| Memorystore TLS | 1 | 0.15 | 0.81 | +0.66 | 0.20 | 1.14 | +0.95 |
| Memorystore TLS | 4 | 0.15 | 0.78 | +0.62 | 0.18 | 1.13 | +0.95 |

The cost is mostly the round trip to Redis: Memorystore's network path is about twice as long as a Redis VM's in the same zone, and TLS adds nothing measurable. Rejecting a request costs the same as allowing it (Redis: +0.33 ms either way; 1 to 8 % more requests per second), since a rejected request skips the counting step.

## Throughput and CPU

Under full load the app's CPU is the limit, never Redis: with 4 workers at 50 requests in flight the app runs at 400 % (all 4 cores) while the Redis VM uses 17 %. The limiter's cost is Python work in the app, about 0.17 ms of CPU per request with memory and 0.37 ms with Redis or Memorystore.

| Storage (4 workers, concurrency 50) | Req/s with | Req/s without | App CPU per request with (ms) | Of which the limiter (ms) | Redis server CPU |
| --- | --- | --- | --- | --- | --- |
| memory | 11,194 | 21,029 | 0.36 | 0.17 | - |
| Redis VM | 7,200 | 21,712 | 0.56 | 0.37 | 17 % |
| Memorystore | 7,263 | 21,798 | 0.55 | 0.37 | 56 % |
| Memorystore TLS | 6,878 | 21,611 | 0.58 | 0.40 | 57 % |

The Redis path costs twice the in-memory path inside the app: building the command, the round trip through redis-py and decoding the script's reply. The Redis VM itself stays mostly idle.

| Storage (concurrency 50) | 1 worker (req/s) | 4 workers (req/s) | Scaling | Scaling without the limiter |
| --- | --- | --- | --- | --- |
| memory | 4,658 | 11,194 | x2.40 | x2.40 |
| Redis VM | 2,892 | 7,200 | x2.49 | x2.45 |
| Memorystore | 2,897 | 7,263 | x2.51 | x2.44 |

The limiter scales with workers as the app does without it, so it adds no contention between workers.

## Throughput and latency against concurrency

The reference policy from 1 to 200 requests in flight. Throughput levels off once the workers' CPU is full (concurrency 10 with 1 worker, 50 with 4); beyond that, latency grows with queueing, not with the limiter's work.

| Storage | Workers | Concurrency | Req/s with | Req/s without | Change | p50 with (ms) | p50 without (ms) | p99 with (ms) | p99 without (ms) | App CPU | Redis CPU |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| memory | 1 | 1 | 3,526 | 6,259 | −44 % | 0.27 | 0.15 | 0.33 | 0.20 | 83 % | - |
| memory | 1 | 10 | 4,369 | 8,697 | −50 % | 1.60 | 0.80 | 3.30 | 1.64 | 100 % | - |
| memory | 1 | 50 | 4,637 | 8,594 | −46 % | 10.1 | 5.46 | 20.3 | 11.0 | 100 % | - |
| memory | 1 | 200 | 4,418 | 8,303 | −47 % | 44.3 | 23.2 | 992 | 163 | 100 % | - |
| memory | 4 | 1 | 3,530 | 5,759 | −39 % | 0.27 | 0.16 | 0.34 | 0.20 | 83 % | - |
| memory | 4 | 10 | 10,218 | 19,019 | −46 % | 0.74 | 0.38 | 1.55 | 0.83 | 393 % | - |
| memory | 4 | 50 | 11,142 | 20,798 | −46 % | 3.92 | 2.23 | 7.96 | 4.63 | 400 % | - |
| memory | 4 | 200 | 11,355 | 21,907 | −48 % | 17.2 | 8.99 | 34.6 | 18.0 | 400 % | - |
| Redis VM | 1 | 1 | 1,979 | 6,111 | −68 % | 0.49 | 0.15 | 0.58 | 0.20 | 80 % | 5 % |
| Redis VM | 1 | 10 | 2,632 | 9,171 | −71 % | 2.75 | 0.75 | 4.21 | 1.55 | 100 % | 6 % |
| Redis VM | 1 | 50 | 2,863 | 8,823 | −68 % | 16.2 | 5.31 | 35.7 | 10.6 | 100 % | 7 % |
| Redis VM | 1 | 200 | 2,803 | 8,499 | −67 % | 69.5 | 23.2 | 954 | 50.5 | 100 % | 7 % |
| Redis VM | 4 | 1 | 1,984 | 5,815 | −66 % | 0.49 | 0.16 | 0.59 | 0.20 | 80 % | 5 % |
| Redis VM | 4 | 10 | 5,718 | 19,506 | −71 % | 1.72 | 0.37 | 1.86 | 0.78 | 300 % | 13 % |
| Redis VM | 4 | 50 | 7,268 | 21,887 | −67 % | 6.19 | 2.02 | 10.0 | 4.32 | 400 % | 17 % |
| Redis VM | 4 | 200 | 7,353 | 22,261 | −67 % | 26.3 | 8.81 | 57.8 | 17.5 | 400 % | 17 % |
| Memorystore | 1 | 1 | 1,220 | 6,261 | −81 % | 0.80 | 0.15 | 1.03 | 0.20 | 52 % | 17 % |
| Memorystore | 1 | 10 | 2,564 | 8,522 | −70 % | 3.29 | 0.81 | 4.15 | 1.67 | 100 % | 25 % |
| Memorystore | 1 | 50 | 2,815 | 8,775 | −68 % | 16.3 | 5.34 | 34.8 | 10.7 | 100 % | 27 % |
| Memorystore | 1 | 200 | 2,867 | 8,737 | −67 % | 67.5 | 22.6 | 900 | 49.1 | 100 % | 27 % |
| Memorystore | 4 | 1 | 1,242 | 6,192 | −80 % | 0.78 | 0.15 | 1.02 | 0.20 | 53 % | 16 % |
| Memorystore | 4 | 10 | 5,541 | 19,612 | −72 % | 1.30 | 0.37 | 2.28 | 0.79 | 293 % | 44 % |
| Memorystore | 4 | 50 | 7,288 | 21,869 | −67 % | 6.12 | 2.12 | 9.94 | 4.38 | 400 % | 55 % |
| Memorystore | 4 | 200 | 7,342 | 22,306 | −67 % | 26.3 | 8.75 | 58.4 | 17.5 | 400 % | 54 % |

With 200 requests in flight on a single worker, the app is heavily overloaded with or without the limiter: the slowest 0.1 % take 2.7 to 3.0 s (p99.9) and the very slowest 3.5 to 4.0 s with the limiter, against about 1.4 s (p99.9) without. With 4 workers the same load stays below 59 ms at p99.

## Latency at a realistic load

`wrk2` sends a fixed number of requests per second, a share of the limited maximum measured just before, and the same rate to both endpoints. At 50 and 80 % of the maximum, p99 stays at about 3 to 6 ms on every storage, with one exception: memory with 4 workers reached 36 ms at 80 %. At 95 %, the load is so close to the maximum that a small dip in capacity during the run builds a queue, and the results are unstable: from a p99 of 4 ms (Redis VM, 1 worker) to 11 s (memory, 4 workers). Plan for peak traffic at or below about 80 % of the limited maximum, and lower for in-memory storage with several workers.

| Storage | Workers | Share | Maximum (req/s) | Sent (req/s) | p50 with (ms) | p50 without (ms) | p99 with (ms) | p99 without (ms) | p99.9 with (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| memory | 1 | 50 % | 4,572 | 2,283 | 1.24 | 0.99 | 2.67 | 1.98 | 13.0 |
| memory | 1 | 80 % | 4,572 | 3,651 | 2.27 | 1.26 | 4.30 | 2.48 | 4.93 |
| memory | 1 | 95 % | 4,572 | 4,229 | 586 | 1.04 | 1,471 | 2.13 | 2,759 |
| memory | 4 | 50 % | 11,815 | 5,873 | 1.67 | 1.29 | 6.33 | 3.77 | 8.04 |
| memory | 4 | 80 % | 11,815 | 9,398 | 4.41 | 1.30 | 36.0 | 2.76 | 90.5 |
| memory | 4 | 95 % | 11,815 | 10,087 | 2,441 | 1.23 | 11,436 | 2.58 | 19,038 |
| Redis VM | 1 | 50 % | 2,418 | 1,208 | 2.19 | 1.00 | 3.97 | 2.03 | 4.41 |
| Redis VM | 1 | 80 % | 2,418 | 1,932 | 1.99 | 1.16 | 3.74 | 6.66 | 7.16 |
| Redis VM | 1 | 95 % | 2,418 | 2,294 | 2.37 | 1.19 | 4.04 | 6.72 | 4.65 |
| Redis VM | 4 | 50 % | 7,276 | 3,632 | 2.38 | 1.05 | 3.98 | 2.12 | 4.69 |
| Redis VM | 4 | 80 % | 7,276 | 5,809 | 2.32 | 1.26 | 5.01 | 3.53 | 8.80 |
| Redis VM | 4 | 95 % | 7,276 | 6,889 | 7.10 | 1.07 | 47.8 | 2.13 | 58.9 |
| Memorystore | 1 | 50 % | 2,837 | 1,418 | 2.26 | 1.19 | 3.66 | 6.80 | 4.36 |
| Memorystore | 1 | 80 % | 2,837 | 2,267 | 2.76 | 1.19 | 4.81 | 6.87 | 12.3 |
| Memorystore | 1 | 95 % | 2,837 | 2,691 | 14.5 | 1.00 | 50.4 | 2.04 | 56.3 |
| Memorystore | 4 | 50 % | 7,307 | 3,647 | 2.39 | 1.06 | 3.98 | 2.10 | 4.81 |
| Memorystore | 4 | 80 % | 7,307 | 5,835 | 2.56 | 1.05 | 5.50 | 2.11 | 9.63 |
| Memorystore | 4 | 95 % | 7,307 | 6,927 | 5.58 | 1.08 | 47.7 | 2.15 | 127 |

At these rates a few slow moments decide p99: several rows have a higher p99 on the endpoint without the limiter than with it (for example 6.7 against 3.7 ms), so read the 50 and 80 % rows as a range, not as exact figures.

## What changes the cost

Only the number of policies and rules on an endpoint changes the cost noticeably. Every policy and rule is checked in one Redis round trip, so latency grows gently, but each one adds Python work per request, which lowers throughput at full load.

| Set-up (1 worker) | Added p50, Redis VM (ms) | Added p50, memory (ms) | Req/s at concurrency 50, Redis VM, with / without |
| --- | --- | --- | --- |
| 1 policy x 1 rule | +0.34 | +0.11 | 2,916 / 8,923 |
| 1 policy x 3 rules | +0.37 | +0.14 | 2,764 / 8,914 |
| 3 policies x 1 rule | +0.46 | +0.20 | 2,295 / 8,934 |
| 5 policies x 1 rule | +0.54 | +0.27 | 2,003 / 8,766 |
| 5 policies x 3 rules (the maximum) | +0.69 | +0.33 | 1,751 / 8,849 |

Every other setting stays within a few hundredths of a millisecond of the reference: +0.30 to 0.38 ms on Redis and +0.10 to 0.14 ms in memory. The table holds every configuration scenario; the "without" column differs where FastAPI itself does more work for the endpoint (body field, dependency, path, query).

The scenario names: **policies-rules/PxR** is P policies of R rules each; **identity-source** is where the caller's identity comes from; **identity-resolver** is a custom resolver; **identity-combination** is an identity of 1 to 5 parts (`IP | header | ...`); **identity-value-size** is the size of the identity's value; **action** is the action applied, **idle** (configured, never reached) or **triggered** (one caller exceeds the limit, so the action is applied); **budget** is the policy as an endpoint limit, or as a `Budget` on 1 or 5 endpoints sharing one count; **exempt** is no exempt function, or one (sync or async) returning False (every request counted) or True (never counted); **key-format** is short or long Redis keys.

| Scenario | Added p50, memory (ms) | Added p50, Redis VM (ms) | Req/s at concurrency 50, Redis VM, with / without |
| --- | --- | --- | --- |
| identity-source/ip (the reference) | +0.12 | +0.33 | 2,891 / 8,733 |
| identity-source/header | +0.12 | +0.35 | 2,882 / 8,797 |
| identity-source/cookie | +0.11 | +0.34 | 2,884 / 8,888 |
| identity-source/authorization | +0.11 | +0.32 | 2,879 / 8,792 |
| identity-source/path | +0.12 | +0.35 | 2,739 / 7,909 |
| identity-source/query | +0.13 | +0.33 | 2,688 / 7,587 |
| identity-source/body-field | +0.13 | +0.35 | 2,501 / 6,733 |
| identity-source/dependency | +0.12 | +0.38 | 2,154 / 3,882 |
| identity-resolver/trivial | +0.11 | +0.32 | 2,862 / 8,776 |
| identity-resolver/realistic (verifies a signed token) | +0.12 | +0.33 | 2,808 / 8,773 |
| identity-combination/1-part | +0.12 | +0.33 | 2,871 / 8,852 |
| identity-combination/2-parts | +0.12 | +0.36 | 2,867 / 8,882 |
| identity-combination/3-parts | +0.13 | +0.33 | 2,837 / 8,848 |
| identity-combination/5-parts | +0.13 | +0.33 | 2,796 / 8,913 |
| identity-value-size/10b | +0.11 | +0.33 | 2,938 / 8,787 |
| identity-value-size/200b | +0.11 | +0.35 | 2,866 / 8,628 |
| identity-value-size/4kb | +0.11 | +0.32 | 2,827 / 8,477 |
| action/reject (idle) | +0.11 | +0.33 | 2,875 / 8,837 |
| action/reject (triggered) | +0.12 | +0.34 | 2,862 / 8,828 |
| action/lockout (idle) | +0.12 | +0.36 | 2,840 / 8,890 |
| action/lockout (triggered) | +0.13 | +0.33 | 2,796 / 8,825 |
| action/random-lockout (idle) | +0.13 | +0.34 | 2,817 / 8,987 |
| action/random-lockout (triggered) | +0.14 | +0.35 | 2,780 / 8,688 |
| action/escalating-lockout (idle) | +0.13 | +0.36 | 2,680 / 8,594 |
| action/escalating-lockout (triggered) | +0.13 | +0.35 | 2,715 / 8,855 |
| budget/endpoint-limit | +0.12 | +0.34 | 2,896 / 8,874 |
| budget/1-endpoint | +0.10 | +0.32 | 3,010 / 8,752 |
| budget/5-endpoints | +0.10 | +0.30 | 2,963 / 8,696 |
| exempt/none | +0.11 | +0.33 | 2,886 / 8,770 |
| exempt/sync-false | +0.12 | +0.36 | 2,834 / 8,846 |
| exempt/async-false | +0.12 | +0.33 | 2,889 / 8,796 |
| exempt/sync-true (every caller exempt) | +0.01 | +0.01 | 8,067 / 8,931 |
| key-format/short | +0.12 | +0.33 | 2,901 / 8,919 |
| key-format/long | +0.12 | +0.34 | 2,914 / 8,878 |
| policies-rules/1x1 | +0.11 | +0.34 | 2,916 / 8,923 |
| policies-rules/1x3 | +0.14 | +0.37 | 2,764 / 8,914 |
| policies-rules/3x1 | +0.20 | +0.46 | 2,295 / 8,934 |
| policies-rules/5x1 | +0.27 | +0.54 | 2,003 / 8,766 |
| policies-rules/5x3 | +0.33 | +0.69 | 1,751 / 8,849 |

An exempt caller is almost free (+0.01 ms): the check is skipped entirely. A triggered action costs the same as an idle one.

## Features

`RateLimitInfo` adds almost nothing per request (+0.01 ms), though about 7 % fewer requests per second at full load; failure counting costs one extra round trip on Redis (about +0.1 ms), since a success is refunded after the endpoint answers.

| Feature | Storage | Added p50 at concurrency 1 (ms) | Added p99 at concurrency 1 (ms) | Req/s at concurrency 50, with / without |
| --- | --- | --- | --- | --- |
| `RateLimitInfo` off | memory | +0.11 | +0.14 | 4,650 / 8,715 |
| `RateLimitInfo` on | memory | +0.14 | +0.16 | 4,314 / 8,601 |
| `RateLimitInfo` off | Redis VM | +0.35 | +0.38 | 2,908 / 8,929 |
| `RateLimitInfo` on | Redis VM | +0.36 | +0.41 | 2,718 / 8,679 |
| failure counting, mixed answers | memory | +0.17 | +0.19 | 3,653 / 8,555 |
| failure counting, mixed answers | Redis VM | +0.44 | +0.47 | 2,147 / 8,641 |
| failure counting, mixed answers | Memorystore | +0.71 | +0.93 | 2,142 / 8,655 |

Failure counting lowers throughput at full load more than its latency suggests (about 26 % fewer requests per second on Redis than the reference), because every allowed request makes two calls to Redis.

## Exactness under 1000 simultaneous requests

Each burst sends 1000 requests at the same instant over raw sockets to an endpoint limited to 100. Every burst allowed exactly 100: the check and the count happen in one atomic step (one Lua script on Redis, one lock in memory), so there is no race.

| Storage | Workers | Bursts exact | Most allowed | p50 answer time (ms) | Slowest p99 (ms) | Stalled answers |
| --- | --- | --- | --- | --- | --- | --- |
| memory | 1 | 20 of 20 | 100 | 175 | 225 | 4 |
| Memorystore | 1 | 20 of 20 | 100 | 390 | 699 | 0 |
| Memorystore | 4 | 20 of 20 | 100 | 134 | 458 | 0 |
| Redis VM | 1 | 20 of 20 | 100 | 375 | 659 | 0 |
| Redis VM | 4 | 20 of 20 | 100 | 133 | 581 | 0 |

The answer times are for the whole burst queued at once, so they measure how fast the app drains 1000 requests, not a single request's cost. The 4 stalled answers (memory, 1 worker) were TCP packet losses on the network: they still arrived with the right status and are counted apart.

## Stability over 45 minutes

A steady load for 45 minutes, in 9 segments of 5 minutes, with many distinct callers.

| Storage | Req/s | p99 over the segments (ms) | App memory growth | Redis memory growth | Keys in Redis | Keys a minute after the load |
| --- | --- | --- | --- | --- | --- | --- |
| Redis VM | about 3,700 | 3.2 to 10.8, no trend | x1.00 | x0.97 | about 277,000, flat | 0 |
| memory | about 5,920 | 2.7 to 7.6, no trend | x1.88 | - | - | - |

With Redis, nothing grows: every key expires on its own, and all of them were gone a minute after the load stopped. With in-memory storage the app's memory nearly doubled, because an entry is only cleaned up when the same key is used again: with many distinct callers, it keeps growing. In-memory storage suits development, tests and small apps, not long-running servers with many callers.

## Redis outages and Memorystore failovers

Each outage ran under load with 4 workers and 50 connections, with redis-py's socket timeout at 0.5 s or unset. Every case behaved as `outages.md` documents: FAIL_OPEN allows, FAIL_CLOSED refuses with 503, and after the outage the same app process recovered at once, with no restart and its counting resumed.

| Outage | Mode | Socket timeout | Req/s before | Req/s during | p99 during (ms) | Answers during | After (req/s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Redis stopped | FAIL_CLOSED | 0.5 s | 7,218 | 7,030 | 9.70 | 421,957 × 503 | 7,230 |
| Redis stopped | FAIL_CLOSED | none | 7,409 | 7,116 | 9.48 | 427,071 × 503 | 7,404 |
| Redis stopped | FAIL_OPEN | 0.5 s | 7,224 | 7,034 | 9.80 | 422,171 × 200 | 7,436 |
| Redis stopped | FAIL_OPEN | none | 7,257 | 7,054 | 9.83 | 423,358 × 200 | 7,233 |
| Redis frozen | FAIL_CLOSED | 0.5 s | 7,226 | 95 | 505 | 5,712 × 503 | 7,387 |
| Redis frozen | FAIL_CLOSED | none | 7,219 | 10 | 5,009 | 576 × 503 | 7,217 |
| Redis frozen | FAIL_OPEN | 0.5 s | 7,299 | 95 | 505 | 5,712 × 200 | 7,378 |
| Redis frozen | FAIL_OPEN | none | 7,253 | 10 | 5,008 | 576 × 200 | 7,254 |
| Memorystore failover | FAIL_CLOSED | 0.5 s | 7,164 | 6,270 | 502 | 316,936 × 200, 1,624 × 503 | 6,863 |
| Memorystore failover | FAIL_CLOSED | none | 6,898 | 6,763 | 22.1 | 341,558 × 200, 1,323 × 503 | 7,301 |
| Memorystore failover | FAIL_OPEN | 0.5 s | 7,152 | 6,362 | 502 | 355,646 × 200 | 6,897 |
| Memorystore failover | FAIL_OPEN | none | 6,881 | 6,348 | 41.7 | 323,156 × 200 | 7,201 |

- **A stopped Redis is cheap:** the connection is refused at once, so the app keeps answering at almost full speed, all 503 or all 200 depending on the mode.
- **A frozen Redis is the dangerous case:** with a 0.5 s timeout every request waits 0.5 s and then gets its answer (95 req/s). With no timeout, the frozen Redis holds every connection, so each request waits until the connection pool gives up (the benchmark app's pool waits at most 5 s for a free connection) and then gets its answer: 10 req/s, with a p99 of 5 s. Always set a socket timeout.
- **A Memorystore failover is a stall of a few seconds, whatever the policy:** while the primary switches, the app answers far fewer requests. FAIL_CLOSED refused about 1,300 to 1,600 requests in that time; FAIL_OPEN refused none, but answered as few as 3,173 requests in 5 s. The policy only decides whether the requests answered during the stall are allowed or refused.

The worst 5 seconds of each failover, against about 31,000 to 37,000 requests answered in every other 5 seconds:

| Failover | Seconds | Requests answered | Refused (503) | Share refused |
| --- | --- | --- | --- | --- |
| FAIL_CLOSED, 0.5 s timeout | 15–20 | 11,626 | 1,589 | 13.7 % |
| FAIL_CLOSED, no timeout | 15–20 | 22,942 | 1,323 | 5.8 % |
| FAIL_OPEN, 0.5 s timeout | 15–20 | 9,746 | 0 | 0 % |
| FAIL_OPEN, no timeout | 20–25 | 3,173 | 0 | 0 % |

The socket timeout did not make the stall shorter: the dips came both with and without it. The first run of this benchmark showed the same stall (as few as 432 requests in 5 s). Every 5 seconds of each failover is in the full report.

## Recommendations

**For people using the library**

- Set a short socket timeout on the Redis client (0.5 s was measured): without one, a frozen Redis makes every request wait until the connection pool gives up.
- Use a larger or blocking connection pool than redis-py's default: the benchmark used a blocking pool of 1000 connections with a 5 s wait.
- Use Redis, not in-memory storage, for long-running servers with many distinct callers.
- Prefer a Redis close to the app: Memorystore cost about twice a Redis VM in the same zone; TLS cost nothing extra.
- Plan capacity at about 80 % of the limited maximum, and keep the number of policies and rules per endpoint small.

**For the library**

- 0.1.1 (docs): the connection pool, in-memory storage growth, the socket timeout with these figures, and a capacity-planning note.
- 0.2 (performance): reduce the Python work around each Redis call (0.37 ms of CPU per request), for example with the `hiredis` parser, a simpler reply from the Lua script than JSON, and fewer objects built per policy and rule. None of these is measured yet; the planned micro-benchmarks are the way to choose.

## How it was measured

| Item | Detail |
| --- | --- |
| Library | fastapi-heimdall 0.1.0, installed from PyPI; its 1182 tests run against the installed package in every session |
| Machines | Google Cloud, us-central1-a: app, Redis and load generator each on its own c3-standard-4 (4 vCPU), no public IPs, placed close together (compact placement) |
| Redis | Redis on its own VM; Memorystore Standard (high availability), plain and TLS |
| App | FastAPI on uvicorn, 1 or 4 workers, Python 3.14; the endpoint returns at once, with and without the limiter |
| Load | `wrk` for maximum throughput, `wrk2` for fixed rates, raw sockets for bursts; 10 s request timeout |
| Repeats | each figure is the median of 3 runs after a warm-up (configuration: 30 s each; the rest: 60 s) |
| Checks | before and after each run, the limiter's behaviour is checked; a run with a failed check is marked FAIL |
| Data | 253 runs from 2 sessions run in parallel on 31 December 2026 and 1 January 2027: `configuration` alone, and every other group together. The median time to open a TCP connection from the load generator was the same in both (0.27 ms to the app, 0.26 ms to the Redis VM, 0.32 to 0.33 ms to Memorystore) |

This is the second full run. The first (7 sessions, 30 and 31 December) placed one session's machines further apart, so its configuration tables could not be compared with the rest; its conclusions were the same, and its report stays in the repository's history.

## Read with care

- **The endpoint does no work.** In an endpoint with real work, the same added milliseconds are a far smaller share: the -40 % to -80 % throughput changes are the worst case, not what an app will see.
- **Differences under about 0.05 ms at concurrency 1 are within the noise.**
- **2 runs have a spread over 10 % between their 3 repeats;** the report marks them with `*`.
- **One cloud, one machine type, one zone.** Other machines, regions or a busier network will give other absolute numbers.

The full tables and charts are in the [full report](report.md), and every figure is in [summary.json](https://github.com/Achyut-sudo/fastapi-heimdall/blob/bench/v0.1.0/benchmarks/results/0.1.0/summary.json).
