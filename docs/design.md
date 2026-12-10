# FASTAPI-HEIMDALL - REDIS RATE LIMITER: DESIGN DECISIONS (VERSION 2)

```text
Package: fastapi-heimdall (install) / fastapi_heimdall (import). FastAPI / Starlette + Redis 7.4+.
Version 1 (docs/design_v1.txt) is the frozen base. This version is
kept consistent with every decision taken after it; earlier decisions below are
updated in place where a later decision changed them.
```

## LIBRARY BOUNDARY

```text
The rate limiter is a STANDALONE, GENERIC package, usable by any app and
publishable on its own. An app uses it like any third-party library.
  Library:  generic mechanisms only - policies, rules, identities, budgets, the
            decorator, the Lua scripts, configuration.
            Targets FastAPI / Starlette + Redis 7.4+.
  App:      everything domain-specific - its own identities (e.g. the username
            being logged into, a device cookie), policies, limits, which endpoints
            are limited.
  Examples in this document are generic app code (marked "app code"), never part of
  the library and never tied to one specific app.
  Rule: no app concepts inside the library (accounts, login, cookies, a specific
        proxy vendor, the app's auth). Every decision is checked against this.
```

## CHANGES IN VERSION 2

```text
  Decision 11 (new) - several policies in ONE decorator: @rate_limit(policy, ...)
                      every policy on an endpoint has a different identity;
                      FAIL_CLOSED wins; lockouts stay per policy;
                      Retry-After = longest reported lockout; new full script flow.
  Decision 12 (new) - strikes TTL = lock duration + reset_after
                      (forgiveness starts when the lock ends);
                      validation reset_after > max removed.
  Updated for 11    - Core concepts, Decisions 2, 3, 5A, 5D, 6A, 6C, 7, 8, 10.
  Updated for 12    - Decisions 8, 10, 10B, EscalatingLockout validation.
  Decision 13 (new) - after-phase: count = ALL | FAILURES (per decorator),
                      failure_statuses (per decorator), refund of the request uuid
                      in one atomic step; reset_on_success per policy;
                      after-phase errors are best effort.
  Updated for 13    - Core concepts, Decisions 5C, 7, 8, 11.
  Decision 13E (new) - Identity gets a "shared" flag; reset_on_success is refused at
                      startup only if EVERY part of the policy's identity is shared.
  Updated for 13E   - Core concepts (Identity), Decisions 9, 9D, 13C.
  Library boundary  - new section above.
  Decision 14 (new) - Identity gets a "claimed" flag; Lockout / RandomLockout /
                      EscalatingLockout refused at startup if EVERY part of the
                      policy's identity is claimed; Reject stays allowed.
  Updated for 14    - Core concepts (Identity), Decisions 9, 9D, 10, 13E example.
  Decision 15 (new) - generic identity helpers (header, cookie, query, path, body field,
                      Authorization Bearer / Basic) with safe default flags.
  Updated for 15    - Core concepts (Identity), Decision 9.
  Generic examples  - all examples are generic app code (no app-specific names), so the
                      document can move with the library into its own project.
  Reject confirmed  - Reject stays allowed on claimed identities (Decision 14).
  Decision 17 (new) - the only built-in identity is IP; USER / API_KEY are no longer
                      built-ins: the app builds them from what it has VERIFIED, via the
                      helper Identity.from_argument(...) reading an endpoint argument.
  Updated for 17    - Core concepts (Identity), Decisions 9, 9B, 13E, 14, 15.
  Decision 18 (new) - IP = request.client.host; proxy resolution is the SERVER's job
                      (e.g. uvicorn proxy headers); no proxy logic or resolver hook in
                      the library; app-specific IP logic -> custom identity.
  Updated for 18    - Library boundary, Decisions 9, 9A, 14, 17.
  Decision 18A (new) - IP may read an endpoint argument instead: IP.from_argument(name);
                      missing parameter -> startup error; None value -> 401; never a
                      silent fallback to request.client.host.
  Updated for 18A   - Decisions 9, 11, 18.
  Decision 19 (new) - endpoint part of every key = 12-hex SHA-256 code of the route's
                      URL template; found by a tag on the decorated function and a
                      discovery step (limiter.bind(app)) at startup; no HTTP method in
                      the key; startup checks (duplicates, code collisions, decorated
                      but not routed); error if the limiter is used before bind.
  Updated for 19    - Decisions 5D, 6, 8A, 9C, 9D, 11 (key layout).
  Decision 19 closed - scope= dropped; bind(app, strict=False) added.
  Name              - fastapi-heimdall / import fastapi_heimdall (heimdall, doorman taken
                      on PyPI; fastapi- prefix states the scope; full import name
                      cannot clash with the existing "heimdall" package).
  Decision 20 (new) - limiter setup (RateLimiter(redis, prefix, default_policy)); 429
                      body in the error shape + retry_after field AND Retry-After header
                      (always together); NOSCRIPT -> reload the same script, retry once;
                      reset only via limiter.flush() (never at startup); v1 builds
                      Reject, Lockout, RandomLockout (EscalatingLockout later).
  Updated for 20    - Decisions 8, 10, 10A.
  Decision 16 (new) - the decorator wraps async AND sync endpoints; sync ones run in a
                      thread pool, exactly as the framework would run them.
  Decision 21 (new) - the decorators are methods of the limiter: @limiter.rate_limit(...)
                      and @limiter.shared_rate_limit(...); registry, budget names and
                      default policy live on the limiter instance; no global state.
                      "@rate_limit" elsewhere in this document is short for
                      @limiter.rate_limit.
  Updated for 21    - Core concepts (Decorator), Decisions 6B, 6C, 19, 20A.
```

## CORE CONCEPTS

```text
Rule     = one limit, a pure filter. Has: limit, window. No identity.
           Example: 5 requests per minute.
Policy   = a set of rules + how to apply them.
           Has: name, key_by (Identity), rules, on_cache_failure, on_limit_exceeded.
           Example: login_protection = key_by IP, rules [5/min, 20/hour], Lockout(900)
Budget   = a named policy shared by several endpoints (one set of counts).
Identity = name + resolver(ctx) -> str + shared flag + claimed flag. Built-in IP
           (the only one the library can prove), helpers or custom; combinable
           with | (see Decisions 9, 15, 17).
           shared=True  when one value can cover many different callers (e.g. an IP),
                        see Decision 13E (guards reset_on_success).
           claimed=True when anyone can produce the value in a request, nothing
                        proves it (e.g. a typed username), see Decision 14
                        (guards lockouts).
           Helpers build common identities from the request (header, cookie, query,
           path, body field, Authorization), see Decision 15.
Decorator = @rate_limit(policy, ..., count=..., failure_statuses=...) - one or more
           policies per endpoint, each with a DIFFERENT identity, all checked in one
           script call (see Decision 11); what counts after the endpoint ran is decided
           once for the whole decorator (see Decision 13).
           A method of the limiter: @limiter.rate_limit(...) (see Decision 21).

Analogy: a rule is one speed limit sign; a policy is the full traffic plan for a road.
```

## DECISION 1: How are rules combined inside a policy?

```text
Options:
  A) AND - request must pass ALL rules
  B) OR  - request must pass ANY rule
  C) Configurable per policy

Pros / Cons:
  AND  + Each added rule makes protection stronger
       + Simple to reason about
  OR   - Each added rule makes protection weaker
       - Attacker only needs to satisfy one rule, so strict rules become useless
  Configurable
       - Extra complexity for a mode (OR) with no real use case
       - The usual "OR" need (free vs premium limits) is really
         "pick a different policy", not OR

DECIDED: AND only.
```

## DECISION 2: What happens if Redis is down?

```text
Parameter: on_cache_failure (use an Enum, not a string, to avoid typos)
Options:
  FAIL_OPEN   - allow all requests
  FAIL_CLOSED - block all requests

Pros / Cons:
  FAIL_OPEN    + App stays up when Redis is down
               - No protection during the outage
               Good for: normal APIs, where availability matters more
  FAIL_CLOSED  + Protection is never bypassed
               - App goes down whenever Redis goes down
               Good for: login, payments, costly endpoints

DECIDED: Configurable per policy via on_cache_failure.
  Several policies on one endpoint: FAIL_CLOSED wins (see Decision 11).
```

## DECISION 3: How does an endpoint get its policy?

```text
Options:
  A) Per-route decorator: @rate_limit(policy)
  B) Central config mapping routes to policies
  C) Both

DECIDED: Decorator with one or more policy objects.
         @rate_limit(policy, ...) -> uses those policies (see Decision 11)
         @rate_limit()            -> falls back to ONE app-wide default policy
```

## DECISION 4: Are undecorated routes limited?

```text
Options:
  A) Opt-in  - only decorated routes are limited
  B) Safe by default - every route gets the default policy (needs middleware)

Pros / Cons:
  Opt-in          + Simple, decorator only, no middleware
                  + Other rate-limiting libraries can own other endpoints
                  - A forgotten decorator means no limit on that route
  Safe by default + Nothing is accidentally left unprotected
                  - Needs middleware
                  - Clashes with other rate limiters on the same routes

DECIDED: Opt-in. Only decorated endpoints are enforced.
Reason: other endpoints may use pre-existing libraries.
```

## DECISION 5: Counting model - fixed counter or sliding window log?

```text
Options:
  A) Fixed window counter - one number per rule, INCR + key TTL, resets when TTL ends
  B) Sliding window log   - store each request; count requests in the last N seconds from now

Pros / Cons:
  Fixed counter       + Very low memory (one number per rule)
                      + Simple, fast
                      - Boundary burst on EVERY rule: count resets all at once
                        20/hour -> 20 at 12:59 + 20 at 13:01 = 40 in 2 minutes
                      - Each rule's window starts when ITS key is created, so
                        windows of different rules are misaligned; worst case hard to predict
  Sliding window log  + Exact: each check looks back N seconds from now, nothing resets
                      + No boundary burst, no window alignment issues
                      - More memory: stores one entry per request in the window

DECIDED: Sliding window log.
```

