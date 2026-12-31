# fastapi-heimdall 0.1.0: performance

With charts: [interactive report](report.html). The short version: [the performance analysis](index.md).

Measured on Google Cloud with three separate machines (the app, Redis, the load generator; c3-standard-4, one zone), the released package from PyPI, and every number checked for correct behaviour before it counts. Each figure is the median of 3 runs (configuration: 3 runs of 30 s; the rest: 3 runs of 60 s), after a warm-up. The endpoint itself does nothing, so the figures show the limiter's own cost at its largest share: in an endpoint with real work, the same added milliseconds are a far smaller share.

Generated 2026-12-31 12:16 UTC. How the benchmark works: `benchmarks/PLAN.md`.

## How to read this report

- **p50, p99:** half of the requests were answered faster than p50, and 99 % faster than p99: p99 is the slowest 1 %.
- **with, without:** the same endpoint with the limiter and without it, measured in the same run; Added is with minus without, the limiter's own cost.
- **Concurrency:** the requests in flight at once. At 1 nothing waits, so the times are the limiter's cost; at 50 or 200 the app is full and the times include queueing.
- **Workers:** the uvicorn worker processes, on the app's machine with 4 CPUs.
- **Requests/s:** the requests answered per second at full speed; Change compares it with the endpoint without the limiter.
- **Storage:** memory (inside the app's process), Redis VM (Redis on its own machine in the same zone), Memorystore (Google's managed Redis), with or without TLS.
- **Checks:** PASS means the limiter behaved correctly in that run (see Behaviour checks); a row marked * had repeats more than 10 % apart.

## The cost per request

One request at a time (concurrency 1), so no request waits for another: the difference between the endpoint with the limiter and the same endpoint without it is the limiter's own cost. The reference policy: one IP limit, never reached.

| Storage | Workers | p50 without (ms) | p50 with (ms) | Added p50 (ms) | p99 without (ms) | p99 with (ms) | Added p99 (ms) | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| memory | 1 | 0.15 | 0.28 | +0.13 | 0.21 | 0.37 | +0.15 | PASS |
| memory | 4 | 0.16 | 0.29 | +0.13 | 0.21 | 0.38 | +0.16 | PASS |
| Redis VM | 1 | 0.15 | 0.50 | +0.34 | 0.21 | 0.61 | +0.40 | PASS |
| Redis VM | 4 | 0.15 | 0.53 | +0.37 | 0.21 | 0.68 | +0.46 | PASS |
| Memorystore | 1 | 0.16 | 0.90 | +0.74 | 0.21 | 1.26 | +1.04 | PASS |
| Memorystore | 4 | 0.15 | 0.93 | +0.77 | 0.21 | 1.43 | +1.21 | PASS |
| Memorystore TLS | 1 | 0.16 | 0.90 | +0.74 | 0.21 | 1.15 | +0.93 | PASS |
| Memorystore TLS | 4 | 0.15 | 0.90 | +0.74 | 0.21 | 1.16 | +0.95 | PASS |

## Allowed and rejected

The reference policy, never reached (allowed), and a limit of 1 a minute, always exceeded (rejected).

| Scenario | Storage | Workers | Concurrency | Requests/s with | Requests/s without | Change | p50 with (ms) | Added p50 (ms) | p99 with (ms) | Added p99 (ms) | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| check/allowed | memory | 1 | 1 | 3,366 | 5,930 | −43 % | 0.28 | +0.13 | 0.37 | +0.15 | PASS |
| check/allowed | memory | 1 | 50 | 4,498 | 8,439 | −47 % | 10.4 | +4.88 | 20.9 | +9.78 | PASS |
| check/allowed | memory | 4 | 1 | 3,299 | 5,779 | −43 % | 0.29 | +0.13 | 0.38 | +0.16 | PASS |
| check/allowed | memory | 4 | 50 | 11,049 | 20,926 | −47 % | 3.96 | +1.75 | 8.06 | +3.17 | PASS |
| check/allowed | Redis VM | 1 | 1 | 1,942 | 6,004 | −68 % | 0.50 | +0.34 | 0.61 | +0.40 | PASS |
| check/allowed | Redis VM | 1 | 50 | 2,820 | 8,849 | −68 % | 16.4 | +11.1 | 41.8 | +31.2 | PASS |
| check/allowed | Redis VM | 4 | 1 | 1,837 | 5,984 | −69 % | 0.53 | +0.37 | 0.68 | +0.46 | PASS |
| check/allowed | Redis VM | 4 | 50 | 7,123 | 21,511 | −67 % | 6.34 | +4.21 | 10.2 | +5.73 | PASS |
| check/allowed | Memorystore | 1 | 1 | 1,085 | 5,870 | −82 % | 0.90 | +0.74 | 1.26 | +1.04 | PASS |
| check/allowed | Memorystore | 1 | 50 | 2,819 | 8,833 | −68 % | 16.1 | +10.8 | 46.7 | +36.1 | PASS |
| check/allowed | Memorystore | 4 | 1 | 1,051 | 5,870 | −82 % | 0.93 | +0.77 | 1.43 | +1.21 | PASS |
| check/allowed | Memorystore | 4 | 50 | 7,021 | 21,508 | −67 % | 6.51 | +4.35 | 10.4 | +5.94 | PASS |
| check/allowed | Memorystore TLS | 1 | 1 | 1,094 | 5,876 | −81 % | 0.90 | +0.74 | 1.15 | +0.93 | PASS |
| check/allowed | Memorystore TLS | 1 | 50 | 2,641 | 8,661 | −70 % | 17.2 | +11.8 | 47.2 | +36.4 | PASS |
| check/allowed | Memorystore TLS | 4 | 1 | 1,092 | 5,976 | −82 % | 0.90 | +0.74 | 1.16 | +0.95 | PASS |
| check/allowed | Memorystore TLS | 4 | 50 | 6,745 | 21,592 | −69 % | 6.61 | +4.44 | 10.7 | +6.18 | PASS |
| check/rejected | memory | 1 | 1 | 3,577 | 6,241 | −43 % | 0.27 | +0.12 | 0.34 | +0.13 | PASS |
| check/rejected | memory | 1 | 50 | 4,904 | 9,318 | −47 % | 9.57 | +4.54 | 19.2 | +9.10 | PASS |
| check/rejected | Redis VM | 1 | 1 | 1,994 | 6,216 | −68 % | 0.49 | +0.34 | 0.60 | +0.39 | PASS |
| check/rejected | Redis VM | 1 | 50 | 2,922 | 9,455 | −69 % | 15.8 | +10.9 | 44.7 | +34.8 | PASS |
| check/rejected | Memorystore | 1 | 1 | 1,103 | 6,315 | −83 % | 0.87 | +0.72 | 1.47 | +1.27 | PASS |
| check/rejected | Memorystore | 1 | 50 | 2,886 | 9,300 | −69 % | 15.8 | +10.8 | 40.0 | +29.9 | PASS |

Absolute times at concurrency 1 include the network time between the VMs, which depends on where Google placed them and differs between sessions: compare the Added columns across tables and sessions, not the absolute ones.

## Configuration

How the cost changes with the number of policies and rules, the identity source, the action, a budget, an exempt function and the key format.

