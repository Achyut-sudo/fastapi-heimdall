# fastapi-heimdall 0.1.0 performance analysis

31 December 2026

fastapi-heimdall 0.1.0 adds about 0.13 ms per request with in-memory storage, 0.35 ms with Redis in the same zone and 0.75 ms with Memorystore; it allowed exactly the limit in every burst of 1000 simultaneous requests, stayed flat over 45 minutes on Redis, and handled every Redis outage as documented. All 253 runs passed their behaviour checks. The figures come from Google Cloud (app, Redis and load generator on separate c3-standard-4 machines) with an endpoint that does no work, so they show the limiter's cost at its largest share.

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
| How much latency does the limiter add per request? | memory +0.13 ms, Redis VM +0.35 ms, Memorystore +0.75 ms (p50, one request at a time); p99 adds +0.15, +0.40 to 0.46 and +0.93 to 1.21 ms |
| Does TLS to Memorystore cost more? | no: +0.74 ms with and without TLS |
| How much capacity does it take? | on an empty endpoint, 4 workers: 21,500 req/s without, about 11,000 with memory, about 7,200 with Redis or Memorystore |
| What limits throughput? | the app's CPU: 400 % (all 4 cores) at saturation, while the Redis VM uses 17 % |
| How much CPU per request? | 0.17 ms in the app with memory, 0.38 ms with Redis or Memorystore |
| Does it scale with workers? | yes: 1 to 4 workers gives x2.5, the same as without the limiter |
| What makes it more expensive? | only the number of policies and rules: +0.25 ms for 1 x 1 up to +0.69 ms for 5 x 3 (Redis) |
| What does not matter? | the identity source, the number of identity parts, the value size up to 4 KB, the action, budgets, exempt functions, the key format |
| Latency at a realistic load? | at 80 % of the limited maximum: p50 +1 to 2.5 ms, p99 about 5 to 6 ms |
| Is it exact under contention? | yes: 100 of 100 bursts of 1000 simultaneous requests allowed exactly 100 |
| Is it stable over time? | with Redis, yes: memory and keys flat over 45 minutes; in-memory storage grew x1.89 with distinct callers |
| What happens when Redis fails? | as documented: FAIL_OPEN allows, FAIL_CLOSED refuses with 503; recovery immediate, without a restart; a Memorystore failover stalls the app for up to about 5 s |
| What should users set? | a short socket timeout (a frozen Redis without one hangs requests) and a larger or blocking connection pool |

## Correctness