## DECISION 5A: Is identity resolved per rule or per policy?

```text
Options:
  A) Per rule only             - every rule has its own key_by
  B) Policy default + override - policy has a default key_by; a rule may override it
  C) Per policy only           - one identity for all rules; rules are pure filters

Pros / Cons:
  Per rule / override  + Mixed identities (ip AND username) in one policy
                       - A policy's hashes drift across identities:
                           rl:/login:ip:1.2.3.4:minute
                           rl:/login:username:achyut:day
                         no longer one coherent set of counts for one client
                       - More complex resolution
  Per policy only      + One identity -> one set of hashes -> rules filter them
                       + Rules stay pure filters: (limit, window), no identity
                       - Cannot mix identities in one policy
                       - Stacking decorators rejected (ambiguous); mixing identities
                         on one endpoint needs several policies (see Decision 11)

DECIDED: Per policy only (C).
  Rule   = (limit, window)          - pure filter, no key_by
  Policy = key_by + rules + on_cache_failure + on_limit_exceeded
  One decorator per endpoint: @rate_limit(policy, ...). No stacking.
  Mixed identities: never inside one policy; on one endpoint via several policies,
  each with its own identity (see Decision 11).

  Constraint: window must be UNIQUE per policy.
    Two rules with the same window share one hash (same key) -> every request
    written twice -> double count. Policy must reject duplicate windows at creation.
```

## DECISION 5B: How is the sliding window log stored in Redis?

```text
Options:
  A) One ZSET per identity - score = timestamp; ZCOUNT per rule window
  B) One HASH per identity - per-field TTL = longest window; HLEN = count
  C) One HASH per rule     - per-field TTL = that rule's window; HLEN per rule

Pros / Cons:
  ZSET (A)            + One entry per request, serves all rules
                      + Per-rule counts via query: ZCOUNT over [now - window, now]
                      + Works on any Redis version
                      - Must trim old entries manually on every request (ZREMRANGEBYSCORE)
  Single hash (B)     + Redis expires entries itself
                      - Fields carry no timestamp: HLEN only answers the LONGEST window
                      - Cannot check shorter rules (5/min) -> only works with one rule
  Hash per rule (C)   + Exact sliding window per rule
                      + Per-rule counts via storage: one hash per rule, HLEN each
                      + Redis expires entries itself; idle keys vanish automatically
                      + One hash per window (max 3 per identity).
                      - Memory: each request stored once per rule
                      - Needs Redis 7.4+ (HEXPIRE, per-field TTL)

DECIDED: Hash per rule (C).
  Each hash is its own sliding window log; Redis does the expiry.
  Check Redis version on the deployment target (7.4+ required).
```

## DECISION 5C: What is the field name inside each hash?

```text
Options:
  A) HLEN + 1
  B) max + 1
  C) Unique id (UUID or timestamp + random)

Pros / Cons:
  HLEN + 1   - BUG: old fields expire, HLEN drops, the new name collides with a
               live field, HSET overwrites instead of adding -> undercount
               Example: {1,2,3} -> "1" expires -> HLEN=2 -> writes "3" again -> count stays 2
  max + 1    - Hash doesn't track its max; must read all fields (slow)
             - Two instances can read the same max and write the same name -> collision
  Unique id  + No reads needed, no collisions
             + Names carry no meaning; only HLEN matters

DECIDED: Unique id.
  One id per request, shared by every rule hash of every policy of the decorator.
  It also lets the after-phase take exactly this request back (refund, Decision 13).
```

## DECISION 5D: Which windows are allowed, and how do they appear in the key?

```text
Options:
  A) Fixed set: MINUTE, HOUR, DAY - at most one rule each (max 3 rules per policy)
  B) Any window size in seconds   - each window at most once per policy

Pros / Cons:
  Fixed set  + Simple and predictable; every policy has the same shape
             + Readable keys: rl:/login:ip:1.2.3.4:minute
             + Max 3 rules -> max 3 hashes per identity; bounded cost per request
             - Cannot express e.g. "3 per 10 seconds" without adding a new window
  Any size   + Fully flexible
             - Policies vary in shape; keys less readable (:60, :3600)
             - Unbounded number of rules per policy

DECIDED: Fixed set (A).
  Window is an Enum:
    MINUTE = 60, HOUR = 3600, DAY = 86400
    name  -> used in the key
    value -> used as the field TTL (seconds)
  Validation at policy creation:
    - Each window used at most once (duplicates would share one hash -> double count)
    - 1 to 3 rules per policy
  Adding a new window later = adding one Enum member (deliberate change)

Key layout: final format in 8A (hash tags), 9C (hashed identity value) and 19
(endpoint code).
    <prefix>:{<endpoint_code>:<identity_type>:<identity_value>}:<window_name> -> HASH
    <endpoint_code> = first 12 hex of SHA-256(route URL template), see Decision 19
    e.g. /api/auth/login -> 0601f3f5960a
    rl:{0601f3f5960a:ip:<hash>}:minute  -> { <uuid>: "", ... }  field TTL 60s
    rl:{0601f3f5960a:ip:<hash>}:hour    -> { <uuid>: "", ... }  field TTL 3600s
    rl:{0601f3f5960a:ip:<hash>}:day     -> { <uuid>: "", ... }  field TTL 86400s
  why {} ? use {} around the important identifier section to resolve the keys to the redis  ndoe in case of redis cluster   

Notes:
  - Redis has no nesting: these are independent top-level keys sharing a prefix
  - No parent key; each hash is deleted on its own when its last field expires
  - Including the endpoint code in the key means counts are per endpoint (see Decision 6);
    one code per URL template, whatever the HTTP method (see Decision 19)

Request flow for ONE policy (check first, all-or-nothing - see Decision 7):
  1. For each rule:  HLEN <key>  -> if count >= limit -> REJECT (write nothing)
  2. All passed -> for each rule:
       HSET    <key> <unique_id> ""             add the request
       HEXPIRE <key> <window.value> <field>     field slides out after the window
  3. ALLOW
  Steps 1-2 must run as ONE atomic step (see Decision 8).
  Full flow for one or more policies, including lockouts and strikes: see Decision 11.
```

## DECISION 6: Is the count shared across endpoints or kept per endpoint?

```text
Options:
  A) Per endpoint only     - key = endpoint + identity
  B) Shared per policy     - key = policy + identity
  C) Per endpoint by default + explicit shared Budget
       Budget = named group; every endpoint in it resolves to the same hashes

Use cases for sharing:
  - Auth brute force: /login, /login/otp, /forgot-password -> attacker targets
    the account through any door; per endpoint gives N x the tries
  - Costly feature quota: /ai/* -> limit protects the shared resource
  - API plan quota: "1000 requests/day" is about the client, not an endpoint
Use case for per endpoint:
  - Limit protects that endpoint's own capacity (slow report: 10/min)

Pros / Cons:
  Per endpoint only  + Simple, no ambiguity
                     - Cannot express shared budgets / quotas
  Shared per policy  - Sharing depends on passing the SAME object:
                       two identical Policy(...) objects would not share -> ambiguous
  Budget (C)         + Sharing is explicit and named, not tied to object identity
                     + Default stays simple (per endpoint)
                     - Needs a registry to keep budget names unique

DECIDED: C - per endpoint by default, explicit Budget for sharing.
  Per endpoint key: rl:{<endpoint_code>:<identity_type>:<hash>}:<window>  (code: Decision 19)
  Budget key:       rl:{budget:<budget_name>:<identity_type>:<hash>}:<window>
  (hash tags: 8A, hashed value: 9C)
```

## DECISION 6A: Does the Budget own the policy?

```text
Options:
  A) Budget owns the policy - one key_by + one set of rules; endpoints only join
  B) Policy-agnostic budget - each endpoint brings its own policy

Pros / Cons:
  Owns policy     + Budget means exactly one thing: one identity, one limit
                  - An endpoint cannot add its own extra limit on top of the budget
                    (would need a budget AND a policy on one endpoint; budgets and
                     policies are not mixed, see Decision 11)
  Policy-agnostic - Different limits on the same hash -> limit becomes meaningless
                      /login (5/min) and /login/otp (10/min) share one hash;
                      at 7 entries /login rejects, /otp allows -> attacker uses /otp
                  - Different key_by -> different keys -> nothing is shared
                      /forgot-password with key_by user writes to
                      rl:budget:auth:user:..., not rl:budget:auth:ip:...

DECIDED: Budget owns the policy.
  Budget = name + key_by + rules + on_cache_failure + on_limit_exceeded
  Example:
    auth = Budget(name="auth", key_by=ip,
                  rules=[Rule(5, Window.MINUTE), Rule(20, Window.HOUR)])
```

## DECISION 6B: How are Budget names kept unique?

```text
Options:
  A) Registry - budgets register by name; duplicate name raises at startup
  B) Enum     - all budget names listed in one Enum
  C) No check

Pros / Cons:
  Registry  + Clashes fail loudly at startup
            + Adding a budget needs no central edit
  Enum      + Typos impossible
            - Every new budget means editing the Enum
  No check  - Typo or clash silently splits or merges budgets

DECIDED: Registry, fail at startup.
  Reason: the name decides sharing, so a clash or typo must fail loudly.
  The registry belongs to the limiter instance (Decision 21): names are unique per
  limiter; two limiters keep separate registries.
```

## DECISION 6C: How does an endpoint attach a policy or a budget?