| Scenario | Storage | Workers | Concurrency | Requests/s with | Requests/s without | Change | p50 with (ms) | Added p50 (ms) | p99 with (ms) | Added p99 (ms) | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| action/escalating-lockout (idle)* | memory | 1 | 1 | 1,043 | 1,072 | −3 % | 0.94 | +0.02 | 1.06 | +0.05 | PASS |
| action/escalating-lockout (triggered) | memory | 1 | 1 | 1,030 | 1,182 | −13 % | 0.95 | +0.12 | 1.06 | +0.14 | PASS |
| action/escalating-lockout (idle) | memory | 1 | 50 | 4,378 | 8,544 | −49 % | 10.0 | +5.27 | 20.6 | +10.8 | PASS |
| action/escalating-lockout (triggered) | memory | 1 | 50 | 4,175 | 8,572 | −51 % | 10.6 | +5.85 | 21.6 | +11.9 | PASS |
| action/escalating-lockout (idle)* | Redis VM | 1 | 1 | 829 | 1,120 | −26 % | 1.18 | +0.30 | 1.35 | +0.37 | PASS |
| action/escalating-lockout (triggered)* | Redis VM | 1 | 1 | 790 | 1,098 | −28 % | 1.24 | +0.34 | 1.50 | +0.50 | PASS |
| action/escalating-lockout (idle) | Redis VM | 1 | 50 | 2,687 | 8,597 | −69 % | 17.1 | +12.3 | 41.5 | +31.8 | PASS |
| action/escalating-lockout (triggered) | Redis VM | 1 | 50 | 2,683 | 8,755 | −69 % | 17.0 | +12.3 | 42.3 | +32.7 | PASS |
| action/lockout (idle)* | memory | 1 | 1 | 1,000 | 1,149 | −13 % | 0.98 | +0.12 | 1.18 | +0.20 | PASS |
| action/lockout (triggered)* | memory | 1 | 1 | 1,062 | 1,276 | −17 % | 0.92 | +0.16 | 1.10 | +0.21 | PASS |
| action/lockout (idle) | memory | 1 | 50 | 4,495 | 8,545 | −47 % | 9.76 | +4.97 | 19.9 | +10.2 | PASS |
| action/lockout (triggered) | memory | 1 | 50 | 4,375 | 8,591 | −49 % | 10.0 | +5.28 | 20.4 | +10.6 | PASS |
| action/lockout (idle) | Redis VM | 1 | 1 | 790 | 1,130 | −30 % | 1.24 | +0.38 | 1.40 | +0.42 | PASS |
| action/lockout (triggered)* | Redis VM | 1 | 1 | 829 | 1,123 | −26 % | 1.19 | +0.31 | 1.38 | +0.39 | PASS |
| action/lockout (idle) | Redis VM | 1 | 50 | 2,782 | 8,722 | −68 % | 16.6 | +11.9 | 41.0 | +31.5 | PASS |
| action/lockout (triggered) | Redis VM | 1 | 50 | 2,776 | 8,697 | −68 % | 16.5 | +11.8 | 41.3 | +31.7 | PASS |
| action/random-lockout (idle)* | memory | 1 | 1 | 1,065 | 1,132 | −6 % | 0.92 | +0.06 | 1.04 | +0.07 | PASS |
| action/random-lockout (triggered) | memory | 1 | 1 | 1,060 | 1,132 | −6 % | 0.92 | +0.06 | 1.09 | +0.13 | PASS |
| action/random-lockout (idle) | memory | 1 | 50 | 4,428 | 8,534 | −48 % | 9.92 | +5.13 | 20.2 | +10.4 | PASS |
| action/random-lockout (triggered) | memory | 1 | 50 | 4,287 | 8,669 | −51 % | 10.3 | +5.58 | 20.9 | +11.3 | PASS |
| action/random-lockout (idle) | Redis VM | 1 | 1 | 826 | 1,211 | −32 % | 1.19 | +0.38 | 1.35 | +0.43 | PASS |
| action/random-lockout (triggered) | Redis VM | 1 | 1 | 798 | 1,154 | −31 % | 1.23 | +0.38 | 1.38 | +0.42 | PASS |
| action/random-lockout (idle) | Redis VM | 1 | 50 | 2,781 | 8,735 | −68 % | 16.4 | +11.8 | 41.7 | +32.2 | PASS |
| action/random-lockout (triggered) | Redis VM | 1 | 50 | 2,723 | 8,672 | −69 % | 16.9 | +12.2 | 41.7 | +32.1 | PASS |
| action/reject (idle)* | memory | 1 | 1 | 1,022 | 1,220 | −16 % | 0.96 | +0.15 | 1.12 | +0.22 | PASS |
| action/reject (triggered)* | memory | 1 | 1 | 1,018 | 1,126 | −10 % | 0.96 | +0.09 | 1.10 | +0.10 | PASS |
| action/reject (idle) | memory | 1 | 50 | 4,533 | 8,391 | −46 % | 9.69 | +4.81 | 19.7 | +9.71 | PASS |
| action/reject (triggered) | memory | 1 | 50 | 4,549 | 8,553 | −47 % | 9.67 | +4.88 | 19.6 | +9.86 | PASS |
| action/reject (idle)* | Redis VM | 1 | 1 | 819 | 1,117 | −27 % | 1.20 | +0.33 | 1.37 | +0.35 | PASS |
| action/reject (triggered)* | Redis VM | 1 | 1 | 851 | 1,133 | −25 % | 1.16 | +0.29 | 1.32 | +0.34 | PASS |
| action/reject (idle) | Redis VM | 1 | 50 | 2,810 | 8,677 | −68 % | 16.4 | +11.7 | 41.4 | +31.9 | PASS |
| action/reject (triggered) | Redis VM | 1 | 50 | 2,795 | 8,732 | −68 % | 16.3 | +11.7 | 41.6 | +32.0 | PASS |
| budget/1-endpoint* | memory | 1 | 1 | 1,056 | 1,129 | −6 % | 0.93 | +0.06 | 1.07 | +0.10 | PASS |
| budget/1-endpoint | memory | 1 | 50 | 4,892 | 8,464 | −42 % | 8.97 | +4.16 | 18.2 | +8.33 | PASS |
| budget/1-endpoint | Redis VM | 1 | 1 | 901 | 1,125 | −20 % | 1.09 | +0.22 | 1.31 | +0.33 | PASS |
| budget/1-endpoint | Redis VM | 1 | 50 | 2,978 | 8,796 | −66 % | 15.5 | +10.8 | 40.0 | +30.5 | PASS |
| budget/5-endpoints* | memory | 1 | 1 | 1,094 | 1,109 | −1 % | 0.90 | +0.02 | 1.01 | +0.01 | PASS |
| budget/5-endpoints | memory | 1 | 50 | 4,970 | 8,512 | −42 % | 8.82 | +4.01 | 17.9 | +8.04 | PASS |
| budget/5-endpoints | Redis VM | 1 | 1 | 1,961 | 5,881 | −67 % | 0.49 | +0.33 | 0.67 | +0.47 | PASS |
| budget/5-endpoints | Redis VM | 1 | 50 | 3,025 | 8,753 | −65 % | 15.3 | +9.95 | 39.4 | +28.7 | PASS |
| budget/endpoint-limit* | memory | 1 | 1 | 991 | 1,087 | −9 % | 0.99 | +0.09 | 1.10 | +0.11 | PASS |
| budget/endpoint-limit | memory | 1 | 50 | 4,566 | 8,543 | −47 % | 9.61 | +4.83 | 19.6 | +9.81 | PASS |
| budget/endpoint-limit* | Redis VM | 1 | 1 | 853 | 1,179 | −28 % | 1.15 | +0.32 | 1.31 | +0.29 | PASS |
| budget/endpoint-limit | Redis VM | 1 | 50 | 2,821 | 8,753 | −68 % | 16.2 | +11.6 | 41.1 | +31.6 | PASS |
| exempt/async-false* | memory | 1 | 1 | 1,016 | 1,232 | −17 % | 0.96 | +0.17 | 1.09 | +0.19 | PASS |
| exempt/async-false | memory | 1 | 50 | 4,587 | 8,562 | −46 % | 9.58 | +4.80 | 19.4 | +9.57 | PASS |
| exempt/async-false | Redis VM | 1 | 1 | 797 | 1,235 | −35 % | 1.23 | +0.44 | 1.42 | +0.52 | PASS |
| exempt/async-false | Redis VM | 1 | 50 | 2,777 | 8,723 | −68 % | 16.4 | +11.7 | 41.7 | +32.2 | PASS |
| exempt/none* | memory | 1 | 1 | 984 | 1,199 | −18 % | 1.00 | +0.18 | 1.14 | +0.07 | PASS |
| exempt/none | memory | 1 | 50 | 4,514 | 8,601 | −48 % | 9.74 | +4.98 | 19.8 | +10.1 | PASS |
| exempt/none | Redis VM | 1 | 1 | 799 | 1,226 | −35 % | 1.22 | +0.43 | 1.46 | +0.54 | PASS |
| exempt/none | Redis VM | 1 | 50 | 2,849 | 8,695 | −67 % | 16.1 | +11.4 | 41.4 | +31.8 | PASS |
| exempt/sync-false | memory | 1 | 1 | 997 | 1,163 | −14 % | 0.99 | +0.15 | 1.10 | +0.11 | PASS |
| exempt/sync-false | memory | 1 | 50 | 4,650 | 8,591 | −46 % | 9.44 | +4.70 | 19.3 | +9.61 | PASS |
| exempt/sync-false | Redis VM | 1 | 1 | 767 | 1,213 | −37 % | 1.28 | +0.48 | 1.51 | +0.57 | PASS |
| exempt/sync-false | Redis VM | 1 | 50 | 2,833 | 8,777 | −68 % | 16.2 | +11.6 | 41.4 | +32.0 | PASS |
| exempt/sync-true* | memory | 1 | 1 | 1,154 | 1,089 | +6 % | 0.84 | −0.06 | 0.98 | −0.05 | PASS |
| exempt/sync-true | memory | 1 | 50 | 7,920 | 8,674 | −9 % | 5.24 | +0.52 | 10.6 | +1.07 | PASS |
| exempt/sync-true* | Redis VM | 1 | 1 | 1,135 | 1,231 | −8 % | 0.86 | +0.07 | 0.98 | +0.09 | PASS |
| exempt/sync-true | Redis VM | 1 | 50 | 7,805 | 8,672 | −10 % | 5.34 | +0.62 | 10.9 | +1.26 | PASS |
| identity-combination/1-part* | memory | 1 | 1 | 989 | 1,266 | −22 % | 0.99 | +0.22 | 1.14 | +0.18 | PASS |
| identity-combination/1-part | memory | 1 | 50 | 4,580 | 8,590 | −47 % | 9.63 | +4.88 | 19.5 | +9.85 | PASS |
| identity-combination/1-part* | Redis VM | 1 | 1 | 854 | 1,171 | −27 % | 1.15 | +0.32 | 1.29 | +0.33 | PASS |
| identity-combination/1-part | Redis VM | 1 | 50 | 2,831 | 8,722 | −68 % | 16.2 | +11.5 | 40.8 | +31.2 | PASS |
| identity-combination/2-parts* | memory | 1 | 1 | 1,022 | 1,231 | −17 % | 0.96 | +0.16 | 1.08 | +0.18 | PASS |
| identity-combination/2-parts | memory | 1 | 50 | 4,549 | 8,622 | −47 % | 9.65 | +4.90 | 19.6 | +9.97 | PASS |
| identity-combination/2-parts* | Redis VM | 1 | 1 | 831 | 1,121 | −26 % | 1.18 | +0.31 | 1.34 | +0.37 | PASS |
| identity-combination/2-parts | Redis VM | 1 | 50 | 2,762 | 8,671 | −68 % | 16.5 | +11.7 | 42.4 | +32.8 | PASS |
| identity-combination/3-parts* | memory | 1 | 1 | 992 | 1,235 | −20 % | 0.99 | +0.20 | 1.08 | +0.20 | PASS |
| identity-combination/3-parts | memory | 1 | 50 | 4,379 | 8,525 | −49 % | 10.1 | +5.28 | 20.5 | +10.7 | PASS |
| identity-combination/3-parts | Redis VM | 1 | 1 | 821 | 1,124 | −27 % | 1.20 | +0.33 | 1.37 | +0.38 | PASS |
| identity-combination/3-parts | Redis VM | 1 | 50 | 2,748 | 8,548 | −68 % | 16.6 | +11.8 | 41.5 | +31.8 | PASS |
| identity-combination/5-parts* | memory | 1 | 1 | 1,055 | 1,217 | −13 % | 0.93 | +0.13 | 1.05 | +0.10 | PASS |
| identity-combination/5-parts | memory | 1 | 50 | 4,330 | 8,486 | −49 % | 10.2 | +5.33 | 20.6 | +10.7 | PASS |
| identity-combination/5-parts | Redis VM | 1 | 1 | 784 | 1,127 | −30 % | 1.26 | +0.39 | 1.38 | +0.42 | PASS |
| identity-combination/5-parts | Redis VM | 1 | 50 | 2,717 | 8,751 | −69 % | 16.9 | +12.2 | 41.3 | +31.8 | PASS |
| identity-resolver/realistic | memory | 1 | 1 | 1,023 | 1,092 | −6 % | 0.96 | +0.06 | 1.06 | +0.07 | PASS |
| identity-resolver/realistic | memory | 1 | 50 | 4,429 | 8,414 | −47 % | 9.93 | +5.07 | 20.3 | +10.4 | PASS |
| identity-resolver/realistic* | Redis VM | 1 | 1 | 784 | 1,087 | −28 % | 1.25 | +0.35 | 1.39 | +0.40 | PASS |
| identity-resolver/realistic | Redis VM | 1 | 50 | 2,703 | 8,532 | −68 % | 16.9 | +12.1 | 47.6 | +37.9 | PASS |
| identity-resolver/trivial | memory | 1 | 1 | 1,035 | 1,117 | −7 % | 0.95 | +0.07 | 1.05 | +0.09 | PASS |
| identity-resolver/trivial | memory | 1 | 50 | 4,617 | 8,517 | −46 % | 9.54 | +4.75 | 19.3 | +9.59 | PASS |
| identity-resolver/trivial* | Redis VM | 1 | 1 | 849 | 1,236 | −31 % | 1.16 | +0.36 | 1.30 | +0.36 | PASS |
| identity-resolver/trivial | Redis VM | 1 | 50 | 2,780 | 8,622 | −68 % | 16.5 | +11.8 | 47.1 | +37.5 | PASS |
| identity-source/authorization | memory | 1 | 1 | 1,034 | 1,188 | −13 % | 0.95 | +0.12 | 1.06 | +0.13 | PASS |
| identity-source/authorization | memory | 1 | 50 | 4,666 | 8,495 | −45 % | 9.42 | +4.59 | 19.1 | +9.21 | PASS |
| identity-source/authorization* | Redis VM | 1 | 1 | 829 | 1,138 | −27 % | 1.19 | +0.33 | 1.32 | +0.36 | PASS |
| identity-source/authorization | Redis VM | 1 | 50 | 2,888 | 8,754 | −67 % | 15.9 | +11.3 | 40.4 | +30.8 | PASS |
| identity-source/body-field* | memory | 1 | 1 | 949 | 1,141 | −17 % | 1.03 | +0.17 | 1.19 | +0.22 | PASS |
| identity-source/body-field | memory | 1 | 50 | 3,634 | 6,480 | −44 % | 12.4 | +5.82 | 25.1 | +11.7 | PASS |
| identity-source/body-field* | Redis VM | 1 | 1 | 735 | 1,112 | −34 % | 1.34 | +0.46 | 1.49 | +0.52 | PASS |
| identity-source/body-field | Redis VM | 1 | 50 | 2,418 | 6,734 | −64 % | 18.9 | +12.7 | 52.2 | +39.4 | PASS |
| identity-source/cookie* | memory | 1 | 1 | 1,080 | 1,146 | −6 % | 0.91 | +0.05 | 1.06 | +0.08 | PASS |
| identity-source/cookie | memory | 1 | 50 | 4,755 | 8,660 | −45 % | 9.24 | +4.53 | 18.7 | +9.09 | PASS |
| identity-source/cookie* | Redis VM | 1 | 1 | 869 | 1,227 | −29 % | 1.13 | +0.33 | 1.28 | +0.41 | PASS |
| identity-source/cookie | Redis VM | 1 | 50 | 2,861 | 8,759 | −67 % | 15.9 | +11.3 | 40.5 | +31.0 | PASS |
| identity-source/dependency | memory | 1 | 1 | 856 | 999 | −14 % | 1.15 | +0.17 | 1.27 | +0.16 | PASS |
| identity-source/dependency | memory | 1 | 50 | 2,804 | 3,888 | −28 % | 16.0 | +5.38 | 70.7 | −9.79 | PASS |
| identity-source/dependency | Redis VM | 1 | 1 | 738 | 994 | −26 % | 1.34 | +0.35 | 1.49 | +0.39 | PASS |
| identity-source/dependency | Redis VM | 1 | 50 | 2,078 | 4,128 | −50 % | 22.4 | +11.8 | 49.5 | +11.4 | PASS |
| identity-source/header* | memory | 1 | 1 | 1,083 | 1,124 | −4 % | 0.91 | +0.04 | 1.01 | +0.04 | PASS |
| identity-source/header | memory | 1 | 50 | 4,686 | 8,605 | −46 % | 9.38 | +4.64 | 19.1 | +9.44 | PASS |
| identity-source/header* | Redis VM | 1 | 1 | 841 | 1,174 | −28 % | 1.17 | +0.34 | 1.29 | +0.38 | PASS |
| identity-source/header | Redis VM | 1 | 50 | 2,816 | 8,617 | −67 % | 16.4 | +11.6 | 41.0 | +31.3 | PASS |
| identity-source/ip* | memory | 1 | 1 | 1,040 | 1,271 | −18 % | 0.95 | +0.17 | 1.03 | +0.17 | PASS |
| identity-source/ip | memory | 1 | 50 | 4,616 | 8,555 | −46 % | 9.52 | +4.74 | 19.3 | +9.58 | PASS |
| identity-source/ip | Redis VM | 1 | 1 | 838 | 1,103 | −24 % | 1.18 | +0.29 | 1.28 | +0.30 | PASS |
| identity-source/ip | Redis VM | 1 | 50 | 2,873 | 8,829 | −67 % | 16.0 | +11.4 | 40.7 | +31.3 | PASS |
| identity-source/path* | memory | 1 | 1 | 992 | 1,105 | −10 % | 0.99 | +0.10 | 1.08 | +0.10 | PASS |
| identity-source/path | memory | 1 | 50 | 4,314 | 7,701 | −44 % | 10.2 | +4.83 | 20.6 | +9.75 | PASS |
| identity-source/path* | Redis VM | 1 | 1 | 840 | 1,112 | −24 % | 1.17 | +0.29 | 1.33 | +0.36 | PASS |
| identity-source/path | Redis VM | 1 | 50 | 2,698 | 7,768 | −65 % | 17.1 | +11.7 | 43.0 | +32.1 | PASS |
| identity-source/query* | memory | 1 | 1 | 1,072 | 1,117 | −4 % | 0.92 | +0.04 | 1.03 | +0.06 | PASS |
| identity-source/query | memory | 1 | 50 | 4,164 | 7,389 | −44 % | 10.6 | +4.93 | 21.5 | +10.0 | PASS |
| identity-source/query | Redis VM | 1 | 1 | 779 | 1,143 | −32 % | 1.26 | +0.41 | 1.45 | +0.46 | PASS |
| identity-source/query | Redis VM | 1 | 50 | 2,609 | 7,346 | −64 % | 17.6 | +11.9 | 43.8 | +32.2 | PASS |
| identity-value-size/10b | memory | 1 | 1 | 1,046 | 1,160 | −10 % | 0.94 | +0.09 | 1.07 | +0.11 | PASS |
| identity-value-size/10b | memory | 1 | 50 | 4,673 | 8,566 | −45 % | 9.41 | +4.64 | 19.1 | +9.33 | PASS |
| identity-value-size/10b | Redis VM | 1 | 1 | 813 | 1,094 | −26 % | 1.21 | +0.31 | 1.39 | +0.38 | PASS |
| identity-value-size/10b | Redis VM | 1 | 50 | 2,849 | 8,709 | −67 % | 16.0 | +11.3 | 40.6 | +31.0 | PASS |
| identity-value-size/200b* | memory | 1 | 1 | 1,006 | 1,249 | −19 % | 0.97 | +0.19 | 1.09 | +0.20 | PASS |
| identity-value-size/200b | memory | 1 | 50 | 4,647 | 8,520 | −45 % | 9.46 | +4.67 | 19.3 | +9.53 | PASS |
| identity-value-size/200b* | Redis VM | 1 | 1 | 830 | 1,216 | −32 % | 1.18 | +0.38 | 1.32 | +0.39 | PASS |
| identity-value-size/200b | Redis VM | 1 | 50 | 2,818 | 8,596 | −67 % | 16.4 | +11.7 | 42.3 | +32.6 | PASS |
| identity-value-size/4kb | memory | 1 | 1 | 991 | 1,107 | −11 % | 0.99 | +0.10 | 1.11 | +0.12 | PASS |
| identity-value-size/4kb | memory | 1 | 50 | 4,376 | 7,992 | −45 % | 10.0 | +4.94 | 20.4 | +9.84 | PASS |
| identity-value-size/4kb* | Redis VM | 1 | 1 | 797 | 1,142 | −30 % | 1.24 | +0.39 | 1.40 | +0.41 | PASS |
| identity-value-size/4kb | Redis VM | 1 | 50 | 2,775 | 8,222 | −66 % | 16.6 | +11.7 | 42.3 | +32.2 | PASS |
| key-format/long* | memory | 1 | 1 | 1,009 | 1,104 | −9 % | 0.97 | +0.09 | 1.11 | +0.09 | PASS |
| key-format/long | memory | 1 | 50 | 4,559 | 8,547 | −47 % | 9.64 | +4.85 | 19.5 | +9.78 | PASS |
| key-format/long | Redis VM | 1 | 1 | 1,861 | 5,782 | −68 % | 0.52 | +0.36 | 0.68 | +0.47 | PASS |
| key-format/long | Redis VM | 1 | 50 | 2,844 | 8,701 | −67 % | 16.2 | +10.8 | 44.2 | +33.4 | PASS |
| key-format/short* | memory | 1 | 1 | 1,109 | 1,168 | −5 % | 0.89 | +0.05 | 1.01 | +0.05 | PASS |
| key-format/short | memory | 1 | 50 | 4,652 | 8,482 | −45 % | 9.43 | +4.59 | 19.3 | +9.41 | PASS |
| key-format/short | Redis VM | 1 | 1 | 1,878 | 5,755 | −67 % | 0.51 | +0.35 | 0.71 | +0.49 | PASS |
| key-format/short | Redis VM | 1 | 50 | 2,858 | 8,692 | −67 % | 16.2 | +10.8 | 43.4 | +32.6 | PASS |
| policies-rules/1x1* | memory | 1 | 1 | 994 | 1,249 | −20 % | 0.99 | +0.20 | 1.08 | +0.21 | PASS |
| policies-rules/1x1 | memory | 1 | 50 | 4,577 | 8,551 | −46 % | 9.60 | +4.80 | 19.4 | +9.70 | PASS |
| policies-rules/1x1* | Redis VM | 1 | 1 | 861 | 1,096 | −21 % | 1.15 | +0.25 | 1.25 | +0.27 | PASS |
| policies-rules/1x1 | Redis VM | 1 | 50 | 2,851 | 8,662 | −67 % | 16.2 | +11.4 | 40.1 | +30.5 | PASS |
| policies-rules/1x3 | memory | 1 | 1 | 1,060 | 1,191 | −11 % | 0.93 | +0.10 | 0.99 | +0.09 | PASS |
| policies-rules/1x3 | memory | 1 | 50 | 4,125 | 8,461 | −51 % | 10.7 | +5.88 | 21.9 | +11.9 | PASS |
| policies-rules/1x3* | Redis VM | 1 | 1 | 771 | 1,124 | −31 % | 1.28 | +0.40 | 1.41 | +0.43 | PASS |
| policies-rules/1x3 | Redis VM | 1 | 50 | 2,656 | 8,788 | −70 % | 17.4 | +12.7 | 42.3 | +32.9 | PASS |
| policies-rules/3x1* | memory | 1 | 1 | 922 | 1,087 | −15 % | 1.07 | +0.16 | 1.18 | +0.18 | PASS |
| policies-rules/3x1 | memory | 1 | 50 | 3,334 | 8,470 | −61 % | 13.5 | +8.66 | 27.7 | +17.8 | PASS |
| policies-rules/3x1 | Redis VM | 1 | 1 | 736 | 1,173 | −37 % | 1.34 | +0.51 | 1.45 | +0.47 | PASS |
| policies-rules/3x1 | Redis VM | 1 | 50 | 2,262 | 8,594 | −74 % | 20.5 | +15.7 | 46.5 | +36.8 | PASS |
| policies-rules/5x1* | memory | 1 | 1 | 903 | 1,233 | −27 % | 1.09 | +0.29 | 1.26 | +0.39 | PASS |
| policies-rules/5x1 | memory | 1 | 50 | 2,710 | 8,488 | −68 % | 16.7 | +11.8 | 33.9 | +24.0 | PASS |
| policies-rules/5x1 | Redis VM | 1 | 1 | 698 | 1,165 | −40 % | 1.42 | +0.57 | 1.54 | +0.60 | PASS |
| policies-rules/5x1 | Redis VM | 1 | 50 | 1,936 | 8,635 | −78 % | 23.6 | +18.9 | 50.5 | +40.9 | PASS |
| policies-rules/5x3* | memory | 1 | 1 | 815 | 1,225 | −33 % | 1.21 | +0.41 | 1.34 | +0.44 | PASS |
| policies-rules/5x3 | memory | 1 | 50 | 2,183 | 8,581 | −75 % | 20.6 | +15.8 | 180.4 | +170.7 | PASS |
| policies-rules/5x3* | Redis VM | 1 | 1 | 647 | 1,173 | −45 % | 1.53 | +0.69 | 1.68 | +0.73 | PASS |
| policies-rules/5x3 | Redis VM | 1 | 50 | 1,715 | 8,765 | −80 % | 26.8 | +22.2 | 54.5 | +45.0 | PASS |