Every one of the 253 runs passed its behaviour checks: 551 checks passed, 11 were skipped (the Redis key checks on in-memory storage, which has no keys to inspect) and 1 is informational (in-memory storage's memory growth over the soak). The library's own 1182 tests passed in every session, against the installed package.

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
| memory | 1 | 0.15 | 0.28 | +0.13 | 0.21 | 0.37 | +0.15 |
| memory | 4 | 0.16 | 0.29 | +0.13 | 0.21 | 0.38 | +0.16 |
| Redis VM | 1 | 0.15 | 0.50 | +0.34 | 0.21 | 0.61 | +0.40 |
| Redis VM | 4 | 0.15 | 0.53 | +0.37 | 0.21 | 0.68 | +0.46 |
| Memorystore | 1 | 0.16 | 0.90 | +0.74 | 0.21 | 1.26 | +1.04 |
| Memorystore | 4 | 0.15 | 0.93 | +0.77 | 0.21 | 1.43 | +1.21 |
| Memorystore TLS | 1 | 0.16 | 0.90 | +0.74 | 0.21 | 1.15 | +0.93 |
| Memorystore TLS | 4 | 0.15 | 0.90 | +0.74 | 0.21 | 1.16 | +0.95 |

The cost is mostly the round trip to Redis: Memorystore's network path is about twice as long as a Redis VM's in the same zone, and TLS adds nothing measurable. Rejecting a request costs the same or slightly less than allowing it (Redis: +0.34 ms either way; 3 to 9 % more requests per second), since a rejected request skips the counting step.

## Throughput and CPU

Under full load the app's CPU is the limit, never Redis: with 4 workers at 50 requests in flight the app runs at 400 % (all 4 cores) while the Redis VM uses 17 %. The limiter's cost is Python work in the app, about 0.17 ms of CPU per request with memory and 0.38 ms with Redis or Memorystore.

| Storage (4 workers, concurrency 50) | Req/s with | Req/s without | App CPU per request with (ms) | Of which the limiter (ms) | Redis server CPU |
| --- | --- | --- | --- | --- | --- |
| memory | 11,049 | 20,926 | 0.36 | 0.17 | - |
| Redis VM | 7,123 | 21,511 | 0.56 | 0.38 | 17 % |
| Memorystore | 7,021 | 21,508 | 0.57 | 0.38 | 71 % |
| Memorystore TLS | 6,745 | 21,592 | 0.59 | 0.41 | 68 % |

The Redis path costs twice the in-memory path inside the app: building the command, the round trip through redis-py and decoding the script's reply. The Redis VM itself stays mostly idle.

| Storage (concurrency 50) | 1 worker (req/s) | 4 workers (req/s) | Scaling | Scaling without the limiter |
| --- | --- | --- | --- | --- |
| memory | 4,498 | 11,049 | x2.46 | x2.48 |
| Redis VM | 2,820 | 7,123 | x2.53 | x2.43 |
| Memorystore | 2,819 | 7,021 | x2.49 | x2.43 |

The limiter scales with workers exactly as the app does without it, so it adds no contention between workers.

## Throughput and latency against concurrency

The reference policy from 1 to 200 requests in flight. Throughput levels off once the workers' CPU is full (concurrency 10 with 1 worker, 50 with 4); beyond that, latency grows with queueing, not with the limiter's work.

| Storage | Workers | Concurrency | Req/s with | Req/s without | Change | p50 with (ms) | p50 without (ms) | p99 with (ms) | p99 without (ms) | App CPU | Redis CPU |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| memory | 1 | 1 | 3,367 | 5,768 | −42 % | 0.28 | 0.16 | 0.39 | 0.25 | 80 % | - |
| memory | 1 | 10 | 4,280 | 8,855 | −52 % | 1.63 | 0.78 | 3.34 | 1.63 | 100 % | - |
| memory | 1 | 50 | 4,572 | 8,533 | −46 % | 10.3 | 5.50 | 20.6 | 11.0 | 100 % | - |
| memory | 1 | 200 | 4,315 | 8,002 | −46 % | 45.1 | 23.9 | 1,022 | 205 | 100 % | - |
| memory | 4 | 1 | 3,362 | 5,874 | −43 % | 0.28 | 0.16 | 0.36 | 0.21 | 80 % | - |
| memory | 4 | 10 | 9,997 | 18,642 | −46 % | 0.73 | 0.38 | 1.58 | 0.83 | 389 % | - |
| memory | 4 | 50 | 11,183 | 21,226 | −47 % | 3.91 | 2.10 | 8.40 | 4.49 | 400 % | - |
| memory | 4 | 200 | 11,471 | 21,810 | −47 % | 17.1 | 8.95 | 34.4 | 18.0 | 400 % | - |
| Redis VM | 1 | 1 | 1,856 | 5,846 | −68 % | 0.53 | 0.16 | 0.62 | 0.21 | 76 % | 5 % |
| Redis VM | 1 | 10 | 2,593 | 8,819 | −71 % | 2.80 | 0.79 | 4.28 | 1.62 | 100 % | 7 % |
| Redis VM | 1 | 50 | 2,848 | 8,651 | −67 % | 16.2 | 5.43 | 42.3 | 10.9 | 100 % | 7 % |
| Redis VM | 1 | 200 | 2,754 | 8,449 | −67 % | 69.9 | 23.3 | 941 | 184 | 100 % | 7 % |
| Redis VM | 4 | 1 | 1,863 | 5,756 | −68 % | 0.52 | 0.16 | 0.64 | 0.20 | 75 % | 5 % |
| Redis VM | 4 | 10 | 5,746 | 19,534 | −71 % | 1.72 | 0.36 | 1.92 | 0.77 | 300 % | 14 % |
| Redis VM | 4 | 50 | 7,258 | 21,730 | −67 % | 6.20 | 2.12 | 9.89 | 4.40 | 400 % | 17 % |
| Redis VM | 4 | 200 | 7,241 | 22,320 | −68 % | 26.7 | 8.78 | 60.9 | 17.6 | 400 % | 17 % |
| Memorystore | 1 | 1 | 1,342 | 5,701 | −76 % | 0.72 | 0.16 | 1.00 | 0.21 | 58 % | 17 % |
| Memorystore | 1 | 10 | 2,585 | 8,764 | −70 % | 2.80 | 0.79 | 4.26 | 1.63 | 100 % | 27 % |
| Memorystore | 1 | 50 | 2,867 | 8,739 | −67 % | 16.1 | 5.37 | 40.6 | 10.8 | 100 % | 29 % |
| Memorystore | 1 | 200 | 2,808 | 8,553 | −67 % | 68.0 | 23.0 | 892 | 52.2 | 100 % | 24 % |
| Memorystore | 4 | 1 | 1,390 | 5,853 | −76 % | 0.70 | 0.16 | 0.94 | 0.22 | 58 % | 17 % |
| Memorystore | 4 | 10 | 5,650 | 18,357 | −69 % | 1.23 | 0.38 | 2.24 | 0.79 | 298 % | 45 % |
| Memorystore | 4 | 50 | 7,337 | 21,724 | −66 % | 6.09 | 2.12 | 9.31 | 4.41 | 400 % | 53 % |
| Memorystore | 4 | 200 | 7,249 | 22,249 | −67 % | 26.6 | 8.78 | 62.3 | 17.6 | 400 % | 59 % |

With 200 requests in flight on a single worker, the app is heavily overloaded with or without the limiter: the slowest 0.1 % take 2.7 to 3.1 s (p99.9) and the very slowest 3.5 to 4.1 s with the limiter, against 1.4 to 1.6 s (p99.9) without. With 4 workers the same load stays below 63 ms at p99.

## Latency at a realistic load

`wrk2` sends a fixed number of requests per second, a share of the limited maximum measured just before, and the same rate to both endpoints. At 80 % of the maximum the limiter adds 1 to 2.5 ms at p50 and keeps p99 at about 5 to 6 ms on every storage; at 95 % requests queue and the tail grows to 80 to 250 ms at p99. Plan for peak traffic at or below about 80 % of the limited maximum.

| Storage | Workers | Share | Maximum (req/s) | Sent (req/s) | p50 with (ms) | p50 without (ms) | p99 with (ms) | p99 without (ms) | p99.9 with (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| memory | 1 | 50 % | 4,466 | 2,221 | 1.95 | 1.35 | 13.0 | 7.34 | 13.6 |
| memory | 1 | 80 % | 4,466 | 3,553 | 5.52 | 1.02 | 13.3 | 2.08 | 14.1 |
| memory | 1 | 95 % | 4,466 | 4,219 | 12.3 | 1.06 | 79.5 | 2.17 | 108 |
| memory | 4 | 50 % | 11,567 | 5,773 | 1.40 | 1.10 | 2.89 | 2.22 | 8.03 |
| memory | 4 | 80 % | 11,567 | 9,234 | 1.73 | 1.16 | 5.84 | 2.40 | 18.6 |
| memory | 4 | 95 % | 11,567 | 10,966 | 5.12 | 1.20 | 183 | 2.52 | 1,522 |
| Redis VM | 1 | 50 % | 2,780 | 1,389 | 1.92 | 1.17 | 3.55 | 6.78 | 4.21 |
| Redis VM | 1 | 80 % | 2,780 | 2,221 | 3.74 | 1.12 | 5.37 | 2.19 | 5.83 |
| Redis VM | 1 | 95 % | 2,780 | 2,633 | 79.4 | 1.06 | 193 | 2.13 | 411 |
| Redis VM | 4 | 50 % | 7,156 | 3,557 | 2.14 | 1.06 | 11.1 | 2.04 | 12.9 |
| Redis VM | 4 | 80 % | 7,156 | 5,715 | 3.50 | 1.18 | 6.06 | 2.34 | 9.56 |
| Redis VM | 4 | 95 % | 7,156 | 6,749 | 10.1 | 1.07 | 179 | 2.16 | 578 |
| Memorystore | 1 | 50 % | 2,780 | 1,383 | 2.32 | 1.18 | 27.3 | 6.93 | 60.0 |
| Memorystore | 1 | 80 % | 2,780 | 2,221 | 3.86 | 1.12 | 5.35 | 2.18 | 13.0 |
| Memorystore | 1 | 95 % | 2,780 | 2,637 | 43.1 | 1.07 | 222 | 2.20 | 590 |
| Memorystore | 4 | 50 % | 7,227 | 3,607 | 2.20 | 1.28 | 4.32 | 3.81 | 5.17 |
| Memorystore | 4 | 80 % | 7,227 | 5,771 | 2.99 | 1.31 | 5.83 | 3.74 | 10.2 |
| Memorystore | 4 | 95 % | 7,227 | 6,851 | 6.45 | 1.36 | 249 | 3.73 | 572 |

The 50 % rows are noisy: several have a higher p99 than the 80 % row of the same set-up, including on the endpoint without the limiter, so quote the 80 % rows.

## What changes the cost

Only the number of policies and rules on an endpoint changes the cost noticeably. Every policy and rule is checked in one Redis round trip, so latency grows gently, but each one adds Python work per request, which lowers throughput at full load.

| Set-up (Redis VM, 1 worker) | Added p50 at concurrency 1 (ms) | Req/s at concurrency 50, with / without |
| --- | --- | --- |
| 1 policy x 1 rule | +0.25 | 2,851 / 8,662 |
| 1 policy x 3 rules | +0.40 | 2,656 / 8,788 |
| 3 policies x 1 rule | +0.51 | 2,262 / 8,594 |
| 5 policies x 1 rule | +0.57 | 1,936 / 8,635 |
| 5 policies x 3 rules (the maximum) | +0.69 | 1,715 / 8,765 |

Every other setting stays within about 0.1 ms of the reference (+0.25 to 0.48 ms on Redis), which is close to the measuring noise at concurrency 1. The table holds every configuration scenario; the "without" column differs where FastAPI itself does more work for the endpoint (body field, dependency, path, query).

The configuration scenarios ran on machines placed further apart than the other sections: at concurrency 1 the endpoint without the limiter answers in about 0.86 ms here, against 0.16 ms elsewhere. That lowers their absolute times and requests/s at concurrency 1, but the added times are comparable with the other sections.

The scenario names: **policies-rules/PxR** is P policies of R rules each; **identity-source** is where the caller's identity comes from; **identity-resolver** is a custom resolver; **identity-combination** is an identity of 1 to 5 parts (`IP | header | ...`); **identity-value-size** is the size of the identity's value; **action** is the action applied, **idle** (configured, never reached) or **triggered** (one caller exceeds the limit, so the action is applied); **budget** is the policy as an endpoint limit, or as a `Budget` on 1 or 5 endpoints sharing one count; **exempt** is no exempt function, or one (sync or async) returning False (every request counted) or True (never counted); **key-format** is short or long Redis keys.

| Scenario | Added p50, memory (ms) | Added p50, Redis VM (ms) | Req/s at concurrency 50, Redis VM, with / without |
| --- | --- | --- | --- |
| identity-source/ip (the reference) | +0.17 | +0.29 | 2,873 / 8,829 |
| identity-source/header | +0.04 | +0.34 | 2,816 / 8,617 |
| identity-source/cookie | +0.05 | +0.33 | 2,861 / 8,759 |
| identity-source/authorization | +0.12 | +0.33 | 2,888 / 8,754 |
| identity-source/path | +0.10 | +0.29 | 2,698 / 7,768 |
| identity-source/query | +0.04 | +0.41 | 2,609 / 7,346 |
| identity-source/body-field | +0.17 | +0.46 | 2,418 / 6,734 |
| identity-source/dependency | +0.17 | +0.35 | 2,078 / 4,128 |
| identity-resolver/trivial | +0.07 | +0.36 | 2,780 / 8,622 |
| identity-resolver/realistic (verifies a signed token) | +0.06 | +0.35 | 2,703 / 8,532 |
| identity-combination/1-part | +0.22 | +0.32 | 2,831 / 8,722 |
| identity-combination/2-parts | +0.16 | +0.31 | 2,762 / 8,671 |
| identity-combination/3-parts | +0.20 | +0.33 | 2,748 / 8,548 |
| identity-combination/5-parts | +0.13 | +0.39 | 2,717 / 8,751 |
| identity-value-size/10b | +0.09 | +0.31 | 2,849 / 8,709 |
| identity-value-size/200b | +0.19 | +0.38 | 2,818 / 8,596 |
| identity-value-size/4kb | +0.10 | +0.39 | 2,775 / 8,222 |
| action/reject (idle) | +0.15 | +0.33 | 2,810 / 8,677 |
| action/reject (triggered) | +0.09 | +0.29 | 2,795 / 8,732 |
| action/lockout (idle) | +0.12 | +0.38 | 2,782 / 8,722 |
| action/lockout (triggered) | +0.16 | +0.31 | 2,776 / 8,697 |
| action/random-lockout (idle) | +0.06 | +0.38 | 2,781 / 8,735 |
| action/random-lockout (triggered) | +0.06 | +0.38 | 2,723 / 8,672 |
| action/escalating-lockout (idle) | +0.02 | +0.30 | 2,687 / 8,597 |
| action/escalating-lockout (triggered) | +0.12 | +0.34 | 2,683 / 8,755 |
| budget/endpoint-limit | +0.09 | +0.32 | 2,821 / 8,753 |
| budget/1-endpoint | +0.06 | +0.22 | 2,978 / 8,796 |
| budget/5-endpoints | +0.02 | +0.33 | 3,025 / 8,753 |
| exempt/none | +0.18 | +0.43 | 2,849 / 8,695 |
| exempt/sync-false | +0.15 | +0.48 | 2,833 / 8,777 |
| exempt/async-false | +0.17 | +0.44 | 2,777 / 8,723 |
| exempt/sync-true (every caller exempt) | −0.06 | +0.07 | 7,805 / 8,672 |
| key-format/short | +0.05 | +0.35 | 2,858 / 8,692 |
| key-format/long | +0.09 | +0.36 | 2,844 / 8,701 |
| policies-rules/1x1 | +0.20 | +0.25 | 2,851 / 8,662 |
| policies-rules/1x3 | +0.10 | +0.40 | 2,656 / 8,788 |
| policies-rules/3x1 | +0.16 | +0.51 | 2,262 / 8,594 |
| policies-rules/5x1 | +0.29 | +0.57 | 1,936 / 8,635 |
| policies-rules/5x3 | +0.41 | +0.69 | 1,715 / 8,765 |

An exempt caller is almost free (+0.07 ms on Redis): the check is skipped entirely. "Triggered" means the action's limit was reached during the load; it costs the same as idle.

## Features

`RateLimitInfo` is free; failure counting costs one extra round trip on Redis (about +0.1 ms), since a success is refunded after the endpoint answers.

| Feature | Storage | Added p50 at concurrency 1 (ms) | Added p99 at concurrency 1 (ms) | Req/s at concurrency 50, with / without |
| --- | --- | --- | --- | --- |
| `RateLimitInfo` off | memory | +0.12 | +0.15 | 4,505 / 8,473 |
| `RateLimitInfo` on | memory | +0.14 | +0.16 | 4,241 / 8,525 |
| `RateLimitInfo` off | Redis VM | +0.34 | +0.40 | 2,876 / 8,831 |
| `RateLimitInfo` on | Redis VM | +0.36 | +0.43 | 2,694 / 8,627 |
| failure counting, mixed answers | memory | +0.19 | +0.21 | 3,631 / 8,428 |
| failure counting, mixed answers | Redis VM | +0.46 | +0.53 | 2,133 / 8,580 |
| failure counting, mixed answers | Memorystore | +0.83 | +1.26 | 2,084 / 8,494 |

Failure counting lowers throughput at full load more than its latency suggests (about 25 % fewer requests per second on Redis than the reference), because every allowed request makes two calls to Redis.

## Exactness under 1000 simultaneous requests

Each burst sends 1000 requests at the same instant over raw sockets to an endpoint limited to 100. Every burst allowed exactly 100: the check and the count happen in one atomic step (one Lua script on Redis, one lock in memory), so there is no race.

| Storage | Workers | Bursts exact | Most allowed | p50 answer time (ms) | Slowest p99 (ms) | Stalled answers |
| --- | --- | --- | --- | --- | --- | --- |
| memory | 1 | 20 of 20 | 100 | 195 | 422 | 6 |
| Redis VM | 1 | 20 of 20 | 100 | 425 | 716 | 0 |
| Redis VM | 4 | 20 of 20 | 100 | 145 | 341 | 0 |
| Memorystore | 1 | 20 of 20 | 100 | 436 | 787 | 0 |
| Memorystore | 4 | 20 of 20 | 100 | 144 | 407 | 0 |

The answer times are for the whole burst queued at once, so they measure how fast the app drains 1000 requests, not a single request's cost. The 6 stalled answers (memory, 1 worker) were TCP packet losses on the network: they still arrived with the right status and are counted apart.

## Stability over 45 minutes

A steady load for 45 minutes, in 9 segments of 5 minutes, with many distinct callers.

| Storage | Req/s | p99 over the segments (ms) | App memory growth | Redis memory growth | Keys in Redis | Keys a minute after the load |
| --- | --- | --- | --- | --- | --- | --- |
| Redis VM | about 3,650 | 3.8 to 16.9, no trend | x1.00 | x1.00 | about 270,000, flat | 0 |
| memory | about 5,960 | 2.8 to 7.3, no trend | x1.89 | - | - | - |

With Redis, nothing grows: every key expires on its own, and all of them were gone a minute after the load stopped. With in-memory storage the app's memory nearly doubled, because an entry is only cleaned up when the same key is used again: with many distinct callers, it keeps growing. In-memory storage suits development, tests and small apps, not long-running servers with many callers.

## Redis outages and Memorystore failovers

Each outage ran under load with 4 workers and 50 connections, with redis-py's socket timeout at 0.5 s or unset. Every case behaved as `outages.md` documents: FAIL_OPEN allows, FAIL_CLOSED refuses with 503, and after the outage the same app process recovered at once, with no restart and its counting resumed.

| Outage | Mode | Socket timeout | Req/s before | Req/s during | p99 during (ms) | Answers during | After (req/s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Redis stopped | FAIL_CLOSED | 0.5 s | 7,281 | 6,970 | 10.0 | 418,321 × 503 | 7,286 |
| Redis stopped | FAIL_CLOSED | none | 7,168 | 6,967 | 9.8 | 418,182 × 503 | 7,179 |
| Redis stopped | FAIL_OPEN | 0.5 s | 7,179 | 6,932 | 10.0 | 415,998 × 200 | 7,161 |
| Redis stopped | FAIL_OPEN | none | 7,206 | 7,010 | 10.0 | 420,733 × 200 | 7,211 |
| Redis frozen | FAIL_CLOSED | 0.5 s | 7,190 | 95 | 505 | 5,712 × 503 | 7,335 |
| Redis frozen | FAIL_CLOSED | none | 7,205 | 10 | - | 576 × 503, 576 timeouts | 7,198 |
| Redis frozen | FAIL_OPEN | 0.5 s | 7,195 | 95 | 506 | 5,712 × 200 | 7,195 |
| Redis frozen | FAIL_OPEN | none | 7,363 | 10 | - | 576 × 200, 576 timeouts | 7,188 |
| Memorystore failover | FAIL_CLOSED | 0.5 s | 7,096 | 6,646 | 491 | 368,132 × 200, 1,461 × 503 | 6,738 |
| Memorystore failover | FAIL_CLOSED | none | 6,773 | 6,346 | 48.7 | 351,653 × 200, 1,282 × 503 | 7,227 |
| Memorystore failover | FAIL_OPEN | 0.5 s | 7,142 | 6,204 | 509 | 312,807 × 200 | 6,822 |
| Memorystore failover | FAIL_OPEN | none | 6,809 | 6,627 | 20.8 | 336,052 × 200 | 7,215 |

- **A stopped Redis is cheap:** the connection is refused at once, so the app keeps answering at almost full speed, all 503 or all 200 depending on the mode.
- **A frozen Redis is the dangerous case:** with a 0.5 s timeout every request waits 0.5 s and then gets its answer (95 req/s); with no timeout, requests hang until the client gives up (576 hit the load generator's 10 s timeout). Always set a socket timeout.
- **A Memorystore failover is a stall of up to about 5 seconds, whatever the policy:** while the primary switches, the app answers far fewer requests. FAIL_CLOSED refused about 1,300 to 1,500 requests in that time; FAIL_OPEN refused none, but answered as few as 432 requests in 5 s. The policy only decides whether the requests answered during the stall are allowed or refused.

The worst 5 seconds of each failover, against about 34,000 to 36,000 requests answered in every other 5 seconds:

| Failover | Requests answered | Refused (503) | Share refused |
| --- | --- | --- | --- |
| FAIL_CLOSED, 0.5 s timeout, 20–25 s | 24,135 | 190 | 0.8 % |
| FAIL_CLOSED, 0.5 s timeout, 15–20 s | 33,341 | 1,269 | 3.8 % |
| FAIL_CLOSED, no timeout | 3,197 | 1,282 | 40.1 % |
| FAIL_OPEN, 0.5 s timeout | 432 | 0 | 0 % |
| FAIL_OPEN, no timeout | 20,365 | 0 | 0 % |

The socket timeout did not make the stall shorter: the deepest dips came both with and without it, depending on when the switch fell in the 5-second slices. Every 5 seconds of each failover is in the full report.

## Recommendations

**For people using the library**

- Set a short socket timeout on the Redis client (0.5 s was measured): without one, a frozen Redis hangs requests.
- Use a larger or blocking connection pool than redis-py's default: the benchmark used a blocking pool of 1000 connections with a 5 s wait.
- Use Redis, not in-memory storage, for long-running servers with many distinct callers.
- Prefer a Redis close to the app: Memorystore cost twice a Redis VM in the same zone; TLS cost nothing extra.
- Plan capacity at about 80 % of the limited maximum, and keep the number of policies and rules per endpoint small.

**For the library**

- 0.1.1 (docs): the connection pool, in-memory storage growth, the socket timeout with these figures, and a capacity-planning note.
- 0.2 (performance): reduce the Python work around each Redis call (0.38 ms of CPU per request), for example with the `hiredis` parser, a simpler reply from the Lua script than JSON, and fewer objects built per policy and rule. None of these is measured yet; the planned micro-benchmarks are the way to choose.

## How it was measured

| Item | Detail |
| --- | --- |
| Library | fastapi-heimdall 0.1.0, installed from PyPI; its 1182 tests run against the installed package in every session |
| Machines | Google Cloud, us-central1-a: app, Redis and load generator each on its own c3-standard-4 (4 vCPU), no public IPs |
| Redis | Redis on its own VM; Memorystore Standard (high availability), plain and TLS |
| App | FastAPI on uvicorn, 1 or 4 workers, Python 3.14; the endpoint returns at once, with and without the limiter |
| Load | `wrk` for maximum throughput, `wrk2` for fixed rates, raw sockets for bursts; 10 s request timeout |
| Repeats | each figure is the median of 3 runs after a warm-up (configuration: 30 s each; the rest: 60 s) |
| Checks | before and after each run, the limiter's behaviour is checked; a run with a failed check is marked FAIL |
| Data | 253 runs from 7 sessions on 30 and 31 December 2026; 11 runs were rerun after fixes to the benchmark, and the rerun replaced the first: 6 whose key checks looked after the keys had expired (NOT CHECKED), 3 at concurrency 200 that failed because the load generator's 2 s timeout counted slow answers as errors, and 2 failovers measured again across their whole length |

## Read with care

- **The endpoint does no work.** In an endpoint with real work, the same added milliseconds are a far smaller share: the -40 % to -80 % throughput changes are the worst case, not what an app will see.
- **Absolute times at concurrency 1 depend on VM placement,** which Google chooses and which differs between sessions. Compare the added times, not the absolute ones, across tables.
- **Differences under about 0.1 ms at concurrency 1 are within the noise.**
- **26 runs have a spread over 10 % between their 3 repeats;** the report marks them with `*`.
- **One cloud, one machine type, one zone.** Other machines, regions or a busier network will give other absolute numbers.

The full tables are in the [full report](report.md), the same report with charts is the [interactive report](report.html), and every figure is in [summary.json](https://github.com/Achyut-sudo/fastapi-heimdall/blob/bench/v0.1.0/benchmarks/results/0.1.0/summary.json).