```text
Options:
  A) One decorator, type check     - @rate_limit(policy_or_budget)
  B) One decorator, keyword        - @rate_limit(policy=...) / @rate_limit(budget=...)
  C) Separate decorators           - @rate_limit(policy) / @shared_rate_limit(budget)

Pros / Cons:
  Type check  - Can't tell if it's shared without checking the variable
  Keyword     + One entry point
              - Needs "exactly one of policy / budget" validation
  Separate    + Sharing is visible at the call site
              + Each decorator takes one type: simple signatures and type hints
              + Matches established libraries (Flask-Limiter / slowapi:
                limit vs shared_limit)
              - Two names to document
              - Default fallback exists on only one of them

DECIDED: Separate decorators (C).
  @rate_limit(policy, ...)     -> per endpoint, one or more policies (see Decision 11)
  @rate_limit()                -> per endpoint, app-wide default policy
  @shared_rate_limit(budget)   -> shared via budget
  Both are methods of the limiter: @limiter.rate_limit(...),
  @limiter.shared_rate_limit(budget) (Decision 21).

  Stacking guard (needed in ANY option):
    The first decorator marks the function; a second rate-limit decorator on
    the same endpoint (same or different type) raises at startup.
    Even one decorator could be stacked: @rate_limit(a) @rate_limit(b).
```

## DECISION 6D: Is the app-wide default per endpoint or shared?

```text
Options:
  A) Per endpoint      - default policy, counted separately on each endpoint
  B) Shared budget     - all default endpoints share one budget (app-wide quota)

DECIDED: Per endpoint.
  Reason: sharing is always explicit; @rate_limit() never shares.

  @shared_rate_limit has NO default - budget argument is required.
    Reason: a default budget would silently merge every endpoint that skips
    the argument (e.g. /login and /reports/export sharing one limit).
    A budget exists to NAME what is shared; an unnamed default defeats that.
    App-wide quota, if ever needed -> an explicit named Budget ("global").
    The asymmetry with @rate_limit() is intentional: a per-endpoint default
    cannot affect other endpoints; a shared default can.
```

## DECISION 7: Do rejected requests count?

```text
Scenario: policy 5/min + 20/hour; client already used 5 this minute.
          Request #6 -> minute rule fails -> REJECTED.
          Is #6 written into the hashes?

Options:
  X) Write first, then check - rejected requests are counted
  Y) Check first, write only if allowed - rejected requests are NOT counted

Pros / Cons:
  X  + Hammering is punished: every retry pushes the unblock time further out
     - Memory UNBOUNDED: attacker sending 10,000 req/min creates 10,000 fields;
       the rate limiter itself becomes an attack target
     - Impatient real users lock themselves out longer
     - Unblock time is unpredictable -> cannot give an accurate Retry-After
     - Logs requests that consumed nothing (denied requests did no work)
  Y  + Memory BOUNDED: a hash never holds more fields than its rule's limit
       (minute hash max 5, hour hash max 20)
     + Only requests that actually went through are recorded
       (with count=FAILURES, successful ones are taken back afterwards, Decision 13)
     + Predictable unblock: client is unblocked when its oldest entry ages out
     + Fair to real users
     - Hammering while blocked costs the attacker nothing (only 429s)
       -> the limit still holds; attacker never gets more than the limit through

DECIDED: Y - check first, write only if allowed.
  Reason: protects against attackers while keeping memory capped;
          denied requests consumed nothing, so there is nothing to log.

All-or-nothing write:
  Request is written to ALL rule hashes, or to NONE.
  If any rule fails -> nothing written anywhere (not even to rules that passed).
  Reason: partial writes make hashes disagree about what actually happened.
  Several policies on one endpoint: all-or-nothing across ALL their rule hashes
  (see Decision 11).
  After the endpoint ran, a refund also removes the request from ALL hashes or
  from NONE (see Decision 13).

Repeat offenders: handled by on_limit_exceeded lockouts (see Decision 10).
```

## DECISION 8: How do we make each check atomic?

```text
Problem: the request flow (Decision 7, check first) is read -> decide -> write.
  a) Race between app instances (same client, same moment):
       both HLEN see 4 (limit 5) -> both allow -> both HSET -> 6 pass
       -> over-allowing: limit broken
  b) Crash between HSET and HEXPIRE:
       field written without a TTL -> never expires -> count permanently +1
Requirement: read + decide + write + expire happen as ONE step in Redis,
             across ALL rules of the policy.

Options:
  A) MULTI / EXEC         - Redis transaction; commands queued, run together
  B) WATCH + MULTI        - optimistic locking; abort and retry if key changed
  C) Distributed lock     - SET lock NX -> work -> release
  D) Lua script           - EVAL / EVALSHA; Redis runs the script start to finish
  E) Redis Functions      - same Lua, loaded into Redis once as a named library

Pros / Cons:
  MULTI/EXEC    - Cannot DECIDE: HLEN's answer arrives only after EXEC,
                  by which time HSET has already run -> does not fit
  WATCH         + Correct
                - 3+ round trips per request
                - Under load, many requests abort and retry -> gets SLOWER
                  exactly when rate limiting matters most
  Lock          + Correct
                - 3+ round trips; requests wait while the lock is held
                - Crash while holding the lock -> everyone waits for lock expiry
                - Safe release needs a Lua script anyway
  Lua script    + Correct: Redis runs one script at a time, nothing slips in between
                + 1 round trip, regardless of number of rules
                + Stays fast under load (no retries, no locks)
                + Also closes the HSET/HEXPIRE crash gap
                + All limiting logic isolated in one small script
                - Script must stay short (Redis is blocked while it runs);
                  ours is ~40 lines, fine
  Functions     + Same as Lua script
                + Logic can change WITHOUT redeploying the app
                - Extra ops step: library must be loaded into Redis

DECIDED: Lua script (D).
  Reasons: already familiar with Lua scripts in apps; limiting logic lives
           in one isolated script, separate from decorator/policy code.
  Note: the script ships with the app, so changing it is still a deploy.
        If logic must change without redeploy later -> move to Redis Functions
        (same Lua code).

Script contract:
  KEYS = for EACH policy: rule hashes (1 to 3) + lockout key + strikes key (Escalating only)
  ARGV = per policy: limits, window seconds, on_limit_exceeded type + params
         (duration for Lockout/Random; base, factor, max, reset_after,
         jitter_multiplier for Escalating); one request uuid for the whole call
  Logic: see "Full script flow" in Decision 11.
  - UUID and all random numbers generated in Python and passed in
    (script stays deterministic)
  - Load once, call via EVALSHA (Redis caches the script by its hash)
  - NOSCRIPT (Redis restarted / flushed its script cache) -> load the SAME script
    again and retry once (Decision 20)
  - Script call fails (Redis down / error) -> apply on_cache_failure
    (several policies: FAIL_CLOSED wins, see Decision 11)
  - A second, separate atomic call runs AFTER the endpoint (refund / reset,
    Decision 13); on_cache_failure does not apply to it (best effort).
```

## DECISION 8A: Hash tags for Redis Cluster compatibility

```text
Problem: in Redis Cluster, a script may only touch keys on the SAME server.
         A policy's 1-3 rule hashes could land on different servers -> script fails.
Options:
  A) No hash tags   - works only on single Redis
  B) Hash tags      - wrap the shared part of the key in {}; Redis Cluster places
                      keys by the {...} part only, so they land together

Pros / Cons:
  No hash tags  + Slightly simpler keys
                - Moving to Redis Cluster later breaks the script
  Hash tags     + Works on single Redis AND Redis Cluster
                + Zero cost on single Redis ({} are just characters there)

DECIDED: Hash tags from day one. Single Redis vs Cluster stays open.
  Per endpoint: rl:{<endpoint_code>:<identity_type>:<hash>}:<window>
  Budget:       rl:{budget:<budget_name>:<identity_type>:<hash>}:<window>
  Example (endpoint code of /api/auth/login, Decision 19):
    rl:{0601f3f5960a:ip:9f86d081884c7d65}:minute
    rl:{0601f3f5960a:ip:9f86d081884c7d65}:hour
    rl:{0601f3f5960a:ip:9f86d081884c7d65}:day
```

## DECISION 9: How is identity resolved?

```text
Options:
  A) Built-ins only (IP, USER, API_KEY)
  B) Built-ins + custom resolver

DECIDED: B - built-ins + custom resolver, all as the SAME kind of object.
  Identity = name + resolver(ctx) -> str + shared flag (13E) + claimed flag (14)
    Predefined (resolver built in) - only IP (see Decision 17):
      IP       shared=True   claimed=False (request.client.host; proven by the connection,
                                            proxies resolved by the server, Decision 18)
               or IP.from_argument("client_ip"): the app's own resolved IP from an
               endpoint argument, same flags (Decision 18A)
    Helpers:    Identity.from_header(...), from_cookie(...), from_query(...),
                from_path(...), from_body(...), from_authorization(...),
                from_argument(...)                                   (Decisions 15, 17)
                e.g. a verified user: Identity.from_argument("current_user",
                attribute="id", shared=False, claimed=False)
    Custom:     Identity(name="tenant", resolver=my_fn)
                  -> shared=True, claimed=True (defaults: safe)
                Identity.from_body("username", shared=False)
                  -> explicit opt-in to not shared; still claimed=True
  Key building just calls each part's resolver; no special case for custom.
  Names are unique: the reserved name (ip) and duplicates rejected at startup.
```

## DECISION 9A: What is the custom resolver's signature?

