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

Three separate virtual machines on Google Cloud, in **one zone** (`us-central1-a`), on **one VPC**, talking
over **internal IP addresses**:

| VM | Role | Type |
|---|---|---|
| `app` | uvicorn serving the benchmark app | `c3-standard-4` (4 vCPU, 16 GB) |
| `redis` | Redis 7.4, installed natively (no Docker) | `c3-standard-4` |
| `load` | the load generators (`wrk` and `wrk2`) and the metrics collection | `c3-standard-4` |

- Ubuntu 24.04 LTS on all three; Python 3.14 installed with `uv`.
- Standard (not spot) VMs, so that none is stopped in the middle of a run.
- Redis: persistence off (`save ""`, `appendonly no`), no password, bound to the internal
  address only; `maxmemory` large enough that nothing is evicted.
- A second Redis setup, **Memorystore for Redis** (Google's managed Redis, Standard tier:
  a primary and a replica, Redis 7.x, in the same region and network), is measured next
  to our own Redis for the scenarios where the Redis service can change the result (see
  the catalogue below): what users of a managed Redis can expect. It runs without TLS and
  without a password, so that its numbers compare directly with our own Redis, plus
  `cost/check/allowed` once more with TLS on (`memorystore-tls`). Terraform creates and deletes
  it with the VMs.
- Every version is recorded with the results: the OS, kernel, Python, uvicorn, FastAPI,
  Starlette, Pydantic, redis-py, the Redis server, `wrk`, `wrk2`, and the VM types and zone.

## Method

- **Baseline in every scenario:** the same endpoint **without** a limiter, measured in
  the same run. Results are reported as the difference from that baseline, not only as
  absolute numbers.
- **The endpoint does nothing** (`return {}`). This deliberately shows the worst case:
  with no work in the endpoint, the limiter's cost is as visible as it can be. The
  results page also shows what that cost means next to realistic endpoint times (1, 10
  and 100 ms).
- **Load generators: `wrk` and `wrk2`, driven by the same Lua scripts.** A Lua hook runs
  for every request, so each request can carry its own client IP, header, cookie or token
  (a tool that sends the same headers on every request could not simulate many callers).
  - **`wrk`** keeps a **fixed number of requests in flight** (the concurrency levels): it
    measures throughput and contention, for the `cost`, `configuration`, `features`,
    `load` and `correctness` groups.
  - **`wrk2`** sends requests at a **fixed rate**, and records each request's delay from
    when it should have been sent, so slow moments are not under-counted (*coordinated
    omission*: a fixed-concurrency tool sends fewer requests while the server stalls,
    which makes p99 and p99.9 look better than users would see). It measures the soak,
    and the tail latency near saturation.
  - The Lua scripts write each run's results as JSON, for the report.