Scenario names: policies-rules/PxR is P policies of R rules each (1x1 is the reference); identity-source is where the caller's identity comes from (ip is the reference); identity-resolver is a custom resolver, trivial (returns a header) or realistic (decodes a signed token); identity-combination is an identity of 1 to 5 parts (IP | header | ...); identity-value-size is the size of the identity's value; action is Reject, Lockout, RandomLockout or EscalatingLockout, idle (configured, never reached) or triggered (one caller exceeds the limit, so the action is applied); budget is the policy as an endpoint limit, or as a Budget on 1 or 5 endpoints sharing one count; exempt is no exempt function, or one (sync or async) returning False (every request counted) or True (never counted); key-format is short or long Redis keys.
* the 3 runs differed by more than 10 % in requests per second: read that row with care.
This table ran in sessions whose machines were further apart: at concurrency 1 the endpoint without the limiter answers in about 0.86 ms here, against 0.16 ms in the other tables, so its requests/s and absolute times are lower. The Added columns are comparable: use those.

## Features

Failure counting with `count=FAILURES`, and an endpoint that reads `RateLimitInfo`.

| Scenario | Storage | Workers | Concurrency | Requests/s with | Requests/s without | Change | p50 with (ms) | Added p50 (ms) | p99 with (ms) | Added p99 (ms) | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| failure-counting/mixed | memory | 1 | 1 | 2,823 | 6,025 | −53 % | 0.34 | +0.19 | 0.42 | +0.21 | PASS |
| failure-counting/mixed | memory | 1 | 50 | 3,631 | 8,428 | −57 % | 12.9 | +7.35 | 25.9 | +14.7 | PASS |
| failure-counting/mixed | Redis VM | 1 | 1 | 1,591 | 5,978 | −73 % | 0.62 | +0.46 | 0.73 | +0.53 | PASS |
| failure-counting/mixed | Redis VM | 1 | 50 | 2,133 | 8,580 | −75 % | 21.8 | +16.4 | 48.9 | +37.9 | PASS |
| failure-counting/mixed | Memorystore | 1 | 1 | 982 | 5,989 | −84 % | 0.99 | +0.83 | 1.46 | +1.26 | PASS |
| failure-counting/mixed | Memorystore | 1 | 50 | 2,084 | 8,494 | −75 % | 22.1 | +16.6 | 49.1 | +38.0 | PASS |
| rate-limit-info/with | memory | 1 | 1 | 3,181 | 5,720 | −44 % | 0.30 | +0.14 | 0.38 | +0.16 | PASS |
| rate-limit-info/with | memory | 1 | 50 | 4,241 | 8,525 | −50 % | 11.1 | +5.56 | 22.2 | +11.1 | PASS |
| rate-limit-info/with | Redis VM | 1 | 1 | 1,860 | 5,862 | −68 % | 0.52 | +0.36 | 0.65 | +0.43 | PASS |
| rate-limit-info/with | Redis VM | 1 | 50 | 2,694 | 8,627 | −69 % | 17.2 | +11.8 | 46.8 | +35.8 | PASS |
| rate-limit-info/without | memory | 1 | 1 | 3,372 | 5,785 | −42 % | 0.28 | +0.12 | 0.36 | +0.15 | PASS |
| rate-limit-info/without | memory | 1 | 50 | 4,505 | 8,473 | −47 % | 10.4 | +4.85 | 20.9 | +9.75 | PASS |
| rate-limit-info/without | Redis VM | 1 | 1 | 1,941 | 5,764 | −66 % | 0.50 | +0.34 | 0.61 | +0.40 | PASS |
| rate-limit-info/without | Redis VM | 1 | 50 | 2,876 | 8,831 | −67 % | 16.1 | +10.8 | 41.0 | +30.3 | PASS |

