# fastapi-heimdall 0.1.0: performance

The short version: [the performance analysis](index.md).

Measured on Google Cloud with three separate machines (the app, Redis, the load generator; c3-standard-4, one zone), the released package from PyPI, and every number checked for correct behaviour before it counts. Each figure is the median of 3 runs (configuration: 3 runs of 30 s; the rest: 3 runs of 60 s), after a warm-up. The endpoint itself does nothing, so the figures show the limiter's own cost at its largest share: in an endpoint with real work, the same added milliseconds are a far smaller share.

Generated 2027-01-01 07:23 UTC. How the benchmark works: `benchmarks/PLAN.md`.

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
| memory | 1 | 0.15 | 0.27 | +0.12 | 0.18 | 0.33 | +0.14 | PASS |
| memory | 4 | 0.15 | 0.26 | +0.12 | 0.20 | 0.33 | +0.13 | PASS |
| Redis VM | 1 | 0.15 | 0.48 | +0.33 | 0.20 | 0.57 | +0.37 | PASS |
| Redis VM | 4 | 0.14 | 0.49 | +0.34 | 0.19 | 0.58 | +0.39 | PASS |
| Memorystore | 1 | 0.15 | 0.78 | +0.63 | 0.20 | 1.01 | +0.81 | PASS |
| Memorystore | 4 | 0.15 | 0.80 | +0.66 | 0.18 | 1.06 | +0.88 | PASS |
| Memorystore TLS | 1 | 0.15 | 0.81 | +0.66 | 0.20 | 1.14 | +0.95 | PASS |
| Memorystore TLS | 4 | 0.15 | 0.78 | +0.62 | 0.18 | 1.13 | +0.95 | PASS |

## Allowed and rejected

The reference policy, never reached (allowed), and a limit of 1 a minute, always exceeded (rejected).

| Scenario | Storage | Workers | Concurrency | Requests/s with | Requests/s without | Change | p50 with (ms) | Added p50 (ms) | p99 with (ms) | Added p99 (ms) | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| check/allowed | memory | 1 | 1 | 3,575 | 6,323 | −43 % | 0.27 | +0.12 | 0.33 | +0.14 | PASS |
| check/allowed | memory | 1 | 50 | 4,658 | 8,756 | −47 % | 10.1 | +4.71 | 20.2 | +9.45 | PASS |
| check/allowed | memory | 4 | 1 | 3,614 | 6,259 | −42 % | 0.26 | +0.12 | 0.33 | +0.13 | PASS |
| check/allowed | memory | 4 | 50 | 11,194 | 21,029 | −47 % | 3.91 | +1.82 | 7.92 | +3.41 | PASS |
| check/allowed | Redis VM | 1 | 1 | 2,028 | 6,254 | −68 % | 0.48 | +0.33 | 0.57 | +0.37 | PASS |
| check/allowed | Redis VM | 1 | 50 | 2,892 | 8,872 | −67 % | 16.1 | +10.8 | 33.3 | +22.7 | PASS |
| check/allowed | Redis VM | 4 | 1 | 1,981 | 6,357 | −69 % | 0.49 | +0.34 | 0.58 | +0.39 | PASS |
| check/allowed | Redis VM | 4 | 50 | 7,200 | 21,712 | −67 % | 6.30 | +4.19 | 10.1 | +5.65 | PASS |
| check/allowed | Memorystore | 1 | 1 | 1,254 | 6,246 | −80 % | 0.78 | +0.63 | 1.01 | +0.81 | PASS |
| check/allowed | Memorystore | 1 | 50 | 2,897 | 8,942 | −68 % | 15.9 | +10.6 | 33.2 | +22.7 | PASS |
| check/allowed | Memorystore | 4 | 1 | 1,208 | 6,208 | −81 % | 0.80 | +0.66 | 1.06 | +0.88 | PASS |
| check/allowed | Memorystore | 4 | 50 | 7,263 | 21,798 | −67 % | 6.13 | +4.12 | 9.96 | +5.62 | PASS |
| check/allowed | Memorystore TLS | 1 | 1 | 1,196 | 6,293 | −81 % | 0.81 | +0.66 | 1.14 | +0.95 | PASS |
| check/allowed | Memorystore TLS | 1 | 50 | 2,788 | 8,978 | −69 % | 16.5 | +11.3 | 34.0 | +23.5 | PASS |
| check/allowed | Memorystore TLS | 4 | 1 | 1,241 | 6,099 | −80 % | 0.78 | +0.62 | 1.13 | +0.95 | PASS |
| check/allowed | Memorystore TLS | 4 | 50 | 6,878 | 21,611 | −68 % | 6.47 | +4.42 | 10.5 | +6.13 | PASS |
| check/rejected | memory | 1 | 1 | 3,701 | 6,721 | −45 % | 0.26 | +0.12 | 0.32 | +0.12 | PASS |
| check/rejected | memory | 1 | 50 | 5,027 | 9,562 | −47 % | 9.34 | +4.44 | 18.7 | +8.89 | PASS |
| check/rejected | Redis VM | 1 | 1 | 2,063 | 6,648 | −69 % | 0.47 | +0.33 | 0.57 | +0.37 | PASS |
| check/rejected | Redis VM | 1 | 50 | 3,010 | 9,494 | −68 % | 15.5 | +10.5 | 32.2 | +22.3 | PASS |
| check/rejected | Memorystore | 1 | 1 | 1,274 | 6,765 | −81 % | 0.77 | +0.63 | 0.99 | +0.82 | PASS |
| check/rejected | Memorystore | 1 | 50 | 2,919 | 9,581 | −70 % | 15.8 | +10.9 | 32.7 | +23.0 | PASS |

Absolute times at concurrency 1 include the network time between the VMs, which depends on where Google placed them and differs between sessions: compare the Added columns across tables and sessions, not the absolute ones.

## Configuration

How the cost changes with the number of policies and rules, the identity source, the action, a budget, an exempt function and the key format.

<div class="heimdall-chart"><svg viewBox='0 0 720 2444' role='img' aria-label='Added p50 per request, one request at a time'><text x='24' y='24' class='title'>Added p50 per request, one request at a time</text><rect x='24' y='38' width='12' height='12' fill='var(--c1)'/><text x='42' y='48' class='legend'>memory</text><rect x='194' y='38' width='12' height='12' fill='var(--c2)'/><text x='212' y='48' class='legend'>Redis VM</text><line x1='250.0' x2='250.0' y1='64' y2='2408' class='grid'/><text x='250.0' y='2424' text-anchor='middle' class='tick'>0</text><line x1='357.5' x2='357.5' y1='64' y2='2408' class='grid'/><text x='357.5' y='2424' text-anchor='middle' class='tick'>0.25</text><line x1='465.0' x2='465.0' y1='64' y2='2408' class='grid'/><text x='465.0' y='2424' text-anchor='middle' class='tick'>0.5</text><line x1='572.5' x2='572.5' y1='64' y2='2408' class='grid'/><text x='572.5' y='2424' text-anchor='middle' class='tick'>0.75</text><line x1='680.0' x2='680.0' y1='64' y2='2408' class='grid'/><text x='680.0' y='2424' text-anchor='middle' class='tick'>1</text><text x='242' y='90.0' text-anchor='end' class='tick'>action/escalating-lockout (idle)</text><rect x='250' y='67' width='55.5' height='16' fill='var(--c1)' rx='2'/><text x='309.5' y='79.0' class='value'>0.13</text><rect x='250' y='89' width='156.5' height='16' fill='var(--c2)' rx='2'/><text x='410.5' y='101.0' class='value'>0.36</text><text x='242' y='150.0' text-anchor='end' class='tick'>action/escalating-lockout (triggered)</text><rect x='250' y='127' width='57.2' height='16' fill='var(--c1)' rx='2'/><text x='311.2' y='139.0' class='value'>0.13</text><rect x='250' y='149' width='152.6' height='16' fill='var(--c2)' rx='2'/><text x='406.6' y='161.0' class='value'>0.35</text><text x='242' y='210.0' text-anchor='end' class='tick'>action/lockout (idle)</text><rect x='250' y='187' width='50.7' height='16' fill='var(--c1)' rx='2'/><text x='304.7' y='199.0' class='value'>0.12</text><rect x='250' y='209' width='155.7' height='16' fill='var(--c2)' rx='2'/><text x='409.7' y='221.0' class='value'>0.36</text><text x='242' y='270.0' text-anchor='end' class='tick'>action/lockout (triggered)</text><rect x='250' y='247' width='55.5' height='16' fill='var(--c1)' rx='2'/><text x='309.5' y='259.0' class='value'>0.13</text><rect x='250' y='269' width='141.0' height='16' fill='var(--c2)' rx='2'/><text x='395.0' y='281.0' class='value'>0.33</text><text x='242' y='330.0' text-anchor='end' class='tick'>action/random-lockout (idle)</text><rect x='250' y='307' width='55.9' height='16' fill='var(--c1)' rx='2'/><text x='309.9' y='319.0' class='value'>0.13</text><rect x='250' y='329' width='147.9' height='16' fill='var(--c2)' rx='2'/><text x='401.9' y='341.0' class='value'>0.34</text><text x='242' y='390.0' text-anchor='end' class='tick'>action/random-lockout (triggered)</text><rect x='250' y='367' width='58.9' height='16' fill='var(--c1)' rx='2'/><text x='312.9' y='379.0' class='value'>0.14</text><rect x='250' y='389' width='151.4' height='16' fill='var(--c2)' rx='2'/><text x='405.4' y='401.0' class='value'>0.35</text><text x='242' y='450.0' text-anchor='end' class='tick'>action/reject (idle)</text><rect x='250' y='427' width='48.6' height='16' fill='var(--c1)' rx='2'/><text x='302.6' y='439.0' class='value'>0.11</text><rect x='250' y='449' width='142.8' height='16' fill='var(--c2)' rx='2'/><text x='396.8' y='461.0' class='value'>0.33</text><text x='242' y='510.0' text-anchor='end' class='tick'>action/reject (triggered)</text><rect x='250' y='487' width='49.4' height='16' fill='var(--c1)' rx='2'/><text x='303.4' y='499.0' class='value'>0.12</text><rect x='250' y='509' width='146.2' height='16' fill='var(--c2)' rx='2'/><text x='400.2' y='521.0' class='value'>0.34</text><text x='242' y='570.0' text-anchor='end' class='tick'>budget/1-endpoint</text><rect x='250' y='547' width='43.4' height='16' fill='var(--c1)' rx='2'/><text x='297.4' y='559.0' class='value'>0.10</text><rect x='250' y='569' width='135.9' height='16' fill='var(--c2)' rx='2'/><text x='389.9' y='581.0' class='value'>0.32</text><text x='242' y='630.0' text-anchor='end' class='tick'>budget/5-endpoints</text><rect x='250' y='607' width='42.1' height='16' fill='var(--c1)' rx='2'/><text x='296.1' y='619.0' class='value'>0.10</text><rect x='250' y='629' width='130.7' height='16' fill='var(--c2)' rx='2'/><text x='384.7' y='641.0' class='value'>0.30</text><text x='242' y='690.0' text-anchor='end' class='tick'>budget/endpoint-limit</text><rect x='250' y='667' width='50.7' height='16' fill='var(--c1)' rx='2'/><text x='304.7' y='679.0' class='value'>0.12</text><rect x='250' y='689' width='144.5' height='16' fill='var(--c2)' rx='2'/><text x='398.5' y='701.0' class='value'>0.34</text><text x='242' y='750.0' text-anchor='end' class='tick'>exempt/async-false</text><rect x='250' y='727' width='50.7' height='16' fill='var(--c1)' rx='2'/><text x='304.7' y='739.0' class='value'>0.12</text><rect x='250' y='749' width='143.2' height='16' fill='var(--c2)' rx='2'/><text x='397.2' y='761.0' class='value'>0.33</text><text x='242' y='810.0' text-anchor='end' class='tick'>exempt/none</text><rect x='250' y='787' width='49.0' height='16' fill='var(--c1)' rx='2'/><text x='303.0' y='799.0' class='value'>0.11</text><rect x='250' y='809' width='143.2' height='16' fill='var(--c2)' rx='2'/><text x='397.2' y='821.0' class='value'>0.33</text><text x='242' y='870.0' text-anchor='end' class='tick'>exempt/sync-false</text><rect x='250' y='847' width='50.7' height='16' fill='var(--c1)' rx='2'/><text x='304.7' y='859.0' class='value'>0.12</text><rect x='250' y='869' width='154.4' height='16' fill='var(--c2)' rx='2'/><text x='408.4' y='881.0' class='value'>0.36</text><text x='242' y='930.0' text-anchor='end' class='tick'>exempt/sync-true</text><rect x='250' y='907' width='6.0' height='16' fill='var(--c1)' rx='2'/><text x='260.0' y='919.0' class='value'>0.01</text><rect x='250' y='929' width='4.3' height='16' fill='var(--c2)' rx='2'/><text x='258.3' y='941.0' class='value'>0.01</text><text x='242' y='990.0' text-anchor='end' class='tick'>identity-combination/1-part</text><rect x='250' y='967' width='50.7' height='16' fill='var(--c1)' rx='2'/><text x='304.7' y='979.0' class='value'>0.12</text><rect x='250' y='989' width='141.0' height='16' fill='var(--c2)' rx='2'/><text x='395.0' y='1001.0' class='value'>0.33</text><text x='242' y='1050.0' text-anchor='end' class='tick'>identity-combination/2-parts</text><rect x='250' y='1027' width='53.3' height='16' fill='var(--c1)' rx='2'/><text x='307.3' y='1039.0' class='value'>0.12</text><rect x='250' y='1049' width='155.2' height='16' fill='var(--c2)' rx='2'/><text x='409.2' y='1061.0' class='value'>0.36</text><text x='242' y='1110.0' text-anchor='end' class='tick'>identity-combination/3-parts</text><rect x='250' y='1087' width='54.2' height='16' fill='var(--c1)' rx='2'/><text x='308.2' y='1099.0' class='value'>0.13</text><rect x='250' y='1109' width='142.3' height='16' fill='var(--c2)' rx='2'/><text x='396.3' y='1121.0' class='value'>0.33</text><text x='242' y='1170.0' text-anchor='end' class='tick'>identity-combination/5-parts</text><rect x='250' y='1147' width='55.9' height='16' fill='var(--c1)' rx='2'/><text x='309.9' y='1159.0' class='value'>0.13</text><rect x='250' y='1169' width='142.3' height='16' fill='var(--c2)' rx='2'/><text x='396.3' y='1181.0' class='value'>0.33</text><text x='242' y='1230.0' text-anchor='end' class='tick'>identity-resolver/realistic</text><rect x='250' y='1207' width='51.6' height='16' fill='var(--c1)' rx='2'/><text x='305.6' y='1219.0' class='value'>0.12</text><rect x='250' y='1229' width='142.8' height='16' fill='var(--c2)' rx='2'/><text x='396.8' y='1241.0' class='value'>0.33</text><text x='242' y='1290.0' text-anchor='end' class='tick'>identity-resolver/trivial</text><rect x='250' y='1267' width='47.3' height='16' fill='var(--c1)' rx='2'/><text x='301.3' y='1279.0' class='value'>0.11</text><rect x='250' y='1289' width='139.3' height='16' fill='var(--c2)' rx='2'/><text x='393.3' y='1301.0' class='value'>0.32</text><text x='242' y='1350.0' text-anchor='end' class='tick'>identity-source/authorization</text><rect x='250' y='1327' width='48.2' height='16' fill='var(--c1)' rx='2'/><text x='302.2' y='1339.0' class='value'>0.11</text><rect x='250' y='1349' width='137.6' height='16' fill='var(--c2)' rx='2'/><text x='391.6' y='1361.0' class='value'>0.32</text><text x='242' y='1410.0' text-anchor='end' class='tick'>identity-source/body-field</text><rect x='250' y='1387' width='56.3' height='16' fill='var(--c1)' rx='2'/><text x='310.3' y='1399.0' class='value'>0.13</text><rect x='250' y='1409' width='149.2' height='16' fill='var(--c2)' rx='2'/><text x='403.2' y='1421.0' class='value'>0.35</text><text x='242' y='1470.0' text-anchor='end' class='tick'>identity-source/cookie</text><rect x='250' y='1447' width='46.4' height='16' fill='var(--c1)' rx='2'/><text x='300.4' y='1459.0' class='value'>0.11</text><rect x='250' y='1469' width='145.8' height='16' fill='var(--c2)' rx='2'/><text x='399.8' y='1481.0' class='value'>0.34</text><text x='242' y='1530.0' text-anchor='end' class='tick'>identity-source/dependency</text><rect x='250' y='1507' width='50.7' height='16' fill='var(--c1)' rx='2'/><text x='304.7' y='1519.0' class='value'>0.12</text><rect x='250' y='1529' width='162.5' height='16' fill='var(--c2)' rx='2'/><text x='416.5' y='1541.0' class='value'>0.38</text><text x='242' y='1590.0' text-anchor='end' class='tick'>identity-source/header</text><rect x='250' y='1567' width='49.4' height='16' fill='var(--c1)' rx='2'/><text x='303.4' y='1579.0' class='value'>0.12</text><rect x='250' y='1589' width='151.8' height='16' fill='var(--c2)' rx='2'/><text x='405.8' y='1601.0' class='value'>0.35</text><text x='242' y='1650.0' text-anchor='end' class='tick'>identity-source/ip</text><rect x='250' y='1627' width='49.9' height='16' fill='var(--c1)' rx='2'/><text x='303.9' y='1639.0' class='value'>0.12</text><rect x='250' y='1649' width='140.2' height='16' fill='var(--c2)' rx='2'/><text x='394.2' y='1661.0' class='value'>0.33</text><text x='242' y='1710.0' text-anchor='end' class='tick'>identity-source/path</text><rect x='250' y='1687' width='51.2' height='16' fill='var(--c1)' rx='2'/><text x='305.2' y='1699.0' class='value'>0.12</text><rect x='250' y='1709' width='149.2' height='16' fill='var(--c2)' rx='2'/><text x='403.2' y='1721.0' class='value'>0.35</text><text x='242' y='1770.0' text-anchor='end' class='tick'>identity-source/query</text><rect x='250' y='1747' width='54.6' height='16' fill='var(--c1)' rx='2'/><text x='308.6' y='1759.0' class='value'>0.13</text><rect x='250' y='1769' width='141.5' height='16' fill='var(--c2)' rx='2'/><text x='395.5' y='1781.0' class='value'>0.33</text><text x='242' y='1830.0' text-anchor='end' class='tick'>identity-value-size/10b</text><rect x='250' y='1807' width='48.6' height='16' fill='var(--c1)' rx='2'/><text x='302.6' y='1819.0' class='value'>0.11</text><rect x='250' y='1829' width='140.2' height='16' fill='var(--c2)' rx='2'/><text x='394.2' y='1841.0' class='value'>0.33</text><text x='242' y='1890.0' text-anchor='end' class='tick'>identity-value-size/200b</text><rect x='250' y='1867' width='48.6' height='16' fill='var(--c1)' rx='2'/><text x='302.6' y='1879.0' class='value'>0.11</text><rect x='250' y='1889' width='150.5' height='16' fill='var(--c2)' rx='2'/><text x='404.5' y='1901.0' class='value'>0.35</text><text x='242' y='1950.0' text-anchor='end' class='tick'>identity-value-size/4kb</text><rect x='250' y='1927' width='49.0' height='16' fill='var(--c1)' rx='2'/><text x='303.0' y='1939.0' class='value'>0.11</text><rect x='250' y='1949' width='138.9' height='16' fill='var(--c2)' rx='2'/><text x='392.9' y='1961.0' class='value'>0.32</text><text x='242' y='2010.0' text-anchor='end' class='tick'>key-format/long</text><rect x='250' y='1987' width='51.2' height='16' fill='var(--c1)' rx='2'/><text x='305.2' y='1999.0' class='value'>0.12</text><rect x='250' y='2009' width='144.9' height='16' fill='var(--c2)' rx='2'/><text x='398.9' y='2021.0' class='value'>0.34</text><text x='242' y='2070.0' text-anchor='end' class='tick'>key-format/short</text><rect x='250' y='2047' width='49.9' height='16' fill='var(--c1)' rx='2'/><text x='303.9' y='2059.0' class='value'>0.12</text><rect x='250' y='2069' width='141.0' height='16' fill='var(--c2)' rx='2'/><text x='395.0' y='2081.0' class='value'>0.33</text><text x='242' y='2130.0' text-anchor='end' class='tick'>policies-rules/1x1</text><rect x='250' y='2107' width='48.2' height='16' fill='var(--c1)' rx='2'/><text x='302.2' y='2119.0' class='value'>0.11</text><rect x='250' y='2129' width='148.4' height='16' fill='var(--c2)' rx='2'/><text x='402.4' y='2141.0' class='value'>0.34</text><text x='242' y='2190.0' text-anchor='end' class='tick'>policies-rules/1x3</text><rect x='250' y='2167' width='61.5' height='16' fill='var(--c1)' rx='2'/><text x='315.5' y='2179.0' class='value'>0.14</text><rect x='250' y='2189' width='158.7' height='16' fill='var(--c2)' rx='2'/><text x='412.7' y='2201.0' class='value'>0.37</text><text x='242' y='2250.0' text-anchor='end' class='tick'>policies-rules/3x1</text><rect x='250' y='2227' width='87.3' height='16' fill='var(--c1)' rx='2'/><text x='341.3' y='2239.0' class='value'>0.20</text><rect x='250' y='2249' width='196.5' height='16' fill='var(--c2)' rx='2'/><text x='450.5' y='2261.0' class='value'>0.46</text><text x='242' y='2310.0' text-anchor='end' class='tick'>policies-rules/5x1</text><rect x='250' y='2287' width='114.8' height='16' fill='var(--c1)' rx='2'/><text x='368.8' y='2299.0' class='value'>0.27</text><rect x='250' y='2309' width='231.8' height='16' fill='var(--c2)' rx='2'/><text x='485.8' y='2321.0' class='value'>0.54</text><text x='242' y='2370.0' text-anchor='end' class='tick'>policies-rules/5x3</text><rect x='250' y='2347' width='143.6' height='16' fill='var(--c1)' rx='2'/><text x='397.6' y='2359.0' class='value'>0.33</text><rect x='250' y='2369' width='297.1' height='16' fill='var(--c2)' rx='2'/><text x='551.1' y='2381.0' class='value'>0.69</text><text x='465' y='2440' text-anchor='middle' class='axis'>milliseconds added by the limiter (p50, concurrency 1)</text></svg></div>