- **Warm-up and measurement:** a warm-up that is not recorded, then **3 measured runs**
  per target, at a fixed concurrency (`wrk`) or a fixed rate (`wrk2`), as the scenario
  says; the median run is reported, with the spread. The lengths are set per group in
  the catalogue's `timing`:
  - **every group but `configuration`:** a 30-second warm-up, then 3 runs of 60 seconds;
  - **`configuration`:** a 10-second warm-up, then 3 runs of 30 seconds. Its scenarios
    compare variants with each other under steady load, which 30 seconds measures well,
    and it holds 156 of the 250 runs: the full lengths would make the whole benchmark
    take about 32 hours instead of about 20 h 40 min.
  - `--profile half` halves every warm-up and run (30-second runs; 15 seconds for
    `configuration`), for when there is less time; `--profile full`, the default, is the
    timing above. `--duration` sets the seconds per run exactly, for every group, and
    cannot be combined with `--profile`; `--runs` sets the number of runs. None of them
    changes the soak, which exists to show behaviour over a long time.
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
  carries a different simulated client IP from a large pool (an `X-Forwarded-For` header
  set by the load generator's Lua script, trusted only from the `load` VM through
  uvicorn's proxy settings), so that
  no identity reaches its limit and the limit is not what is measured. Scenarios that
  need rejections (callers `one` in the catalogue) reuse the same identity on purpose.

## Scenarios

Every scenario has a **name**, `group/scenario/variant` (lowercase, words joined by
hyphens), for example `configuration/identity-source/header`. The name is used to select
it, appears in every log line, and is its place in the results. Selecting a prefix
selects everything under it: `configuration/identity-source` is all its variants,
`configuration` the whole group.

Every scenario is compared with the same endpoint **without** a limiter, in the same app
process and the same run.

### Groups

| Group | Question |
|---|---|
| `cost` | What does one check cost, allowed and rejected? |
| `configuration` | How does the app's setup change the cost: policies, rules, identities, actions, budgets, exemptions, key format? |
| `features` | What do the optional features cost? |
| `load` | How does it behave under contention? |
| `correctness` | Is the limit exact under load? |
| `stability` | Does it stay healthy over time, and through outages? |

### The catalogue

The columns say exactly which options each scenario runs with. **Storages:** `memory`
(`InMemoryStorage`), `redis` (our own Redis VM), `memorystore`, `memorystore-tls`
(Memorystore with TLS on). **Callers:** `many` means a different simulated client IP for
each request, so no identity reaches its limit; `one` means the same identity on
purpose, so the limit is reached. Unless stated, every policy uses `IP`, one minute rule
with a limit that is never reached, and `Reject`.

#### `cost`

| Name | Setup | Storages | Workers | Concurrency | Callers | Checks |
|---|---|---|---|---|---|---|
| `cost/check/allowed` | the reference policy | memory, redis, memorystore, memorystore-tls | 1, 4 | 1, 50 | many | every request 200; no 429 |
| `cost/check/rejected` | a limit of 1 per minute, always exceeded | memory, redis, memorystore | 1 | 1, 50 | one | exactly 1 allowed, then 429; no `Retry-After` (`Reject`) |

#### `configuration`

All at workers 1, concurrency 1 and 50, storages memory and redis (the work they vary
happens in the app, so Memorystore cannot change it), callers many, unless stated.

| Name | Setup | Checks |
|---|---|---|
| `configuration/policies-rules/1x1` | 1 policy, 1 rule (the reference) | the limit holds |
| `configuration/policies-rules/1x3` | 1 policy, 3 rules (minute, hour, day) | every rule counts |
| `configuration/policies-rules/3x1` | 3 policies, 1 rule each | every policy counts separately |
| `configuration/policies-rules/5x1` | 5 policies (the maximum), 1 rule each | every policy counts separately |
| `configuration/policies-rules/5x3` | 5 policies, 3 rules each (the largest allowed) | every policy and rule counts |
| `configuration/identity-source/ip` | `IP` (the reference) | one count per client IP |
| `configuration/identity-source/header` | a header | one count per header value |
| `configuration/identity-source/cookie` | a cookie | one count per cookie value |
| `configuration/identity-source/authorization` | `Authorization: Bearer …` | one count per token |
| `configuration/identity-source/path` | a path parameter | one count per path value |
| `configuration/identity-source/query` | a query parameter | one count per query value |
| `configuration/identity-source/body-field` | a field of the request body model (`from_model`) | one count per field value |
| `configuration/identity-source/dependency` | an endpoint argument resolved by a dependency (`from_argument`) | one count per argument value |
| `configuration/identity-resolver/trivial` | a custom resolver returning a header | one count per value |
| `configuration/identity-resolver/realistic` | a custom resolver doing real work (decoding a signed token) | one count per token |
| `configuration/identity-combination/1-part` | `IP` | one count per value |
| `configuration/identity-combination/2-parts` | `IP \| header` | one count per combination |
| `configuration/identity-combination/3-parts` | `IP \| header \| cookie` | one count per combination |
| `configuration/identity-combination/5-parts` | five parts (the maximum) | one count per combination |
| `configuration/identity-value-size/10b` | a header value of 10 bytes | one count per value |
| `configuration/identity-value-size/200b` | a header value of 200 bytes | one count per value |
| `configuration/identity-value-size/4kb` | a header value of 4 KB (a long token) | one count per value |
| `configuration/action/reject` | `Reject` (the reference) | no `Retry-After` |
| `configuration/action/lockout` | `Lockout` | the lock lasts its duration; nothing counted during it |
| `configuration/action/random-lockout` | `RandomLockout` | the lock lasts between its bounds |
| `configuration/action/escalating-lockout` | `EscalatingLockout` | the steps grow, then stay at the maximum |
| `configuration/budget/endpoint-limit` | the reference policy as a `rate_limit` | the limit holds |
| `configuration/budget/1-endpoint` | the same policy as a `Budget` on 1 endpoint | the limit holds |
| `configuration/budget/5-endpoints` | the same `Budget` on 5 endpoints | the 5 endpoints share one count |
| `configuration/exempt/none` | no `exempt` function (the reference) | every request counted |
| `configuration/exempt/sync-false` | a sync function returning `False` | every request counted |
| `configuration/exempt/sync-true` | a sync function returning `True` | never limited, never counted |
| `configuration/exempt/async-false` | an async function returning `False` | every request counted |
| `configuration/key-format/short` | `long_keys=False` (the default) | the keys have the short form, with TTLs |
| `configuration/key-format/long` | `long_keys=True` | the keys have the long form, with TTLs |

Every `configuration/action/*` scenario is measured twice: **idle** (callers many: the
action is configured but never triggered) and **triggered** (callers one: the limit is
exceeded and the action is applied, writing the lockout and strike keys).

#### `features`, `load`, `correctness`, `stability`

| Name | Setup | Storages | Workers | Concurrency | Callers | Checks |
|---|---|---|---|---|---|---|
| `features/failure-counting/mixed` | `count=FAILURES`, `failure_statuses={401}`, `reset_on_success` on `IP \| header`; half 401, half 200 | memory, redis, memorystore | 1 | 1, 50 | many | 401 counted, 200 refunded, a success resets |
| `features/rate-limit-info/without` | the reference endpoint | memory, redis | 1 | 1, 50 | many | (the reference) |
| `features/rate-limit-info/with` | the same endpoint with a `RateLimitInfo \| None` parameter | memory, redis | 1 | 1, 50 | many | `remaining` counts down; `tightest` is the right rule |
| `load/concurrency/levels` | the reference policy; `wrk` | memory, redis, memorystore | 1, 4 | 1, 10, 50, 200 | many | no unexpected errors at any level |
| `load/rate/near-saturation` | the reference policy; `wrk2` at 50 %, 80 % and 95 % of the maximum throughput that `load/concurrency/levels` measured for the same storage and workers | memory, redis, memorystore | 1, 4 | rate: 50 %, 80 %, 95 % of the maximum | many | no unexpected errors; p99 and p99.9 recorded without coordinated omission |
| `correctness/exactness/bursts` | bursts of 1000 simultaneous requests against a limit of 100, repeated 20 times | memory, redis, memorystore | 1, 4 (memory: 1 only) | 1000 (the burst) | one | exactly 100 allowed per burst |
| `stability/soak/steady` | 45 minutes at a steady rate, many distinct callers, short windows; `wrk2`; `/limited` only (its checks are about the limiter) | memory, redis | 4 | rate: 50 % of the maximum | many | latency and process memory flat (memory's lazy expiry measured); Redis keys expire, no build-up |
| `stability/outage/fail-open` | `FAIL_OPEN`; redis: Redis stopped (refused connections), and in a separate run frozen (nothing answers), then brought back, during the load; memorystore: a manual failover during the load; socket timeouts 0.5 s and the defaults | redis, memorystore | 4 | 50 | many | 200 during the outage; recovery without a restart |
| `stability/outage/fail-closed` | the same with `FAIL_CLOSED`; both outage scenarios measure `/limited` only | redis, memorystore | 4 | 50 | many | 503 during the outage; recovery without a restart |

`memory` has no backend, so it cannot fail: the outage scenarios do not run with it.

### The catalogue file and the run spec

- **`benchmarks/scenarios.json`** is the catalogue above as data: every scenario by name,
  with its setup, storages, workers, concurrency, callers and checks. It is the single
  definition that the app, the checks and the orchestrator all read, so they can never
  disagree about what a scenario is.
- **For each run,** the orchestrator writes a **run spec**: the scenario's entry, resolved
  for this run (one storage, one worker count, one concurrency, the Redis address, the key
  prefix), as a JSON file. The app is started with `BENCH_SPEC=<path to that file>` and
  builds exactly that setup. The spec is saved with the run's results, so every result
  carries the exact definition that produced it.

## Behaviour checks

A speed number only means something if the limiter behaved correctly while it was
measured. The **Checks** column of the catalogue is checked automatically, twice:

1. **Before the load:** a few precise requests with exact expected answers, sent through
   the real app under uvicorn to a **check copy** of the scenario: the same policies,
   identities and actions, with every limit set to 3 and every lock to a few seconds, so
   a limit is reached in a few requests and a lock is over in seconds. The library runs
   the same code whatever the numbers are, so the behaviour checked is the behaviour
   measured. Memory and Redis are checked the same way, through the HTTP answers only.
2. **After the load:** the results of the real run: no unexpected errors (5xx, timeouts),
   the status codes add up to what the limits allow and, on Redis, the storage itself:
   keys have TTLs, the short or long key form, the budget's single shared count and, in
   the soak, keys expire with no build-up.

A failed check marks the scenario **FAILED**, with what was expected and what was seen,
and **its speed numbers are not published**. The report lists every check, PASS or FAIL.

## Layers of a run

A run executes these layers in order; each must pass before the next starts, so a
problem is found early, before hours of load:

| Layer | What | Stops the run if |
|---|---|---|
| **1. Environment** | the recorded versions; `fastapi-heimdall` is 0.1.0 from PyPI, imported from `site-packages`; every machine reaches the others | anything is wrong, missing or unreachable |
| **2. The library's test suite** | the tests of tag `v0.1.0` (fetched from GitHub at run time, never copied into this branch), against the installed package, with our own Redis and, if selected, Memorystore; the same import check as `release.sh` | a test fails, or the tests import anything but the installed package |
| **3. Behaviour checks** | the selected scenarios' checks, without load | a check fails |
| **4. Load tests** | the measurements, and the checks after the load | a check fails (that scenario is marked FAILED) |
| **5. Stability and outages** | the `stability` group, with its checks | a check fails |

Managed services can block some commands. If Memorystore blocks a command a library test
needs (`SCRIPT FLUSH`, for example), layer 2 runs the full suite on our own Redis and, on
Memorystore, every test except those, which the report lists by name.

## Running it: `benchmarks/bench.sh`

One command runs everything; each step can also be run on its own. The laptop never
connects to the VMs (decision 22): `up` creates them, the load VM starts the run by itself
when it boots, and `status` and `fetch` read the bucket.

| Command | Does |
|---|---|
| `bench.sh all [options]` | `up`, waits until the run is finished or failed, `fetch`, then `down`, which **always runs**, even on an error or Ctrl+C (`--keep` skips it) |
| `bench.sh plan [options]` | shows what `up` would create, without creating anything |
| `bench.sh up [--source local\|github] [options]` | checks the tools, logins and project; asks before creating anything (`--yes` skips the question); creates the bucket, uploads the code (`--source local`), then the network, the VMs and, if the selection uses it, Memorystore; each run gets its own id and OpenTofu workspace |
| `bench.sh status` | the VMs' boot progress (from their console output), the run's `status.json` and the end of its `progress.log`, and a warning while Memorystore exists |
| `bench.sh fetch` | copies the results to `results/cloud/<run id>/` |
| `bench.sh down` | fetches first; then deletes everything the run created. If the fetch fails, it deletes only the VMs and Memorystore and **keeps the bucket**, so no result is lost |
| `bench.sh report` | builds the Performance page tables from the results (step 5; needs no cloud) |

`--run ID` picks a run other than the current one. Only the report copies clean
sessions (committed code, matching versions) from `results/cloud/` into
`results/0.1.0/`.

**Safety net:** the VMs are created with a **maximum lifetime** (`max_run_duration`, with
deletion as its action), so Google deletes them by itself even if `down` never runs, for
example when the laptop disconnects before the end. Memorystore has no such setting, so
`status`, and the end of every run, warn clearly while it still exists.

## Sessions

A full run does not need to happen in one go. Each group can run in its own session,
with the machines created at its start and deleted at its end, and the results of all
sessions are merged by the report. The planned sessions (times from `--dry-run`):

| Session | Groups | Runs | Time |
|---|---|---|---|
| 1 | `cost`, `features`, `correctness` | 41 | about 4 h 15 min |
| 2 | `configuration` | 156 | about 8 h 55 min |
| 3 | `load` | 42 | about 5 h 05 min |
| 4 | `stability` | 14 | about 2 h 20 min |

With `--profile half`, the sessions take about 2 h 10 min, 4 h 35 min, 2 h 40 min and
2 h (the soak keeps its full length): about 11 h 25 min in total, instead of about
20 h 40 min.

**Sessions can run in parallel.** Each run has its own id, network, VMs, bucket and
OpenTofu state (`infra/runs/<run id>/`), so two `bench.sh` processes never touch each
other's resources; with several runs, `status`, `fetch` and `down` need `--run`, and
`bench.sh list` shows them. The project's quota limits how many run at once: a session
uses 12 C3 CPUs, and the project allows 24 in `us-central1` (32 in all regions), so
**two at a time**. Pairing the long session with the short ones, the whole phase 1 takes
about 10 hours:

| Round | In parallel | Time |
|---|---|---|
| 1 | session 2, and session 1 followed by session 4 | about 9 h |
| 2 | session 3 | about 5 h |

or, with session 3 started as soon as session 1 and 4's slot is free, about 9.5 hours
in all. Sessions that run at the same time are on different machines, which is fine:
no comparison spans two sessions.

Merged sessions stay comparable because:

- **every session uses the same setup:** the same machine types and zone, the same
  Ubuntu image, the same Redis version and the same `uv.lock`; each session records its
  versions, and the report refuses to merge sessions whose versions differ;
- **a comparison never spans two sessions:** `/limited` against `/baseline`, and the
  variants of one scenario, always run in the same session, because a session runs
  whole groups; only the summary combines groups;
- **every session is checked on its own:** it runs layers 1-3 before its load tests;
- **a session resumes:** started again, it skips the combinations that already have
  complete results, so a failure loses one combination, not the session.

## Choosing what to run

| Option | Example | Default |
|---|---|---|
| `--scenarios` | `--scenarios cost/check/allowed,configuration/identity-source` | all |
| `--groups` | `--groups configuration,correctness` | all |
| `--storages` | `--storages memory,redis` | the scenario's storages |
| `--workers` | `--workers 1` | the scenario's workers |
| `--concurrency` | `--concurrency 1,50` | the scenario's concurrency |
| `--profile` | `--profile half`: every warm-up and run halved | `full`: the catalogue's timing |
| `--duration` | `--duration 45`: exactly 45 s per run, every group (not with `--profile`) | the profile's timing |
| `--runs` | `--runs 1` | 3 |
| `--verify-only` | layers 1-3 only (minutes instead of hours) | off |
| `--dry-run` | lists every run that would happen, by name and options, and the expected time, without running anything | off |
| `--keep` | (`all` only) do not delete the machines at the end | off |

- The options **narrow** a scenario's own choices, never widen them: `--storages
  memorystore` with a scenario whose storages are memory and redis skips it, and says
  why. A combination that cannot apply is always **skipped with its reason**, never
  silently.
- **Memorystore is created only when a selected scenario uses it.**
- Every result is stored under its full name and options, so results never mix:
  `results/0.1.0/<name>/<storage>/w<workers>-c<concurrency>/run<n>.json`, for example
  `results/0.1.0/configuration/identity-source/header/redis/w1-c50/run2.json`.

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

- `benchmarks/`: `bench.sh`, the scenario catalogue (`scenarios.json`), the Terraform
  setup and start-up scripts (`infra/`), the benchmark app (`app/`), the orchestrator and
  the checks (`orchestrator/`), the Lua scripts for `wrk` and `wrk2` (`loadgen/`), the
  report builder (`report/`), the micro-benchmarks
  (`micro/`), and a `README.md` explaining how to reproduce everything.
- `benchmarks/results/0.1.0/`: the raw results of every run, and the recorded versions.
- A **Performance** page for the documentation site: the setup, the method, the
  numbers, and the conclusions.

## Decisions

1. **The infrastructure is created and destroyed with Terraform** (`benchmarks/infra/`):
   one `terraform apply` creates the network, the firewall rules, the three VMs and,
   when a selected scenario uses it, the Memorystore instance, and
   one `terraform destroy` removes exactly those resources, even after a failed run, so
   no machine is left running and billing. Each VM installs its software with a start-up
   script. The Terraform state file is never committed. The files are plain Terraform,
   which OpenTofu (the open-source fork, `tofu`) runs unchanged; `bench.sh` uses `tofu`
   when it is installed and `terraform` otherwise. OpenTofu is the one installed here,
   since Homebrew no longer ships Terraform itself.
2. **The Performance page goes live with the phase 1 results.** The comparison with other
   libraries (phase 2) is added to it later.
3. **The region is `us-central1` and the zone `us-central1-a`;** the project is set
   before the first run (`bench.sh` reads it, nothing in the repository names it). The
   region does not change the results, since all traffic stays inside one zone; it is
   usually Google Cloud's cheapest, with c3 machines and Memorystore always available.
   Considered: `asia-south1` (Mumbai: quicker SSH from India, typically 10-20 % dearer).
4. **Memorystore is part of phase 1,** as a second, realistic Redis setup, for the
   scenarios whose storages include it in the catalogue.
5. **Scenarios are grouped by the question they answer** (six groups); storage, workers
   and concurrency are separate options, and the orchestrator runs any selection.
6. **Every scenario has behaviour checks,** before and after the load; a failed check
   withholds that scenario's numbers. A run executes five layers in order, and the
   library's own tests come from the release tag, not from a copy.
7. **Scenarios have names,** `group/scenario/variant`, and are defined once, as data, in
   `scenarios.json`. Each run gets a resolved JSON run spec, passed to the app as a file
   (`BENCH_SPEC`) and saved with its results.
8. **One command, `bench.sh all`, runs everything,** and every step can run on its own;
   `down` always runs at the end (fetching the results first, and keeping the bucket if
   that fails), and the VMs also have a maximum lifetime (the estimate x 1.5 plus 2
   hours, at most 48), so they are deleted even if the laptop disconnects. Since
   decision 22 there is no separate `run` or `wait` step: the load VM starts the run
   when it boots.
9. **The load generators are `wrk` (fixed concurrency: throughput and contention) and
   `wrk2` (fixed rate: the soak and tail latency, without coordinated omission), driven by
   the same Lua scripts,** which vary the client IP, headers, cookies and tokens per
   request. `oha` was dropped: it sends the same headers on every request, so it cannot
   simulate many callers. Considered: `oha`, `wrk`, `wrk2`, `k6`, `vegeta`, `locust`,
   `hey`.
10. **Run lengths are set per group** (`configuration`: a 10-second warm-up and 3 runs of
    30 seconds; every other group: 30 seconds and 3 runs of 60 seconds), which brings the
    full run from about 32 hours to about 20 h 40 min; **a full run is split into sessions by
    group,** merged by the report, with the same versions required in every session.

11. **Checks before the load use a check copy of each scenario** (limits of 3, locks of
    a few seconds) and only the HTTP answers; **checks after the load use the real run:**
    its status-code counts and, on Redis, its keys. Considered: probing the benchmark
    configuration itself and reading counters from Redis (memory could not be checked,
    and lock checks would wait minutes), and the check copy alone (the storage checks
    would not see the measured run).
12. **Lock checks read the lock from `Retry-After`,** the interface callers see: while a
    caller is locked, `Retry-After` counts down, and when the lock ends the next request
    starts a new lock (the shortest window is a minute, so the limit is still exceeded)
    and `Retry-After` jumps back up; the checks time that jump, with a 0.3-second
    tolerance. `nothing-counted-during-a-lock` waits just over the minute and expects the
    caller to be allowed again. Considered: reading the lock and the counters from Redis
    (exact, but Redis only, and tied to the library's internal key layout).
13. **`wrk2` stays, and runs only in the cloud.** It is the only fixed-rate tool that
    reuses the Lua script (so `wrk` and `wrk2` send the same requests) and the lightest,
    so the load machine does not distort the numbers; it does not build on Apple
    Silicon, so local runs skip the rate runs and the soak, with that reason, and the
    first thing run in the cloud is a short smoke test of them (`--profile half`).
    Considered: k6 (on the laptop, but much more CPU per request, and the request
    variation written a second time in JavaScript), vegeta (needs a request generator
    at tens of thousands per second), oha (the same headers on every request), locust
    (too slow), and dropping `load/rate` (loses latency at a normal load).
14. **The maximum throughput for the rate runs and the soak is measured just before
    them:** 20 seconds of `wrk` at concurrency 200 on `/limited`, after a short warm-up,
    for the same storage and worker count, saved with the runs; `/limited` and
    `/baseline` then get the same absolute rate. About 4 minutes in a full run.
    Considered: reusing the best result of `load/concurrency/levels` (no extra time, but
    the rate runs and the soak could only run after it, in the same session).
15. **Bursts are sent by the orchestrator in Python:** it opens all the burst's
    connections first, then releases every request at once, and counts the answers;
    **each burst uses a new caller,** so no burst waits for the previous one's minute to
    pass (20 bursts take under a minute instead of 20). Considered: `wrk` (it runs for a
    length of time, not a number of requests) and waiting a minute between bursts
    (about 2 hours in a full run).
16. **Memory bursts run with 1 worker only.** In-memory storage counts in each worker
    separately, so with 4 workers a burst can let through anywhere from 1 to 4 times
    the limit, and "exactly 100" would fail by design; redis and memorystore keep 1
    and 4 workers. A scenario's `exclude` entries skip such combinations, with the
    reason. Considered: keeping memory at 4 workers with a looser check (at most the
    limit per worker), which could hide a real race.
17. **Our own Redis is broken in two ways, in separate runs: stopped** (every connection
    refused at once, like a crash) **and frozen** (connections stay open, nothing
    answers, like a hung server or a network cut); Memorystore uses its failover. The
    freeze is what the socket-timeout variants are for: with a 0.5-second timeout each
    request gets its FAIL_OPEN or FAIL_CLOSED answer after 0.5 seconds, and with no
    timeout requests wait until Redis returns. Considered: only stopping (the timeout
    variants would show the same thing) and only freezing (misses the plain crash).
18. **The soak runs on `/limited` only.** It tests the limiter over time (latency and
    memory stay flat, keys expire), and `/baseline` has no limiter, so a 45-minute soak
    of it would add nothing; this saves about 1.5 hours of the `stability` session.
    A scenario's `targets` lists the targets it measures (default: both).
19. **The outages measure `/limited` only,** like the soak: `/baseline` does not use
    Redis, so breaking Redis while it is measured shows nothing, and it emptied Redis
    before the recovery check counted the keys (the check now counts them right after
    `/limited`'s last segment). This halves the outage runs' time.
20. **The app's Redis client uses a `BlockingConnectionPool` with `max_connections=1000`
    and a 5-second wait `timeout`,** recorded in each run's spec. redis-py's default
    async pool allows 100 connections per process and fails the 101st simultaneous
    command at once, which the library rightly treats as an outage (Decision 76), so
    the bursts and concurrency 200 would measure the pool, not the limiter. 1000 is the
    most one worker holds at once (a burst on 1 worker), so requests practically never
    wait; blocking is only a safety net. The missing warning about the default pool in
    the library's `redis.md` is parked for 0.1.1. Considered: the default pool (as the
    docs show) and a plain larger pool (fails instead of waiting if ever exceeded).
21. **The orchestrator controls the app and redis VMs through a small control service
    on each,** not SSH: HTTP endpoints to start and stop the app (with its spec and
    worker count), read its CPU and memory, and stop, freeze, restore and flush Redis.
    It listens only on the private network, the firewall allows it only from the load
    VM, and it exists only as long as the VMs. No SSH keys or SSH access are created
    for the benchmark, so nothing reaches into the Google Cloud account beyond the
    machines' own lifetime. Considered: SSH with a key Terraform creates (the private
    key ends up in Terraform's state, its backup and the VM metadata), SSH with a key
    created on the load VM (one key, but still an SSH pathway to manage), and
    `gcloud compute ssh` from the load VM (a service account allowed to log in to
    other VMs).
22. **The laptop never connects to the VMs.** `bench.sh up` creates the machines with
    the run options in the load VM's metadata; the load VM starts the orchestrator by
    itself when it boots, and writes its progress and results to a Cloud Storage
    bucket, which `bench.sh status` and `fetch` read with the user's own gcloud login.
    The load VM's service account may write only to that bucket; `down` deletes the
    VMs, and the bucket once its results are fetched. Considered: SSH through IAP
    (gcloud creates an SSH key on the laptop) and an IAP tunnel to the load VM's
    control service (an extra firewall rule, and status only while the tunnel is open).
23. **The VMs set themselves up at boot, and `bench.sh up --source` decides where their
    code comes from.** Each VM's startup script installs what it needs (Redis; uv,
    Python 3.14 and the locked packages; `wrk` and `wrk2` built on the load VM), starts
    its control service, and the load VM then starts the orchestrator: there is no
    separate set-up step. `--source local` (the default) uploads the code as it is on
    the laptop to the bucket; `--source github` clones the current commit, which must
    be pushed (`bench.sh` checks). Every session records its source, its commit and
    whether the code had uncommitted changes, and the report refuses to publish a
    session that ran uncommitted code. The VMs reach the internet (PyPI, Ubuntu
    packages, GitHub) through Cloud NAT, outgoing only. Considered: a pre-built machine
    image (faster boot, but one more thing to build and keep current) and a single
    source (local only: nothing ties results to a pushed commit; GitHub only: every try
    needs a push).
24. **The burst check judges the limiter's decisions, and reports delivery apart.** In the
    cloud, about 1 burst in 70 had a few answers stall on the way back: their status
    line arrived, the rest did not within 30 s (packets lost and retransmitted between
    the VMs; the app machine showed exactly as many orphaned sockets, and no library
    warning or server error). The sender keeps the status line of such an answer, so
    "exactly 100 allowed" is checked on every answer's status; stalled deliveries are
    counted and reported, but do not fail the check. An answer with no status line at
    all still fails it, since its decision is unknown. Each burst also records both
    machines' TCP counters and the app's new log lines.
25. **A Memorystore failover is measured for its whole length,** in 5-second slices of
    load until Google reports it done (a timeline, and their total), because the switch
    is a short blip at an unpredictable moment of a minute or more, not a fixed outage.
    The checks judge what the library controls: with `FAIL_CLOSED` every answer is 200
    or 503, with `FAIL_OPEN` every answer is 200, never another error, a socket error
    or a hang; how many requests were refused, and for how long, is measured and
    reported, since that is Google's behaviour.
26. **Sessions can run two at a time.** Each run keeps its own OpenTofu folder and state
    (`infra/runs/<run id>/`, with no shared "current run"), run ids include the seconds,
    and with several runs `status`, `fetch` and `down` require `--run`, so parallel
    `bench.sh` processes cannot act on each other's run. The project's quota (24 C3
    CPUs in the region, 12 per session) allows two at once, which brings phase 1 to
    about 10 hours. Considered: OpenTofu workspaces (one selected workspace shared by
    every process) and running the sessions one after another (about 22 hours).
27. **The report writes Markdown, HTML or both (`--format`).** `performance.md` holds
    the tables, for the repository (GitHub strips SVG from Markdown);
    `performance-site.md` holds the same tables with the charts as inline SVG, each
    above its table, for the docs site (its stylesheet colours them in the site's light
    and dark themes); the HTML page holds the tables and charts on its own (cost per
    request, throughput against concurrency, latency at a fixed rate, the soak, every
    5 seconds of each failover). Every table carries the notes a reader needs (terms,
    scenario names, placement, outages, checks, reruns). `--from-summary` rebuilds the
    pages from a saved `summary.json`, which keeps everything the pages show (including
    excluded sessions' source and every session's versions). Considered: Markdown only
    (no charts), HTML only, the HTML page embedded in the docs site (a page in a page,
    outside the site's theme) and the charts as images (not themed, 12 more files).
28. **Only the report and `summary.json` (every number it shows) are committed** to
    `results/0.1.0/`; the raw per-run files stay in `results/cloud/` (git-ignored) and
    are kept as an archive outside git. Considered: committing every raw file (fully
    reproducible from the repository, but tens of MB in its history).
29. **Three check fixes found by the full run** (253 runs, 10 failed checks, none caused
    by the library), with the affected runs rerun under the fixed rules rather than any
    result rewritten: (a) the Redis key checks read a sample of the keys taken right
    after the last `/limited` run, since the keys of a minute rule expire while
    `/baseline` runs; (b) during a failover with no socket timeout, requests may wait for
    the switch, which is measured and reported instead of failing the check, as for a
    frozen Redis; (c) `wrk` and `wrk2` wait 10 seconds for an answer instead of their
    default 2, so a request slowed by an overloaded app (concurrency 200 on 1 worker,
    with or without the limiter) is measured as latency, not counted as an error.
30. **The 3 VMs of a session are placed together, and the distance is measured.** A
    compact placement policy (`collocation = "COLLOCATED"`) puts them close together,
    since one session of the first full run had its machines further apart (the
    endpoint without the limiter answered in 0.86 ms at concurrency 1, against 0.16 ms
    in the others), so its tables could not be compared directly with the rest. At the
    start of each session, the load VM measures the median time to open a TCP
    connection to the app and to each Redis (50 each), which the report's Sessions
    table shows. If Google has no room for the VMs together, `up` fails before any run
    and is retried. Memorystore is not a VM, so its distance can still vary; the
    measurement shows by how much. Considered: placement only (no proof it worked) and
    measuring only (the mismatch could recur).
31. **The rerun of phase 1 is two sessions, in parallel:** `configuration` alone (about
    8 h 55 min, no Memorystore), and `cost`, `features`, `correctness`, `load` and
    `stability` together (about 11 h 40 min), at full length so the figures stay
    comparable with the first run. The whole rerun takes about 11 h 40 min, and only
    one session pays for Memorystore. Considered: `configuration` with `stability`
    against the rest (25 minutes sooner, but Memorystore in both sessions) and
    `--profile half` (about 6 hours, but less data behind each figure).

## Open questions

None. The Google Cloud project is set before the first run (decision 3).