Scenario names: failure-counting/mixed counts only failures (count=FAILURES), with half the answers 401 (counted) and half 200 (refunded); rate-limit-info/with reads RateLimitInfo in the endpoint, /without does not.
Absolute times at concurrency 1 include the network time between the VMs, which depends on where Google placed them and differs between sessions: compare the Added columns across tables and sessions, not the absolute ones.

## Throughput and latency against concurrency

The reference policy from 1 to 200 requests in flight.

| Scenario | Storage | Workers | Concurrency | Requests/s with | Requests/s without | Change | p50 with (ms) | Added p50 (ms) | p99 with (ms) | Added p99 (ms) | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| concurrency/levels | memory | 1 | 1 | 3,367 | 5,768 | −42 % | 0.28 | +0.12 | 0.39 | +0.14 | PASS |
| concurrency/levels | memory | 1 | 10 | 4,280 | 8,855 | −52 % | 1.63 | +0.85 | 3.34 | +1.72 | PASS |
| concurrency/levels | memory | 1 | 50 | 4,572 | 8,533 | −46 % | 10.3 | +4.75 | 20.6 | +9.54 | PASS |
| concurrency/levels | memory | 1 | 200 | 4,315 | 8,002 | −46 % | 45.1 | +21.2 | 1021.7 | +816.4 | PASS |
| concurrency/levels | memory | 4 | 1 | 3,362 | 5,874 | −43 % | 0.28 | +0.13 | 0.36 | +0.15 | PASS |
| concurrency/levels | memory | 4 | 10 | 9,997 | 18,642 | −46 % | 0.73 | +0.36 | 1.58 | +0.75 | PASS |
| concurrency/levels | memory | 4 | 50 | 11,183 | 21,226 | −47 % | 3.91 | +1.81 | 8.40 | +3.91 | PASS |
| concurrency/levels | memory | 4 | 200 | 11,471 | 21,810 | −47 % | 17.1 | +8.12 | 34.4 | +16.5 | PASS |
| concurrency/levels | Redis VM | 1 | 1 | 1,856 | 5,846 | −68 % | 0.53 | +0.37 | 0.62 | +0.41 | PASS |
| concurrency/levels | Redis VM | 1 | 10 | 2,593 | 8,819 | −71 % | 2.80 | +2.01 | 4.28 | +2.66 | PASS |
| concurrency/levels | Redis VM | 1 | 50 | 2,848 | 8,651 | −67 % | 16.2 | +10.8 | 42.3 | +31.4 | PASS |
| concurrency/levels | Redis VM | 1 | 200 | 2,754 | 8,449 | −67 % | 69.9 | +46.6 | 940.7 | +757.2 | PASS |
| concurrency/levels | Redis VM | 4 | 1 | 1,863 | 5,756 | −68 % | 0.52 | +0.36 | 0.64 | +0.43 | PASS |
| concurrency/levels | Redis VM | 4 | 10 | 5,746 | 19,534 | −71 % | 1.72 | +1.35 | 1.92 | +1.15 | PASS |
| concurrency/levels | Redis VM | 4 | 50 | 7,258 | 21,730 | −67 % | 6.20 | +4.07 | 9.89 | +5.49 | PASS |
| concurrency/levels | Redis VM | 4 | 200 | 7,241 | 22,320 | −68 % | 26.7 | +17.9 | 60.9 | +43.2 | PASS |
| concurrency/levels | Memorystore | 1 | 1 | 1,342 | 5,701 | −76 % | 0.72 | +0.56 | 1.00 | +0.79 | PASS |
| concurrency/levels | Memorystore | 1 | 10 | 2,585 | 8,764 | −70 % | 2.80 | +2.01 | 4.26 | +2.63 | PASS |
| concurrency/levels | Memorystore | 1 | 50 | 2,867 | 8,739 | −67 % | 16.1 | +10.7 | 40.6 | +29.8 | PASS |
| concurrency/levels | Memorystore | 1 | 200 | 2,808 | 8,553 | −67 % | 68.0 | +45.0 | 892.0 | +839.9 | PASS |
| concurrency/levels | Memorystore | 4 | 1 | 1,390 | 5,853 | −76 % | 0.70 | +0.54 | 0.94 | +0.72 | PASS |
| concurrency/levels* | Memorystore | 4 | 10 | 5,650 | 18,357 | −69 % | 1.23 | +0.85 | 2.24 | +1.44 | PASS |
| concurrency/levels | Memorystore | 4 | 50 | 7,337 | 21,724 | −66 % | 6.09 | +3.97 | 9.31 | +4.91 | PASS |
| concurrency/levels | Memorystore | 4 | 200 | 7,249 | 22,249 | −67 % | 26.6 | +17.8 | 62.3 | +44.7 | PASS |