| Scenario | Storage | Workers | Concurrency | Requests/s with | Requests/s without | Change | p50 with (ms) | Added p50 (ms) | p99 with (ms) | Added p99 (ms) | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| action/escalating-lockout (idle) | memory | 1 | 1 | 3,316 | 5,825 | −43 % | 0.29 | +0.13 | 0.36 | +0.15 | PASS |
| action/escalating-lockout (triggered) | memory | 1 | 1 | 3,251 | 5,756 | −44 % | 0.29 | +0.13 | 0.37 | +0.15 | PASS |
| action/escalating-lockout (idle) | memory | 1 | 50 | 4,494 | 8,716 | −48 % | 10.4 | +5.05 | 20.9 | +10.1 | PASS |
| action/escalating-lockout (triggered) | memory | 1 | 50 | 4,296 | 8,717 | −51 % | 10.9 | +5.53 | 22.0 | +11.2 | PASS |
| action/escalating-lockout (idle) | Redis VM | 1 | 1 | 1,863 | 5,819 | −68 % | 0.52 | +0.36 | 0.61 | +0.40 | PASS |
| action/escalating-lockout (triggered) | Redis VM | 1 | 1 | 1,890 | 5,852 | −68 % | 0.51 | +0.35 | 0.61 | +0.40 | PASS |
| action/escalating-lockout (idle) | Redis VM | 1 | 50 | 2,680 | 8,594 | −69 % | 17.3 | +11.9 | 39.5 | +28.5 | PASS |
| action/escalating-lockout (triggered) | Redis VM | 1 | 50 | 2,715 | 8,855 | −69 % | 17.1 | +11.8 | 38.7 | +28.1 | PASS |
| action/lockout (idle) | memory | 1 | 1 | 3,432 | 5,742 | −40 % | 0.28 | +0.12 | 0.35 | +0.13 | PASS |
| action/lockout (triggered) | memory | 1 | 1 | 3,298 | 5,723 | −42 % | 0.29 | +0.13 | 0.36 | +0.14 | PASS |
| action/lockout (idle) | memory | 1 | 50 | 4,536 | 8,591 | −47 % | 10.3 | +4.89 | 20.8 | +9.82 | PASS |
| action/lockout (triggered) | memory | 1 | 50 | 4,436 | 8,765 | −49 % | 10.5 | +5.20 | 21.4 | +10.7 | PASS |
| action/lockout (idle) | Redis VM | 1 | 1 | 1,874 | 5,727 | −67 % | 0.52 | +0.36 | 0.61 | +0.40 | PASS |
| action/lockout (triggered) | Redis VM | 1 | 1 | 1,990 | 5,783 | −66 % | 0.49 | +0.33 | 0.59 | +0.38 | PASS |
| action/lockout (idle) | Redis VM | 1 | 50 | 2,840 | 8,890 | −68 % | 16.4 | +11.1 | 37.5 | +27.0 | PASS |
| action/lockout (triggered) | Redis VM | 1 | 50 | 2,796 | 8,825 | −68 % | 16.6 | +11.3 | 37.5 | +26.8 | PASS |
| action/random-lockout (idle) | memory | 1 | 1 | 3,339 | 5,861 | −43 % | 0.29 | +0.13 | 0.36 | +0.14 | PASS |
| action/random-lockout (triggered) | memory | 1 | 1 | 3,231 | 5,767 | −44 % | 0.30 | +0.14 | 0.36 | +0.15 | PASS |
| action/random-lockout (idle) | memory | 1 | 50 | 4,373 | 8,673 | −50 % | 10.7 | +5.33 | 21.6 | +10.7 | PASS |
| action/random-lockout (triggered) | memory | 1 | 50 | 4,387 | 8,779 | −50 % | 10.7 | +5.35 | 21.5 | +10.8 | PASS |
| action/random-lockout (idle) | Redis VM | 1 | 1 | 1,943 | 5,801 | −67 % | 0.50 | +0.34 | 0.58 | +0.36 | PASS |
| action/random-lockout (triggered) | Redis VM | 1 | 1 | 1,898 | 5,783 | −67 % | 0.51 | +0.35 | 0.61 | +0.39 | PASS |
| action/random-lockout (idle) | Redis VM | 1 | 50 | 2,817 | 8,987 | −69 % | 16.5 | +11.3 | 36.5 | +26.0 | PASS |
| action/random-lockout (triggered) | Redis VM | 1 | 50 | 2,780 | 8,688 | −68 % | 16.7 | +11.3 | 37.0 | +26.2 | PASS |
| action/reject (idle) | memory | 1 | 1 | 3,499 | 5,769 | −39 % | 0.27 | +0.11 | 0.34 | +0.12 | PASS |
| action/reject (triggered) | memory | 1 | 1 | 3,488 | 5,789 | −40 % | 0.27 | +0.12 | 0.34 | +0.12 | PASS |
| action/reject (idle) | memory | 1 | 50 | 4,587 | 8,585 | −47 % | 10.2 | +4.75 | 20.5 | +9.54 | PASS |
| action/reject (triggered) | memory | 1 | 50 | 4,640 | 8,619 | −46 % | 10.1 | +4.69 | 20.3 | +9.43 | PASS |
| action/reject (idle) | Redis VM | 1 | 1 | 1,957 | 5,726 | −66 % | 0.49 | +0.33 | 0.60 | +0.38 | PASS |
| action/reject (triggered) | Redis VM | 1 | 1 | 1,950 | 5,797 | −66 % | 0.50 | +0.34 | 0.59 | +0.38 | PASS |
| action/reject (idle) | Redis VM | 1 | 50 | 2,875 | 8,837 | −67 % | 16.2 | +10.8 | 36.2 | +25.5 | PASS |
| action/reject (triggered) | Redis VM | 1 | 50 | 2,862 | 8,828 | −68 % | 16.2 | +10.9 | 36.6 | +26.0 | PASS |
| budget/1-endpoint | memory | 1 | 1 | 3,656 | 5,857 | −38 % | 0.26 | +0.10 | 0.33 | +0.11 | PASS |
| budget/1-endpoint | memory | 1 | 50 | 5,086 | 8,824 | −42 % | 9.23 | +3.92 | 18.5 | +7.87 | PASS |
| budget/1-endpoint | Redis VM | 1 | 1 | 2,042 | 5,763 | −65 % | 0.48 | +0.32 | 0.57 | +0.35 | PASS |
| budget/1-endpoint | Redis VM | 1 | 50 | 3,010 | 8,752 | −66 % | 15.4 | +10.1 | 37.0 | +26.3 | PASS |
| budget/5-endpoints | memory | 1 | 1 | 3,700 | 5,812 | −36 % | 0.26 | +0.10 | 0.33 | +0.11 | PASS |
| budget/5-endpoints | memory | 1 | 50 | 5,059 | 8,642 | −41 % | 9.29 | +3.86 | 18.6 | +7.76 | PASS |
| budget/5-endpoints | Redis VM | 1 | 1 | 2,093 | 5,811 | −64 % | 0.46 | +0.30 | 0.56 | +0.34 | PASS |
| budget/5-endpoints | Redis VM | 1 | 50 | 2,963 | 8,696 | −66 % | 15.6 | +10.2 | 39.5 | +28.7 | PASS |
| budget/endpoint-limit | memory | 1 | 1 | 3,417 | 5,775 | −41 % | 0.28 | +0.12 | 0.36 | +0.14 | PASS |
| budget/endpoint-limit | memory | 1 | 50 | 4,715 | 8,725 | −46 % | 9.90 | +4.53 | 19.9 | +9.17 | PASS |
| budget/endpoint-limit | Redis VM | 1 | 1 | 1,976 | 5,889 | −66 % | 0.49 | +0.34 | 0.58 | +0.36 | PASS |
| budget/endpoint-limit | Redis VM | 1 | 50 | 2,896 | 8,874 | −67 % | 16.0 | +10.7 | 38.0 | +27.4 | PASS |
| exempt/async-false | memory | 1 | 1 | 3,434 | 5,779 | −41 % | 0.28 | +0.12 | 0.34 | +0.13 | PASS |
| exempt/async-false | memory | 1 | 50 | 4,624 | 8,879 | −48 % | 10.1 | +4.85 | 20.4 | +9.75 | PASS |
| exempt/async-false | Redis VM | 1 | 1 | 1,966 | 5,816 | −66 % | 0.49 | +0.33 | 0.59 | +0.37 | PASS |
| exempt/async-false | Redis VM | 1 | 50 | 2,889 | 8,796 | −67 % | 16.0 | +10.7 | 38.9 | +28.2 | PASS |
| exempt/none | memory | 1 | 1 | 3,496 | 5,852 | −40 % | 0.27 | +0.11 | 0.35 | +0.13 | PASS |
| exempt/none | memory | 1 | 50 | 4,626 | 8,688 | −47 % | 10.2 | +4.76 | 20.4 | +9.56 | PASS |
| exempt/none | Redis VM | 1 | 1 | 1,963 | 5,896 | −67 % | 0.49 | +0.33 | 0.60 | +0.39 | PASS |
| exempt/none | Redis VM | 1 | 50 | 2,886 | 8,770 | −67 % | 16.1 | +10.7 | 39.5 | +28.8 | PASS |
| exempt/sync-false | memory | 1 | 1 | 3,384 | 5,633 | −40 % | 0.28 | +0.12 | 0.36 | +0.14 | PASS |
| exempt/sync-false* | memory | 1 | 50 | 4,161 | 8,054 | −48 % | 11.2 | +5.38 | 22.8 | +11.1 | PASS |
| exempt/sync-false | Redis VM | 1 | 1 | 1,883 | 5,810 | −68 % | 0.52 | +0.36 | 0.62 | +0.41 | PASS |
| exempt/sync-false | Redis VM | 1 | 50 | 2,834 | 8,846 | −68 % | 16.4 | +11.1 | 39.0 | +28.4 | PASS |
| exempt/sync-true | memory | 1 | 1 | 5,493 | 5,898 | −7 % | 0.17 | +0.01 | 0.23 | +0.01 | PASS |
| exempt/sync-true | memory | 1 | 50 | 7,921 | 8,789 | −10 % | 5.92 | +0.59 | 11.9 | +1.18 | PASS |
| exempt/sync-true | Redis VM | 1 | 1 | 5,449 | 5,782 | −6 % | 0.17 | +0.01 | 0.23 | +0.01 | PASS |
| exempt/sync-true | Redis VM | 1 | 50 | 8,067 | 8,931 | −10 % | 5.80 | +0.56 | 11.6 | +1.11 | PASS |
| identity-combination/1-part | memory | 1 | 1 | 3,455 | 5,772 | −40 % | 0.28 | +0.12 | 0.35 | +0.13 | PASS |
| identity-combination/1-part | memory | 1 | 50 | 4,702 | 8,752 | −46 % | 9.98 | +4.62 | 20.1 | +9.29 | PASS |
| identity-combination/1-part | Redis VM | 1 | 1 | 1,999 | 5,830 | −66 % | 0.48 | +0.33 | 0.57 | +0.35 | PASS |
| identity-combination/1-part | Redis VM | 1 | 50 | 2,871 | 8,852 | −68 % | 16.2 | +10.9 | 34.9 | +24.3 | PASS |
| identity-combination/2-parts | memory | 1 | 1 | 3,385 | 5,759 | −41 % | 0.28 | +0.12 | 0.35 | +0.13 | PASS |
| identity-combination/2-parts | memory | 1 | 50 | 4,604 | 8,650 | −47 % | 10.2 | +4.76 | 20.4 | +9.55 | PASS |
| identity-combination/2-parts | Redis VM | 1 | 1 | 1,882 | 5,775 | −67 % | 0.52 | +0.36 | 0.61 | +0.40 | PASS |
| identity-combination/2-parts | Redis VM | 1 | 50 | 2,867 | 8,882 | −68 % | 16.2 | +10.9 | 35.2 | +24.6 | PASS |
| identity-combination/3-parts | memory | 1 | 1 | 3,369 | 5,817 | −42 % | 0.28 | +0.13 | 0.35 | +0.13 | PASS |
| identity-combination/3-parts | memory | 1 | 50 | 4,570 | 8,716 | −48 % | 10.3 | +4.89 | 20.6 | +9.81 | PASS |
| identity-combination/3-parts | Redis VM | 1 | 1 | 1,976 | 5,863 | −66 % | 0.49 | +0.33 | 0.60 | +0.39 | PASS |
| identity-combination/3-parts | Redis VM | 1 | 50 | 2,837 | 8,848 | −68 % | 16.4 | +11.1 | 35.7 | +25.0 | PASS |
| identity-combination/5-parts | memory | 1 | 1 | 3,324 | 5,825 | −43 % | 0.29 | +0.13 | 0.36 | +0.14 | PASS |
| identity-combination/5-parts | memory | 1 | 50 | 4,382 | 8,709 | −50 % | 10.7 | +5.33 | 21.5 | +10.7 | PASS |
| identity-combination/5-parts | Redis VM | 1 | 1 | 1,974 | 5,777 | −66 % | 0.49 | +0.33 | 0.57 | +0.36 | PASS |
| identity-combination/5-parts | Redis VM | 1 | 50 | 2,796 | 8,913 | −69 % | 16.6 | +11.4 | 35.6 | +25.1 | PASS |
| identity-resolver/realistic | memory | 1 | 1 | 3,412 | 5,744 | −41 % | 0.28 | +0.12 | 0.35 | +0.13 | PASS |
| identity-resolver/realistic | memory | 1 | 50 | 4,570 | 8,675 | −47 % | 10.3 | +4.87 | 20.6 | +9.78 | PASS |
| identity-resolver/realistic | Redis VM | 1 | 1 | 1,984 | 5,832 | −66 % | 0.49 | +0.33 | 0.58 | +0.36 | PASS |
| identity-resolver/realistic | Redis VM | 1 | 50 | 2,808 | 8,773 | −68 % | 16.6 | +11.2 | 35.6 | +24.9 | PASS |
| identity-resolver/trivial | memory | 1 | 1 | 3,532 | 5,785 | −39 % | 0.27 | +0.11 | 0.34 | +0.12 | PASS |
| identity-resolver/trivial | memory | 1 | 50 | 4,771 | 8,803 | −46 % | 9.85 | +4.52 | 19.8 | +9.07 | PASS |
| identity-resolver/trivial | Redis VM | 1 | 1 | 1,999 | 5,689 | −65 % | 0.48 | +0.32 | 0.57 | +0.34 | PASS |
| identity-resolver/trivial | Redis VM | 1 | 50 | 2,862 | 8,776 | −67 % | 16.2 | +10.9 | 35.4 | +24.6 | PASS |
| identity-source/authorization | memory | 1 | 1 | 3,498 | 5,741 | −39 % | 0.27 | +0.11 | 0.34 | +0.12 | PASS |
| identity-source/authorization | memory | 1 | 50 | 4,717 | 8,762 | −46 % | 9.95 | +4.59 | 19.9 | +9.20 | PASS |
| identity-source/authorization | Redis VM | 1 | 1 | 2,026 | 5,819 | −65 % | 0.48 | +0.32 | 0.56 | +0.35 | PASS |
| identity-source/authorization | Redis VM | 1 | 50 | 2,879 | 8,792 | −67 % | 16.1 | +10.8 | 34.6 | +23.9 | PASS |
| identity-source/body-field | memory | 1 | 1 | 2,952 | 4,786 | −38 % | 0.32 | +0.13 | 0.40 | +0.14 | PASS |
| identity-source/body-field | memory | 1 | 50 | 3,791 | 6,655 | −43 % | 12.4 | +5.32 | 24.8 | +10.7 | PASS |
| identity-source/body-field | Redis VM | 1 | 1 | 1,793 | 4,853 | −63 % | 0.54 | +0.35 | 0.65 | +0.39 | PASS |
| identity-source/body-field | Redis VM | 1 | 50 | 2,501 | 6,733 | −63 % | 18.6 | +11.6 | 39.8 | +25.8 | PASS |
| identity-source/cookie | memory | 1 | 1 | 3,580 | 5,819 | −38 % | 0.27 | +0.11 | 0.33 | +0.12 | PASS |
| identity-source/cookie | memory | 1 | 50 | 4,800 | 8,758 | −45 % | 9.79 | +4.44 | 19.6 | +8.91 | PASS |
| identity-source/cookie | Redis VM | 1 | 1 | 1,954 | 5,808 | −66 % | 0.50 | +0.34 | 0.59 | +0.38 | PASS |
| identity-source/cookie | Redis VM | 1 | 50 | 2,884 | 8,888 | −68 % | 16.1 | +10.9 | 34.0 | +23.5 | PASS |
| identity-source/dependency | memory | 1 | 1 | 2,270 | 3,135 | −28 % | 0.43 | +0.12 | 0.52 | +0.13 | PASS |
| identity-source/dependency | memory | 1 | 50 | 2,785 | 3,791 | −27 % | 16.9 | +4.59 | 50.6 | −3.55 | PASS |
| identity-source/dependency | Redis VM | 1 | 1 | 1,436 | 3,093 | −54 % | 0.69 | +0.38 | 0.79 | +0.39 | PASS |
| identity-source/dependency | Redis VM | 1 | 50 | 2,154 | 3,882 | −45 % | 22.2 | +10.1 | 23.3 | +1.12 | PASS |
| identity-source/header | memory | 1 | 1 | 3,505 | 5,846 | −40 % | 0.27 | +0.12 | 0.34 | +0.13 | PASS |
| identity-source/header | memory | 1 | 50 | 4,746 | 8,817 | −46 % | 9.86 | +4.54 | 19.8 | +9.15 | PASS |
| identity-source/header | Redis VM | 1 | 1 | 1,915 | 5,851 | −67 % | 0.51 | +0.35 | 0.60 | +0.38 | PASS |
| identity-source/header | Redis VM | 1 | 50 | 2,882 | 8,797 | −67 % | 16.1 | +10.8 | 33.7 | +23.0 | PASS |
| identity-source/ip | memory | 1 | 1 | 3,493 | 5,787 | −40 % | 0.27 | +0.12 | 0.34 | +0.13 | PASS |
| identity-source/ip | memory | 1 | 50 | 4,639 | 8,881 | −48 % | 10.1 | +4.84 | 20.3 | +9.72 | PASS |
| identity-source/ip | Redis VM | 1 | 1 | 2,005 | 5,774 | −65 % | 0.48 | +0.33 | 0.57 | +0.36 | PASS |
| identity-source/ip | Redis VM | 1 | 50 | 2,891 | 8,733 | −67 % | 16.1 | +10.7 | 33.9 | +23.2 | PASS |
| identity-source/path | memory | 1 | 1 | 3,274 | 5,351 | −39 % | 0.29 | +0.12 | 0.36 | +0.13 | PASS |
| identity-source/path | memory | 1 | 50 | 4,315 | 7,777 | −45 % | 10.9 | +4.82 | 21.8 | +9.72 | PASS |
| identity-source/path | Redis VM | 1 | 1 | 1,870 | 5,407 | −65 % | 0.52 | +0.35 | 0.62 | +0.39 | PASS |
| identity-source/path | Redis VM | 1 | 50 | 2,739 | 7,909 | −65 % | 17.0 | +11.0 | 37.5 | +25.6 | PASS |
| identity-source/query | memory | 1 | 1 | 3,175 | 5,254 | −40 % | 0.30 | +0.13 | 0.37 | +0.13 | PASS |
| identity-source/query | memory | 1 | 50 | 4,204 | 7,463 | −44 % | 11.2 | +4.88 | 22.4 | +9.80 | PASS |
| identity-source/query | Redis VM | 1 | 1 | 1,911 | 5,314 | −64 % | 0.50 | +0.33 | 0.61 | +0.38 | PASS |
| identity-source/query | Redis VM | 1 | 50 | 2,688 | 7,587 | −65 % | 17.3 | +11.1 | 38.2 | +25.8 | PASS |
| identity-value-size/10b | memory | 1 | 1 | 3,535 | 5,831 | −39 % | 0.27 | +0.11 | 0.34 | +0.12 | PASS |
| identity-value-size/10b | memory | 1 | 50 | 4,711 | 8,808 | −47 % | 9.98 | +4.65 | 20.0 | +9.36 | PASS |
| identity-value-size/10b | Redis VM | 1 | 1 | 2,005 | 5,849 | −66 % | 0.48 | +0.33 | 0.58 | +0.36 | PASS |
| identity-value-size/10b | Redis VM | 1 | 50 | 2,938 | 8,787 | −67 % | 15.8 | +10.5 | 36.9 | +26.2 | PASS |
| identity-value-size/200b | memory | 1 | 1 | 3,499 | 5,657 | −38 % | 0.27 | +0.11 | 0.34 | +0.11 | PASS |
| identity-value-size/200b | memory | 1 | 50 | 4,785 | 8,818 | −46 % | 9.78 | +4.46 | 19.7 | +9.01 | PASS |
| identity-value-size/200b | Redis VM | 1 | 1 | 1,923 | 5,769 | −67 % | 0.51 | +0.35 | 0.59 | +0.38 | PASS |
| identity-value-size/200b | Redis VM | 1 | 50 | 2,866 | 8,628 | −67 % | 16.2 | +10.7 | 37.8 | +26.9 | PASS |
| identity-value-size/4kb | memory | 1 | 1 | 3,429 | 5,670 | −40 % | 0.27 | +0.11 | 0.36 | +0.15 | PASS |
| identity-value-size/4kb | memory | 1 | 50 | 4,467 | 8,365 | −47 % | 10.5 | +4.90 | 21.1 | +9.84 | PASS |
| identity-value-size/4kb | Redis VM | 1 | 1 | 1,991 | 5,658 | −65 % | 0.48 | +0.32 | 0.56 | +0.34 | PASS |
| identity-value-size/4kb | Redis VM | 1 | 50 | 2,827 | 8,477 | −67 % | 16.4 | +10.9 | 38.5 | +27.4 | PASS |
| key-format/long | memory | 1 | 1 | 3,431 | 5,767 | −41 % | 0.28 | +0.12 | 0.34 | +0.13 | PASS |
| key-format/long | memory | 1 | 50 | 4,693 | 8,735 | −46 % | 10.00 | +4.63 | 20.0 | +9.29 | PASS |
| key-format/long | Redis VM | 1 | 1 | 1,948 | 5,750 | −66 % | 0.49 | +0.34 | 0.60 | +0.38 | PASS |
| key-format/long | Redis VM | 1 | 50 | 2,914 | 8,878 | −67 % | 15.9 | +10.7 | 35.7 | +25.2 | PASS |
| key-format/short | memory | 1 | 1 | 3,468 | 5,763 | −40 % | 0.27 | +0.12 | 0.35 | +0.13 | PASS |
| key-format/short | memory | 1 | 50 | 4,670 | 8,762 | −47 % | 10.0 | +4.70 | 20.2 | +9.48 | PASS |
| key-format/short | Redis VM | 1 | 1 | 1,996 | 5,788 | −66 % | 0.48 | +0.33 | 0.58 | +0.36 | PASS |
| key-format/short | Redis VM | 1 | 50 | 2,901 | 8,919 | −67 % | 16.0 | +10.8 | 36.3 | +25.8 | PASS |
| policies-rules/1x1 | memory | 1 | 1 | 3,530 | 5,828 | −39 % | 0.27 | +0.11 | 0.34 | +0.13 | PASS |
| policies-rules/1x1 | memory | 1 | 50 | 4,134 | 7,924 | −48 % | 11.3 | +5.43 | 23.0 | +11.1 | PASS |
| policies-rules/1x1 | Redis VM | 1 | 1 | 1,916 | 5,787 | −67 % | 0.50 | +0.34 | 0.61 | +0.40 | PASS |
| policies-rules/1x1 | Redis VM | 1 | 50 | 2,916 | 8,923 | −67 % | 15.9 | +10.7 | 35.2 | +24.6 | PASS |
| policies-rules/1x3 | memory | 1 | 1 | 3,179 | 5,812 | −45 % | 0.30 | +0.14 | 0.38 | +0.15 | PASS |
| policies-rules/1x3 | memory | 1 | 50 | 4,249 | 8,750 | −51 % | 11.0 | +5.67 | 22.4 | +11.6 | PASS |
| policies-rules/1x3 | Redis VM | 1 | 1 | 1,833 | 5,696 | −68 % | 0.53 | +0.37 | 0.63 | +0.41 | PASS |
| policies-rules/1x3 | Redis VM | 1 | 50 | 2,764 | 8,914 | −69 % | 16.8 | +11.6 | 36.3 | +25.7 | PASS |
| policies-rules/3x1 | memory | 1 | 1 | 2,645 | 5,785 | −54 % | 0.36 | +0.20 | 0.45 | +0.23 | PASS |
| policies-rules/3x1 | memory | 1 | 50 | 3,365 | 8,658 | −61 % | 13.9 | +8.48 | 28.1 | +17.2 | PASS |
| policies-rules/3x1 | Redis VM | 1 | 1 | 1,591 | 5,751 | −72 % | 0.61 | +0.46 | 0.71 | +0.49 | PASS |
| policies-rules/3x1 | Redis VM | 1 | 50 | 2,295 | 8,934 | −74 % | 20.3 | +15.0 | 40.7 | +30.2 | PASS |
| policies-rules/5x1 | memory | 1 | 1 | 2,267 | 5,761 | −61 % | 0.42 | +0.27 | 0.51 | +0.29 | PASS |
| policies-rules/5x1 | memory | 1 | 50 | 2,720 | 8,662 | −69 % | 16.9 | +11.4 | 34.7 | +23.8 | PASS |
| policies-rules/5x1 | Redis VM | 1 | 1 | 1,400 | 5,848 | −76 % | 0.69 | +0.54 | 0.80 | +0.58 | PASS |
| policies-rules/5x1 | Redis VM | 1 | 50 | 2,003 | 8,766 | −77 % | 23.3 | +17.9 | 44.4 | +33.7 | PASS |
| policies-rules/5x3 | memory | 1 | 1 | 1,969 | 5,858 | −66 % | 0.49 | +0.33 | 0.58 | +0.36 | PASS |
| policies-rules/5x3 | memory | 1 | 50 | 2,199 | 8,675 | −75 % | 20.9 | +15.5 | 173.4 | +162.5 | PASS |
| policies-rules/5x3 | Redis VM | 1 | 1 | 1,159 | 5,755 | −80 % | 0.85 | +0.69 | 0.96 | +0.73 | PASS |
| policies-rules/5x3 | Redis VM | 1 | 50 | 1,751 | 8,849 | −80 % | 26.6 | +21.4 | 48.8 | +38.2 | PASS |