```text
Options:
  A) Positional args / *args, **kwargs
  B) One context object: fn(ctx: IdentityContext) -> str

Pros / Cons:
  Args/kwargs     - Adding a parameter later breaks existing resolvers
                  - Not discoverable; easy to misuse
  Context object  + Adding fields later never breaks existing resolvers
                  + Typed: autocomplete shows every available field
                  + Standard pattern (FastAPI Request, Starlette scope)

DECIDED: One context object.
  IdentityContext fields:
    request          Starlette Request (escape hatch)
    route_path       route TEMPLATE, e.g. /users/{user_id} (not the real URL)
    method           e.g. POST
    client_ip        request.client.host: proxy headers are resolved by the server
                     before the app sees the request (Decision 18); resolvers must not
                     parse X-Forwarded-For themselves - classic security bug
    path_params      e.g. {"user_id": "42"}
    headers
    endpoint_kwargs  resolved endpoint arguments, INCLUDING the validated
                     request model, e.g. ctx.endpoint_kwargs["body"].username
    policy_name      which policy / budget is asking
  Note: decorator wraps the endpoint, so FastAPI has already parsed and
        validated the body -> no re-reading of the request body.
        Trade-off: limit checked AFTER validation; malformed requests never count.
```

## DECISION 9B: What if a resolver returns an invalid identity?

```text
Custom resolver:
  Must return a non-empty str.
  Other type, empty string, or exception -> 500 to the client
                                         + custom error raised/logged in backend
  Reason: this is a bug in the resolver; fail loudly.
  Empty string is invalid: all such requests would share ONE bucket.

Built-in or helper identity with a missing value (e.g. no current user, an absent
header or cookie):
  Not a bug - a normal situation; 500 would be wrong.
  Options:
    A) 401 Unauthorized
    B) Fall back to IP
  Pros / Cons:
    401          + Key structure stays static: a policy's identity always gives the
                   same kind of key
                 + Honest: endpoint requires that identity
                 - Anonymous users cannot use that endpoint
    Fallback IP  + Anonymous users still limited
                 - Key structure changes per request (user: or ip:) -> unpredictable

DECIDED: 401.
  Reason: keys must be static in structure for a given policy.
```

## DECISION 9C: How are unsafe characters in identity values handled?

```text
Problem: values like "a}b:c" break the key format, including {} hash tags.
Options:
  A) Hash the value (SHA-256, truncated)
  B) Escape special characters

Pros / Cons:
  Hash    + Always safe, whatever the input
          + Fixed length: long identities (emails, API keys) become short keys
          - Value not readable when inspecting Redis
  Escape  + Readable
          - Easy to get wrong; one missed character breaks keys
          - Long identities -> long keys

DECIDED: Hash.
  Hash ONLY the value; identity type stays readable.
  SHA-256, first 16 hex chars (64 bits) - collisions practically impossible.
  Example: rl:{0601f3f5960a:user:9f86d081884c7d65}:minute
  (the endpoint part is hashed the same way, 12 hex chars, Decision 19)
```

## DECISION 9D: Can identities be combined?

```text
Options:
  A) Single identity only
  B) Composite via Python Flag enum
  C) Composite via Identity objects supporting | (implement __or__)

Pros / Cons:
  Single         + Simplest
                 - Cannot express "per user per device" style limits
  Flag enum      + Built-in | syntax
                 - Members are just numbers: cannot carry a custom resolver or name
                 - Custom needs extra policy params (custom_resolver, custom_name)
                 - Only ONE custom per policy (CUSTOM is a single member)
  Identity |     + Same | syntax: key_by = IP | user | tenant  (user, tenant: app identities)
                 + Built-ins and customs are the same kind of object
                 + Any number of customs, each carrying its own name + resolver

Composite identity in general:
  + Only NARROWS identity; never collides with single-identity keys
    (type segment differs: ip vs ip|user)
  + Key structure stays static for a given policy
  - Narrower = more buckets = more total budget:
    IP|username on login -> attacker rotating IPs gets fresh tries on the
    same account. Use for fairness, NOT brute-force protection.

DECIDED: C - Identity objects supporting |; customs fully combinable.
  Key: rl:{<endpoint_code>:ip|tenant|user:<hash>}:<window>
  Rules:
    - Parts sorted by NAME when building the key
      -> IP|tenant and tenant|IP give the same key
    - Values joined unambiguously before hashing: "ip=<v>\ntenant=<v>\nuser=<v>"
      (naive concat collides: "1.2.3.4"+"15" == "1.2.3.41"+"5")
    - Any part missing -> 401 (built-in) or 500 (custom), per 9B
    - Shared-ness of a composite: shared ONLY if ALL its parts are shared
      (one non-shared part pins the bucket to a single caller), see 13E
    - Claimed-ness of a composite: claimed ONLY if ALL its parts are claimed
      (one proven part ties the bucket to something an attacker cannot fake), see 14
```

## DECISION 10: What happens when a limit is exceeded?

```text
Parameter: on_limit_exceeded (pairs with on_cache_failure)
Options:
  Reject()                 - respond 429
  Lockout(...)             - 429 now AND block all requests for a fixed time
  RandomLockout(...)       - same, duration random within a range
  EscalatingLockout(...)   - same, duration grows with repeat offenses

Pros / Cons:
  Reject              + Simple; client unblocked as soon as old requests age out
                      - Hammering costs the attacker nothing
  Lockout             + Punishes the attacker; memory bounded (one key per offender)
                      - Real user who crosses the limit is blocked the full time
  RandomLockout       + Spreads unlock moments (no thundering herd of bots)
                      + With Retry-After hidden, also hides the unlock time
                      - Less predictable for real users
  EscalatingLockout   + First offense mild, repeat offenders shut out
                      - Needs a strikes key + more parameters

DECIDED: Configurable per policy via on_limit_exceeded.
  Values are small classes, not an Enum (they carry parameters):
    Reject()
    Lockout(seconds, report_retry_after=True)
    RandomLockout(min, max, report_retry_after=True)
    EscalatingLockout(base, factor, max, jitter, reset_after,
                      report_retry_after=True)
  All lockout types respond 429 (response format: Decision 20).
  v1 builds Reject, Lockout and RandomLockout; EscalatingLockout is fully designed
  (10B, 12) and built later (Decision 20).
  Random numbers are generated in Python and passed to the script
  (script stays deterministic, same rule as the request UUID).
  Lockout / RandomLockout / EscalatingLockout are refused at startup on a policy
  whose identity is claimed in EVERY part; Reject is always allowed (Decision 14).
```

## DECISION 10A: When is Retry-After reported?

```text
Note: Retry-After is OPTIONAL for 429 (RFC 6585: "may include").
Options:
  A) Always
  B) Never
  C) Only for lockouts, controlled by report_retry_after

Pros / Cons:
  Always       - Plain Reject needs the exact time: scan TTLs of up to <limit>
                 fields on every rejection; costly during an attack
  Never        - Locked-out clients can't know how long the lock lasts
  Lockout only + Reject stays zero-cost
               + Lockout value is free: the lockout key's TTL
               + Per policy: sensitive endpoints can hide it from attackers

DECIDED: C.
  Reject: never reports Retry-After (no attribute).
    Con: clients must guess when to retry; well-built clients use
         exponential backoff, and under Decision 7 (Y) retries cost only
         an HLEN check, no memory.
  Lockouts: report_retry_after attribute, default True.
    True  -> Retry-After = remaining TTL of the lockout key
    False -> omitted (hides unlock time; with RandomLockout / jitter the
             attacker cannot predict it at all)
  "Reported" means BOTH the Retry-After header and the retry_after field of the
  429 body, always together; "omitted" means neither (Decision 20).
```

## DECISION 10B: How does EscalatingLockout escalate?

```text
Steps definition:
  A) Explicit list: steps=[60, 300, 900, 3600]
  B) Formula: base, factor, max -> base x factor^(strike-1), capped at max
DECIDED: Formula - uses the strike count directly.

At the cap:
  A) Cycle: reset strikes to 0 at the cap -> 60,120,240,480,60,120...
  B) Stay at max: remain at the cap until forgiven -> 60,120,240,480,480,480...
  Pros / Cons:
    Cycle        + Gentler, fully predictable
                 - Persistent attacker gets periodic relief
                   (avg 225s per strike vs 480s, with base 60 factor 2 max 480)
    Stay at max  + Harsh exactly on persistent offenders
                 + One-off slips never reach the cap, so real users unaffected
DECIDED: Stay at max. Strike count stops at the cap level (does not grow further).

Forgiveness (reset_after) - see Decision 12:
  reset_after = the quiet period AFTER the lock ends.
  Each new strike: strikes + 1 (up to cap level) AND
                   strikes TTL = this lock's duration + reset_after.
  Strikes are deleted only after reset_after passes, counted from the end of the
  lock, with NO new strike.
  Needed even with stay-at-max: otherwise a one-time offender's strikes
  live forever (memory leak + unfair escalation much later).
  Strikes can never expire during a lock (their TTL always covers the lock),
  so no reset_after > max rule is needed.

Jitter:
  duration = min(base x factor^(strike-1) x jitter_multiplier, max)
  Jitter applied BEFORE the clamp, so max is a true ceiling.
  Python passes only jitter_multiplier (e.g. 0.93); the script computes the
  step, because the strike count lives in Redis.

Example (base=60, factor=2, max=480, reset_after=3600):
  10:00  strike 1 -> 60s lock (until 10:01)    strikes TTL 60+3600  -> 11:01
  10:02  strike 2 -> 120s lock (until 10:04)   strikes TTL 120+3600 -> 11:04
  10:05  attacker stops
  11:04  strikes key expires -> forgiven (one hour of quiet after the last lock)
  14:00  slips again -> strike 1 -> 60s


Keys (same hash tag as the rule hashes -> one atomic script, see 8A):
  rl:{<tag>}:minute | hour | day    rule hashes
  rl:{<tag>}:lockout                TTL = lock duration
  rl:{<tag>}:strikes                EscalatingLockout only, TTL = lock duration + reset_after (Decision 12)

Full script flow: see Decision 11 (one flow for one or more policies).
  Per policy, in short:
  1. Lockout key exists -> this policy rejects
     (no strike added: hammering during a lock does not escalate further)
  2. Any rule over its limit -> this policy rejects and applies its on_limit_exceeded
  3. Otherwise -> this policy passes

Validation at policy creation (EscalatingLockout):
  - base > 0, factor >= 1, base <= max
  - reset_after > 0 (forgiveness starts after the lock ends, see Decision 12)
  - jitter between 0 and 1 (e.g. 0.1 = ±10%)
```