* the 3 runs differed by more than 10 % in requests per second: read that row with care.
Absolute times at concurrency 1 include the network time between the VMs, which depends on where Google placed them and differs between sessions: compare the Added columns across tables and sessions, not the absolute ones.

## Latency at a fixed rate

`wrk2` sends a fixed number of requests per second, a share of the maximum measured just before, the same rate to both endpoints: this is the latency at a normal load, without queueing at saturation.

| Storage | Workers | Share of the maximum | Maximum (req/s) | Sent (req/s) | p50 with (ms) | p50 without (ms) | p99 with (ms) | p99 without (ms) | Added p99 (ms) | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| memory | 1 | 50 % | 4,466 | 2,221 | 1.95 | 1.35 | 13.0 | 7.34 | +5.61 | PASS |
| memory | 1 | 80 % | 4,466 | 3,553 | 5.52 | 1.02 | 13.3 | 2.08 | +11.2 | PASS |
| memory | 1 | 95 % | 4,466 | 4,219 | 12.3 | 1.06 | 79.5 | 2.17 | +77.3 | PASS |
| memory | 4 | 50 % | 11,567 | 5,773 | 1.40 | 1.10 | 2.89 | 2.22 | +0.67 | PASS |
| memory | 4 | 80 % | 11,567 | 9,234 | 1.73 | 1.16 | 5.84 | 2.40 | +3.45 | PASS |
| memory | 4 | 95 % | 11,567 | 10,966 | 5.12 | 1.20 | 183.3 | 2.52 | +180.8 | PASS |
| Redis VM | 1 | 50 % | 2,780 | 1,389 | 1.92 | 1.17 | 3.55 | 6.78 | −3.22 | PASS |
| Redis VM | 1 | 80 % | 2,780 | 2,221 | 3.74 | 1.12 | 5.37 | 2.19 | +3.17 | PASS |
| Redis VM | 1 | 95 % | 2,780 | 2,633 | 79.4 | 1.06 | 192.5 | 2.13 | +190.4 | PASS |
| Redis VM | 4 | 50 % | 7,156 | 3,557 | 2.14 | 1.06 | 11.1 | 2.04 | +9.05 | PASS |
| Redis VM | 4 | 80 % | 7,156 | 5,715 | 3.50 | 1.18 | 6.06 | 2.34 | +3.72 | PASS |
| Redis VM | 4 | 95 % | 7,156 | 6,749 | 10.1 | 1.07 | 179.2 | 2.16 | +177.0 | PASS |
| Memorystore | 1 | 50 % | 2,780 | 1,383 | 2.32 | 1.18 | 27.3 | 6.93 | +20.3 | PASS |
| Memorystore | 1 | 80 % | 2,780 | 2,221 | 3.86 | 1.12 | 5.35 | 2.18 | +3.17 | PASS |
| Memorystore | 1 | 95 % | 2,780 | 2,637 | 43.1 | 1.07 | 221.7 | 2.20 | +219.5 | PASS |
| Memorystore | 4 | 50 % | 7,227 | 3,607 | 2.20 | 1.28 | 4.32 | 3.81 | +0.51 | PASS |
| Memorystore | 4 | 80 % | 7,227 | 5,771 | 2.99 | 1.31 | 5.83 | 3.74 | +2.09 | PASS |
| Memorystore | 4 | 95 % | 7,227 | 6,851 | 6.45 | 1.36 | 248.7 | 3.73 | +245.0 | PASS |