Scenario names: policies-rules/PxR is P policies of R rules each (1x1 is the reference); identity-source is where the caller's identity comes from (ip is the reference); identity-resolver is a custom resolver, trivial (returns a header) or realistic (decodes a signed token); identity-combination is an identity of 1 to 5 parts (IP | header | ...); identity-value-size is the size of the identity's value; action is Reject, Lockout, RandomLockout or EscalatingLockout, idle (configured, never reached) or triggered (one caller exceeds the limit, so the action is applied); budget is the policy as an endpoint limit, or as a Budget on 1 or 5 endpoints sharing one count; exempt is no exempt function, or one (sync or async) returning False (every request counted) or True (never counted); key-format is short or long Redis keys.
* the 3 runs differed by more than 10 % in requests per second: read that row with care.
Absolute times at concurrency 1 include the network time between the VMs, which depends on where Google placed them and differs between sessions: compare the Added columns across tables and sessions, not the absolute ones.

## Features

Failure counting with `count=FAILURES`, and an endpoint that reads `RateLimitInfo`.

| Scenario | Storage | Workers | Concurrency | Requests/s with | Requests/s without | Change | p50 with (ms) | Added p50 (ms) | p99 with (ms) | Added p99 (ms) | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| failure-counting/mixed | memory | 1 | 1 | 2,995 | 5,978 | −50 % | 0.32 | +0.17 | 0.39 | +0.19 | PASS |
| failure-counting/mixed | memory | 1 | 50 | 3,653 | 8,555 | −57 % | 12.8 | +7.35 | 25.7 | +14.7 | PASS |
| failure-counting/mixed | Redis VM | 1 | 1 | 1,660 | 6,192 | −73 % | 0.59 | +0.44 | 0.68 | +0.47 | PASS |
| failure-counting/mixed | Redis VM | 1 | 50 | 2,147 | 8,641 | −75 % | 21.8 | +16.4 | 40.3 | +29.4 | PASS |
| failure-counting/mixed | Memorystore | 1 | 1 | 1,136 | 6,298 | −82 % | 0.86 | +0.71 | 1.13 | +0.93 | PASS |
| failure-counting/mixed | Memorystore | 1 | 50 | 2,142 | 8,655 | −75 % | 21.4 | +16.0 | 41.1 | +30.1 | PASS |
| rate-limit-info/with | memory | 1 | 1 | 3,315 | 6,316 | −48 % | 0.29 | +0.14 | 0.33 | +0.16 | PASS |
| rate-limit-info/with | memory | 1 | 50 | 4,314 | 8,601 | −50 % | 10.9 | +5.39 | 21.8 | +10.8 | PASS |
| rate-limit-info/with | Redis VM | 1 | 1 | 1,901 | 6,256 | −70 % | 0.51 | +0.36 | 0.60 | +0.41 | PASS |
| rate-limit-info/with | Redis VM | 1 | 50 | 2,718 | 8,679 | −69 % | 17.1 | +11.7 | 34.9 | +24.1 | PASS |
| rate-limit-info/without | memory | 1 | 1 | 3,521 | 5,795 | −39 % | 0.27 | +0.11 | 0.34 | +0.14 | PASS |
| rate-limit-info/without | memory | 1 | 50 | 4,650 | 8,715 | −47 % | 10.1 | +4.70 | 20.2 | +9.43 | PASS |
| rate-limit-info/without | Redis VM | 1 | 1 | 1,932 | 5,857 | −67 % | 0.51 | +0.35 | 0.58 | +0.38 | PASS |
| rate-limit-info/without | Redis VM | 1 | 50 | 2,908 | 8,929 | −67 % | 16.0 | +10.8 | 33.6 | +23.1 | PASS |

