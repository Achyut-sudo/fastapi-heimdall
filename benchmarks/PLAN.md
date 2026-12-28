# Benchmark plan: fastapi-heimdall 0.1.0

Status: **approved**. Nothing here has been run yet.

## Goal

Publish numbers that anyone can trust and reproduce, answering six questions:

1. **Cost:** how much latency and throughput does the limiter cost per request, with
   `InMemoryStorage` and with `RedisStorage`, compared with the same endpoint without a
   limiter?
2. **Scaling:** how does that cost change with more policies, more rules, other identity
   kinds, more concurrency and more workers?
3. **Exactness:** under heavy concurrent load, does a limit of L allow exactly L?
4. **Stability:** over a long run, do latency, memory and the number of Redis keys stay
   flat?
5. **Outages:** when Redis fails under load, how fast are requests answered
   (`FAIL_OPEN` / `FAIL_CLOSED`), and does the service recover by itself?
6. **Behaviour:** does every feature still work exactly as documented, in the real setup
   and under load? (See [Behaviour checks](#behaviour-checks).)

## What is benchmarked

The **released package from PyPI**, `fastapi-heimdall==0.1.0`, installed in a clean
environment. Never the repository's source. Every script checks at start-up that
`fastapi_heimdall` is version 0.1.0 and is imported from the environment's
`site-packages`, and refuses to run otherwise.

This branch (`bench/v0.1.0`) holds only the benchmark code and results. It has no copy
of the library.

## Environment

Three separate virtual machines on Google Cloud, in **one zone**, on **one VPC**, talking
over **internal IP addresses**:

| VM | Role | Type |
|---|---|---|
| `app` | uvicorn serving the benchmark app | `c3-standard-4` (4 vCPU, 16 GB) |
| `redis` | Redis 7.4, installed natively (no Docker) | `c3-standard-4` |
| `load` | the load generator (`oha`) and the metrics collection | `c3-standard-4` |

- Ubuntu 24.04 LTS on all three; Python 3.14 installed with `uv`.
- Standard (not spot) VMs, so that none is stopped in the middle of a run.
- Redis: persistence off (`save ""`, `appendonly no`), no password, bound to the internal
  address only; `maxmemory` large enough that nothing is evicted.
- A second Redis setup, **Memorystore for Redis** (Google's managed Redis, Standard tier:
  a primary and a replica, Redis 7.x, in the same region and network), is measured next
  to our own Redis for the scenarios where the Redis service can change the result (see
  the matrix below): what users of a managed Redis can expect. It runs without TLS and
  without a password, so that its numbers compare directly with our own Redis, plus one
  extra run of scenario 1 with TLS on. Terraform creates and deletes it with the VMs.
- Every version is recorded with the results: the OS, kernel, Python, uvicorn, FastAPI,
  Starlette, Pydantic, redis-py, the Redis server, `oha`, and the VM types and zone.

## Method

- **Baseline in every scenario:** the same endpoint **without** a limiter, measured in
  the same run. Results are reported as the difference from that baseline, not only as
  absolute numbers.
- **The endpoint does nothing** (`return {}`). This deliberately shows the worst case:
  with no work in the endpoint, the limiter's cost is as visible as it can be. The
  results page also shows what that cost means next to realistic endpoint times (1, 10
  and 100 ms).
- **Warm-up:** 30 seconds of load before each measurement, not recorded.
- **Measurement:** 60 seconds per run, at a fixed concurrency; **3 runs per scenario**;
  the median run is reported, with the spread.
- **Metrics:** requests per second; latency at p50, p90, p99 and p99.9; error rate;
  status codes (200 vs 429); CPU of the `app` and `redis` VMs (for Memorystore, which has
  no VM, its CPU comes from Cloud Monitoring); memory of the app processes; Redis
  commands per second and its own command latency (`INFO commandstats`); the number of
  Redis keys.
- **Fresh state:** the app is restarted between scenarios, and Redis is flushed. Each
  scenario also uses its own key prefix, so leftover keys can never affect another
  scenario, even where a managed service does not allow flushing.
- **Concurrency is not the number of users.** Concurrency is the number of requests in
  flight at the same moment: at concurrency 10, the load generator behaves like 10
  clients that never pause, each sending its next request as soon as the previous
  answer arrives. Real users pause between clicks, so 10 such clients produce as much
  traffic as hundreds or thousands of real users. The levels mean:
  - **1:** one request at a time; nothing waits behind anything else, so this is the
    cleanest measure of the time the limiter adds;
  - **10:** light traffic;
  - **50:** a busy but healthy server;
  - **200:** more than one server keeps up with; requests queue, which shows the maximum
    throughput and whether the limiter makes things worse under pressure.
- **Identities are a separate setting from concurrency.** For the limiter, a "user" is an
  identity value (here, a client IP). Unless a scenario says otherwise, each request
  carries a different simulated client IP from a large pool (a header set by the load
  generator, trusted only from the `load` VM through uvicorn's proxy settings), so that
  no identity reaches its limit and the limit is not what is measured. Scenarios that
  need rejections (2, 8) reuse the same identity on purpose.

## Scenarios

Every scenario is compared with the same endpoint **without** a limiter, in the same run.

| # | Scenario | Variables | Question |
|---|---|---|---|
| 1 | **Base cost, allowed requests** | no limit / `InMemoryStorage` / own Redis / Memorystore; 1 policy, 1 rule; the limit never reached | What does one check cost? |
| 2 | **Base cost, rejected requests** | the same, with the limit always exceeded | What does a 429 cost? |
| 3 | **Policies and rules** | see [Configuration scenarios](#configuration-scenarios) | How does the cost grow with the number of policies and rules? |
| 4 | **Identities** | see [Configuration scenarios](#configuration-scenarios) | What do the identity's source, size and resolver cost? |
| 5 | **Failure counting** | `count=FAILURES` with `reset_on_success`, a mix of 401 and 200 responses | What does the after-phase cost? |
| 6 | **`RateLimitInfo`** | an endpoint with and without the info parameter | What does building the info cost? |
| 7 | **Concurrency and workers** | concurrency 1, 10, 50, 200; 1 and 4 uvicorn workers | How does it behave under contention? |
| 8 | **Exactness under load** | bursts of N simultaneous requests against a limit L (for example N = 1000, L = 100), repeated 20 times, with 1 and 4 workers | Is the limit exact? (`InMemoryStorage` counts per process, so only Redis is expected to be exact across workers.) |
| 9 | **Soak** | 30-60 minutes at a steady rate, many distinct callers, short windows | Do latency, process memory and Redis keys stay flat? (`InMemoryStorage` expires lazily, so its memory growth is measured and reported.) |
| 10 | **Redis outage under load** | own Redis: stopped and restarted during the load; Memorystore: a manual failover during the load; `FAIL_OPEN` vs `FAIL_CLOSED`; socket timeouts 0.5 s vs the defaults | How long are requests during an outage, and is recovery automatic? |
| 11 | **Actions** | see [Configuration scenarios](#configuration-scenarios) | Do lockouts and escalation cost more than a plain reject? |
| 12 | **Endpoint limit vs shared budget** | see [Configuration scenarios](#configuration-scenarios) | Does a shared budget cost more than a `rate_limit`? |
| 13 | **Exemptions** | see [Configuration scenarios](#configuration-scenarios) | What does an `exempt` function cost? |
| 14 | **Key format** | see [Configuration scenarios](#configuration-scenarios) | Does `long_keys=True` cost anything? |

### Groups

Each scenario belongs to exactly one group, by the question it answers. Groups are how a
run is usually selected (see [Choosing what to run](#choosing-what-to-run)).

| Group | Scenarios | Question |
|---|---|---|
| `cost` | 1, 2 | What does one check cost, allowed and rejected? |
| `configuration` | 3, 4, 11, 12, 13, 14 | How does the app's setup change the cost? |
| `features` | 5, 6 | What do the optional features cost? |
| `load` | 7 | How does it behave under contention? |
| `correctness` | 8 | Is the limit exact under load? |
| `stability` | 9, 10 | Does it stay healthy over time, and through outages? |

### Configuration scenarios

These measure how the **configuration** an app chooses changes the cost. Each variant is
compared with the no-limiter baseline and with the simplest setup (one policy on `IP`,
one rule, `Reject`), at concurrency 1 (the clean per-request cost) and 50 (a busy
server), with all requests allowed unless stated.

**3. Policies and rules**

| Variant | Setup |
|---|---|
| 3a | 1 policy × 1 rule (the reference) |
| 3b | 1 policy × 3 rules (minute, hour, day) |
| 3c | 3 policies × 1 rule |
| 3d | 5 policies × 1 rule (the maximum number of policies) |
| 3e | 5 policies × 3 rules (the largest configuration allowed) |

**4. Identities**

| Variant | Setup | What it isolates |
|---|---|---|
| 4a | **source:** `IP` | the client address (the reference) |
| 4b | **source:** a header | reading a request header |
| 4c | **source:** a cookie | parsing the `Cookie` header |
| 4d | **source:** `Authorization: Bearer …` | parsing the credentials |
| 4e | **source:** a path parameter | the route's path parameters |
| 4f | **source:** a query parameter | parsing the query string |
| 4g | **source:** a body model field (`from_model`) | reading the validated body |
| 4h | **source:** an endpoint argument from a dependency (`from_argument`) | a resolved dependency |
| 4i | **custom resolver**, trivial (returns a header) | the custom-resolver path itself |
| 4j | **custom resolver**, doing real work (for example, decoding a signed token) | a realistic resolver; the library's share is the difference from 4i |
| 4k | **combination size:** 1, 2, 3 and 5 parts (`IP`, `IP \| header`, `IP \| header \| cookie`, …, 5 is the maximum) | building and hashing a combined identity |
| 4l | **value size:** short (10 bytes), medium (200 bytes) and long (4 KB) values, such as a long token | hashing longer values |

**11. Actions**

| Variant | Setup |
|---|---|
| 11a | `Reject` (the reference) |
| 11b | `Lockout` |
| 11c | `RandomLockout` |
| 11d | `EscalatingLockout` (it also reads and writes the strikes) |

Each runs with all requests allowed (the action is never triggered: does it cost
anything just by being configured?) and with the limit exceeded (the action is applied:
the lockout and strikes keys are written).

**12. Endpoint limit vs shared budget:** the same policy as a `rate_limit` and as a
`Budget` shared by 1 and by 5 endpoints.

**13. Exemptions:** no `exempt` function; a sync function returning `False` (checked, not
exempt); a sync function returning `True` (exempt: the storage is skipped); an async
function returning `False`.

**14. Key format:** `long_keys=False` (the default) vs `long_keys=True`.

### Which storage runs which scenario

| # | Scenario | `InMemoryStorage` | Own Redis (VM) | Memorystore |
|---|---|---|---|---|
| 1 | Base cost, allowed | yes | yes | yes (+ one run with TLS) |
| 2 | Base cost, rejected | yes | yes | yes |
| 3 | Policies and rules | yes | yes | no: the work is inside the app, around one Redis call |
| 4 | Identities | yes | yes | no: identity resolution happens in the app |
| 5 | Failure counting | yes | yes | yes: the after-phase is a second Redis call |
| 6 | `RateLimitInfo` | yes | yes | no: the info is built in the app |
| 7 | Concurrency and workers | yes | yes | yes |
| 8 | Exactness under load | yes, 1 worker (exact) and 4 workers (expected to allow more: each process counts on its own; measured to show how much) | yes, 1 and 4 workers | yes, 1 and 4 workers |
| 9 | Soak | yes: its memory growth is the main thing to measure (lazy expiry) | yes | no: the same Redis software as our own |
| 10 | Outage | no: it has no backend, so it cannot fail | yes: Redis stopped and restarted | as a **failover**: the Standard tier's manual failover during the load (the outage a managed-Redis user would actually see; it also exercises the `ReadOnlyError` classification) |
| 11 | Actions | yes | yes | no: the same Redis software as our own |
| 12 | Endpoint limit vs shared budget | yes | yes | no: the difference is in the app |
| 13 | Exemptions | yes | yes | no: decided in the app, before any storage call |
| 14 | Key format | yes | yes | no: the keys are built in the app |

## Behaviour checks

A speed number only means something if the limiter behaved correctly while it was
measured. Every scenario therefore has **expected results**, checked automatically:

1. **Before the load:** a few precise requests with exact expected answers. For example:
   scenario 1, every request is answered 200 and none 429; scenario 2, exactly L are
   allowed, then 429, with `Retry-After` only where a lock may be reported; 3 and 4, every
   policy and every identity source counts separately; 5, 401 counted, 200 refunded, and a
   success resets the `reset_on_success` policy; 6, `remaining` counts down and `tightest`
   is the right rule; 11, the lockout durations and the escalation steps, and nothing
   counted during a lock; 12, endpoints on one budget share one count; 13, exempt requests
   are never limited or counted; 14, the keys in Redis have the expected form and TTLs;
   10, `FAIL_OPEN` answers 200 and `FAIL_CLOSED` 503 during the outage, and it recovers
   without a restart.
2. **After the load:** the results are checked too: no unexpected errors (5xx, timeouts),
   the status codes add up to what the limits allow (exactly L per burst with Redis in
   scenario 8), and, in the soak, keys expire with no build-up in Redis.

A failed check marks the scenario **FAILED**, with what was expected and what was seen,
and **its speed numbers are not published**. The report lists every check, PASS or FAIL.

## Layers of a run

A run executes these layers in order; each must pass before the next starts, so a
problem is found early, before hours of load:

| Layer | What | Stops the run if |
|---|---|---|
| **1. Environment** | the recorded versions; `fastapi-heimdall` is 0.1.0 from PyPI, imported from `site-packages`; every machine reaches the others | anything is wrong, missing or unreachable |
| **2. The library's test suite** | the tests of tag `v0.1.0` (fetched from GitHub at run time, never copied into this branch), against the installed package, with our own Redis and, if selected, Memorystore; the same import check as `release.sh` | a test fails, or the tests import anything but the installed package |
| **3. Behaviour checks** | each selected scenario's checks, without load | a check fails |
| **4. Load tests** | the measurements, and the checks after the load | a check fails (that scenario is marked FAILED) |
| **5. Stability and outages** | scenarios 9 and 10, with their checks | a check fails |

Managed services can block some commands. If Memorystore blocks a command a library test
needs (`SCRIPT FLUSH`, for example), layer 2 runs the full suite on our own Redis and, on
Memorystore, every test except those, which the report lists by name.

## Choosing what to run

The orchestrator takes options, so a run does not have to be the whole matrix:

| Option | Example | Default |
|---|---|---|
| `--scenarios` | `--scenarios 1,2,4a-4f,11` | all |
| `--groups` | `--groups configuration,correctness` | all |
| `--storages` | `--storages memory,redis,memorystore` | all |
| `--workers` | `--workers 1,4` | per scenario, as above |
| `--concurrency` | `--concurrency 1,50` | per scenario, as above |
| `--runs`, `--duration` | `--runs 3 --duration 60` | 3 runs of 60 s |
| `--verify-only` | runs layers 1-3 only (minutes instead of hours) | off |
| `--dry-run` | lists what would run, and the expected time, without running anything | off |

- A combination that cannot apply is **skipped with its reason** (for example, the
  outage scenario on `InMemoryStorage`: it has no backend, so it cannot fail), never
  silently.
- **Memorystore is created only when it is selected:** Terraform has a setting to switch
  it on or off.
- Every result is stored under its full selection, so results never mix:
  `results/0.1.0/<group>/<scenario><variant>/<storage>/w<workers>-c<concurrency>/run<n>.json`.

## Micro-benchmarks

Separately from the load tests, `pytest-benchmark` measures the library's own work
without a server: building the keys, `InMemoryStorage.check_and_record`,
`RedisStorage.check_and_record` (one Lua round trip, against our own Redis) and
`settle`. These isolate the
library from the web stack, so a regression in the library itself is easy to spot.

## Phase 2: comparison with other libraries

After phase 1, the same VMs and method compare `fastapi-heimdall` with **`slowapi`** and
**`fastapi-limiter`**. The comparison is only meaningful when it is fair:

- the same Redis, the same limits, the same endpoint;
- the **same algorithm** wherever the libraries offer it (fastapi-heimdall uses sliding
  windows; `slowapi` defaults to fixed windows, so it is configured with its moving
  window, and the difference is stated);
- the features that differ (several policies, lockouts, failure counting) are listed
  next to the numbers, so the comparison is not read as "same features, different
  speed".

## Deliverables

- `benchmarks/`: the Terraform setup and start-up scripts (`infra/`), the benchmark app
  (`app/`), the scenarios and the orchestrator (`scenarios/`), the micro-benchmarks
  (`micro/`), and a `README.md` explaining how to reproduce everything.
- `benchmarks/results/0.1.0/`: the raw results of every run, and the recorded versions.
- A **Performance** page for the documentation site: the setup, the method, the
  numbers, and the conclusions.

## Decisions

1. **The infrastructure is created and destroyed with Terraform** (`benchmarks/infra/`):
   one `terraform apply` creates the network, the firewall rules, the three VMs and the
   Memorystore instance, and
   one `terraform destroy` removes exactly those resources, even after a failed run, so
   no machine is left running and billing. Each VM installs its software with a start-up
   script. The Terraform state file is never committed.
2. **The Performance page goes live with the phase 1 results.** The comparison with other
   libraries (phase 2) is added to it later.
3. **The Google Cloud project, region and zone: parked**, to be decided before the first
   run.
4. **Memorystore is part of phase 1,** as a second, realistic Redis setup, for the
   scenarios marked in the matrix.
5. **Scenarios are grouped by the question they answer** (six groups); storage, workers
   and concurrency are separate options, and the orchestrator runs any selection.
6. **Every scenario has behaviour checks,** before and after the load; a failed check
   withholds that scenario's numbers. A run executes five layers in order, and the
   library's own tests come from the release tag, not from a copy.

## Open questions

None. The Google Cloud project, region and zone are parked (decision 3).