## DECISION 11: Can one endpoint be limited by more than one identity?

```text
Problem: /login must stop two different attacks:
  - one IP trying many accounts      -> needs a count per IP
  - many IPs trying one account      -> needs a count per account
  With one key_by per policy (5A), no stacking (6C), and composites that only
  NARROW identity (9D: IP|username gives every new IP fresh tries on the same
  account), one endpoint cannot hold both counts.

Options:
  A) Allow stacking again          - @rate_limit(a) @rate_limit(b)
  B) Identity groups in one policy - policy gets groups, each with key_by + rules
  C) Several policies in ONE decorator - @rate_limit(policy_a, policy_b)
  D) Accept the gap                - /login keyed by IP only

Pros / Cons:
  Stacking (A)       - Two script calls: not atomic together; policy a may write
                       before policy b rejects -> breaks all-or-nothing (Decision 7)
                     - Decorator order matters; the reasons for 6C remain
  Groups (B)         + One script call, all-or-nothing kept
                     - New concept (group) and one more level inside Policy
  Policies list (C)  + One script call, all-or-nothing kept across all policies
                     + No new concept: Policy stays exactly as it is
                     + on_limit_exceeded stays per policy, e.g. Lockout on IP,
                       Reject on the account (an account lockout would let anyone
                       lock a victim out by spamming wrong passwords)
                     + Policies are reusable building blocks across endpoints
  Accept (D)         - Distributed brute force on one account is not limited

DECIDED: C - one decorator, several policies. Still no stacking.
  @rate_limit(policy_a, policy_b, ..., count=..., failure_statuses=...)
  (count / failure_statuses: see Decision 13)
  @rate_limit()  -> app-wide default policy (unchanged)
  Budgets stay separate: @shared_rate_limit(budget) is not mixed with policies.

  Example:
    USERNAME = Identity.from_body("username", shared=False)      (app code)
    login_ip       = Policy(name="login_ip", key_by=IP,
                           rules=[Rule(5, Window.MINUTE), Rule(20, Window.HOUR)],
                           on_limit_exceeded=Lockout(900))
    login_username = Policy(name="login_username", key_by=USERNAME,
                           rules=[Rule(20, Window.HOUR)],
                           on_limit_exceeded=Reject())
    @rate_limit(login_ip, login_username)

Validation at startup (decorator creation):
  Every policy on one endpoint must have a DIFFERENT identity, whatever its rules.
  Same identity twice -> error at startup.
  How identities are compared:
    Built-in   -> by its Enum member (IP); IP and IP.from_argument(...) are the SAME
                  identity (same "ip" key segment) -> both on one endpoint = clash (18A)
    Helper     -> by helper kind + its arguments (Decision 15 / 17)
                  from_header("X-Api-Key") == from_header("X-Api-Key") -> clash
                  from_header("X-Api-Key") vs from_cookie("session")   -> allowed
    Custom     -> by the resolver function reference
    Composite  -> by the set of its parts (order-independent, same as key sorting in 9D)
                  IP|user == user|IP  -> clash
                  IP vs IP|user       -> different identities, allowed
  Reason: one identity per policy per endpoint keeps every key unique:
    rl:{<endpoint_code>:<identity>:<hash>}:<window>    rule hashes
    rl:{<endpoint_code>:<identity>:<hash>}:lockout     lockout key
    rl:{<endpoint_code>:<identity>:<hash>}:strikes     strikes key
  -> no policy name needed in any key; key layout of 8A / 10 unchanged.

Redis down (on_cache_failure across policies):
  One script call for all policies -> it works or fails as a whole.
  DECIDED: FAIL_CLOSED wins. If any policy is FAIL_CLOSED, the request is blocked.
  Reason: adding a fail-open policy must never weaken a fail-closed one.

Lockouts stay per policy (nothing merged):
  Each policy keeps its own lockout key, strikes key and on_limit_exceeded.
  Every request checks ALL policies (no early exit on the first rejection).

Retry-After with several locked policies:
  One response -> one Retry-After header.
  DECIDED: Retry-After = the LONGEST remaining lockout among the locked policies
           that have report_retry_after=True.
           Policies with report_retry_after=False are left out of the calculation
           (their unlock time stays hidden).
           Only hidden policies locked -> no Retry-After header.
  Accepted consequence: if a hidden policy's lock is longer than the reported
    value, the client retries at the reported time and gets another 429.

Full script flow (replaces the single-policy flow of Decision 10):
  KEYS = for each policy: its rule hashes (1-3) + lockout key + strikes key (Escalating only)
  1. For EACH policy:
       lockout key exists               -> this policy rejects
                                           (no new strike, as in Decision 10)
       else any rule over its limit     -> this policy rejects, apply ITS on_limit_exceeded:
                                             Reject            -> nothing more
                                             Lockout / Random  -> SET lockout key, TTL = duration
                                             Escalating        -> strikes +1 (capped),
                                                                  compute duration from strikes,
                                                                  SET lockout key, TTL = duration,
                                                                  strikes TTL = duration + reset_after
                                                                  (Decision 12)
       else                             -> this policy passes
  2. Any policy rejected -> 429, write NOTHING to any rule hash (all-or-nothing, Decision 7)
                            Retry-After per the rule above
  3. No policy rejected  -> HSET + HEXPIRE the request uuid into every rule hash
                            of every policy -> ALLOW
  4. After the endpoint  -> refund / reset step (see Decision 13)

Redis Cluster note:
  Different identities -> different {...} hash tags -> keys may sit on different
  nodes, and one script cannot touch them all. Single Redis: no issue.
  If moving to Cluster later: one script call per policy (atomic per policy,
  not all-or-nothing across policies), or one tag per endpoint + request.
  Stays open, like 8A.
```

## DECISION 12: When does forgiveness (reset_after) start?

```text
Amends Decision 10B (strikes TTL rule and EscalatingLockout validation).

Problem: in the first design, every strike set strikes TTL = reset_after, counted
  FROM THE STRIKE. That time already runs during the lock, so:
  - the quiet period left after unlocking shrinks as locks grow
    (reset_after=3600, max=3000 -> only 600s of probation after a max lock)
  - a validation rule (reset_after > max) was needed, otherwise strikes could
    expire DURING a lock and escalation would never build

Options:
  A) Strikes TTL = reset_after                    (from the strike)
  B) Strikes TTL = lock duration + reset_after    (from the end of the lock)

Pros / Cons:
  From the strike (A)    - reset_after partly overlaps the lock; meaning is unclear
                         - Probation after a lock shrinks as locks grow
                         - Needs the extra rule reset_after > max
  From lock end (B)      + reset_after has one meaning: the quiet period after unlocking
                         + Probation is always exactly reset_after, whatever the lock length
                         + Strikes can never expire during a lock -> no extra rule
                         + Same cost: the script computes the duration anyway and sets
                           both TTLs in the same atomic step

DECIDED: B - strikes TTL = lock duration + reset_after.
  On each strike (in the script, Decision 11 flow):
    strikes + 1 (capped at the max level)
    duration = min(base x factor^(strike-1) x jitter_multiplier, max)
    SET lockout key, TTL = duration
    strikes TTL = duration + reset_after
  Unchanged:
    - Hammering during a lock adds no strike and does NOT refresh the strikes TTL
      (Decision 10, step 1) -> probation simply starts when the lock ends
    - Retry-After stays the lockout key's remaining TTL; strikes are never reported
    - Lockout / RandomLockout have no strikes -> not affected
  Validation (EscalatingLockout): reset_after > 0 (replaces reset_after > max)

  Example (base=60, factor=2, max=480, reset_after=600):
    10:00  strike 1 -> lock 60s  (until 10:01)   strikes expire 10:11
    10:05  strike 2 -> lock 120s (until 10:07)   strikes expire 10:17
    10:20  strike  -> strikes already expired -> strike 1 again -> 60s
```

## DECISION 13: What counts - every allowed request, or only failures?

```text
Problem: Decision 7 writes every ALLOWED request before the endpoint runs, so
  successful requests use up budget too:
  - alice logs in correctly 5 times in a minute (several devices) -> blocked
  - 50 people behind one office / mobile IP log in correctly -> the 51st is blocked
  What login should slow down is guessing, i.e. FAILED attempts.
```

### DECISION 13A: How are only failures counted?

```text
Options:
  A) Count all            - write before the endpoint, keep it (as in Decision 7)
  B) Reserve, then refund - write before the endpoint (atomic check + write, as now);
                            after the endpoint, take the request back if it should
                            not count
  C) Write after failure  - nothing written before; write only after a failure

Pros / Cons:
  Count all (A)       + Simplest
                      - Successful requests use up budget
  Reserve/refund (B)  + Limit stays exact under parallel requests: the reservation
                        happens in the atomic before-step
                      + Uses the request's unique id (5C) as it is
                      - One extra Redis call after requests that do not count
  After failure (C)   - Race: 20 guesses sent at the same moment all pass the check
                        (nothing written yet) -> the limit means nothing for
                        parallel attacks

DECIDED: B - reserve, then refund.
```

### DECISION 13B: Who decides what counts - each policy or the decorator?