Scenario names: failure-counting/mixed counts only failures (count=FAILURES), with half the answers 401 (counted) and half 200 (refunded); rate-limit-info/with reads RateLimitInfo in the endpoint, /without does not.
Absolute times at concurrency 1 include the network time between the VMs, which depends on where Google placed them and differs between sessions: compare the Added columns across tables and sessions, not the absolute ones.

## Throughput and latency against concurrency

The reference policy from 1 to 200 requests in flight.

<div class="heimdall-chart"><svg viewBox='0 0 720 340' role='img' aria-label='Throughput against concurrency, 1 worker'><text x='64' y='24' class='title'>Throughput against concurrency, 1 worker</text><line x1='64' x2='560' y1='288.0' y2='288.0' class='grid'/><text x='56' y='292.0' text-anchor='end' class='tick'>0</text><line x1='64' x2='560' y1='228.0' y2='228.0' class='grid'/><text x='56' y='232.0' text-anchor='end' class='tick'>2,500</text><line x1='64' x2='560' y1='168.0' y2='168.0' class='grid'/><text x='56' y='172.0' text-anchor='end' class='tick'>5,000</text><line x1='64' x2='560' y1='108.0' y2='108.0' class='grid'/><text x='56' y='112.0' text-anchor='end' class='tick'>7,500</text><line x1='64' x2='560' y1='48.0' y2='48.0' class='grid'/><text x='56' y='52.0' text-anchor='end' class='tick'>10,000</text><text x='64.0' y='308' text-anchor='middle' class='tick'>1</text><text x='229.3' y='308' text-anchor='middle' class='tick'>10</text><text x='394.7' y='308' text-anchor='middle' class='tick'>50</text><text x='560.0' y='308' text-anchor='middle' class='tick'>200</text><text x='16' y='168' transform='rotate(-90 16 168)' text-anchor='middle' class='axis'>requests per second</text><polyline points='64.0,203.4 229.3,183.1 394.7,176.7 560.0,182.0' fill='none' stroke='var(--c1)' stroke-width='2'/><circle cx='64.0' cy='203.4' r='3' fill='var(--c1)'/><circle cx='229.3' cy='183.1' r='3' fill='var(--c1)'/><circle cx='394.7' cy='176.7' r='3' fill='var(--c1)'/><circle cx='560.0' cy='182.0' r='3' fill='var(--c1)'/><line x1='576' x2='596' y1='56' y2='56' stroke='var(--c1)' stroke-width='2'/><text x='602' y='60' class='legend'>memory, with</text><polyline points='64.0,240.5 229.3,224.8 394.7,219.3 560.0,220.7' fill='none' stroke='var(--c2)' stroke-width='2'/><circle cx='64.0' cy='240.5' r='3' fill='var(--c2)'/><circle cx='229.3' cy='224.8' r='3' fill='var(--c2)'/><circle cx='394.7' cy='219.3' r='3' fill='var(--c2)'/><circle cx='560.0' cy='220.7' r='3' fill='var(--c2)'/><line x1='576' x2='596' y1='76' y2='76' stroke='var(--c2)' stroke-width='2'/><text x='602' y='80' class='legend'>Redis VM, with</text><polyline points='64.0,258.7 229.3,226.5 394.7,220.4 560.0,219.2' fill='none' stroke='var(--c3)' stroke-width='2'/><circle cx='64.0' cy='258.7' r='3' fill='var(--c3)'/><circle cx='229.3' cy='226.5' r='3' fill='var(--c3)'/><circle cx='394.7' cy='220.4' r='3' fill='var(--c3)'/><circle cx='560.0' cy='219.2' r='3' fill='var(--c3)'/><line x1='576' x2='596' y1='96' y2='96' stroke='var(--c3)' stroke-width='2'/><text x='602' y='100' class='legend'>Memorystore, with</text><polyline points='64.0,137.8 229.3,79.3 394.7,77.4 560.0,84.0' fill='none' stroke='var(--c6)' stroke-width='2' stroke-dasharray='5 4'/><circle cx='64.0' cy='137.8' r='3' fill='var(--c6)'/><circle cx='229.3' cy='79.3' r='3' fill='var(--c6)'/><circle cx='394.7' cy='77.4' r='3' fill='var(--c6)'/><circle cx='560.0' cy='84.0' r='3' fill='var(--c6)'/><line x1='576' x2='596' y1='116' y2='116' stroke='var(--c6)' stroke-width='2' stroke-dasharray='5 4'/><text x='602' y='120' class='legend'>without the limiter</text></svg></div>

