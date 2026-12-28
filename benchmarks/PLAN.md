# Benchmark plan: fastapi-heimdall 0.1.0

Status: **approved**. Nothing here has been run yet.

## Goal

Publish numbers that anyone can trust and reproduce, answering five questions:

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
- **Identities:** unless a scenario says otherwise, requests come from many simulated
  client IPs (a header set by the load generator, trusted through uvicorn's proxy
  settings), so that one caller's counter does not dominate.

## Scenarios

Every scenario is compared with the same endpoint **without** a limiter, in the same run.

| # | Scenario | Variables | Question |
|---|---|---|---|
| 1 | **Base cost, allowed requests** | no limit / `InMemoryStorage` / own Redis / Memorystore; 1 policy, 1 rule; the limit never reached | What does one check cost? |
| 2 | **Base cost, rejected requests** | the same, with the limit always exceeded | What does a 429 cost? |
| 3 | **Configuration size** | 1, 3, 5 policies; 1, 2, 3 rules per policy | How does the cost grow with the configuration? |
| 4 | **Identity kinds** | `IP`, a header, a body model field, `IP \| header`, a custom resolver | What does resolving an identity cost? |
| 5 | **Failure counting** | `count=FAILURES` with `reset_on_success`, a mix of 401 and 200 responses | What does the after-phase cost? |
| 6 | **`RateLimitInfo`** | an endpoint with and without the info parameter | What does building the info cost? |
| 7 | **Concurrency and workers** | concurrency 1, 10, 50, 200; 1 and 4 uvicorn workers | How does it behave under contention? |
| 8 | **Exactness under load** | bursts of N simultaneous requests against a limit L (for example N = 1000, L = 100), repeated 20 times, with 1 and 4 workers | Is the limit exact? (`InMemoryStorage` counts per process, so only Redis is expected to be exact across workers.) |
| 9 | **Soak** | 30-60 minutes at a steady rate, many distinct callers, short windows | Do latency, process memory and Redis keys stay flat? (`InMemoryStorage` expires lazily, so its memory growth is measured and reported.) |
| 10 | **Redis outage under load** | own Redis: stopped and restarted during the load; Memorystore: a manual failover during the load; `FAIL_OPEN` vs `FAIL_CLOSED`; socket timeouts 0.5 s vs the defaults | How long are requests during an outage, and is recovery automatic? |

### Which storage runs which scenario

| # | Scenario | `InMemoryStorage` | Own Redis (VM) | Memorystore |
|---|---|---|---|---|
| 1 | Base cost, allowed | yes | yes | yes (+ one run with TLS) |
| 2 | Base cost, rejected | yes | yes | yes |
| 3 | Configuration size | yes | yes | no: the work is inside the app, around one Redis call |
| 4 | Identity kinds | yes | yes | no: identity resolution happens in the app |
| 5 | Failure counting | yes | yes | yes: the after-phase is a second Redis call |
| 6 | `RateLimitInfo` | yes | yes | no: the info is built in the app |
| 7 | Concurrency and workers | yes | yes | yes |
| 8 | Exactness under load | yes, 1 worker (exact) and 4 workers (expected to allow more: each process counts on its own; measured to show how much) | yes, 1 and 4 workers | yes, 1 and 4 workers |
| 9 | Soak | yes: its memory growth is the main thing to measure (lazy expiry) | yes | no: the same Redis software as our own |
| 10 | Outage | no: it has no backend, so it cannot fail | yes: Redis stopped and restarted | as a **failover**: the Standard tier's manual failover during the load (the outage a managed-Redis user would actually see; it also exercises the `ReadOnlyError` classification) |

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

## Open questions

None. The Google Cloud project, region and zone are parked (decision 3).