Maximum is the endpoint with the limiter's own requests/s at full speed, measured just before; both endpoints are then sent the same rate (Sent).

## Exactness under 1000 simultaneous requests

Each burst releases 1000 requests from one caller at the same instant, against a limit of 100; every burst comes from a new caller.

| Storage | Workers | Bursts | Exactly the limit | Most allowed in one burst | Stalled answers | Unanswered | p50 (ms) | Slowest p99 (ms) | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| memory | 1 | 20 | 20 of 20 | 100 | 6 | 0 | 195.0 | 421.9 | PASS |
| Redis VM | 1 | 20 | 20 of 20 | 100 | 0 | 0 | 425.1 | 716.2 | PASS |
| Redis VM | 4 | 20 | 20 of 20 | 100 | 0 | 0 | 144.8 | 341.4 | PASS |
| Memorystore | 1 | 20 | 20 of 20 | 100 | 0 | 0 | 436.1 | 786.8 | PASS |
| Memorystore | 4 | 20 | 20 of 20 | 100 | 0 | 0 | 144.0 | 406.6 | PASS |

p50 and Slowest p99 are the times from sending a request to its answer while the whole burst of 1000 is queued at once: they show how fast the app works through a burst, not one request's cost. Unanswered requests got no answer at all.
A stalled answer is one whose status arrived but whose rest was delayed over 30 s on the network; it is counted by its status, and reported apart.