<div class="heimdall-chart"><svg viewBox='0 0 720 340' role='img' aria-label='Throughput against concurrency, 4 workers'><text x='64' y='24' class='title'>Throughput against concurrency, 4 workers</text><line x1='64' x2='560' y1='288.0' y2='288.0' class='grid'/><text x='56' y='292.0' text-anchor='end' class='tick'>0</text><line x1='64' x2='560' y1='228.0' y2='228.0' class='grid'/><text x='56' y='232.0' text-anchor='end' class='tick'>6,250</text><line x1='64' x2='560' y1='168.0' y2='168.0' class='grid'/><text x='56' y='172.0' text-anchor='end' class='tick'>12,500</text><line x1='64' x2='560' y1='108.0' y2='108.0' class='grid'/><text x='56' y='112.0' text-anchor='end' class='tick'>18,750</text><line x1='64' x2='560' y1='48.0' y2='48.0' class='grid'/><text x='56' y='52.0' text-anchor='end' class='tick'>25,000</text><text x='64.0' y='308' text-anchor='middle' class='tick'>1</text><text x='229.3' y='308' text-anchor='middle' class='tick'>10</text><text x='394.7' y='308' text-anchor='middle' class='tick'>50</text><text x='560.0' y='308' text-anchor='middle' class='tick'>200</text><text x='16' y='168' transform='rotate(-90 16 168)' text-anchor='middle' class='axis'>requests per second</text><polyline points='64.0,254.1 229.3,189.9 394.7,181.0 560.0,179.0' fill='none' stroke='var(--c1)' stroke-width='2'/><circle cx='64.0' cy='254.1' r='3' fill='var(--c1)'/><circle cx='229.3' cy='189.9' r='3' fill='var(--c1)'/><circle cx='394.7' cy='181.0' r='3' fill='var(--c1)'/><circle cx='560.0' cy='179.0' r='3' fill='var(--c1)'/><line x1='576' x2='596' y1='56' y2='56' stroke='var(--c1)' stroke-width='2'/><text x='602' y='60' class='legend'>memory, with</text><polyline points='64.0,269.0 229.3,233.1 394.7,218.2 560.0,217.4' fill='none' stroke='var(--c2)' stroke-width='2'/><circle cx='64.0' cy='269.0' r='3' fill='var(--c2)'/><circle cx='229.3' cy='233.1' r='3' fill='var(--c2)'/><circle cx='394.7' cy='218.2' r='3' fill='var(--c2)'/><circle cx='560.0' cy='217.4' r='3' fill='var(--c2)'/><line x1='576' x2='596' y1='76' y2='76' stroke='var(--c2)' stroke-width='2'/><text x='602' y='80' class='legend'>Redis VM, with</text><polyline points='64.0,276.1 229.3,234.8 394.7,218.0 560.0,217.5' fill='none' stroke='var(--c3)' stroke-width='2'/><circle cx='64.0' cy='276.1' r='3' fill='var(--c3)'/><circle cx='229.3' cy='234.8' r='3' fill='var(--c3)'/><circle cx='394.7' cy='218.0' r='3' fill='var(--c3)'/><circle cx='560.0' cy='217.5' r='3' fill='var(--c3)'/><line x1='576' x2='596' y1='96' y2='96' stroke='var(--c3)' stroke-width='2'/><text x='602' y='100' class='legend'>Memorystore, with</text><polyline points='64.0,232.2 229.3,100.7 394.7,78.1 560.0,74.3' fill='none' stroke='var(--c6)' stroke-width='2' stroke-dasharray='5 4'/><circle cx='64.0' cy='232.2' r='3' fill='var(--c6)'/><circle cx='229.3' cy='100.7' r='3' fill='var(--c6)'/><circle cx='394.7' cy='78.1' r='3' fill='var(--c6)'/><circle cx='560.0' cy='74.3' r='3' fill='var(--c6)'/><line x1='576' x2='596' y1='116' y2='116' stroke='var(--c6)' stroke-width='2' stroke-dasharray='5 4'/><text x='602' y='120' class='legend'>without the limiter</text></svg></div>

<div class="heimdall-chart"><svg viewBox='0 0 720 340' role='img' aria-label='p99 latency against concurrency, 1 worker'><text x='64' y='24' class='title'>p99 latency against concurrency, 1 worker</text><line x1='64' x2='560' y1='288.0' y2='288.0' class='grid'/><text x='56' y='292.0' text-anchor='end' class='tick'>0</text><line x1='64' x2='560' y1='228.0' y2='228.0' class='grid'/><text x='56' y='232.0' text-anchor='end' class='tick'>500</text><line x1='64' x2='560' y1='168.0' y2='168.0' class='grid'/><text x='56' y='172.0' text-anchor='end' class='tick'>1,000</text><line x1='64' x2='560' y1='108.0' y2='108.0' class='grid'/><text x='56' y='112.0' text-anchor='end' class='tick'>1,500</text><line x1='64' x2='560' y1='48.0' y2='48.0' class='grid'/><text x='56' y='52.0' text-anchor='end' class='tick'>2,000</text><text x='64.0' y='308' text-anchor='middle' class='tick'>1</text><text x='229.3' y='308' text-anchor='middle' class='tick'>10</text><text x='394.7' y='308' text-anchor='middle' class='tick'>50</text><text x='560.0' y='308' text-anchor='middle' class='tick'>200</text><text x='16' y='168' transform='rotate(-90 16 168)' text-anchor='middle' class='axis'>p99 (ms)</text><polyline points='64.0,288.0 229.3,287.6 394.7,285.6 560.0,169.0' fill='none' stroke='var(--c1)' stroke-width='2'/><circle cx='64.0' cy='288.0' r='3' fill='var(--c1)'/><circle cx='229.3' cy='287.6' r='3' fill='var(--c1)'/><circle cx='394.7' cy='285.6' r='3' fill='var(--c1)'/><circle cx='560.0' cy='169.0' r='3' fill='var(--c1)'/><line x1='576' x2='596' y1='56' y2='56' stroke='var(--c1)' stroke-width='2'/><text x='602' y='60' class='legend'>memory, with</text><polyline points='64.0,287.9 229.3,287.5 394.7,283.7 560.0,173.5' fill='none' stroke='var(--c2)' stroke-width='2'/><circle cx='64.0' cy='287.9' r='3' fill='var(--c2)'/><circle cx='229.3' cy='287.5' r='3' fill='var(--c2)'/><circle cx='394.7' cy='283.7' r='3' fill='var(--c2)'/><circle cx='560.0' cy='173.5' r='3' fill='var(--c2)'/><line x1='576' x2='596' y1='76' y2='76' stroke='var(--c2)' stroke-width='2'/><text x='602' y='80' class='legend'>Redis VM, with</text><polyline points='64.0,287.9 229.3,287.5 394.7,283.8 560.0,180.0' fill='none' stroke='var(--c3)' stroke-width='2'/><circle cx='64.0' cy='287.9' r='3' fill='var(--c3)'/><circle cx='229.3' cy='287.5' r='3' fill='var(--c3)'/><circle cx='394.7' cy='283.8' r='3' fill='var(--c3)'/><circle cx='560.0' cy='180.0' r='3' fill='var(--c3)'/><line x1='576' x2='596' y1='96' y2='96' stroke='var(--c3)' stroke-width='2'/><text x='602' y='100' class='legend'>Memorystore, with</text><polyline points='64.0,288.0 229.3,287.8 394.7,286.7 560.0,281.9' fill='none' stroke='var(--c6)' stroke-width='2' stroke-dasharray='5 4'/><circle cx='64.0' cy='288.0' r='3' fill='var(--c6)'/><circle cx='229.3' cy='287.8' r='3' fill='var(--c6)'/><circle cx='394.7' cy='286.7' r='3' fill='var(--c6)'/><circle cx='560.0' cy='281.9' r='3' fill='var(--c6)'/><line x1='576' x2='596' y1='116' y2='116' stroke='var(--c6)' stroke-width='2' stroke-dasharray='5 4'/><text x='602' y='120' class='legend'>without the limiter</text></svg></div>

<div class="heimdall-chart"><svg viewBox='0 0 720 340' role='img' aria-label='p99 latency against concurrency, 4 workers'><text x='64' y='24' class='title'>p99 latency against concurrency, 4 workers</text><line x1='64' x2='560' y1='288.0' y2='288.0' class='grid'/><text x='56' y='292.0' text-anchor='end' class='tick'>0</text><line x1='64' x2='560' y1='228.0' y2='228.0' class='grid'/><text x='56' y='232.0' text-anchor='end' class='tick'>25</text><line x1='64' x2='560' y1='168.0' y2='168.0' class='grid'/><text x='56' y='172.0' text-anchor='end' class='tick'>50</text><line x1='64' x2='560' y1='108.0' y2='108.0' class='grid'/><text x='56' y='112.0' text-anchor='end' class='tick'>75</text><line x1='64' x2='560' y1='48.0' y2='48.0' class='grid'/><text x='56' y='52.0' text-anchor='end' class='tick'>100</text><text x='64.0' y='308' text-anchor='middle' class='tick'>1</text><text x='229.3' y='308' text-anchor='middle' class='tick'>10</text><text x='394.7' y='308' text-anchor='middle' class='tick'>50</text><text x='560.0' y='308' text-anchor='middle' class='tick'>200</text><text x='16' y='168' transform='rotate(-90 16 168)' text-anchor='middle' class='axis'>p99 (ms)</text><polyline points='64.0,287.2 229.3,284.3 394.7,268.9 560.0,205.0' fill='none' stroke='var(--c1)' stroke-width='2'/><circle cx='64.0' cy='287.2' r='3' fill='var(--c1)'/><circle cx='229.3' cy='284.3' r='3' fill='var(--c1)'/><circle cx='394.7' cy='268.9' r='3' fill='var(--c1)'/><circle cx='560.0' cy='205.0' r='3' fill='var(--c1)'/><line x1='576' x2='596' y1='56' y2='56' stroke='var(--c1)' stroke-width='2'/><text x='602' y='60' class='legend'>memory, with</text><polyline points='64.0,286.6 229.3,283.5 394.7,263.9 560.0,149.3' fill='none' stroke='var(--c2)' stroke-width='2'/><circle cx='64.0' cy='286.6' r='3' fill='var(--c2)'/><circle cx='229.3' cy='283.5' r='3' fill='var(--c2)'/><circle cx='394.7' cy='263.9' r='3' fill='var(--c2)'/><circle cx='560.0' cy='149.3' r='3' fill='var(--c2)'/><line x1='576' x2='596' y1='76' y2='76' stroke='var(--c2)' stroke-width='2'/><text x='602' y='80' class='legend'>Redis VM, with</text><polyline points='64.0,285.6 229.3,282.5 394.7,264.1 560.0,147.8' fill='none' stroke='var(--c3)' stroke-width='2'/><circle cx='64.0' cy='285.6' r='3' fill='var(--c3)'/><circle cx='229.3' cy='282.5' r='3' fill='var(--c3)'/><circle cx='394.7' cy='264.1' r='3' fill='var(--c3)'/><circle cx='560.0' cy='147.8' r='3' fill='var(--c3)'/><line x1='576' x2='596' y1='96' y2='96' stroke='var(--c3)' stroke-width='2'/><text x='602' y='100' class='legend'>Memorystore, with</text><polyline points='64.0,287.5 229.3,286.1 394.7,277.5 560.0,245.9' fill='none' stroke='var(--c6)' stroke-width='2' stroke-dasharray='5 4'/><circle cx='64.0' cy='287.5' r='3' fill='var(--c6)'/><circle cx='229.3' cy='286.1' r='3' fill='var(--c6)'/><circle cx='394.7' cy='277.5' r='3' fill='var(--c6)'/><circle cx='560.0' cy='245.9' r='3' fill='var(--c6)'/><line x1='576' x2='596' y1='116' y2='116' stroke='var(--c6)' stroke-width='2' stroke-dasharray='5 4'/><text x='602' y='120' class='legend'>without the limiter</text></svg></div>

| Scenario | Storage | Workers | Concurrency | Requests/s with | Requests/s without | Change | p50 with (ms) | Added p50 (ms) | p99 with (ms) | Added p99 (ms) | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| concurrency/levels | memory | 1 | 1 | 3,526 | 6,259 | −44 % | 0.27 | +0.13 | 0.33 | +0.13 | PASS |
| concurrency/levels* | memory | 1 | 10 | 4,369 | 8,697 | −50 % | 1.60 | +0.80 | 3.30 | +1.65 | PASS |
| concurrency/levels | memory | 1 | 50 | 4,637 | 8,594 | −46 % | 10.1 | +4.65 | 20.3 | +9.32 | PASS |
| concurrency/levels | memory | 1 | 200 | 4,418 | 8,303 | −47 % | 44.3 | +21.0 | 991.6 | +828.3 | PASS |
| concurrency/levels* | memory | 4 | 1 | 3,530 | 5,759 | −39 % | 0.27 | +0.11 | 0.34 | +0.14 | PASS |
| concurrency/levels | memory | 4 | 10 | 10,218 | 19,019 | −46 % | 0.74 | +0.37 | 1.55 | +0.72 | PASS |
| concurrency/levels | memory | 4 | 50 | 11,142 | 20,798 | −46 % | 3.92 | +1.69 | 7.96 | +3.33 | PASS |
| concurrency/levels | memory | 4 | 200 | 11,355 | 21,907 | −48 % | 17.2 | +8.25 | 34.6 | +16.5 | PASS |
| concurrency/levels | Redis VM | 1 | 1 | 1,979 | 6,111 | −68 % | 0.49 | +0.34 | 0.58 | +0.38 | PASS |
| concurrency/levels | Redis VM | 1 | 10 | 2,632 | 9,171 | −71 % | 2.75 | +2.00 | 4.21 | +2.65 | PASS |
| concurrency/levels | Redis VM | 1 | 50 | 2,863 | 8,823 | −68 % | 16.2 | +10.9 | 35.7 | +25.1 | PASS |
| concurrency/levels | Redis VM | 1 | 200 | 2,803 | 8,499 | −67 % | 69.5 | +46.2 | 953.9 | +903.4 | PASS |
| concurrency/levels | Redis VM | 4 | 1 | 1,984 | 5,815 | −66 % | 0.49 | +0.33 | 0.59 | +0.39 | PASS |
| concurrency/levels | Redis VM | 4 | 10 | 5,718 | 19,506 | −71 % | 1.72 | +1.35 | 1.86 | +1.08 | PASS |
| concurrency/levels | Redis VM | 4 | 50 | 7,268 | 21,887 | −67 % | 6.19 | +4.18 | 10.0 | +5.73 | PASS |
| concurrency/levels | Redis VM | 4 | 200 | 7,353 | 22,261 | −67 % | 26.3 | +17.5 | 57.8 | +40.3 | PASS |
| concurrency/levels | Memorystore | 1 | 1 | 1,220 | 6,261 | −81 % | 0.80 | +0.65 | 1.03 | +0.83 | PASS |
| concurrency/levels | Memorystore | 1 | 10 | 2,564 | 8,522 | −70 % | 3.29 | +2.48 | 4.15 | +2.48 | PASS |
| concurrency/levels | Memorystore | 1 | 50 | 2,815 | 8,775 | −68 % | 16.3 | +11.0 | 34.8 | +24.1 | PASS |
| concurrency/levels | Memorystore | 1 | 200 | 2,867 | 8,737 | −67 % | 67.5 | +44.9 | 899.7 | +850.6 | PASS |
| concurrency/levels | Memorystore | 4 | 1 | 1,242 | 6,192 | −80 % | 0.78 | +0.64 | 1.02 | +0.82 | PASS |
| concurrency/levels* | Memorystore | 4 | 10 | 5,541 | 19,612 | −72 % | 1.30 | +0.94 | 2.28 | +1.49 | PASS |
| concurrency/levels | Memorystore | 4 | 50 | 7,288 | 21,869 | −67 % | 6.12 | +3.99 | 9.94 | +5.56 | PASS |
| concurrency/levels | Memorystore | 4 | 200 | 7,342 | 22,306 | −67 % | 26.3 | +17.5 | 58.4 | +40.9 | PASS |