```text
Options:
  A) Per policy     - each policy has its own count mode and failure statuses
  B) Per decorator  - one setting for all policies of the endpoint

Pros / Cons:
  Per policy     - One request has ONE outcome (e.g. 401); policies could judge the
                   same fact differently -> the request stays in some hashes and is
                   refunded from others -> hashes disagree (breaks all-or-nothing)
  Per decorator  + One outcome, one judgement, for every policy of the endpoint
                 + All-or-nothing also holds after the endpoint

DECIDED: B - per decorator.
  @rate_limit(policy_a, policy_b, count=CountMode.FAILURES, failure_statuses={401, 403})
  count:            ALL (default) | FAILURES
  failure_statuses: set of HTTP status codes that count as a failure
                    (used with count=FAILURES; default {401, 403})
  Outcome of the endpoint:
    - normal response         -> its status code
    - HTTPException raised    -> its status_code (re-raised unchanged afterwards)
    - 5xx / unexpected error  -> never a failure: server fault, not the client's
                                 -> refunded (and the error re-raised)
    - 422 never reaches the decorator (FastAPI rejects the body before), never counts
```

### DECISION 13C: Reset on success

```text
Options:
  A) Per policy     - reset_on_success flag on the policy
  B) Per decorator  - reset all policies of the endpoint on success
  C) No reset

Pros / Cons:
  Per policy     + Exactly the useful behaviour: reset the USERNAME policy on success,
                   never the IP
                 + Not inconsistent: policies count different things; after alice's
                   success "account failures = 0, IP failures = 3" is simply true
                   (the password proved the account, not the IP)
                 + Locks are not affected: a locked policy rejects BEFORE the
                   endpoint, so a locked user can never reach a success; locks
                   always end through their own TTL
  Per decorator  - Would reset the IP policy too: an attacker logs into their OWN
                   account between guesses and refills the IP budget each time
                   (unlimited password spraying) -> unusable on login
  No reset       + Simplest; failures age out of the sliding window anyway

DECIDED: A - per policy.
  Policy(..., reset_on_success=True)
  On success: DEL this policy's rule hashes and strikes key for this identity.
  Validation at startup: see Decision 13E (refused only if every part of the
  policy's identity is shared).
```

### DECISION 13D: What if Redis fails in the after-phase?

```text
  The endpoint already succeeded (e.g. alice is logged in); failing her request
  because the refund failed would be wrong.
DECIDED: Best effort. Log a warning, keep the response unchanged.
  Worst case: one success stays counted -> the limit is slightly STRICTER, never
  weaker. on_cache_failure applies only to the before-step.

After-phase flow (one atomic call, AFTER the endpoint):
  outcome = status code of the response / exception (5xx counts as "not a failure")
  1. count=ALL                                    -> keep the request (no refund)
     count=FAILURES and outcome in failure_statuses -> keep the request
     count=FAILURES and outcome not a failure       -> HDEL the request uuid from
                                                       every rule hash of every policy
     5xx / unexpected error                       -> HDEL (refund), whatever count is
  2. outcome is a success (not a failure, not 5xx):
       for each policy with reset_on_success=True -> DEL its rule hashes + strikes key
  3. Steps 1 and 2 run as ONE atomic call (no read-then-decide inside, so MULTI/EXEC
     is enough; or a small Lua script, same style as the before-step).
  4. Call fails -> log a warning, response unchanged (13D).
  Rejected requests (429) never reach this step: nothing was written for them.

Example (app code): @rate_limit(login_ip, login_username, count=FAILURES,
                                failure_statuses={401})
         login_username has reset_on_success=True
  wrong password  -> 401 -> kept in login_ip and login_username
  wrong password  -> 401 -> kept
  right password  -> 200 -> refunded from both; login_username reset to 0;
                            login_ip still holds the 2 failures
```

## DECISION 13E: Which identities may use reset_on_success?

```text
Problem: a bucket keyed by a SHARED marker (an IP, a device cookie) covers many
  different callers. If a success resets it, an attacker logs into THEIR OWN
  account between guesses and refills the budget they use against others:
    attacker IP -> 3 wrong passwords on alice / bob / carol (IP failures: 3)
                -> correct login as mallory (attacker's own account)
                -> reset_on_success on the IP policy -> IP failures: 0
                -> repeat forever = unlimited password spraying
  A reset is only safe when the bucket belongs to ONE caller: the same one whose
  successful request triggers the reset.
  The library is generic (see LIBRARY BOUNDARY): it cannot know what an account,
  a login or a device cookie is.

Options:
  A) Library enforces nothing     - docs warn; the app is responsible
  B) Identities declare "shared"  - library refuses reset_on_success when the
                                    identity is shared; the app declares its identities
  C) Library knows accounts       - built-in ACCOUNT identity, allow list

Pros / Cons:
  Enforce nothing (A)  + Simplest library (how Flask-Limiter / slowapi do it)
                       - Nothing stops a dangerous mistake
  Shared flag (B)      + Library stays domain-free: it only knows "can one value
                         cover many callers?", not why
                       + Safe by default: custom identities are shared unless their
                         author says otherwise -> forgetting gives an error, not a hole
                       + The opt-in is explicit and visible in the app's code
  Knows accounts (C)   - Puts login semantics into a generic package (breaks the
                         library boundary)

DECIDED: B - identities carry a shared flag.
  Meaning of the flag:
    shared=False -> one value identifies exactly ONE caller (the one whose success
                    triggers the reset)
    shared=True  -> one value can cover many different callers
                    (IP, device cookie, tenant / organisation, country, ...)
  Defaults:
    IP       -> shared=True
    Helpers  -> per helper (Decision 15)
    Custom   -> shared=True unless the author sets shared=False
  Composite (IP | X | ...): shared ONLY if ALL parts are shared.
    One non-shared part pins the bucket to a single caller -> reset is safe.
  Validation at startup (policy creation):
    reset_on_success=True and EVERY part of key_by is shared -> error

  Examples:
    key_by=IP                       all shared       -> reset_on_success refused
    key_by=DEVICE (custom, shared)  all shared       -> refused
    key_by=IP | DEVICE              all shared       -> refused
    key_by=USERNAME (shared=False)  not shared       -> allowed
    key_by=IP | USERNAME            one part not shared -> allowed
    key_by=tenant (custom, default) shared           -> refused until shared=False

  Responsibility of the app: set shared=False ONLY for identities whose value
  really identifies one caller. A tenant / organisation id is shared, even though
  it is not an IP.

  Example (app code, not the library):
    USERNAME = Identity.from_body("username", shared=False)   (claimed=True by default, see 14)
    login_ip       = Policy(name="login_ip",       key_by=IP,       ...)
    login_username = Policy(name="login_username", key_by=USERNAME, ..., reset_on_success=True)
```

## DECISION 14: Which identities may carry a lockout?

```text
Problem: a lockout blocks EVERYTHING for one identity value. If anyone can send
  requests that count against SOMEONE ELSE's value, they can lock that person out
  without ever getting in (lockout denial of service):
    attacker: 20 wrong passwords with the typed username "alice" (no access needed)
    -> limit crossed -> Lockout(3600) on alice's bucket
    -> alice's own correct login -> 429 for an hour; the attacker repeats hourly
  The danger is not "shared": a typed username is not shared, but anyone can type it.
  The real property: can a request simply CLAIM the value, with nothing proving it?

Options:
  A) Docs guideline only       - any combination allowed; docs explain the risk
  B) Identities declare "claimed" - library refuses lockouts when the identity is
                                    claimed; the developer declares the flag
  C) Warning at startup        - allowed, but logs a warning

Pros / Cons:
  Guideline (A)  + Simplest
                 - Nothing stops the mistake
  Claimed (B)    + Same pattern as 13E: generic, safe by default, explicit opt-in
                 + Library stays domain-free: it only knows "claimed or proven",
                   not what a login or an account is
                 - A second flag to understand
  Warning (C)    - Warnings get ignored

DECIDED: B - identities carry a claimed flag.
  Meaning:
    claimed=True  -> anyone can produce this value in a request; nothing proves it
                     (a typed username, a body field, a query parameter, a raw header)
    claimed=False -> the value is PROVEN before use: only its real owner can send
                     requests with it (verified user from a token, a secret API key,
                     the connection's IP, proxies resolved by the server, Decision 18)
  Defaults:
    IP       -> claimed=False
    Helpers  -> claimed=True (they only read values, Decision 15); a verified user or
                API key is built with from_argument(..., claimed=False) (Decision 17)
    Custom   -> claimed=True unless the developer sets claimed=False
  Composite: claimed ONLY if ALL parts are claimed.
    One proven part ties the bucket to something an attacker cannot fake:
    IP | <typed username> -> the attacker only fills (attacker-IP, alice);
    alice from her own IP has a different bucket.
  Validation at startup (policy creation):
    on_limit_exceeded is Lockout / RandomLockout / EscalatingLockout
    and EVERY part of key_by is claimed -> error
  Reject is always allowed (it is not a lock: old attempts age out of the window).
    Docs note ("full window" effect): an attacker who keeps sending failures can keep
    a claimed identity's window FULL, so its owner is rejected while the attack goes
    on. Softened by generous limits on claimed identities and by composites with a
    proven part (e.g. IP | username) for the strict limits.

  Responsibility of the developer: set claimed=False ONLY when the value is verified
  before the limiter sees it. The library reads values, it never verifies them;
  a wrong flag cannot be detected by the library.

  The two flags guard different things:
    flag      question it answers                    guards
    shared    can one value cover MANY callers?      reset_on_success (13E)
    claimed   can ANYONE produce this value?         lockouts (14)

    identity                     shared  claimed  reset_on_success  lockout
    IP                           yes     no       refused           allowed
    typed username (custom)      no      yes      allowed           refused
    IP | typed username          no      no       allowed           allowed
    verified user (17)           no      no       allowed           allowed
    tenant (custom, default)     yes     yes      refused           refused

  Example (app code, not the library):
    USERNAME = Identity.from_body("username", shared=False)          (claimed=True by default)
    login_ip       = Policy(name="login_ip",       key_by=IP,       ..., on_limit_exceeded=Lockout(900))
    login_username = Policy(name="login_username", key_by=USERNAME, ..., on_limit_exceeded=Reject(),
                            reset_on_success=True)
    Lockout(...) on login_username -> error at startup (every part claimed)
```