## Stability over 45 minutes

A steady rate (50 % of the maximum) for 45 minutes, in nine 5-minute segments, with every request from a new caller.

| Storage | p99, first segment (ms) | p99, last segment (ms) | App memory growth | Redis memory growth | Keys left 65 s after | Checks |
| --- | --- | --- | --- | --- | --- | --- |
| memory | 2.83 | 6.77 | × 1.89 | - | - | PASS |
| Redis VM | 3.84 | 16.9 | × 1.00 | × 1.00 | 0 | PASS |

Memory growth compares the end of the second segment with the end of the last one. In-memory storage removes an entry only when its key is used again, so with distinct callers its growth is expected and reported, not judged.

## Redis outages under load

Redis is stopped (connections refused), frozen (nothing answers), or Memorystore fails over, while 50 requests stay in flight; then it comes back.

| Policy | Storage | Socket timeout | Outage | Before (req/s) | During | After (req/s) | Same process, keys again | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FAIL_CLOSED | Redis VM | 0.5 s | freeze | 7,190 | 5,712 × 503; 95 req/s, p99 505.4 ms | 7,335 | yes | PASS |
| FAIL_CLOSED | Redis VM | 0.5 s | stop | 7,281 | 418,321 × 503; 6,970 req/s, p99 10.0 ms | 7,286 | yes | PASS |
| FAIL_CLOSED | Redis VM | none | freeze | 7,205 | 576 × 503; 10 req/s, p99 0.00 ms | 7,198 | yes | PASS |
| FAIL_CLOSED | Redis VM | none | stop | 7,168 | 418,182 × 503; 6,967 req/s, p99 9.81 ms | 7,179 | yes | PASS |
| FAIL_CLOSED | Memorystore | 0.5 s | failover | 7,096 | 368,132 × 200, 1,461 × 503 in 56 s; 1,461 refused over about 15 s | 6,738 | yes | PASS |
| FAIL_CLOSED | Memorystore | none | failover | 6,773 | 351,653 × 200, 1,282 × 503 in 56 s; 1,282 refused over about 5 s | 7,227 | yes | PASS |
| FAIL_OPEN | Redis VM | 0.5 s | freeze | 7,195 | 5,712 × 200; 95 req/s, p99 506.1 ms | 7,195 | yes | PASS |
| FAIL_OPEN | Redis VM | 0.5 s | stop | 7,179 | 415,998 × 200; 6,932 req/s, p99 9.96 ms | 7,161 | yes | PASS |
| FAIL_OPEN | Redis VM | none | freeze | 7,363 | 576 × 200; 10 req/s, p99 0.00 ms | 7,188 | yes | PASS |
| FAIL_OPEN | Redis VM | none | stop | 7,206 | 420,733 × 200; 7,010 req/s, p99 9.97 ms | 7,211 | yes | PASS |
| FAIL_OPEN | Memorystore | 0.5 s | failover | 7,142 | 312,807 × 200 in 50 s; none refused | 6,822 | yes | PASS |
| FAIL_OPEN | Memorystore | none | failover | 6,809 | 336,052 × 200 in 51 s; none refused | 7,215 | yes | PASS |

FAIL_CLOSED refuses requests with 503 while Redis cannot be reached; FAIL_OPEN allows them. The socket timeout is how long redis-py waits for Redis before giving up (none: it waits until the connection fails). Same process, keys again: after the outage, the same app process (no restart) counts in Redis again. A p99 of 0.00 ms means no latency was recorded: the requests waited until the load generator's 10 s timeout.

## Memorystore failover, FAIL_CLOSED, 0.5 s socket timeout: every 5 seconds

The requests answered in each 5 seconds of the failover, and how many of them were refused (503).

| Seconds | Requests answered | 200 | 503 | Share refused |
| --- | --- | --- | --- | --- |
| 0–5 | 36,390 | 36,390 | 0 | 0.0 % |
| 5–10 | 36,293 | 36,293 | 0 | 0.0 % |
| 10–15 | 35,946 | 35,946 | 0 | 0.0 % |
| 15–20 | 33,341 | 32,072 | 1,269 | 3.8 % |
| 20–25 | 24,135 | 23,945 | 190 | 0.8 % |
| 25–30 | 33,861 | 33,859 | 2 | 0.0 % |
| 30–35 | 34,348 | 34,348 | 0 | 0.0 % |
| 35–40 | 33,148 | 33,148 | 0 | 0.0 % |
| 40–45 | 34,398 | 34,398 | 0 | 0.0 % |
| 45–50 | 34,079 | 34,079 | 0 | 0.0 % |
| 50–55 | 33,654 | 33,654 | 0 | 0.0 % |

## Memorystore failover, FAIL_CLOSED, no socket timeout: every 5 seconds

The requests answered in each 5 seconds of the failover, and how many of them were refused (503).