* the 3 runs differed by more than 10 % in requests per second: read that row with care.
Absolute times at concurrency 1 include the network time between the VMs, which depends on where Google placed them and differs between sessions: compare the Added columns across tables and sessions, not the absolute ones.

## Latency at a fixed rate

`wrk2` sends a fixed number of requests per second, a share of the maximum measured just before, the same rate to both endpoints: this is the latency at a normal load, without queueing at saturation.

<div class="heimdall-chart"><svg viewBox='0 0 720 340' role='img' aria-label='p99 at a fixed rate, 1 worker'><text x='64' y='24' class='title'>p99 at a fixed rate, 1 worker</text><line x1='64' x2='560' y1='288.0' y2='288.0' class='grid'/><text x='56' y='292.0' text-anchor='end' class='tick'>0</text><line x1='64' x2='560' y1='228.0' y2='228.0' class='grid'/><text x='56' y='232.0' text-anchor='end' class='tick'>500</text><line x1='64' x2='560' y1='168.0' y2='168.0' class='grid'/><text x='56' y='172.0' text-anchor='end' class='tick'>1,000</text><line x1='64' x2='560' y1='108.0' y2='108.0' class='grid'/><text x='56' y='112.0' text-anchor='end' class='tick'>1,500</text><line x1='64' x2='560' y1='48.0' y2='48.0' class='grid'/><text x='56' y='52.0' text-anchor='end' class='tick'>2,000</text><text x='64.0' y='308' text-anchor='middle' class='tick'>50 %</text><text x='312.0' y='308' text-anchor='middle' class='tick'>80 %</text><text x='560.0' y='308' text-anchor='middle' class='tick'>95 %</text><text x='16' y='168' transform='rotate(-90 16 168)' text-anchor='middle' class='axis'>p99 (ms)</text><polyline points='64.0,287.7 312.0,287.5 560.0,111.4' fill='none' stroke='var(--c1)' stroke-width='2'/><circle cx='64.0' cy='287.7' r='3' fill='var(--c1)'/><circle cx='312.0' cy='287.5' r='3' fill='var(--c1)'/><circle cx='560.0' cy='111.4' r='3' fill='var(--c1)'/><line x1='576' x2='596' y1='56' y2='56' stroke='var(--c1)' stroke-width='2'/><text x='602' y='60' class='legend'>memory, with</text><polyline points='64.0,287.8 312.0,287.7 560.0,287.7' fill='none' stroke='var(--c1)' stroke-width='2' stroke-dasharray='5 4'/><circle cx='64.0' cy='287.8' r='3' fill='var(--c1)'/><circle cx='312.0' cy='287.7' r='3' fill='var(--c1)'/><circle cx='560.0' cy='287.7' r='3' fill='var(--c1)'/><line x1='576' x2='596' y1='76' y2='76' stroke='var(--c1)' stroke-width='2' stroke-dasharray='5 4'/><text x='602' y='80' class='legend'>memory, without</text><polyline points='64.0,287.5 312.0,287.6 560.0,287.5' fill='none' stroke='var(--c2)' stroke-width='2'/><circle cx='64.0' cy='287.5' r='3' fill='var(--c2)'/><circle cx='312.0' cy='287.6' r='3' fill='var(--c2)'/><circle cx='560.0' cy='287.5' r='3' fill='var(--c2)'/><line x1='576' x2='596' y1='96' y2='96' stroke='var(--c2)' stroke-width='2'/><text x='602' y='100' class='legend'>Redis VM, with</text><polyline points='64.0,287.8 312.0,287.2 560.0,287.2' fill='none' stroke='var(--c2)' stroke-width='2' stroke-dasharray='5 4'/><circle cx='64.0' cy='287.8' r='3' fill='var(--c2)'/><circle cx='312.0' cy='287.2' r='3' fill='var(--c2)'/><circle cx='560.0' cy='287.2' r='3' fill='var(--c2)'/><line x1='576' x2='596' y1='116' y2='116' stroke='var(--c2)' stroke-width='2' stroke-dasharray='5 4'/><text x='602' y='120' class='legend'>Redis VM, without</text><polyline points='64.0,287.6 312.0,287.4 560.0,281.9' fill='none' stroke='var(--c3)' stroke-width='2'/><circle cx='64.0' cy='287.6' r='3' fill='var(--c3)'/><circle cx='312.0' cy='287.4' r='3' fill='var(--c3)'/><circle cx='560.0' cy='281.9' r='3' fill='var(--c3)'/><line x1='576' x2='596' y1='136' y2='136' stroke='var(--c3)' stroke-width='2'/><text x='602' y='140' class='legend'>Memorystore, with</text><polyline points='64.0,287.2 312.0,287.2 560.0,287.8' fill='none' stroke='var(--c3)' stroke-width='2' stroke-dasharray='5 4'/><circle cx='64.0' cy='287.2' r='3' fill='var(--c3)'/><circle cx='312.0' cy='287.2' r='3' fill='var(--c3)'/><circle cx='560.0' cy='287.8' r='3' fill='var(--c3)'/><line x1='576' x2='596' y1='156' y2='156' stroke='var(--c3)' stroke-width='2' stroke-dasharray='5 4'/><text x='602' y='160' class='legend'>Memorystore, without</text></svg></div>

<div class="heimdall-chart"><svg viewBox='0 0 720 340' role='img' aria-label='p99 at a fixed rate, 4 workers'><text x='64' y='24' class='title'>p99 at a fixed rate, 4 workers</text><line x1='64' x2='560' y1='288.0' y2='288.0' class='grid'/><text x='56' y='292.0' text-anchor='end' class='tick'>0</text><line x1='64' x2='560' y1='228.0' y2='228.0' class='grid'/><text x='56' y='232.0' text-anchor='end' class='tick'>5,000</text><line x1='64' x2='560' y1='168.0' y2='168.0' class='grid'/><text x='56' y='172.0' text-anchor='end' class='tick'>10,000</text><line x1='64' x2='560' y1='108.0' y2='108.0' class='grid'/><text x='56' y='112.0' text-anchor='end' class='tick'>15,000</text><line x1='64' x2='560' y1='48.0' y2='48.0' class='grid'/><text x='56' y='52.0' text-anchor='end' class='tick'>20,000</text><text x='64.0' y='308' text-anchor='middle' class='tick'>50 %</text><text x='312.0' y='308' text-anchor='middle' class='tick'>80 %</text><text x='560.0' y='308' text-anchor='middle' class='tick'>95 %</text><text x='16' y='168' transform='rotate(-90 16 168)' text-anchor='middle' class='axis'>p99 (ms)</text><polyline points='64.0,287.9 312.0,287.6 560.0,150.8' fill='none' stroke='var(--c1)' stroke-width='2'/><circle cx='64.0' cy='287.9' r='3' fill='var(--c1)'/><circle cx='312.0' cy='287.6' r='3' fill='var(--c1)'/><circle cx='560.0' cy='150.8' r='3' fill='var(--c1)'/><line x1='576' x2='596' y1='56' y2='56' stroke='var(--c1)' stroke-width='2'/><text x='602' y='60' class='legend'>memory, with</text><polyline points='64.0,288.0 312.0,288.0 560.0,288.0' fill='none' stroke='var(--c1)' stroke-width='2' stroke-dasharray='5 4'/><circle cx='64.0' cy='288.0' r='3' fill='var(--c1)'/><circle cx='312.0' cy='288.0' r='3' fill='var(--c1)'/><circle cx='560.0' cy='288.0' r='3' fill='var(--c1)'/><line x1='576' x2='596' y1='76' y2='76' stroke='var(--c1)' stroke-width='2' stroke-dasharray='5 4'/><text x='602' y='80' class='legend'>memory, without</text><polyline points='64.0,288.0 312.0,287.9 560.0,287.4' fill='none' stroke='var(--c2)' stroke-width='2'/><circle cx='64.0' cy='288.0' r='3' fill='var(--c2)'/><circle cx='312.0' cy='287.9' r='3' fill='var(--c2)'/><circle cx='560.0' cy='287.4' r='3' fill='var(--c2)'/><line x1='576' x2='596' y1='96' y2='96' stroke='var(--c2)' stroke-width='2'/><text x='602' y='100' class='legend'>Redis VM, with</text><polyline points='64.0,288.0 312.0,288.0 560.0,288.0' fill='none' stroke='var(--c2)' stroke-width='2' stroke-dasharray='5 4'/><circle cx='64.0' cy='288.0' r='3' fill='var(--c2)'/><circle cx='312.0' cy='288.0' r='3' fill='var(--c2)'/><circle cx='560.0' cy='288.0' r='3' fill='var(--c2)'/><line x1='576' x2='596' y1='116' y2='116' stroke='var(--c2)' stroke-width='2' stroke-dasharray='5 4'/><text x='602' y='120' class='legend'>Redis VM, without</text><polyline points='64.0,288.0 312.0,287.9 560.0,287.4' fill='none' stroke='var(--c3)' stroke-width='2'/><circle cx='64.0' cy='288.0' r='3' fill='var(--c3)'/><circle cx='312.0' cy='287.9' r='3' fill='var(--c3)'/><circle cx='560.0' cy='287.4' r='3' fill='var(--c3)'/><line x1='576' x2='596' y1='136' y2='136' stroke='var(--c3)' stroke-width='2'/><text x='602' y='140' class='legend'>Memorystore, with</text><polyline points='64.0,288.0 312.0,288.0 560.0,288.0' fill='none' stroke='var(--c3)' stroke-width='2' stroke-dasharray='5 4'/><circle cx='64.0' cy='288.0' r='3' fill='var(--c3)'/><circle cx='312.0' cy='288.0' r='3' fill='var(--c3)'/><circle cx='560.0' cy='288.0' r='3' fill='var(--c3)'/><line x1='576' x2='596' y1='156' y2='156' stroke='var(--c3)' stroke-width='2' stroke-dasharray='5 4'/><text x='602' y='160' class='legend'>Memorystore, without</text></svg></div>

| Storage | Workers | Share of the maximum | Maximum (req/s) | Sent (req/s) | p50 with (ms) | p50 without (ms) | p99 with (ms) | p99 without (ms) | Added p99 (ms) | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| memory | 1 | 50 % | 4,572 | 2,283 | 1.24 | 0.99 | 2.67 | 1.98 | +0.70 | PASS |
| memory | 1 | 80 % | 4,572 | 3,651 | 2.27 | 1.26 | 4.30 | 2.48 | +1.83 | PASS |
| memory | 1 | 95 % | 4,572 | 4,229 | 586.2 | 1.04 | 1471.5 | 2.13 | +1469.4 | PASS |
| memory | 4 | 50 % | 11,815 | 5,873 | 1.67 | 1.29 | 6.33 | 3.77 | +2.56 | PASS |
| memory | 4 | 80 % | 11,815 | 9,398 | 4.41 | 1.30 | 36.0 | 2.76 | +33.3 | PASS |
| memory | 4 | 95 % | 11,815 | 10,087 | 2441.2 | 1.23 | 11436.0 | 2.58 | +11433.5 | PASS |
| Redis VM | 1 | 50 % | 2,418 | 1,208 | 2.19 | 1.00 | 3.97 | 2.03 | +1.95 | PASS |
| Redis VM | 1 | 80 % | 2,418 | 1,932 | 1.99 | 1.16 | 3.74 | 6.66 | −2.92 | PASS |
| Redis VM | 1 | 95 % | 2,418 | 2,294 | 2.37 | 1.19 | 4.04 | 6.72 | −2.68 | PASS |
| Redis VM | 4 | 50 % | 7,276 | 3,632 | 2.38 | 1.05 | 3.98 | 2.12 | +1.87 | PASS |
| Redis VM | 4 | 80 % | 7,276 | 5,809 | 2.32 | 1.26 | 5.01 | 3.53 | +1.48 | PASS |
| Redis VM | 4 | 95 % | 7,276 | 6,889 | 7.10 | 1.07 | 47.8 | 2.13 | +45.6 | PASS |
| Memorystore | 1 | 50 % | 2,837 | 1,418 | 2.26 | 1.19 | 3.66 | 6.80 | −3.14 | PASS |
| Memorystore | 1 | 80 % | 2,837 | 2,267 | 2.76 | 1.19 | 4.81 | 6.87 | −2.06 | PASS |
| Memorystore | 1 | 95 % | 2,837 | 2,691 | 14.5 | 1.00 | 50.4 | 2.04 | +48.4 | PASS |
| Memorystore | 4 | 50 % | 7,307 | 3,647 | 2.39 | 1.06 | 3.98 | 2.10 | +1.88 | PASS |
| Memorystore | 4 | 80 % | 7,307 | 5,835 | 2.56 | 1.05 | 5.50 | 2.11 | +3.39 | PASS |
| Memorystore | 4 | 95 % | 7,307 | 6,927 | 5.58 | 1.08 | 47.7 | 2.15 | +45.6 | PASS |

Maximum is the endpoint with the limiter's own requests/s at full speed, measured just before; both endpoints are then sent the same rate (Sent).

## Exactness under 1000 simultaneous requests

Each burst releases 1000 requests from one caller at the same instant, against a limit of 100; every burst comes from a new caller.

| Storage | Workers | Bursts | Exactly the limit | Most allowed in one burst | Stalled answers | Unanswered | p50 (ms) | Slowest p99 (ms) | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| memory | 1 | 20 | 20 of 20 | 100 | 4 | 0 | 174.9 | 224.9 | PASS |
| Redis VM | 1 | 20 | 20 of 20 | 100 | 0 | 0 | 374.6 | 659.4 | PASS |
| Redis VM | 4 | 20 | 20 of 20 | 100 | 0 | 0 | 132.8 | 580.7 | PASS |
| Memorystore | 1 | 20 | 20 of 20 | 100 | 0 | 0 | 389.7 | 698.5 | PASS |
| Memorystore | 4 | 20 | 20 of 20 | 100 | 0 | 0 | 134.5 | 457.8 | PASS |