## DECISION 15: Generic identity helpers

```text
Problem: most identities are "a value from the request" (a header, a cookie, a
  parameter, a body field). Every developer writing these resolvers by hand repeats
  the same code and has to pick the safety flags (13E, 14) themselves.
  The library may offer them as long as they stay generic (LIBRARY BOUNDARY):
  they only READ the request, they know nothing about the app.

Options:
  A) Custom resolvers only - every identity written by the developer
  B) Generic helpers       - ready-made factories with safe default flags;
                             custom resolvers still possible

DECIDED: B - generic helpers.
  helper                                   value from                          shared  claimed
  Identity.from_header("X-Api-Key")        a request header                    False   True
  Identity.from_cookie("session")          a cookie                            False   True
  Identity.from_query("client_id")         a query parameter                   True    True
  Identity.from_path("user_id")            a path parameter                    True    True
  Identity.from_body("username")           a field of the validated request    False   True
                                           model (ctx.endpoint_kwargs)
  Identity.from_authorization("Bearer")    the token of Authorization: Bearer  False   True
  Identity.from_authorization("Basic")     the USERNAME part of                False   True
                                           Authorization: Basic
  Identity.from_argument("x", attribute=)  an argument the endpoint already     False   True
                                           received (e.g. from a dependency),
                                           see Decision 17

  Every helper defaults to claimed=True: the library only reads the value, it never
  verifies it (anyone can send "Authorization: Bearer whatever" or
  "Basic alice:wrong"). Query and path values default to shared=True as well
  (anyone can type any value, and many callers may use the same one).
  The developer may override the flags (e.g. claimed=False) only when the value is
  verified before the limiter sees it.

  Missing value (header / cookie / field absent): handled like any missing identity
  part (Decision 9B).

  Note on Bearer tokens: access tokens usually expire and get refreshed, so the
  token STRING changes; a limit keyed by the raw token resets with every refresh.
  For "per logged-in user" limits, the stable value is the user id inside the
  VERIFIED token, which only the app's authentication can provide: use
  from_argument on the verified user the endpoint receives (Decision 17).
```

## DECISION 16: Sync endpoints inside the (async) decorator

```text
Problem: the decorator's wrapper is async (it awaits Redis). The framework sees an
  async function and runs it ON THE EVENT LOOP (the one thread serving all requests).
  If the wrapper calls a SYNC endpoint (def ...) directly, the endpoint's blocking
  work (e.g. sync database calls) also runs on the event loop -> every other request
  waits. Without the decorator, the framework would have run that sync endpoint in a
  thread pool, so the decorator would silently change how the endpoint runs.

Options:
  A) Detect and offload - sync endpoint -> call it via the thread pool
                          (starlette.concurrency.run_in_threadpool, what FastAPI does)
  B) Async only         - refuse sync endpoints at startup
  C) Call directly      - no special handling

Pros / Cons:
  Offload (A)    + Transparent: an endpoint runs exactly as it would without the decorator
                 + Decided once, when the decorator is applied (startup), not per request
  Async only (B) - Forces developers to rewrite endpoints; unfriendly for a library
  Directly (C)   - Silently blocks the server under load

DECIDED: A - detect and offload.
  At decoration time: inspect.iscoroutinefunction(endpoint)
    async endpoint -> wrapper awaits it
    sync endpoint  -> wrapper runs it via run_in_threadpool
  The before-step and after-step (Redis calls) always run in the async wrapper.

  Note (not the library's concern): an ASYNC endpoint that does blocking work inside
  (e.g. sync database calls) still blocks the event loop; the decorator only awaits it
  and can neither cause nor fix that.
```

## DECISION 17: Where does a PROVEN user (or API key) identity come from?

```text
Problem: Decision 9 listed USER and API_KEY as built-ins and Decision 14 marked them
  proven (claimed=False). But the library cannot prove either (LIBRARY BOUNDARY):
    USER    - knowing who the user is needs the APP's authentication (verify the
              token, check the session): its secrets, token format, session store
    API_KEY - the library can READ a key header, not know whether the key is valid;
              anyone can send "X-Api-Key: anything"
  Only IP can be proven by the library itself (the connection, request.client.host,
  with proxies resolved by the server, Decision 18).

Options:
  A) Library verifies             - the library gets the app's auth configuration
  B) App-supplied hook            - one global function, e.g. user_resolver(ctx),
                                    registered in the limiter config; USER calls it
  C) Only IP is built in; the app builds user / key identities from what it has
     ALREADY verified, via a generic helper reading an endpoint argument

Pros / Cons:
  Verifies (A)  - Puts the app's authentication into the library
  Hook (B)      - A hidden global; "proven" depends on what that function does
  Argument (C)  + Library stays generic and honest: verification happens once, in the
                  app, before the limiter runs
                + Works with any auth system (it only reads an argument)
                + Wiring mistakes caught at startup (see below)

DECIDED: C.
  Built-in identities: IP only.
  New helper (Decision 15 table):
    Identity.from_argument(name, attribute=None, shared=False, claimed=True)
      reads ctx.endpoint_kwargs[name] (and .attribute of it, if given)
  A per-user limit (app code):
    CURRENT_USER = Identity.from_argument("current_user", attribute="id",
                                          shared=False, claimed=False)
    @rate_limit(Policy(name="export_user", key_by=CURRENT_USER,
                       rules=[Rule(10, Window.HOUR)]))
    async def export(request: Request,
                     current_user: Annotated[User, Depends(get_current_user)]): ...

  Why it works:
    - The decorator itself cannot use Depends: its arguments are evaluated at
      startup (no request yet), and Depends is only resolved by the framework for
      endpoints and other dependencies (called directly, a function just receives
      the Depends marker object).
    - The ENDPOINT declares the dependency; the framework resolves it per request
      and passes the result to the wrapper in kwargs; the helper reads it from there.
    - Order: the app's auth runs BEFORE the wrapper. An invalid token gets the app's
      401 and never reaches the limiter.
    - claimed=False is the developer's statement that the argument comes from
      verified authentication; the library trusts it, like any flag (14).

  Startup checks (decorator creation, from the endpoint signature):
    - from_argument names a parameter the endpoint does not have -> error
      (a typo or a renamed parameter cannot silently disable a limit)
    - found by NAME, not by type: explicit, and works when two arguments share a type
  Request time:
    - argument is None / attribute missing -> handled as a missing value (9B: 401)

  API keys (app code):
    - if the app validates the key in a dependency: from_argument(<that argument>,
      claimed=False)
    - if not: from_header("X-Api-Key") -> stays claimed=True (only read, not verified)
```

## DECISION 18: How is the client IP resolved?

```text
Problem: IP is the only identity the library proves (Decision 17). Behind a proxy or a
  tunnel, every request arrives from the proxy's address (e.g. 127.0.0.1); the real
  client IP is in a forwarding header. Forwarding headers can be sent by ANYONE, so
  believing them from any peer would let a client fake its IP (dodge limits, frame
  others). They may only be believed from known proxies.

Options:
  A) Library resolves      - own trusted_proxies + header configuration
  B) Endpoint argument     - the app passes the IP: from_argument("client_ip", ...)
  C) request.client.host   - the SERVER resolves proxies before the app sees the
                             request; the library just reads the connection address

Pros / Cons:
  Library (A)   - Duplicates what servers and middleware already do; two places
                  that can disagree about the IP
  Argument (B)  - Every limited endpoint needs a parameter it may not use; the
                  app-wide default policy (usually by IP) would need it everywhere
  Server (C)    + Zero boilerplate; the standard ASGI way
                + One source of truth: the app's own code and the limiter see the
                  same IP
                + Library stays free of proxy and vendor specifics

DECIDED: C - IP = request.client.host.
  The library contains no proxy logic and no global resolver hook.
  Per identity, IP can read the app's own resolved IP instead (Decision 18A).
  Making request.client.host the real client IP is the deployment's job, e.g.:
    uvicorn --proxy-headers --forwarded-allow-ips="<the proxies' addresses>"
    (uvicorn defaults: proxy_headers on, forwarded_allow_ips = 127.0.0.1, i.e. a
     tunnel or proxy on the same machine is already trusted; it reads
     X-Forwarded-For only from those addresses)
    or a proxy-headers middleware.
  An app that wants its own IP logic uses IP.from_argument(...) (Decision 18A), or a
  custom identity with flags it chooses itself.
  Docs note: IP is proven (claimed=False) ONLY if the server's allowed proxy list
  contains just the real proxies; a too-wide list lets clients fake their IP.
  request.client missing (no address known) -> handled as a missing value (9B: 401).
```

## DECISION 18A: Can IP come from an endpoint argument?

```text
Amends Decision 18 (IP = request.client.host only).

Problem: an app may resolve the client IP itself (e.g. a dependency that knows its
  own proxy setup) and want the limiter to use THAT value, while keeping IP's name,
  its "ip" key segment and its flags (shared=True, claimed=False). Writing a full
  custom identity for this loses the IP semantics and repeats code.

DECIDED: IP takes an optional source.
  IP                         -> request.client.host (Decision 18)
  IP.from_argument("x")      -> the endpoint argument "x" (e.g. the app's resolved IP)
  Same identity, same key segment ("ip"), same flags in both forms.

Fallback between the two sources: NONE (always the source that was chosen).
  "Not found" has two cases:
    Endpoint has no parameter "x" (typo, renamed parameter)
      -> known at startup -> ERROR at startup
      Reason: a silent fallback would hide the typo; the app's IP logic would quietly
              not be used.
    Parameter exists, but its value is None / empty for this request
      -> missing value -> 401 (Decision 9B)
      Reason: falling back to request.client.host would, behind a proxy, use the
              PROXY's address (e.g. 127.0.0.1): every such request would share one
              bucket - all blocked together or the limit stops meaning anything per
              client - and silently.

Consequences:
  - Several policies on one endpoint (Decision 11): IP and IP.from_argument(...) are
    the same identity -> both on one endpoint -> error at startup (same keys).
  - claimed=False stays: with from_argument, the app vouches that its resolver
    returns the real client IP (developer's responsibility, as for every flag).
```