| Seconds | Requests answered | 200 | 503 | Share refused |
| --- | --- | --- | --- | --- |
| 0–5 | 34,498 | 34,498 | 0 | 0.0 % |
| 5–10 | 34,025 | 34,025 | 0 | 0.0 % |
| 10–15 | 34,189 | 34,189 | 0 | 0.0 % |
| 15–20 | 34,500 | 34,500 | 0 | 0.0 % |
| 20–25 | 3,197 | 1,915 | 1,282 | 40.1 % |
| 25–30 | 34,132 | 34,132 | 0 | 0.0 % |
| 30–35 | 35,968 | 35,968 | 0 | 0.0 % |
| 35–40 | 35,420 | 35,420 | 0 | 0.0 % |
| 40–45 | 36,008 | 36,008 | 0 | 0.0 % |
| 45–50 | 35,455 | 35,455 | 0 | 0.0 % |
| 50–55 | 35,543 | 35,543 | 0 | 0.0 % |

## Memorystore failover, FAIL_OPEN, 0.5 s socket timeout: every 5 seconds

The requests answered in each 5 seconds of the failover, and how many of them were refused (503). FAIL_OPEN allows every request when Redis cannot answer, so none is refused: the failover shows only as fewer requests answered.

| Seconds | Requests answered | 200 | 503 | Share refused |
| --- | --- | --- | --- | --- |
| 0–5 | 36,050 | 36,050 | 0 | 0.0 % |
| 5–10 | 35,749 | 35,749 | 0 | 0.0 % |
| 10–15 | 36,428 | 36,428 | 0 | 0.0 % |
| 15–20 | 33,141 | 33,141 | 0 | 0.0 % |
| 20–25 | 432 | 432 | 0 | 0.0 % |
| 25–30 | 34,729 | 34,729 | 0 | 0.0 % |
| 30–35 | 33,275 | 33,275 | 0 | 0.0 % |
| 35–40 | 34,773 | 34,773 | 0 | 0.0 % |
| 40–45 | 34,476 | 34,476 | 0 | 0.0 % |
| 45–50 | 33,754 | 33,754 | 0 | 0.0 % |

## Memorystore failover, FAIL_OPEN, no socket timeout: every 5 seconds

The requests answered in each 5 seconds of the failover, and how many of them were refused (503). FAIL_OPEN allows every request when Redis cannot answer, so none is refused: the failover shows only as fewer requests answered.

| Seconds | Requests answered | 200 | 503 | Share refused |
| --- | --- | --- | --- | --- |
| 0–5 | 34,544 | 34,544 | 0 | 0.0 % |
| 5–10 | 34,549 | 34,549 | 0 | 0.0 % |
| 10–15 | 34,327 | 34,327 | 0 | 0.0 % |
| 15–20 | 20,365 | 20,365 | 0 | 0.0 % |
| 20–25 | 32,082 | 32,082 | 0 | 0.0 % |
| 25–30 | 36,186 | 36,186 | 0 | 0.0 % |
| 30–35 | 36,655 | 36,655 | 0 | 0.0 % |
| 35–40 | 36,271 | 36,271 | 0 | 0.0 % |
| 40–45 | 35,369 | 35,369 | 0 | 0.0 % |
| 45–50 | 35,704 | 35,704 | 0 | 0.0 % |

## Behaviour checks

Every run's checks, before and after the load: 551 PASS, 11 SKIP, 1 INFO. The checks after the load are judged again from the saved results with the current rules; a verdict that changed is listed below. A run with a failed check is marked FAIL in every table above, and its numbers should not be quoted.

No check failed, and none was judged differently from its recorded verdict.
SKIP is a check that does not apply, such as a Redis key check on in-memory storage. INFO is reported, not judged, such as in-memory storage's memory growth over the soak.

## Sessions

Every session found, and whether its results are used.

| Session | Used | Code | Reason |
| --- | --- | --- | --- |
| r261230-073152 | yes | github 40af4e3dad52 |  |
| r261230-073429 | yes | github 40af4e3dad52 |  |
| r261230-131433 | yes | github 40af4e3dad52 |  |
| r261230-154814 | yes | github 40af4e3dad52 |  |
| r261231-072111 | yes | github 2dc33a6d5850 |  |
| r261231-074153 | yes | github 2dc33a6d5850 |  |
| r261231-074941 | yes | github 5c63e8f793c2 |  |
| r261229-1513 | no | ?  | no environment record (layer 1 never ran); no source.json: where the code came from is unknown; the code came from unknown; published results need --source github and committed code |
| r261229-1540 | no | ?  | no environment record (layer 1 never ran); no source.json: where the code came from is unknown; the code came from unknown; published results need --source github and committed code |
| r261229-1606 | no | local 20de97ab0cfa | the code came from local with uncommitted changes; published results need --source github and committed code |
| r261230-0641 | no | local 2f6a68db660b | the code came from local with uncommitted changes; published results need --source github and committed code |

## Reruns

Runs measured again in a later session (after a fix to the benchmark's own checks); only the later run is used above.

| Run | First session | Its checks | Replaced by |
| --- | --- | --- | --- |
| configuration/budget/5-endpoints/redis/w1-c1 | r261230-073152 | NOT CHECKED | r261231-072111 |
| configuration/budget/5-endpoints/redis/w1-c50 | r261230-073152 | NOT CHECKED | r261231-072111 |
| configuration/key-format/long/redis/w1-c1 | r261230-073152 | NOT CHECKED | r261231-072111 |
| configuration/key-format/long/redis/w1-c50 | r261230-073152 | NOT CHECKED | r261231-072111 |
| configuration/key-format/short/redis/w1-c1 | r261230-073152 | NOT CHECKED | r261231-072111 |
| configuration/key-format/short/redis/w1-c50 | r261230-073152 | NOT CHECKED | r261231-072111 |
| load/concurrency/levels/memory/w1-c200 | r261230-154814 | FAIL | r261231-074941 |
| load/concurrency/levels/memorystore/w1-c200 | r261230-154814 | FAIL | r261231-074941 |
| load/concurrency/levels/redis/w1-c200 | r261230-154814 | FAIL | r261231-074941 |
| stability/outage/fail-closed/memorystore/w4-c50/timeout-0.5s/failover | r261230-131433 | PASS | r261231-074153 |
| stability/outage/fail-closed/memorystore/w4-c50/timeout-default/failover | r261230-131433 | PASS | r261231-074153 |

NOT CHECKED: the first run's checks could not judge its results. FAIL: a check failed. In both cases the run was measured again after a fix to the benchmark, and only the rerun is used.

## Environment

The same in every session used (the report refuses sessions whose versions differ).

| What | Version |
| --- | --- |
| Machines | 3 × c3-standard-4 (4 CPUs), us-central1-a |
| Python | 3.14.10 |
| fastapi | 0.169.1 |
| fastapi-heimdall | 0.1.0 |
| httpx | 0.29.0 |
| pydantic | 2.14.4 |
| pytest | 9.2.0 |
| redis | 8.2.1 |
| starlette | 1.11.2 |
| uvicorn | 0.58.0 |
| Redis server (Redis VM) | 7.0.15 |
| Redis server (Memorystore) | 7.2.4 |
| Redis server (Memorystore TLS) | 7.2.4 |
| wrk | wrk 4.2.0 [epoll] Copyright (C) 2012 Will Glozer |
| wrk2 | wrk 4.0.0 [epoll] Copyright (C) 2012 Will Glozer |