p50 and Slowest p99 are the times from sending a request to its answer while the whole burst of 1000 is queued at once: they show how fast the app works through a burst, not one request's cost. Unanswered requests got no answer at all.
A stalled answer is one whose status arrived but whose rest was delayed over 30 s on the network; it is counted by its status, and reported apart.

## Stability over 45 minutes

A steady rate (50 % of the maximum) for 45 minutes, in nine 5-minute segments, with every request from a new caller.

<div class="heimdall-chart"><svg viewBox='0 0 720 340' role='img' aria-label='p99 over the 45-minute soak, per 5-minute segment'><text x='64' y='24' class='title'>p99 over the 45-minute soak, per 5-minute segment</text><line x1='64' x2='560' y1='288.0' y2='288.0' class='grid'/><text x='56' y='292.0' text-anchor='end' class='tick'>0</text><line x1='64' x2='560' y1='228.0' y2='228.0' class='grid'/><text x='56' y='232.0' text-anchor='end' class='tick'>5</text><line x1='64' x2='560' y1='168.0' y2='168.0' class='grid'/><text x='56' y='172.0' text-anchor='end' class='tick'>10</text><line x1='64' x2='560' y1='108.0' y2='108.0' class='grid'/><text x='56' y='112.0' text-anchor='end' class='tick'>15</text><line x1='64' x2='560' y1='48.0' y2='48.0' class='grid'/><text x='56' y='52.0' text-anchor='end' class='tick'>20</text><text x='64.0' y='308' text-anchor='middle' class='tick'>5</text><text x='126.0' y='308' text-anchor='middle' class='tick'>10</text><text x='188.0' y='308' text-anchor='middle' class='tick'>15</text><text x='250.0' y='308' text-anchor='middle' class='tick'>20</text><text x='312.0' y='308' text-anchor='middle' class='tick'>25</text><text x='374.0' y='308' text-anchor='middle' class='tick'>30</text><text x='436.0' y='308' text-anchor='middle' class='tick'>35</text><text x='498.0' y='308' text-anchor='middle' class='tick'>40</text><text x='560.0' y='308' text-anchor='middle' class='tick'>45</text><text x='16' y='168' transform='rotate(-90 16 168)' text-anchor='middle' class='axis'>p99 (ms)</text><text x='312' y='332' text-anchor='middle' class='axis'>minutes into the soak (end of each segment)</text><polyline points='64.0,211.5 126.0,198.3 188.0,255.0 250.0,199.5 312.0,255.9 374.0,253.2 436.0,254.2 498.0,255.1 560.0,196.2' fill='none' stroke='var(--c1)' stroke-width='2'/><circle cx='64.0' cy='211.5' r='3' fill='var(--c1)'/><circle cx='126.0' cy='198.3' r='3' fill='var(--c1)'/><circle cx='188.0' cy='255.0' r='3' fill='var(--c1)'/><circle cx='250.0' cy='199.5' r='3' fill='var(--c1)'/><circle cx='312.0' cy='255.9' r='3' fill='var(--c1)'/><circle cx='374.0' cy='253.2' r='3' fill='var(--c1)'/><circle cx='436.0' cy='254.2' r='3' fill='var(--c1)'/><circle cx='498.0' cy='255.1' r='3' fill='var(--c1)'/><circle cx='560.0' cy='196.2' r='3' fill='var(--c1)'/><line x1='576' x2='596' y1='56' y2='56' stroke='var(--c1)' stroke-width='2'/><text x='602' y='60' class='legend'>memory</text><polyline points='64.0,163.8 126.0,161.6 188.0,166.7 250.0,158.4 312.0,249.8 374.0,164.6 436.0,249.7 498.0,161.7 560.0,249.8' fill='none' stroke='var(--c2)' stroke-width='2'/><circle cx='64.0' cy='163.8' r='3' fill='var(--c2)'/><circle cx='126.0' cy='161.6' r='3' fill='var(--c2)'/><circle cx='188.0' cy='166.7' r='3' fill='var(--c2)'/><circle cx='250.0' cy='158.4' r='3' fill='var(--c2)'/><circle cx='312.0' cy='249.8' r='3' fill='var(--c2)'/><circle cx='374.0' cy='164.6' r='3' fill='var(--c2)'/><circle cx='436.0' cy='249.7' r='3' fill='var(--c2)'/><circle cx='498.0' cy='161.7' r='3' fill='var(--c2)'/><circle cx='560.0' cy='249.8' r='3' fill='var(--c2)'/><line x1='576' x2='596' y1='76' y2='76' stroke='var(--c2)' stroke-width='2'/><text x='602' y='80' class='legend'>Redis VM</text></svg></div>

| Storage | p99, first segment (ms) | p99, last segment (ms) | App memory growth | Redis memory growth | Keys left 65 s after | Checks |
| --- | --- | --- | --- | --- | --- | --- |
| memory | 6.38 | 7.65 | × 1.88 | - | - | PASS |
| Redis VM | 10.4 | 3.18 | × 1.00 | × 0.97 | 0 | PASS |

Memory growth compares the end of the second segment with the end of the last one. In-memory storage removes an entry only when its key is used again, so with distinct callers its growth is expected and reported, not judged.

## Redis outages under load

Redis is stopped (connections refused), frozen (nothing answers), or Memorystore fails over, while 50 requests stay in flight; then it comes back.

| Policy | Storage | Socket timeout | Outage | Before (req/s) | During | After (req/s) | Same process, keys again | Checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FAIL_CLOSED | Redis VM | 0.5 s | freeze | 7,226 | 5,712 × 503; 95 req/s, p99 505.3 ms | 7,387 | yes | PASS |
| FAIL_CLOSED | Redis VM | 0.5 s | stop | 7,218 | 421,957 × 503; 7,030 req/s, p99 9.70 ms | 7,230 | yes | PASS |
| FAIL_CLOSED | Redis VM | none | freeze | 7,219 | 576 × 503; 10 req/s, p99 5008.7 ms | 7,217 | yes | PASS |
| FAIL_CLOSED | Redis VM | none | stop | 7,409 | 427,071 × 503; 7,116 req/s, p99 9.48 ms | 7,404 | yes | PASS |
| FAIL_CLOSED | Memorystore | 0.5 s | failover | 7,164 | 316,936 × 200, 1,624 × 503 in 51 s; 1,624 refused over about 10 s | 6,863 | yes | PASS |
| FAIL_CLOSED | Memorystore | none | failover | 6,898 | 341,558 × 200, 1,323 × 503 in 51 s; 1,323 refused over about 5 s | 7,301 | yes | PASS |
| FAIL_OPEN | Redis VM | 0.5 s | freeze | 7,299 | 5,712 × 200; 95 req/s, p99 504.8 ms | 7,378 | yes | PASS |
| FAIL_OPEN | Redis VM | 0.5 s | stop | 7,224 | 422,171 × 200; 7,034 req/s, p99 9.80 ms | 7,436 | yes | PASS |
| FAIL_OPEN | Redis VM | none | freeze | 7,253 | 576 × 200; 10 req/s, p99 5008.5 ms | 7,254 | yes | PASS |
| FAIL_OPEN | Redis VM | none | stop | 7,257 | 423,358 × 200; 7,054 req/s, p99 9.83 ms | 7,233 | yes | PASS |
| FAIL_OPEN | Memorystore | 0.5 s | failover | 7,152 | 355,646 × 200 in 56 s; none refused | 6,897 | yes | PASS |
| FAIL_OPEN | Memorystore | none | failover | 6,881 | 323,156 × 200 in 51 s; none refused | 7,201 | yes | PASS |

FAIL_CLOSED refuses requests with 503 while Redis cannot be reached; FAIL_OPEN allows them. The socket timeout is how long redis-py waits for Redis before giving up (none: it waits until the connection fails). Same process, keys again: after the outage, the same app process (no restart) counts in Redis again. With no socket timeout, a frozen Redis holds every connection, so each request waits until the benchmark app's connection pool gives up (it waits at most 5 s for a free connection), then gets its FAIL_CLOSED or FAIL_OPEN answer: hence a p99 of about 5,000 ms.

## Memorystore failover, FAIL_CLOSED, 0.5 s socket timeout: every 5 seconds

The requests answered in each 5 seconds of the failover, and how many of them were refused (503).

<div class="heimdall-chart"><svg viewBox='0 0 720 340' role='img' aria-label='Memorystore failover, FAIL_CLOSED, 0.5 s socket timeout: every 5 seconds'><text x='64' y='24' class='title'>Memorystore failover, FAIL_CLOSED, 0.5 s socket timeout: every 5 seconds</text><line x1='64' x2='560' y1='288.0' y2='288.0' class='grid'/><text x='56' y='292.0' text-anchor='end' class='tick'>0</text><line x1='64' x2='560' y1='228.0' y2='228.0' class='grid'/><text x='56' y='232.0' text-anchor='end' class='tick'>12,500</text><line x1='64' x2='560' y1='168.0' y2='168.0' class='grid'/><text x='56' y='172.0' text-anchor='end' class='tick'>25,000</text><line x1='64' x2='560' y1='108.0' y2='108.0' class='grid'/><text x='56' y='112.0' text-anchor='end' class='tick'>37,500</text><line x1='64' x2='560' y1='48.0' y2='48.0' class='grid'/><text x='56' y='52.0' text-anchor='end' class='tick'>50,000</text><text x='64.0' y='308' text-anchor='middle' class='tick'>0–5</text><text x='119.1' y='308' text-anchor='middle' class='tick'>5–10</text><text x='174.2' y='308' text-anchor='middle' class='tick'>10–15</text><text x='229.3' y='308' text-anchor='middle' class='tick'>15–20</text><text x='284.4' y='308' text-anchor='middle' class='tick'>20–25</text><text x='339.6' y='308' text-anchor='middle' class='tick'>25–30</text><text x='394.7' y='308' text-anchor='middle' class='tick'>30–35</text><text x='449.8' y='308' text-anchor='middle' class='tick'>35–40</text><text x='504.9' y='308' text-anchor='middle' class='tick'>40–45</text><text x='560.0' y='308' text-anchor='middle' class='tick'>45–50</text><text x='16' y='168' transform='rotate(-90 16 168)' text-anchor='middle' class='axis'>requests per 5 s</text><text x='312' y='332' text-anchor='middle' class='axis'>seconds into the failover</text><polyline points='64.0,112.1 119.1,115.3 174.2,116.3 229.3,232.2 284.4,140.5 339.6,124.1 394.7,125.6 449.8,128.5 504.9,129.8 560.0,126.4' fill='none' stroke='var(--c1)' stroke-width='2'/><circle cx='64.0' cy='112.1' r='3' fill='var(--c1)'/><circle cx='119.1' cy='115.3' r='3' fill='var(--c1)'/><circle cx='174.2' cy='116.3' r='3' fill='var(--c1)'/><circle cx='229.3' cy='232.2' r='3' fill='var(--c1)'/><circle cx='284.4' cy='140.5' r='3' fill='var(--c1)'/><circle cx='339.6' cy='124.1' r='3' fill='var(--c1)'/><circle cx='394.7' cy='125.6' r='3' fill='var(--c1)'/><circle cx='449.8' cy='128.5' r='3' fill='var(--c1)'/><circle cx='504.9' cy='129.8' r='3' fill='var(--c1)'/><circle cx='560.0' cy='126.4' r='3' fill='var(--c1)'/><line x1='576' x2='596' y1='56' y2='56' stroke='var(--c1)' stroke-width='2'/><text x='602' y='60' class='legend'>answered</text><polyline points='64.0,288.0 119.1,288.0 174.2,288.0 229.3,280.4 284.4,287.8 339.6,288.0 394.7,288.0 449.8,288.0 504.9,288.0 560.0,288.0' fill='none' stroke='var(--c4)' stroke-width='2'/><circle cx='64.0' cy='288.0' r='3' fill='var(--c4)'/><circle cx='119.1' cy='288.0' r='3' fill='var(--c4)'/><circle cx='174.2' cy='288.0' r='3' fill='var(--c4)'/><circle cx='229.3' cy='280.4' r='3' fill='var(--c4)'/><circle cx='284.4' cy='287.8' r='3' fill='var(--c4)'/><circle cx='339.6' cy='288.0' r='3' fill='var(--c4)'/><circle cx='394.7' cy='288.0' r='3' fill='var(--c4)'/><circle cx='449.8' cy='288.0' r='3' fill='var(--c4)'/><circle cx='504.9' cy='288.0' r='3' fill='var(--c4)'/><circle cx='560.0' cy='288.0' r='3' fill='var(--c4)'/><line x1='576' x2='596' y1='76' y2='76' stroke='var(--c4)' stroke-width='2'/><text x='602' y='80' class='legend'>refused (503)</text></svg></div>

| Seconds | Requests answered | 200 | 503 | Share refused |
| --- | --- | --- | --- | --- |
| 0–5 | 36,636 | 36,636 | 0 | 0.0 % |
| 5–10 | 35,969 | 35,969 | 0 | 0.0 % |
| 10–15 | 35,769 | 35,769 | 0 | 0.0 % |
| 15–20 | 11,626 | 10,037 | 1,589 | 13.7 % |
| 20–25 | 30,732 | 30,697 | 35 | 0.1 % |
| 25–30 | 34,144 | 34,144 | 0 | 0.0 % |
| 30–35 | 33,838 | 33,838 | 0 | 0.0 % |
| 35–40 | 33,232 | 33,232 | 0 | 0.0 % |
| 40–45 | 32,954 | 32,954 | 0 | 0.0 % |
| 45–50 | 33,660 | 33,660 | 0 | 0.0 % |

## Memorystore failover, FAIL_CLOSED, no socket timeout: every 5 seconds

The requests answered in each 5 seconds of the failover, and how many of them were refused (503).