## DECISION 19: How is the endpoint part of the key found, and checked at startup?

```text
Problem: every key has an endpoint part, so counts are per endpoint. The decorator
  runs BEFORE the framework attaches the URL:
      @router.post("/login")        <- runs second: gives the function its URL
      @rate_limit(policy)           <- runs first: sees ONLY the function
  The full URL (with router and app prefixes) exists only once the app is assembled.
  So the decorator alone cannot build a URL-based key part, nor check at startup
  that the same URL with the same identity is limited twice (e.g. GET and POST).
  The decorator cannot be placed ABOVE the router decorator: the router registers
  the plain function first and never calls the wrapper -> no limiting at all.

Options:
  A) Key by the function        - module + function name; known at decoration time
  B) Route class                - the router uses a library route class that sees
                                  path + methods when each route is created
  C) Tag + discovery            - the decorator tags the function; a discovery step
                                  at startup finds the tags on the app's routes
  D) Numbers by registration order - in-memory table, smallest keys
  E) Lookup table in Redis      - URL -> small id stored in Redis

Pros / Cons:
  Function (A)    + Nothing to call at startup
                  - No URL-based checks; keys show code names; renaming a function
                    resets its counters
  Route class (B) - Every router must use the class; a forgotten one silently
                    disables limits; ties the library to routing internals
  Discovery (C)   + Real URL templates and methods known at startup -> all checks
                  + Works with plain, nested and factory-built endpoints,
                    add_api_route, bound methods (with unwrapping)
                  - One extra call (limiter.bind(app)); covered by an error if forgotten
  Order (D)       - Numbers differ between instances during a rolling deploy (old and
                    new code side by side) or with conditional / factory routes ->
                    endpoints silently share each other's counters and lockouts
  Redis table (E) - Extra round trip or a lookup inside the script; races when
                    assigning ids; one table key breaks Redis Cluster (8A); opaque keys

DECIDED: C - tag + discovery, endpoint part = short hash of the URL template.

  1. Decoration time (import):
     @rate_limit(...) puts a tag on the wrapper (an attribute, e.g. __rate_limit_id__)
     and records it in the registry of the limiter it was called on (Decision 21):
     tag -> policies / budget, settings.
     Registry holds entries by WEAK reference (a factory called repeatedly does not
     leak memory). The tag is for matching only; it NEVER goes into a Redis key
     (a new tag is made on every start).

  2. Discovery (startup): limiter.bind(app), called once after ALL routers are included.
     For every route of the app, find the tag on route.endpoint, unwrapping in this order
     (with a depth limit):
       - tag directly on the object   (plain function; a function decorated by another
                                       decorator that used functools.wraps, which copies
                                       the tag; a bound method, which forwards attribute
                                       lookups)
       - functools.partial            -> repeat on .func
       - inspect.ismethod(obj)        -> repeat on obj.__func__
       - callable instance            -> repeat on type(obj).__call__
                                         (checked LAST: callable() is True for functions too)
       - otherwise                    -> not a limited endpoint
     A decorator WITHOUT functools.wraps hides the tag; such a decorator also breaks the
     framework's parameter injection, so in practice it cannot go unnoticed.

  3. Endpoint code (the endpoint part of every key):
       first 12 hex characters of SHA-256(route URL template)
       e.g. "/api/auth/login" -> 0601f3f5960a
     - URL TEMPLATE, not the real URL: /users/{user_id} gives ONE code
     - full path including all prefixes; the same function mounted at two paths gets
       two codes
     - NO HTTP method: one code per URL template
     - SHA-256 truncated, same function as identity values (9C, 16 hex there)
     - 12 hex = 48 bits: ~1 in 560 million chance of any collision among 1,000 endpoints
     - computed once at bind, kept in memory; logged once as a table
       ("0601f3f5960a = /api/auth/login") for debugging
     Rejected for the endpoint part: order-based numbers (D) and a Redis table (E).

  4. Startup checks (in bind, error -> the app does not start):
     - the same URL template + the same identity limited twice (e.g. GET and POST on
       one URL with policies by IP) -> error
     - two different URL templates producing the same 12-hex code -> error
     - a decorated function (tag in the registry) not found in the app's routes -> error
     - checks look only at THIS app's routes

  5. Request time:
     - a limited endpoint called while the limiter was never bound -> error
       ("rate limiter not initialised")
     - a route added AFTER bind (dynamic registration): the wrapper validates its own
       route on its first request (from the request's matched route)

  6. Decided after review:
     - scope= (renaming an endpoint's key part): DROPPED.
       The endpoint code is already short and stable; sharing is what budgets are for.
     - bind(app, strict=False): ADDED. Switches off ONLY the "decorated but not routed"
       check, for apps that include only some routers on purpose (e.g. tests).
       Default strict=True. Duplicate and code-collision checks always run.
```

## DECISION 20: Limiter setup, the 429 response, script reload, reset, v1 scope

### 20A: How is the limiter created?

```text
  limiter = RateLimiter(redis=<async Redis client>, prefix="rl",
                        default_policy=<Policy used by @rate_limit()>)
  The limiter's defaults (prefix, default policy) are part of initialisation.
  Created at import time, so routers can use @limiter.rate_limit(...) (Decision 21).
  Then, once all routers are included: limiter.bind(app) (Decision 19).
```

## DECISION 21: Where do the decorators live?

```text
Problem: the decorator records each endpoint in "the limiter's registry" (Decision 19),
  and @rate_limit() needs the default policy (Decision 20A). The decorator must reach
  ONE limiter, at import time.

Options:
  A) Methods of the limiter  - @limiter.rate_limit(...), @limiter.shared_rate_limit(...)
  B) Module-level functions  - from fastapi_heimdall import rate_limit; a global registry
  C) Hybrid                  - limiter created at import WITHOUT Redis; Redis attached
                               later, e.g. limiter.init(redis) in lifespan

Pros / Cons:
  Methods (A)      + Registry, budget names, default policy live on one instance
                   + No global state; two limiters in one process stay separate
                   + Same pattern as established libraries (slowapi: @limiter.limit)
                   - Routers import the app's limiter object
                     (cheap: the async Redis client connects only on its first command)
  Module-level (B) + Routers do not depend on the app's limiter object
                   - Hidden global registry; two limiters in one process are ambiguous
                   - Default policy known only at bind
  Hybrid (C)       + Redis client created where the app manages its lifecycle
                   - A third "not initialised" state to check at request time

DECIDED: A - methods of the limiter.
  limiter = RateLimiter(redis=..., prefix="rl", default_policy=...)     (app code)
  @router.post("/login")
  @limiter.rate_limit(login_ip, login_username)
  async def login(...): ...

  @router.post("/forgot-password")
  @limiter.shared_rate_limit(auth)
  async def forgot_password(...): ...

  limiter.bind(app)                         (after all routers are included)
  Elsewhere in this document "@rate_limit" is short for @limiter.rate_limit.
```

### 20B: What does a rejected request look like?

```text
  Status: 429 Too Many Requests.
  Body in the app's usual error shape:
    {"error": "rate_limited",
     "error_description": "Too many attempts. Please try again later.",
     "retry_after": 120}                       <- only when reported
  Header: Retry-After: 120                      <- only when reported
  Reasons:
    - Retry-After is the HTTP standard (RFC 9110): HTTP clients with retry support,
      proxies and CDNs read the header, never the JSON body
    - the body field is easy for the app's own frontend to read
  Rule: header and body field are ALWAYS both present or both absent, following
    report_retry_after (10A) and the several-policies rule (Decision 11: the longest
    reported lockout). A plain Reject reports neither.
  error_description never reveals which policy, identity or limit was hit.
```

### 20C: What if Redis no longer knows the script (NOSCRIPT)?

```text
  Happens after a Redis restart or a script-cache flush.
  EVALSHA -> NOSCRIPT -> load the SAME script again (SCRIPT LOAD) -> retry once.
  Second failure -> handled like any script failure:
    before-step: on_cache_failure (Decision 2 / 11)
    after-step:  best effort (Decision 13D)
```

### 20D: How are all limiter entries reset?

```text
Options:
  A) flush parameter on initialisation - RateLimiter(..., flush=True) deletes every
                                         key with the prefix when the limiter is created
  B) Separate method                   - limiter.flush(), called deliberately
  C) A, refused outside development

Pros / Cons:
  On init (A)   - Runs on EVERY process start: with several instances (or one restart)
                  every starting instance wipes everyone's counters and lockouts
                - An attacker's lockout disappears with every deploy or restart
                - Two apps sharing one Redis and prefix wipe each other's limits
                - Deleting many keys slows down startup
  Method (B)    + Reset is a deliberate action, never a side effect of starting
                + Usable from tests, development, an admin command or an emergency
  Refused (C)   - Needs an environment setting inside the library

DECIDED: B - limiter.flush().
  Deletes every key with the limiter's prefix, using SCAN + UNLINK in batches
  (never KEYS, which blocks Redis).
  Docs note: flush affects every instance and every app sharing the same Redis and
  prefix (all counters AND all lockouts are gone).
```

### 20E: v1 scope

```text
  Built in v1:   Reject, Lockout, RandomLockout.
  Built later:   EscalatingLockout (fully designed in 10B and 12; the script flow of
                 Decision 11 already has its branch, so adding it changes no other part).
```