<div class="heimdall-chart"><svg viewBox='0 0 720 340' role='img' aria-label='Memorystore failover, FAIL_CLOSED, no socket timeout: every 5 seconds'><text x='64' y='24' class='title'>Memorystore failover, FAIL_CLOSED, no socket timeout: every 5 seconds</text><line x1='64' x2='560' y1='288.0' y2='288.0' class='grid'/><text x='56' y='292.0' text-anchor='end' class='tick'>0</text><line x1='64' x2='560' y1='228.0' y2='228.0' class='grid'/><text x='56' y='232.0' text-anchor='end' class='tick'>12,500</text><line x1='64' x2='560' y1='168.0' y2='168.0' class='grid'/><text x='56' y='172.0' text-anchor='end' class='tick'>25,000</text><line x1='64' x2='560' y1='108.0' y2='108.0' class='grid'/><text x='56' y='112.0' text-anchor='end' class='tick'>37,500</text><line x1='64' x2='560' y1='48.0' y2='48.0' class='grid'/><text x='56' y='52.0' text-anchor='end' class='tick'>50,000</text><text x='64.0' y='308' text-anchor='middle' class='tick'>0–5</text><text x='119.1' y='308' text-anchor='middle' class='tick'>5–10</text><text x='174.2' y='308' text-anchor='middle' class='tick'>10–15</text><text x='229.3' y='308' text-anchor='middle' class='tick'>15–20</text><text x='284.4' y='308' text-anchor='middle' class='tick'>20–25</text><text x='339.6' y='308' text-anchor='middle' class='tick'>25–30</text><text x='394.7' y='308' text-anchor='middle' class='tick'>30–35</text><text x='449.8' y='308' text-anchor='middle' class='tick'>35–40</text><text x='504.9' y='308' text-anchor='middle' class='tick'>40–45</text><text x='560.0' y='308' text-anchor='middle' class='tick'>45–50</text><text x='16' y='168' transform='rotate(-90 16 168)' text-anchor='middle' class='axis'>requests per 5 s</text><text x='312' y='332' text-anchor='middle' class='axis'>seconds into the failover</text><polyline points='64.0,119.6 119.1,119.7 174.2,121.0 229.3,177.9 284.4,118.7 339.6,112.1 394.7,121.2 449.8,117.3 504.9,112.6 560.0,114.1' fill='none' stroke='var(--c1)' stroke-width='2'/><circle cx='64.0' cy='119.6' r='3' fill='var(--c1)'/><circle cx='119.1' cy='119.7' r='3' fill='var(--c1)'/><circle cx='174.2' cy='121.0' r='3' fill='var(--c1)'/><circle cx='229.3' cy='177.9' r='3' fill='var(--c1)'/><circle cx='284.4' cy='118.7' r='3' fill='var(--c1)'/><circle cx='339.6' cy='112.1' r='3' fill='var(--c1)'/><circle cx='394.7' cy='121.2' r='3' fill='var(--c1)'/><circle cx='449.8' cy='117.3' r='3' fill='var(--c1)'/><circle cx='504.9' cy='112.6' r='3' fill='var(--c1)'/><circle cx='560.0' cy='114.1' r='3' fill='var(--c1)'/><line x1='576' x2='596' y1='56' y2='56' stroke='var(--c1)' stroke-width='2'/><text x='602' y='60' class='legend'>answered</text><polyline points='64.0,288.0 119.1,288.0 174.2,288.0 229.3,281.6 284.4,288.0 339.6,288.0 394.7,288.0 449.8,288.0 504.9,288.0 560.0,288.0' fill='none' stroke='var(--c4)' stroke-width='2'/><circle cx='64.0' cy='288.0' r='3' fill='var(--c4)'/><circle cx='119.1' cy='288.0' r='3' fill='var(--c4)'/><circle cx='174.2' cy='288.0' r='3' fill='var(--c4)'/><circle cx='229.3' cy='281.6' r='3' fill='var(--c4)'/><circle cx='284.4' cy='288.0' r='3' fill='var(--c4)'/><circle cx='339.6' cy='288.0' r='3' fill='var(--c4)'/><circle cx='394.7' cy='288.0' r='3' fill='var(--c4)'/><circle cx='449.8' cy='288.0' r='3' fill='var(--c4)'/><circle cx='504.9' cy='288.0' r='3' fill='var(--c4)'/><circle cx='560.0' cy='288.0' r='3' fill='var(--c4)'/><line x1='576' x2='596' y1='76' y2='76' stroke='var(--c4)' stroke-width='2'/><text x='602' y='80' class='legend'>refused (503)</text></svg></div>

| Seconds | Requests answered | 200 | 503 | Share refused |
| --- | --- | --- | --- | --- |
| 0–5 | 35,075 | 35,075 | 0 | 0.0 % |
| 5–10 | 35,055 | 35,055 | 0 | 0.0 % |
| 10–15 | 34,797 | 34,797 | 0 | 0.0 % |
| 15–20 | 22,942 | 21,619 | 1,323 | 5.8 % |
| 20–25 | 35,271 | 35,271 | 0 | 0.0 % |
| 25–30 | 36,640 | 36,640 | 0 | 0.0 % |
| 30–35 | 34,756 | 34,756 | 0 | 0.0 % |
| 35–40 | 35,568 | 35,568 | 0 | 0.0 % |
| 40–45 | 36,539 | 36,539 | 0 | 0.0 % |
| 45–50 | 36,238 | 36,238 | 0 | 0.0 % |

## Memorystore failover, FAIL_OPEN, 0.5 s socket timeout: every 5 seconds

The requests answered in each 5 seconds of the failover, and how many of them were refused (503). FAIL_OPEN allows every request when Redis cannot answer, so none is refused: the failover shows only as fewer requests answered.

<div class="heimdall-chart"><svg viewBox='0 0 720 340' role='img' aria-label='Memorystore failover, FAIL_OPEN, 0.5 s socket timeout: every 5 seconds'><text x='64' y='24' class='title'>Memorystore failover, FAIL_OPEN, 0.5 s socket timeout: every 5 seconds</text><line x1='64' x2='560' y1='288.0' y2='288.0' class='grid'/><text x='56' y='292.0' text-anchor='end' class='tick'>0</text><line x1='64' x2='560' y1='228.0' y2='228.0' class='grid'/><text x='56' y='232.0' text-anchor='end' class='tick'>12,500</text><line x1='64' x2='560' y1='168.0' y2='168.0' class='grid'/><text x='56' y='172.0' text-anchor='end' class='tick'>25,000</text><line x1='64' x2='560' y1='108.0' y2='108.0' class='grid'/><text x='56' y='112.0' text-anchor='end' class='tick'>37,500</text><line x1='64' x2='560' y1='48.0' y2='48.0' class='grid'/><text x='56' y='52.0' text-anchor='end' class='tick'>50,000</text><text x='64.0' y='308' text-anchor='middle' class='tick'>0–5</text><text x='113.6' y='308' text-anchor='middle' class='tick'>5–10</text><text x='163.2' y='308' text-anchor='middle' class='tick'>10–15</text><text x='212.8' y='308' text-anchor='middle' class='tick'>15–20</text><text x='262.4' y='308' text-anchor='middle' class='tick'>20–25</text><text x='312.0' y='308' text-anchor='middle' class='tick'>25–30</text><text x='361.6' y='308' text-anchor='middle' class='tick'>30–35</text><text x='411.2' y='308' text-anchor='middle' class='tick'>35–40</text><text x='460.8' y='308' text-anchor='middle' class='tick'>40–45</text><text x='510.4' y='308' text-anchor='middle' class='tick'>45–50</text><text x='560.0' y='308' text-anchor='middle' class='tick'>50–55</text><text x='16' y='168' transform='rotate(-90 16 168)' text-anchor='middle' class='axis'>requests per 5 s</text><text x='312' y='332' text-anchor='middle' class='axis'>seconds into the failover</text><polyline points='64.0,112.9 113.6,111.4 163.2,136.5 212.8,241.2 262.4,122.3 312.0,127.6 361.6,122.2 411.2,123.1 460.8,119.5 510.4,122.1 560.0,122.1' fill='none' stroke='var(--c1)' stroke-width='2'/><circle cx='64.0' cy='112.9' r='3' fill='var(--c1)'/><circle cx='113.6' cy='111.4' r='3' fill='var(--c1)'/><circle cx='163.2' cy='136.5' r='3' fill='var(--c1)'/><circle cx='212.8' cy='241.2' r='3' fill='var(--c1)'/><circle cx='262.4' cy='122.3' r='3' fill='var(--c1)'/><circle cx='312.0' cy='127.6' r='3' fill='var(--c1)'/><circle cx='361.6' cy='122.2' r='3' fill='var(--c1)'/><circle cx='411.2' cy='123.1' r='3' fill='var(--c1)'/><circle cx='460.8' cy='119.5' r='3' fill='var(--c1)'/><circle cx='510.4' cy='122.1' r='3' fill='var(--c1)'/><circle cx='560.0' cy='122.1' r='3' fill='var(--c1)'/><line x1='576' x2='596' y1='56' y2='56' stroke='var(--c1)' stroke-width='2'/><text x='602' y='60' class='legend'>answered</text></svg></div>

| Seconds | Requests answered | 200 | 503 | Share refused |
| --- | --- | --- | --- | --- |
| 0–5 | 36,478 | 36,478 | 0 | 0.0 % |
| 5–10 | 36,785 | 36,785 | 0 | 0.0 % |
| 10–15 | 31,566 | 31,566 | 0 | 0.0 % |
| 15–20 | 9,746 | 9,746 | 0 | 0.0 % |
| 20–25 | 34,512 | 34,512 | 0 | 0.0 % |
| 25–30 | 33,415 | 33,415 | 0 | 0.0 % |
| 30–35 | 34,552 | 34,552 | 0 | 0.0 % |
| 35–40 | 34,361 | 34,361 | 0 | 0.0 % |
| 40–45 | 35,108 | 35,108 | 0 | 0.0 % |
| 45–50 | 34,557 | 34,557 | 0 | 0.0 % |
| 50–55 | 34,566 | 34,566 | 0 | 0.0 % |

## Memorystore failover, FAIL_OPEN, no socket timeout: every 5 seconds

The requests answered in each 5 seconds of the failover, and how many of them were refused (503). FAIL_OPEN allows every request when Redis cannot answer, so none is refused: the failover shows only as fewer requests answered.

<div class="heimdall-chart"><svg viewBox='0 0 720 340' role='img' aria-label='Memorystore failover, FAIL_OPEN, no socket timeout: every 5 seconds'><text x='64' y='24' class='title'>Memorystore failover, FAIL_OPEN, no socket timeout: every 5 seconds</text><line x1='64' x2='560' y1='288.0' y2='288.0' class='grid'/><text x='56' y='292.0' text-anchor='end' class='tick'>0</text><line x1='64' x2='560' y1='228.0' y2='228.0' class='grid'/><text x='56' y='232.0' text-anchor='end' class='tick'>12,500</text><line x1='64' x2='560' y1='168.0' y2='168.0' class='grid'/><text x='56' y='172.0' text-anchor='end' class='tick'>25,000</text><line x1='64' x2='560' y1='108.0' y2='108.0' class='grid'/><text x='56' y='112.0' text-anchor='end' class='tick'>37,500</text><line x1='64' x2='560' y1='48.0' y2='48.0' class='grid'/><text x='56' y='52.0' text-anchor='end' class='tick'>50,000</text><text x='64.0' y='308' text-anchor='middle' class='tick'>0–5</text><text x='119.1' y='308' text-anchor='middle' class='tick'>5–10</text><text x='174.2' y='308' text-anchor='middle' class='tick'>10–15</text><text x='229.3' y='308' text-anchor='middle' class='tick'>15–20</text><text x='284.4' y='308' text-anchor='middle' class='tick'>20–25</text><text x='339.6' y='308' text-anchor='middle' class='tick'>25–30</text><text x='394.7' y='308' text-anchor='middle' class='tick'>30–35</text><text x='449.8' y='308' text-anchor='middle' class='tick'>35–40</text><text x='504.9' y='308' text-anchor='middle' class='tick'>40–45</text><text x='560.0' y='308' text-anchor='middle' class='tick'>45–50</text><text x='16' y='168' transform='rotate(-90 16 168)' text-anchor='middle' class='axis'>requests per 5 s</text><text x='312' y='332' text-anchor='middle' class='axis'>seconds into the failover</text><polyline points='64.0,120.2 119.1,119.8 174.2,121.1 229.3,120.1 284.4,272.8 339.6,114.1 394.7,111.7 449.8,120.2 504.9,114.6 560.0,114.2' fill='none' stroke='var(--c1)' stroke-width='2'/><circle cx='64.0' cy='120.2' r='3' fill='var(--c1)'/><circle cx='119.1' cy='119.8' r='3' fill='var(--c1)'/><circle cx='174.2' cy='121.1' r='3' fill='var(--c1)'/><circle cx='229.3' cy='120.1' r='3' fill='var(--c1)'/><circle cx='284.4' cy='272.8' r='3' fill='var(--c1)'/><circle cx='339.6' cy='114.1' r='3' fill='var(--c1)'/><circle cx='394.7' cy='111.7' r='3' fill='var(--c1)'/><circle cx='449.8' cy='120.2' r='3' fill='var(--c1)'/><circle cx='504.9' cy='114.6' r='3' fill='var(--c1)'/><circle cx='560.0' cy='114.2' r='3' fill='var(--c1)'/><line x1='576' x2='596' y1='56' y2='56' stroke='var(--c1)' stroke-width='2'/><text x='602' y='60' class='legend'>answered</text></svg></div>

| Seconds | Requests answered | 200 | 503 | Share refused |
| --- | --- | --- | --- | --- |
| 0–5 | 34,952 | 34,952 | 0 | 0.0 % |
| 5–10 | 35,036 | 35,036 | 0 | 0.0 % |
| 10–15 | 34,765 | 34,765 | 0 | 0.0 % |
| 15–20 | 34,984 | 34,984 | 0 | 0.0 % |
| 20–25 | 3,173 | 3,173 | 0 | 0.0 % |
| 25–30 | 36,221 | 36,221 | 0 | 0.0 % |
| 30–35 | 36,732 | 36,732 | 0 | 0.0 % |
| 35–40 | 34,960 | 34,960 | 0 | 0.0 % |
| 40–45 | 36,125 | 36,125 | 0 | 0.0 % |
| 45–50 | 36,208 | 36,208 | 0 | 0.0 % |

## Behaviour checks

Every run's checks, before and after the load: 551 PASS, 11 SKIP, 1 INFO. The checks after the load are judged again from the saved results with the current rules; a verdict that changed is listed below. A run with a failed check is marked FAIL in every table above, and its numbers should not be quoted.

No check failed, and none was judged differently from its recorded verdict.
SKIP is a check that does not apply, such as a Redis key check on in-memory storage. INFO is reported, not judged, such as in-memory storage's memory growth over the soak.

## Sessions

Every session found, and whether its results are used.

| Session | Used | Code | Round trip (ms) | Reason |
| --- | --- | --- | --- | --- |
| r261231-135120 | yes | github 02902ca248ac | app 0.27, Redis VM 0.26 |  |
| r261231-135158 | yes | github 02902ca248ac | app 0.27, Redis VM 0.27, Memorystore 0.32, Memorystore TLS 0.33 |  |

Round trip: the median time for the load generator to open a TCP connection to the app and to each Redis, measured at the start of the session: the network distance between the machines. Sessions with similar round trips can be compared directly.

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
