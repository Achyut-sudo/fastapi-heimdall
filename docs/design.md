# FASTAPI-HEIMDALL - REDIS RATE LIMITER: DESIGN DECISIONS (VERSION 2)

```text
Package: fastapi-heimdall (install) / fastapi_heimdall (import). FastAPI / Starlette + Redis 6.2+ (71).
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
            Targets FastAPI / Starlette + Redis 6.2+ (Decision 71).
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
                      discovery step (bind, now fastapi_heimdall.bind(app): 58A, 64)
                      at startup; no HTTP method in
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
                      Reject, Lockout, RandomLockout and EscalatingLockout (20E, revised).
  Updated for 20    - Decisions 8, 10, 10A.
  Decision 16 (new) - the decorator wraps async AND sync endpoints; sync ones run in a
                      thread pool, exactly as the framework would run them.
  Decision 21 (new) - the decorators are methods of the limiter: @limiter.rate_limit(...)
                      and @limiter.shared_rate_limit(...); registry, budget names and
                      default policy live on the limiter instance; no global state.
                      "@rate_limit" elsewhere in this document is short for
                      @limiter.rate_limit.
  Updated for 21    - Core concepts (Decorator), Decisions 6B, 6C, 19, 20A.
  Decision 22 (new) - the wrapper gets the Request through a hidden parameter added to
                      its signature when the endpoint has none; an endpoint's own
                      Request parameter is reused; the endpoint never sees the hidden one.
  Updated for 22    - Decisions 9A, 17.
  Decision 23 (new) - outcome detection: returned Response -> HTTPException -> status
                      set on the injected Response (hidden parameter, as in 22) ->
                      the matched route's status_code -> 200.
  Updated for 23    - Decisions 13B, 13D, 22.
  Decision 24 (new) - exceptions the app turns into a 4xx: a library OUTCOME MIDDLEWARE,
                      installed by bind, reads the FINAL response status and runs the
                      after-phase; the wrapper hands it the request uuid and exact keys
                      through the ASGI scope; supersedes Decision 23 (no hidden Response).
  Updated for 24    - Decisions 4, 8, 13B, 13D, 19, 22, 23 (marked superseded).
  Decision 25 (new) - 429 and 401 are library exceptions (RateLimitedError, MissingIdentity);
                      bind installs default handlers (20B shape) unless the app has
                      registered its own handler for that exception class.
  Updated for 25    - Decisions 9B, 20B.
  Decision 26 (new) - count / failure_statuses (and reset_on_success) of a shared limit
                      live on the Budget, not on @limiter.shared_rate_limit.
  Updated for 26    - Decisions 6A, 6C, 13B.
  Decision 27 (new) - default_policy is optional; @limiter.rate_limit() without one
                      -> error when the decorator is applied (import time).
  Updated for 27    - Decisions 3, 20A.
  Decision 28 (new) - each on_limit_exceeded object builds its own script arguments
                      (script_args()); the script has generic branches reject /
                      lockout(duration) / escalate(...), not one per class.
  Updated for 28    - Decisions 8, 10.
  Decision 29 (new) - EscalatingLockout(base, mode, max, max_jitter, reset_after): the mode
                      object (LinearLockoutMode(step) | ExponentialLockoutMode(factor)) turns base / max into
                      a list of steps once, in Python; the script picks
                      steps[min(strike, #steps)]; at most 20 steps.
  Updated for 29    - Decisions 8, 10, 10B, 12.
  Decision 30 (new) - script arguments: one JSON object per policy, a list of them as
                      ARGV; branch names reject / lockout / escalate; every lockout
                      sends a durations list; max_jitter in [0, 0.5]; EscalatingLockout
                      moves into v1; escalation limited to 20 steps (Decision 29).
  Updated for 30    - Decisions 10, 10A, 10B, 20, 20E, 28, 29.
  Decision 31 (new) - IdentityContext has no policy_name: identity resolution is
                      policy-agnostic; one context per request, shared by all policies.
  Updated for 31    - Decision 9A.
  Decision 32 (new) - request id = secrets.token_urlsafe(16) (later revised to
                      uuid7().hex, see "Updated (request id)"): 128 random bits in 22
                      bytes (base64url); fixed by the library, not configurable.
  Updated for 32    - Decisions 5C, 24.
  Decision 33 (new) - identity internals: Identity = sorted tuple of internal components
                      of three kinds (request_based / argument_based / custom); value
                      hashed as kind[name]value joined by ":" (revised by 48:
                      key part <code>[name]|..., hash over <length>[<value>] joined
                      by "|"); compared by component
                      names; library-generated helper names; reserved names for custom;
                      custom resolver rules; only Identity is public and pipeable.
  Updated for 33    - Decisions 9, 9B, 9D, 11, 15, 18A.
  Decision 34 (new) - from_path reads the RAW path value (validated value: from_argument);
                      from_body dropped; from_model(field, model=M) finds the ONE endpoint
                      argument whose type is exactly M; name model.<Model>.<field>; new kind
                      model_based; from_argument gains an optional argument_type check.
  Updated for 34    - Decisions 9, 15, 17, 33B.
  Decision 35 (new) - from_argument reads a WHOLE endpoint argument; the attribute
                      parameter is removed (objects: from_model or a custom identity).
  Updated for 35    - Decisions 9, 15, 17, 34.
  Decision 36 (new) - one list of supported identity value types (str, int not bool,
                      UUID, StrEnum, IntEnum) in IdentityConstants; checked for values,
                      annotations, argument_type and field_type; IP values must be str and
                      a valid IP address.
  Updated for 36    - Decisions 9B, 18, 18A, 33E.
  Decision 37 (new) - rule shortcuts MinuteRule(n) / HourRule(n) / DayRule(n): a Rule with
                      its window fixed; resolvers are built by the Identity factories and
                      injected into components (not built by the components).
  Updated for 37    - Decisions 5D, 33.
  Decision 38 (new) - Policy(name, key_by, *rules, on_limit_exceeded=Reject(),
                      on_cache_failure=FAIL_CLOSED, reset_on_success=False); name checked
                      like identity names; rules returned in minute/hour/day order; four
                      policy errors.
  Updated for 38    - Decisions 5A, 11, 13E, 14, 17.
  Decision 39 (new) - a budget is a named PolicySet: Budget(name, *policies, count,
                      failure_statuses); PolicySet checks at least one policy, all Policy,
                      names unique, then identities unique; failure_statuses 4xx only.
                      Updated: PolicySet also checks the count cap and key clashes
                      (42), and stores its policies sorted by identity (kind order,
                      then name); failure_statuses are checked by a shared
                      validate_failure_statuses (also used by the decorator).
  Updated for 39    - Core concepts, Decisions 6A, 11, 26.
  Decision 40 (new) - components compared by the source of their value (custom: by
                      name + resolver, revised); identities by class + components; components ordered
                      by kind then name; | checks count cap, then names, then
                      components; IP and IP.from_argument are different identities.
                      Revised: custom components compare class + name + resolver, so
                      Identity("id1", f) and Identity("id2", f) are different; the
                      same-keys case is left to the (kind, name) check of Decision 42.
  Updated for 40    - Decisions 9D, 11, 18A, 33A, 33C, 33D, 41.
  Decision 41 (new) - the name of a custom identity stays mandatory: it keeps keys
                      independent of how the resolver is named or where it lives.
  Updated for 41    - (none; confirms Decisions 9, 33D, 33E)
  Decision 42 (new) - keys stay identity-based (no policy name, no index); PolicySet
                      also refuses two identities with the same (kind, name) tuple; the
                      policy name becomes optional: Policy(key_by, *rules, name=None, ...)
                      defaulting to key_by.name.
  Updated for 42    - Decisions 5A, 6A, 11, 13E, 14, 17, 38A, 38C, 39A.
  Decision 43 (new) - an endpoint joins a budget only by the Budget OBJECT
                      (@limiter.shared_rate_limit(budget)), never by a name string; the
                      budget name stays mandatory and user-given (it is in the key);
                      names are unique per limiter (6B). Same name, another object
                      -> DuplicateBudgetNameError, even if identical (43C).
  Updated for 43    - Decision 6B.
  Decision 44 (new) - budgets register with the limiter automatically when a decorator
                      uses them (preferred); limiter.add_budget(budget) also registers
                      (idempotent for the same object); limiter.get_budget(name) looks
                      one up (UnknownBudgetError, a KeyError); bind logs a warning for
                      registered budgets no endpoint uses. Decorator stays object-only.
  Updated for 44    - Decisions 6B, 43A.
  Decision 45 (new) - unlock (after v1): limiter.unlock_endpoint(route_template, values)
                      and limiter.unlock_budget(budget, values) - a Python call, no
                      library route; unlocks every policy whose identity the values
                      fully cover; nothing covered -> error, never "unlock all".
  Decision 46 (new) - no public object for endpoint limits: @limiter.rate_limit(
                      *policies, count=..., failure_statuses=...) stays as it is.
  Decision 47 (new) - exempt: a predicate that makes a request skip the whole limit;
                      limiter-wide default (RateLimiter(exempt=...)) and per decorator
                      (rate_limit and shared_rate_limit); None inherits, a function
                      replaces, False exempts nobody; not on Policy or Budget.
  Updated for 47    - Decisions 6C, 26.
  Decision 48 (new) - every hashed value carries its length: <length>[<value>],
                      values joined by "|"; the readable part of the key is
                      <kind code>[name]|... (r/a/m/c, precomputed per identity);
                      RateLimiter(long_keys=True) uses full kind words instead.
  Updated for 48    - Decisions 9D, 33 (33C).
  Decision 49 (new) - internal limit objects: the decorators create an _EndpointLimit or
                      a _SharedLimit (common base _Limit) and tag the function with it
                      (inject_self, stacking guard); a limit holds many _Route
                      (template + method); bind fills and freezes them
                      (UnboundEndpointError; bind(app, strict=...)); not public.
  Decision 50 (new) - KeySettings(prefix, long_keys): the Redis / key
                      settings of a limiter, one frozen object passed to keys.py.
  Decision 51 (new) - logging: LogSettings(logger_name, log_values, log_hash_values);
                      values in logs off by default; with log_values=True,
                      log_hash_values must be given (True hashed, False raw);
                      logger_name None ->
                      "fastapi_heimdall", False -> off, a str -> that stdlib logger;
                      the library never configures logging; one finished string per call.
                      RateLimiter does not take log_values / log_hash_values until
                      the DEBUG logging exists (they stay in LogSettings).
  Updated (scope)   - the budget scope is budget[<name>] (no ":" inside a section);
                      Decisions 6, 6A, 8A, 39B, 43, 45C, 49.
  Decision 52 (new) - one root exception: every error the library raises subclasses
                      HeimdallError (with HeimdallTypeError / HeimdallValueError /
                      HeimdallRuntimeError for the built-in categories).
  Decision 53 (new) - public API grouped by namespace: each public name has ONE path
                      (fastapi_heimdall.actions / .identity / .rules / .policy /
                      .budget / .settings / .errors); the root exports only
                      RateLimiter (once it exists).
  Decision 54 (new) - pluggable storage: RateLimiter(storage=...) takes any object
                      implementing the Storage interface (high-level, atomic
                      operations); v1 ships RedisStorage and InMemoryStorage.
  Updated for 54    - Decision 20A.
  Decision 55 (new) - non-public attributes and methods use ONE leading underscore;
                      classes not meant for subclassing are marked @typing.final.
                      Refactor parked until the non-Redis core is stable.
  Decision 56 (new) - RateLimiter(storage, prefix, *, default_policy,
                      default_budget, exempt, long_keys, logger_name): flat
                      settings (KeySettings /
                      LogSettings built inside); shared_rate_limit() without a
                      budget uses default_budget.
  Updated for 56    - Decisions 6C, 20A, 47, 50, 51.
  Decision 57 (new) - binding is explicit: limiter.bind(app, strict=False) per
                      limiter; no library-wide bind; an endpoint of a limiter that
                      was never bound fails loudly on its first request.
  Decision 58 (new) - bind is one library-level call per app,
                      fastapi_heimdall.bind(app, strict=True): one walk over the
                      app's routes binds every tagged endpoint of every limiter;
                      strict defaults to True; under one prefix a budget name may be
                      shared only through the SAME Budget object (storages are never
                      compared); limiter.disable() / enable() switch a limiter off/on.
  Updated for 58    - Decisions 54, 57.
  Decision 59 (new) - PLANNED storage layout (to be discussed with the storage code):
                      one sorted set per rule key instead of hashes with HEXPIRE;
                      expired entries removed by score; TTL refreshed to the window
                      on every write; Redis 7.4+ no longer needed.
  Decision 60 (new) - the limiter hands the storage PLAIN DATA (RuleCheck, ActionCheck,
                      PolicyCheck), never Policy objects; randomness is drawn by the
                      limiter; settle replaces refund + reset (one atomic call).
  Updated for 60    - Decisions 13D, 54.
  Decision 61 (new) - the checks live in checks.py and are named "...Check"; one class
                      per rule window and per action kind; PolicyCheck holds the
                      policy's PolicyKeys and hands out keys by reference;
                      PolicyCheck.new builds a check.
  Updated for 61    - Decision 60.
  Decision 62 (new) - endpoint templates are always hashed in keys, budget names stay
                      readable; the scope comes from limit.scope_value(route);
                      long_keys never changes the scope.
  Updated for 62    - Decision 50.
  Decision 63 (new) - only Storage (a Protocol) and the error classes are open for
                      subclassing; every other class is @typing.final, opened later
                      only when needed.
  Updated for 63    - Decision 55.
  Updated (request id) - uuid7().hex replaces secrets.token_urlsafe(16); Decisions 5C,
                      24, 32, 60.
  Decision 64 (new) - bind(app) only prepares the app; binding runs at startup
                      (lifespan) or on the first request; one walk finds every endpoint
                      on every FastAPI version, in Starlette's matching order; a request
                      finds its full path through its route object; one route under two
                      paths is a bind problem.
  Updated for 64    - Decisions 24, 58A, 58D.
  Decision 65 (new) - InMemoryStorage: one OrderedDict per rule key, time.monotonic
                      (not configurable), atomic by having no await, lazy expiry;
                      checks return one PolicyCheckResult per policy, and retry_after
                      is computed from them; PolicyCheck carries the policy name.
  Updated for 65    - Decisions 54, 60, 61.
  Decision 66 (new) - binding copies the main app's RateLimitedError / MissingIdentity
                      handlers into every mounted app that has none, after the strict
                      check; a main app without them, or a mounted app that already
                      started, is a bind problem.
  Updated for 66    - Decision 25 (bind installs the defaults at the call line).
  Decision 67 (new) - rate limits on FastAPI routes only (v1): a rate-limited endpoint
                      on a plain Starlette Route is refused at bind, always as an
                      error; untagged Starlette routes stay allowed.
  Updated for 67    - Decisions 58A, 64B.
  Decision 68 (new) - storage failures: storages raise StorageUnavailableError for
                      real outages only; FAIL_CLOSED -> 503 (a default handler),
                      FAIL_OPEN -> allowed unrecorded; a warning either way.
  Updated for 68    - Decisions 2, 25, 60, 66.
  Decision 69 (new) - the hash tag is the scope only: <prefix>:{<scope>}:<key part>:
                      <hash>:<suffix>, so all keys of one request share one Redis
                      Cluster slot and one script stays all-or-nothing.
  Updated for 69    - Decisions 8A, 11, 62.
  Decision 70 (new) - the key prefix is required (RateLimiter(storage, prefix) and KeySettings), so two
                      services sharing one Redis cannot share counters by accident.
  Updated for 70    - Decisions 20A, 50, 56A.
  Decision 71 (new) - RedisStorage: one Lua script per check (sorted sets, Redis TIME,
                      milliseconds), a second for settle; StorageUnavailableError for
                      outages (76); Redis 6.2+.
  Updated for 71    - Decisions 20C, 54, 59 (planned -> decided), the Redis version.
  Decision 72 (new) - RateLimitInfo: an endpoint parameter annotated RateLimitInfo | None
                      receives the request's per-rule usage (tightest first), or None
                      when nothing was checked; the library never adds headers.
  Updated for 72    - Decisions 61 (parked -> decided), 65E (reset_after naming closed).
  Decision 73 (new) - hash_value removed: identity values are always hashed; raw values
                      return as a new setting once their encoding is designed.
  Updated for 73    - Decisions 50, 51, 56, 69.
  Decision 74 (new) - the endpoint scope includes the HTTP method: METHOD[/template],
                      validated, then hashed; budgets are unchanged.
  Updated for 74    - Decisions 5D (key notes), 19, 45B, 62.
  Decision 75 (new) - Python 3.14+ for 0.1.0; 3.13 support planned for the next version
                      (from __future__ import annotations, uuid4 for request ids).
  Decision 76 (new) - which Redis errors are outages: connection, timeout, failover,
                      cluster down, out of memory -> StorageUnavailableError; a wrong
                      password / ACL is raised as a configuration error.
  Updated for 76    - Decisions 68, 71.
```

## CORE CONCEPTS

```text
Rule     = one limit, a pure filter. Has: limit, window. No identity.
           Example: 5 requests per minute.
Policy   = a set of rules + how to apply them.
           Has: name, key_by (Identity), rules, on_cache_failure, on_limit_exceeded.
           Example: login_protection = key_by IP, rules [5/min, 20/hour], Lockout(900)
Budget   = a named set of policies (a PolicySet) shared by several endpoints: all of
           them read and write the same counters (Decision 39).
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
  How a failure is recognised and answered (FAIL_CLOSED -> 503, FAIL_OPEN -> allowed
  unrecorded, a warning either way): Decision 68.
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
                                     (none configured -> error at import, Decision 27)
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
  Note (Decision 24): bind adds one middleware, but it limits nothing; it only reads the
  final status of requests a decorated endpoint marked. Undecorated routes are untouched.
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
  Written as Policy(key_by, *rules, name=None, ...) (Decisions 38, 42)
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
  C) Unique id (UUID or timestamp + random; format decided later:
     uuid7().hex, see Decision 32)

Pros / Cons:
  HLEN + 1   - BUG: old fields expire, HLEN drops, the new name collides with a
               live field, HSET overwrites instead of adding -> undercount
               Example: {1,2,3} -> "1" expires -> HLEN=2 -> writes "3" again -> count stays 2
  max + 1    - Hash doesn't track its max; must read all fields (slow)
             - Two instances can read the same max and write the same name -> collision
  Unique id  + No reads needed, no collisions (chances per format: Decision 32)
             + Names carry no meaning; only HLEN matters

DECIDED: Unique id.
  One id per request, shared by every rule hash of every policy of the decorator.
  It also lets the after-phase take exactly this request back (refund, Decision 13).
  Format: uuid7().hex (Decision 32, revised). "uuid" / "request uuid" elsewhere in this
  document means this id.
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
  Shortcuts: MinuteRule(n), HourRule(n), DayRule(n) = Rule(n, <that window>) (Decision 37)

Key layout: final format in 8A (hash tags), 9C (hashed identity value) and 19
(endpoint code).
    <prefix>:{<endpoint_code>}:<identity_type>:<identity_value>:<window_name> -> HASH
  (layout REVISED by Decision 69: the scope is the hash tag)
    <endpoint_code> = first 12 hex of SHA-256(route URL template), see Decision 19
    e.g. /api/auth/login -> 0601f3f5960a
    rl:{0601f3f5960a}:ip:<hash>:minute  -> { <uuid>: "", ... }  field TTL 60s
    rl:{0601f3f5960a}:ip:<hash>:hour    -> { <uuid>: "", ... }  field TTL 3600s
    rl:{0601f3f5960a}:ip:<hash>:day     -> { <uuid>: "", ... }  field TTL 86400s
  why {} ? use {} around the important identifier section to resolve the keys to the redis  ndoe in case of redis cluster   

Notes:
  - Redis has no nesting: these are independent top-level keys sharing a prefix
  - No parent key; each hash is deleted on its own when its last field expires
  - Including the endpoint code in the key means counts are per endpoint (see Decision 6);
    one code per HTTP method and URL template (see Decisions 19, 74)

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
  Per endpoint key: rl:{<endpoint_code>}:<identity_type>:<hash>:<window>  (code: Decision 19)
  Budget key:       rl:{budget[<budget_name>]}:<identity_type>:<hash>:<window>
  (layout REVISED by Decision 69: the scope is the hash tag)
  REVISED (Decision 49): the budget scope is written budget[<name>], never
  budget:<name> - ":" only separates the key's sections, never parts inside one.
  The brackets cannot occur in an endpoint code (hex) or a budget name (check_name),
  so a budget scope can never equal an endpoint scope.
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
                      rl:budget[auth]:user:..., not rl:budget[auth]:ip:...

DECIDED: Budget owns the policy.
  REVISED by Decision 39: a budget owns a fixed SET of policies (one or more, each with
  its own identity). The reasoning above still holds: the budget still means exactly one
  thing, now one set of limits; endpoints only join, they never bring policies.
  Budget = name + policies (a PolicySet) + count + failure_statuses (Decisions 26, 39)
  Example:
    auth_ip   = Policy(IP, MinuteRule(5), HourRule(20))
    auth_user = Policy(USERNAME, HourRule(20))
    auth      = Budget("auth", auth_ip, auth_user,
                       count=CountMode.FAILURES, failure_statuses={401})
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
  Decision 43: budgets are joined by object, never by name; the name is mandatory.
  Decision 44: registration is automatic in the decorator, or explicit with
  limiter.add_budget(budget); limiter.get_budget(name) looks a budget up.
  Two limiters on the same Redis and the same key prefix cannot see each other's
  registries: a budget name used by both would share keys - the prefix separates them.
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
  shared_rate_limit takes only the budget; how it counts is part of the Budget
  (Decision 26).
  Revised by Decision 47: both decorators also take exempt=... (who is limited is
  endpoint logic); shared_rate_limit still takes no counting arguments.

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
  REVISED by Decision 56: @limiter.shared_rate_limit() with no budget uses the
  limiter's default_budget; without one it is an error at decoration.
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
         (a durations list for every lockout: [duration] for Lockout/Random, the
         jittered steps for Escalating, plus reset_after for Escalating, Decisions
         29, 30A); one request uuid for the whole call
         Each on_limit_exceeded object builds its own part (Decision 28).
  Logic: see "Full script flow" in Decision 11.
  - UUID and all random numbers generated in Python and passed in
    (script stays deterministic)
  - Load once, call via EVALSHA (Redis caches the script by its hash)
  - NOSCRIPT (Redis restarted / flushed its script cache) -> load the SAME script
    again and retry once (Decision 20)
  - Script call fails (Redis down / error) -> apply on_cache_failure
    (several policies: FAIL_CLOSED wins, see Decision 11)
  - A second, separate atomic call runs AFTER the response is sent, from the outcome
    middleware (refund / reset, Decisions 13, 24); on_cache_failure does not apply to
    it (best effort).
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

DECIDED: Hash tags from day one. (REVISED by Decision 69: the tag holds the SCOPE
  only, so every key of one request - all its policies - shares one slot.)
  Per endpoint: <prefix>:{<endpoint_code>}:<key part>:<hash>:<suffix>
  Budget:       <prefix>:{budget[<budget_name>]}:<key part>:<hash>:<suffix>
  Example (endpoint code of /api/auth/login, Decision 19; key part 48B):
    rl:{0601f3f5960a}:r[ip]:9f86d081884c7d65:minute
    rl:{0601f3f5960a}:r[ip]:9f86d081884c7d65:hour
    rl:{0601f3f5960a}:r[ip]:9f86d081884c7d65:day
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
                from_path(...), from_model(...), from_authorization(...),
                from_argument(...)                                   (Decisions 15, 17)
                e.g. a verified user id: Identity.from_argument("user_id",
                shared=False, claimed=False)
    Custom:     Identity(name="tenant", resolver=my_fn)
                  -> shared=True, claimed=True (defaults: safe)
                Identity.from_model("username", model=LoginRequest, shared=False)
                  -> explicit opt-in to not shared; still claimed=True
  Key building just calls each part's resolver; no special case for custom.
  Names are unique: the reserved name (ip) and duplicates rejected at startup.
  Internals (Decision 33): an Identity holds internal components of three kinds
  (request_based, argument_based, custom); only Identity is public.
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
    request          Starlette Request (escape hatch); always available, even if the
                     endpoint declares no Request parameter (Decision 22)
    route_path       route TEMPLATE, e.g. /users/{user_id} (not the real URL)
    method           e.g. POST
    client_ip        request.client.host: proxy headers are resolved by the server
                     before the app sees the request (Decision 18); resolvers must not
                     parse X-Forwarded-For themselves - classic security bug
    path_params      e.g. {"user_id": "42"}
    headers
    endpoint_kwargs  resolved endpoint arguments, INCLUDING the validated
                     request model, e.g. ctx.endpoint_kwargs["body"].username
  (policy_name removed, Decision 31: an identity is policy-agnostic, so the context is
   built ONCE per request and shared by every policy of the endpoint)
  Note: decorator wraps the endpoint, so FastAPI has already parsed and
        validated the body -> no re-reading of the request body.
        Trade-off: limit checked AFTER validation; malformed requests never count.
  Sync only (see 47): an async resolver (async def, or an object whose __call__ is
  async) is refused when the Identity is created (InvalidIdentityResolverError); a
  resolver that still returns an awaitable gets it closed and the request answered
  with IdentityResolverError (500). Async lookups belong in a FastAPI dependency,
  read with Identity.from_argument.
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
  Refined (Decision 33): a custom resolver must take exactly one parameter (checked at
  creation); values of the supported types (Decision 36) are accepted and turned into
  str; None or
  "" -> 500; a custom resolver that raises MissingIdentity itself gives a 401.
  Raised as the library exception MissingIdentity; default handler -> 401, the app may
  register its own (Decision 25).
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
  Example: rl:{0601f3f5960a}:user:9f86d081884c7d65:minute   (layout: Decision 69)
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
  Key: rl:{<endpoint_code>}:ip|tenant|user:<hash>:<window>   (layout: Decision 69)
  Rules:
    - Parts sorted by KIND (request_based, argument_based, model_based, custom), then
      by NAME, when building the key (Decision 40)
      -> IP|tenant and tenant|IP give the same key
    - Key part (readable): every component as <kind code>[<name>], in that order,
      joined by "|", e.g. r[ip]|m[model.LoginRequest.username]   (Decision 48)
    - Hashed: only the values, each as <length>[<value>], in that order, joined by
      "|", e.g. "7[1.2.3.4]|5[alice]"   (Decisions 33, 40, 48)
      (naive concat collides: "1.2.3.4"+"15" == "1.2.3.41"+"5"; the per-value
       length marks where every value ends, so no two value tuples give the same
       string - 48)
    - Key segment = component names joined by "|" (no spaces), in the same order,
      e.g. ip|model.LoginRequest.username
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
    EscalatingLockout(base, mode, max, max_jitter, reset_after,  (mode: Decision 29)
                      report_retry_after=True)
  All lockout types respond 429 (response format: Decision 20).
  v1 builds all four: Reject, Lockout, RandomLockout and EscalatingLockout
  (Decision 20E, revised).
  Each value builds its own script arguments (script_args(), Decision 28).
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
    False -> omitted (hides unlock time; with RandomLockout / max_jitter the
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
  REVISED by Decision 29: a mode object (Linear / Exponential) builds the list of
  steps in Python; the script uses the list. ExponentialLockoutMode(2) gives the same durations
  as this formula with factor 2.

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

Jitter (Decision 29):
  Python, per call: durations[i] = max(1, min(round(steps[i] x m), max)),
                    m = uniform(1 - max_jitter, 1 + max_jitter)
  Jitter applied BEFORE the clamp, so max is a true ceiling.
  Python passes the jittered durations list; the script only picks
  durations[min(strike, #durations)], because the strike count lives in Redis.

Example (base=60, mode=ExponentialLockoutMode(2), max=480, reset_after=3600):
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
  - base > 0, base <= max; mode rules and the 20-step limit: Decision 29
  - reset_after > 0 (forgiveness starts after the lock ends, see Decision 12)
  - max_jitter between 0 and 0.5 (e.g. 0.1 = ±10%); jitter is small noise: at 1 the
    multiplier could reach 0 and the lock would vanish (Decision 30)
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
  The policies of one endpoint, and of one budget, form a PolicySet (Decision 39),
  which enforces the different-identity rule below.

  Example:
    USERNAME = Identity.from_model("username", model=LoginRequest, shared=False)      (app code)
    login_ip       = Policy(IP, MinuteRule(5), HourRule(20),
                            on_limit_exceeded=Lockout(900))
    login_username = Policy(USERNAME, HourRule(20),
                            on_limit_exceeded=Reject())
    @rate_limit(login_ip, login_username)

Validation at startup (decorator creation):
  Every policy on one endpoint must have a DIFFERENT identity, whatever its rules.
  Same identity twice -> error at startup.
  How identities are compared (Decision 40): by class and their sorted components,
  where a component is compared by the SOURCE of its value.
    IP vs IP.from_argument(...)     different sources (connection vs argument)
                                    -> different identities, allowed (18A, revised)
    from_header("X-Api-Key") twice  same source "header.x-api-key" -> SAME -> clash
    from_header("X-Api-Key") vs from_cookie("session")      -> different, allowed
    Custom                          by its name AND its resolver function:
                                    Identity("id1", f) vs ("id2", f) -> different, allowed
                                    Identity("t", f) vs ("t", g)  -> different, but the
                                    same keys -> refused by the (kind, name) check (42)
    Composite                       sorted tuple of components (order-independent)
                                    IP|user == user|IP -> clash; IP vs IP|user -> allowed
  One name = one definition across the limiter is the registry's check (Decision 9).
  Reason: one identity per policy per endpoint keeps every key unique:
    rl:{<endpoint_code>}:<identity>:<hash>:<window>    rule hashes
    rl:{<endpoint_code>}:<identity>:<hash>:lockout     lockout key
    rl:{<endpoint_code>}:<identity>:<hash>:strikes     strikes key
  (layout REVISED by Decision 69: the scope is the hash tag)
  -> no policy name needed in any key; key layout of 8A / 10 unchanged.
  Kept by Decision 42: keys stay identity-based; since identities are compared by
  source (40), PolicySet also refuses two identities with the same (kind, name) tuple,
  which would otherwise write the same keys.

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

Redis Cluster note (DECIDED in Decision 69):
  The hash tag holds the scope only (the endpoint code or budget[<name>]), which
  every policy of a request shares; so all keys of one request sit in one slot and
  ONE script keeps the flow above all-or-nothing in Redis Cluster too.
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
    strikes + 1 (capped at the number of steps)
    duration = durations[min(strike, #durations)]   (jitter applied in Python, Decision 29)
    SET lockout key, TTL = duration
    strikes TTL = duration + reset_after
  Unchanged:
    - Hammering during a lock adds no strike and does NOT refresh the strikes TTL
      (Decision 10, step 1) -> probation simply starts when the lock ends
    - Retry-After stays the lockout key's remaining TTL; strikes are never reported
    - Lockout / RandomLockout have no strikes -> not affected
  Validation (EscalatingLockout): reset_after > 0 (replaces reset_after > max)

  Example (base=60, mode=ExponentialLockoutMode(2), max=480, reset_after=600):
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
  Shared limits: the Budget carries count / failure_statuses instead, so every endpoint
  in one budget counts the same way (Decision 26).
  @rate_limit(policy_a, policy_b, count=CountMode.FAILURES, failure_statuses={401, 403})
  count:            ALL (default) | FAILURES
  failure_statuses: set of HTTP status codes that count as a failure
                    (used with count=FAILURES; default {401, 403})
  Outcome of the endpoint = the status of the FINAL response the client gets, read by
  the outcome middleware (Decision 24); exception handlers, the route's status_code and
  an injected Response are already applied:
    - status in failure_statuses -> a failure
    - 5xx / unhandled exception  -> never a failure: server fault, not the client's
                                    -> refunded (the exception passes on unchanged)
    - any other status           -> not a failure
    - 422 never reaches the decorator (FastAPI rejects the body before), never counts:
      nothing was written for it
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

After-phase flow (one atomic call, run by the outcome middleware AFTER the response is
sent, Decision 24):
  outcome = status of the final response; an unhandled exception = 500
            (5xx counts as "not a failure")
  1. count=ALL                                    -> keep the request (no refund)
     count=FAILURES and outcome in failure_statuses -> keep the request
     count=FAILURES and outcome not a failure       -> HDEL the request uuid from
                                                       every rule hash of every policy
     5xx / unexpected error                       -> HDEL (refund), whatever count is
  2. outcome is a success (not a failure, not 5xx):
       for each policy with reset_on_success=True -> DEL its rule hashes + strikes key
  3. Steps 1 and 2 run as ONE atomic call (no read-then-decide inside, so MULTI/EXEC
     is enough; or a small Lua script, same style as the before-step).
     (Decision 60: this is Storage.settle(checks, request_id, refund=..., reset=...);
      the outcome middleware calls it once, and skips it when there is nothing to do)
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
    USERNAME = Identity.from_model("username", model=LoginRequest, shared=False)   (claimed=True by default, see 14)
    login_ip       = Policy(IP,       ...)
    login_username = Policy(USERNAME, ..., reset_on_success=True)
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
    USERNAME = Identity.from_model("username", model=LoginRequest, shared=False)          (claimed=True by default)
    login_ip       = Policy(IP,       ..., on_limit_exceeded=Lockout(900))
    login_username = Policy(USERNAME, ..., on_limit_exceeded=Reject(),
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
  Identity.from_path("user_id")            the RAW path parameter (Decision 34) True    True
  Identity.from_model("username",          a field of the validated request    False   True
                      model=LoginRequest)  model, found by its exact type
                                           (Decision 34; from_body was dropped)
  Identity.from_authorization("Bearer")    the token of Authorization: Bearer  False   True
  Identity.from_authorization("Basic")     the USERNAME part of                False   True
                                           Authorization: Basic
  Identity.from_argument("x")              a whole argument the endpoint        False   True
                                           already received (e.g. from a
                                           dependency), see Decisions 17, 35

  Every helper defaults to claimed=True: the library only reads the value, it never
  verifies it (anyone can send "Authorization: Bearer whatever" or
  "Basic alice:wrong"). Query and path values default to shared=True as well
  (anyone can type any value, and many callers may use the same one).
  The developer may override the flags (e.g. claimed=False) only when the value is
  verified before the limiter sees it.

  Missing value (header / cookie / field absent): handled like any missing identity
  part (Decision 9B).
  Names are generated by the library from the helper and its input, never given by the
  user (Decision 33): header.<lowercased name>, cookie.<name>, query.<name>,
  path.<name>, model.<Model>.<field>, authorization.bearer|basic,
  argument.<name>.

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
    Identity.from_argument(name, *, argument_type=None, shared=False, claimed=True)
      argument_type (optional, Decision 34): the parameter's annotation must be exactly
      that type, checked at startup
      reads the WHOLE argument ctx.endpoint_kwargs[name] (no attribute: Decision 35)
  A per-user limit (app code): the dependency returns the verified id itself
    USER_ID = Identity.from_argument("user_id", shared=False, claimed=False)
    @rate_limit(Policy(USER_ID, HourRule(10)))
    async def export(request: Request,
                     user_id: Annotated[int, Depends(get_current_user_id)]): ...
  A value inside an object: the object is a pydantic model -> from_model (34);
  any other object -> a custom identity (Decision 35).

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

  Startup checks (decorator creation, from the endpoint's ORIGINAL signature, never the
  wrapper's, which may carry the hidden Request parameter of Decision 22):
    - from_argument names a parameter the endpoint does not have -> error
      (a typo or a renamed parameter cannot silently disable a limit)
    - found by NAME, not by type: explicit, and works when two arguments share a type
  Request time:
    - argument is None -> handled as a missing value (9B: 401)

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
  The value must be a valid IPv4 / IPv6 address, else 500 (Decision 36). Test clients
  that report a host name (e.g. Starlette's TestClient: "testclient") must be given a
  real client address in tests.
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
  Same name ("ip") and same flags in both forms, but DIFFERENT identities (revised,
  Decision 40): identity equality follows the SOURCE of the value, and the two read
  different sources (the connection vs an endpoint argument; behind a proxy they can
  really differ). The source kind is part of the hashed value (Decision 33), so their
  keys differ too. Switching an endpoint between IP and IP.from_argument starts fresh
  counters and drops existing lockouts - intended, it is a configuration change.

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
    different identities with different keys -> both on one endpoint are allowed
    (revised by Decision 40; first decided as "same identity -> error").
  - Inside ONE composite they cannot be combined: both are named "ip", and a name may
    appear once per identity (DuplicateComponentNameError, Decision 40).
  - IP.from_argument requires the parameter to be annotated str (argument_type=str,
    fixed), and the value must be a valid IP address, else 500 (Decision 36).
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

  2. Discovery (startup): fastapi_heimdall.bind(app) (REVISED by Decisions 58A and 64;
     first limiter.bind(app) after all routers), called once at module level, before
     the app starts and after every app.add_middleware(...); the discovery itself runs
     at startup or on the first request (64). bind also installs the outcome
     middleware (Decision 24). For every route of the app, find the tag on route.endpoint, unwrapping in this order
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
       first 12 hex characters of SHA-256("<METHOD>[<route URL template>]") (74)
       e.g. "POST[/api/auth/login]"
     - URL TEMPLATE, not the real URL: /users/{user_id} gives ONE code
     - full path including all prefixes; the same function mounted at two paths gets
       two codes
     - the HTTP method is part of it (74): GET /items and POST /items are separate
       endpoints with separate counters (REVISED: first planned without the method)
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
  REVISED by Decision 54: the backend is a Storage object, not a Redis client:
    RateLimiter(storage=RedisStorage(<async Redis client>) | InMemoryStorage(), ...)
  The limiter's settings (prefix - required, Decision 70 - and default policy) are part
  of initialisation.
  default_policy is optional (Decision 27).
  Created at import time, so routers can use @limiter.rate_limit(...) (Decision 21).
  Then, once per app: fastapi_heimdall.bind(app) (Decisions 19, 58A, 64).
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
  This is the DEFAULT response: the wrapper raises RateLimitedError(retry_after) and the
  default handler builds it; an app handler for RateLimitedError replaces it (Decision 25).
```

### 20C: What if Redis no longer knows the script (NOSCRIPT)?

```text
  Happens after a Redis restart or a script-cache flush.
  EVALSHA -> NOSCRIPT -> load the SAME script again (SCRIPT LOAD) -> retry once.
  Built with redis-py's register_script, which does exactly this (Decision 71).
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
  Built in v1:   Reject, Lockout, RandomLockout, EscalatingLockout.
  REVISED: EscalatingLockout was first planned for later; moved into v1 because it is
  fully designed (10B, 12, 29) and small to add (Decision 30).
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

  fastapi_heimdall.bind(app)                (after every app.add_middleware; 58A, 64)
  Elsewhere in this document "@rate_limit" is short for @limiter.rate_limit.
```

## DECISION 22: How does the wrapper get the Request?

```text
Problem: the framework passes the wrapper ONLY the parameters the endpoint declares.
  IP, header, cookie and Authorization identities need the Request, but many endpoints
  do not declare one.

Options:
  A) Hidden parameter       - at decoration time, if the endpoint has no parameter
                              annotated Request, add one to the wrapper's __signature__;
                              the framework fills it; the wrapper removes it before
                              calling the endpoint
  B) Endpoint must declare  - a limited endpoint without request: Request -> startup
                              error (slowapi's approach)
  C) Middleware + context   - a middleware stores the request in a context variable

Pros / Cons:
  Hidden (A)      + Zero boilerplate; endpoints look the same with or without the limiter
                  + Relies on the framework reading __signature__ (stable; its own
                    dependency system depends on it)
                  - Startup checks must use the ORIGINAL signature, not the wrapper's
  Declare (B)     + Simple, explicit, no signature changes
                  - A parameter the endpoint may never use; linters flag it
                  - Adding the limiter changes the endpoint's code
  Middleware (C)  - Brings back the middleware Decision 4 avoided; one more setup step
                    to forget

DECIDED: A - hidden parameter.
  At decoration time:
    endpoint has a parameter annotated Request (any name) -> reuse it, pass it through
    none                                                  -> add a hidden keyword-only
                                                             Request parameter to the
                                                             wrapper's signature; removed
                                                             from kwargs before the call
  The hidden parameter's name cannot clash with the endpoint's own parameter names.
  ctx.endpoint_kwargs (9A) holds only the endpoint's own arguments.
  Startup checks (e.g. from_argument, Decision 17) read the ORIGINAL signature.
  (Decision 23 also added a hidden Response parameter this way; superseded by
  Decision 24, so only the hidden Request remains.)
```

## DECISION 23: How does the wrapper find out the endpoint's status code?

```text
SUPERSEDED by Decision 24 (the final status is read by a middleware instead).
Kept as history.

Problem: with count=FAILURES (Decision 13) the after-phase needs the real status code.
  The wrapper sees it only in some cases:
    endpoint returns a Response              -> its .status_code              (seen)
    endpoint raises HTTPException            -> its .status_code              (seen)
    endpoint returns a dict / model          -> the route's status_code=201 is
                                                applied LATER by the framework (not seen)
    endpoint sets response.status_code = 401 -> the wrapper only gets the dict (not seen)
                on an injected Response
  The last case is a hole: the 401 is judged a success and refunded -> guessing never
  counts.

Options:
  A) Full detection        - hidden Response parameter (mechanism of Decision 22) +
                             the matched route's status_code
  B) Response / exception  - a plain return is always a success
     only
  C) Restrict + document   - with count=FAILURES a failure must be raised as
                             HTTPException or returned as a Response

Pros / Cons:
  Full detection (A)  + Correct in every case above; the same order the framework uses
                        to build the response
                      + The framework gives every Response parameter of one request the
                        SAME object, so the wrapper sees what the endpoint sets
                      - One more hidden parameter
  Response only (B)   - Keeps the hole: a wrong outcome WEAKENS the limit (13D: the
                        after-phase may make it stricter, never weaker)
  Restrict (C)        - Not enforceable: a developer setting response.status_code
                        silently opens the hole

DECIDED: A - full detection.
  Order (first match wins):
    1. endpoint returned a Response            -> its status_code
    2. endpoint raised HTTPException           -> its status_code
    3. status_code set on the injected Response -> that value
    4. the matched route's status_code         -> that value (route read from the request
                                                  at request time, so routes added after
                                                  bind and one function on several routes
                                                  are handled)
    5. otherwise                               -> 200
  Hidden Response parameter: added only if the endpoint has no Response parameter of
  its own (otherwise reused), exactly like the hidden Request (Decision 22).
  Any other exception: unchanged from 13B (treated as 5xx -> refund); see the open
  question on exceptions mapped to 4xx by the app's exception handlers.
```

## DECISION 24: Exceptions the app turns into a 4xx; reading the FINAL status

```text
Problem: the app raises e.g. InvalidCredentials and its own exception handler turns it
  into a 401. The wrapper only sees an exception that is not an HTTPException ->
  under 13B "unexpected error -> 5xx -> refund" -> failed guesses never count.
  Only the handler knows the real status, and it runs AFTER the wrapper:
    ServerErrorMiddleware        turns unhandled exceptions into a 500
      user middlewares
        ExceptionMiddleware      the app's exception handlers run here
          router -> route -> wrapper -> endpoint

Options:
  A) Look up the app's handlers  - exception has a handler (by class, MRO; not
                                   Exception itself) -> keep; no handler -> refund
  B) failure_exceptions          - per decorator, the exception classes that count
  C) Keep every exception        - any non-HTTPException exception counts
  D) Run the handler in the      - read the status from its response
     wrapper
  E) Outcome middleware          - a library middleware OUTSIDE the exception handlers
                                   reads the status of the FINAL response and runs the
                                   after-phase

Pros / Cons:
  Handlers (A)     + No configuration
                   - Guesses: a handled 404 / 409 would also count
                   - Behaviour depends on app configuration not visible at the decorator
  Declare (B)      + Precise, explicit
                   - Forgetting an exception silently reopens the hole
  Keep all (C)     - An outage (e.g. database down) fills budgets; with an IP lockout it
                     can lock out everyone behind one office IP
  Run handler (D)  - The handler runs twice (side effects such as logging repeated)
  Middleware (E)   + Exact in EVERY case: exception handlers, route status_code, injected
                     Response, returned Response, HTTPException; no guessing, no config
                   + Replaces Decision 23 (no hidden Response parameter)
                   + Limits nothing: only acts on requests a decorated endpoint marked
                     (Decision 4 still holds)
                   - bind must run before the first request (see below)
                   - A middleware added AFTER bind would sit outside it (checked, below)
                   - Before- and after-phase live in two components

DECIDED: E - outcome middleware.

  Installed by fastapi_heimdall.bind(app) (app.add_middleware) at the moment bind is
  CALLED, never by the app itself (REVISED by Decision 64; first limiter.bind(app)).
  bind adds two middlewares: the lazy-bind middleware first, then this one, so this one
  is outermost. Starlette puts the newest middleware outermost:
    ServerErrorMiddleware        (Starlette's own; cannot be outside it - fine, see below)
      OutcomeMiddleware          <- the library's: the last one before the client
        lazy-bind middleware     <- the library's: binds on the first request if
                                    lifespan did not run (64)
          app middlewares added before bind
            ExceptionMiddleware
              router -> route -> wrapper -> endpoint
  Pure ASGI middleware (not BaseHTTPMiddleware).

  Hand-over between wrapper and middleware (the ASGI scope):
    The server creates ONE scope dict per request; every layer receives that same dict;
    the wrapper reaches it through request.scope (hidden Request, Decision 22).
    1. Middleware, on the way in: creates a record, puts it in
       scope["fastapi_heimdall"], keeps its own reference to it. The record is created
       with the request id (uuid7().hex, Decision 32).
    2. Wrapper: marks whether the request is exempt (an exempt request is never
       counted, and its after-phase does nothing); after an ALLOWED before-step it
       fills the record:
         the checks sent to the storage (the PolicyChecks of all policies, Decision 61)
         count, failure_statuses, the storage and the logger
         the checks to reset on success: the policies with reset_on_success
    3. Middleware, on the way out: reads its OWN reference (correct even if a layer
       in between shallow-copies the scope: the copy holds the same record object).
       Empty record -> not a limited request (or rejected with 429) -> nothing to do.
  The middleware never rebuilds keys from the URL: identity values belong to the
  request; using the recorded keys keeps the after-phase on exactly what the
  before-step wrote (all-or-nothing, Decision 7).

  Reading the status:
    The middleware wraps send; the status of the http.response.start message is the
    status the client gets.
    An exception passing through before any response started -> status 500 (exactly
    what ServerErrorMiddleware sends) -> refund; the exception is re-raised unchanged.

  When the after-phase runs: after the inner app has finished (response sent), so it
  adds no latency to the response. Best effort, as in 13D.

  Startup checks:
    bind called after the app started (its middleware stack was built, lifespan
    included) -> HeimdallRuntimeError "bind(app) must be called before the application
    starts (outside of lifespan or startup events)."
    When the middleware stack is built (startup, or the first request), the middleware
    checks it is still the outermost user middleware (app.user_middleware[0]); a
    middleware added after bind -> error. So bind must still come after every
    app.add_middleware(...); routers may be included after it (64).
```

## DECISION 25: How are the 429 and the 401 produced?

```text
Problem: Decision 20B fixes one body shape, but apps have their own error shapes.
  The 401 for a missing identity (9B) needs the same answer.

Options:
  A) Wrapper returns the response  - JSONResponse(429) built by the wrapper
  B) Library exceptions + default  - wrapper raises RateLimitedError(retry_after) /
     handlers                        MissingIdentity; bind installs default handlers
                                     unless the app registered its own
  C) Response factory in config    - RateLimiter(..., on_rejected=fn(retry_after))

Pros / Cons:
  Return (A)      + Simplest; header + body field always together
                  - Body shape cannot be changed
  Exceptions (B)  + The framework's standard way to customise errors
                    (app.add_exception_handler)
                  + One mechanism for both 429 and 401
                  + Default handlers keep 20B's behaviour out of the box
                  - A custom handler may leave out Retry-After: 20B's "together" rule
                    becomes the app's responsibility (docs note)
  Factory (C)     - A library-specific hook where the framework already has one;
                    a second hook for the 401

DECIDED: B - library exceptions + default handlers.
  RateLimitedError(retry_after: int | None)   retry_after None = not reported (10A, 11)
    (named RateLimitedError, not RateLimited: library exceptions end in "Error"
     (PEP 8, Decision 52); Flask-Limiter / slowapi call it RateLimitExceeded)
    status_code 429; details = the 20B body, built fresh on every access (a shared
    dict would leak one request's retry_after into every later 429); body keys,
    values and the status code live in RateLimitedErrorConstants; retry_after must
    be a positive int or None (HeimdallTypeError / HeimdallValueError)
  MissingIdentity                        missing identity value (9B)
  bind(app): for each of the two classes, installs the default handler ONLY if the
  app has no handler registered for that exact class. Order does not matter: an app
  handler registered after bind replaces the default (handlers are kept per class).
  fastapi_heimdall.bind(app) does this at the moment it is CALLED, before the app
  starts (64), through install_default_handlers(app), which stays public for apps that
  want the defaults explicitly. Mounted apps get the main app's handlers during binding
  (Decision 66).
  Default handlers:
    RateLimitedError     -> 429, 20B body, Retry-After header + retry_after field when
                       retry_after is not None
    MissingIdentity -> 401, same body shape (error / error_description)
    StorageUnavailableError -> 503, same body shape (Decision 68)
  A rejected request wrote nothing, so the outcome middleware's record stays empty
  (Decision 24).
```

## DECISION 26: How does a shared limit (Budget) decide what counts?

```text
Problem: @limiter.rate_limit takes count= and failure_statuses= (13B);
  @limiter.shared_rate_limit(budget) had no answer.
  Example: an "auth" budget shared by /login and /forgot-password.

Options:
  A) On the decorator  - @limiter.shared_rate_limit(auth, count=..., failure_statuses=...)
  B) On the Budget     - Budget(..., count=..., failure_statuses=...)
  C) Not supported     - budgets always count everything

Pros / Cons:
  Decorator (A)  + Flexible; same shape as rate_limit
                 - Endpoints of one budget may count differently (/login failures only,
                   /forgot-password everything) -> the shared count means different
                   things per door; what 6A rejected
  Budget (B)     + Every endpoint of the budget counts the same way: a budget means
                   exactly one thing (6A)
                 + Decorator stays @limiter.shared_rate_limit(budget)
                 - Two endpoints needing different counting need two budgets (correct:
                   they count different things)
  None (C)       - A shared login budget cannot count only failures, the main case of 13

DECIDED: B - on the Budget.
  Budget(name, *policies, count=CountMode.ALL, failure_statuses={401, 403})
  (Decision 39: a budget holds a set of policies.)
  count / failure_statuses apply to ALL policies of the budget, as they apply to all
  policies of an @rate_limit decorator (13B). Same meaning as 13B; each policy keeps its
  own validation (13E reset_on_success vs shared, 14 lockouts vs claimed).
  failure_statuses: 4xx codes only; must not be empty when count is FAILURES (39).
  @limiter.shared_rate_limit(budget) takes no counting arguments.
  exempt is NOT a counting argument: it lives on the decorator, also for budgets
  (Decision 47) - exempt requests are never written, so the counters keep one meaning.
```

## DECISION 27: @limiter.rate_limit() when no default policy is set

```text
Options:
  A) default_policy required   - RateLimiter(..., default_policy) never None
  B) default_policy optional   - @limiter.rate_limit() without one -> error when the
                                 decorator is applied
  C) Built-in library default  - e.g. IP, 60/min, Reject, FAIL_OPEN

Pros / Cons:
  Required (A)  + @limiter.rate_limit() always works
                - Apps that never use it must invent a policy
  Optional (B)  + Required only when used
                + Fails at import: the decorator is a method of the limiter
                  (Decision 21), so it knows at once; no need to wait for bind
  Built-in (C)  + Zero setup
                - Magic numbers inside the library; the app may not notice which limit
                  it got; every other choice in this design is explicit

DECIDED: B - optional, error at import when missing.
  RateLimiter(redis, prefix="rl", default_policy=None)
  @limiter.rate_limit() with default_policy None -> error naming the endpoint function.
```

## DECISION 28: Who turns on_limit_exceeded into script arguments?

```text
Problem: the script needs each policy's on_limit_exceeded as plain arguments.
  Idea raised: the lockout object should compute the next duration from the current
  strike. But strikes live in Redis: reading them in Python first, then sending the
  duration, is read-then-decide -> two parallel requests both read strike 2 and one
  escalation is lost (the race Decision 8 prevents). Strike-based maths must stay in
  the script.

Options:
  A) Caller builds arguments   - the decorator uses isinstance checks per class
  B) Each action builds its own - action.script_args(); the script has generic
     arguments                    branches
  C) Python mirrors the strike  - duration_for(strike) in Python as well as Lua
     formula
  D) Python sends an expression - a Lua expression string evaluated by the script
     string

Pros / Cons:
  Caller (A)       - isinstance chain in the decorator; every new action edits it
  Own args (B)     + The decorator just calls action.script_args()
                   + Python-computable durations all use ONE script branch (lock):
                     a new type of that kind is Python only, no Lua change
                   - Actions know the script's argument format (one internal format)
  Mirror (C)       - The same formula in two languages; can drift; only Lua is used
  Expression (D)   - Code injection by design (the script runs whatever it receives);
                     code loading inside Redis scripts is restricted
                   - Compiled on every call while Redis is blocked
                   - Logic split between Python strings and the script

DECIDED: B - each action builds its own script arguments.
  Script branches (generic, not one per class):
    reject                                  Reject
    lockout(duration, report)               Lockout, RandomLockout, and any future
                                            type whose duration Python can compute
    escalate(durations, reset_after,        EscalatingLockout (strikes live in Redis,
             report)                        so this logic must be in the script)
  Python computes every random number (RandomLockout duration, the jitter applied to
  the escalation steps) inside script_args(), per call (script stays deterministic,
  Decision 8). Every lockout sends a durations list (Decision 30A).
  A new lockout type needs a Lua change ONLY if it reads or changes Redis state.
  Exact argument layout: fixed together with the script (build step 6).
```

## DECISION 29: How is the escalation shape chosen?

```text
Amends Decision 10B (steps definition), 12 (formula in the script).

Problem: the formula base x factor^(strike-1) only grows exponentially. A steady
  increase (60, 90, 120, 150) cannot be expressed; factor=1 gives a constant.

Options:
  A) Exponential only        - keep the formula
  B) Extra step parameter    - base x factor^(strike-1) + step x (strike-1)
  C) growth="linear" | ...   - mode string; factor or step used depending on it
  D) Explicit list of steps  - steps[min(strike, #steps)]; helpers build common shapes
  E) Mode objects building   - EscalatingLockout(base, mode=LinearLockoutMode(30) | ExponentialLockoutMode(2),
     the list                  max, ...); the mode turns base / max into the steps list

Pros / Cons:
  Exponential only (A) - No steady increase possible
  Step param (B)       - Mixed formula, hard to read when both are set
  Mode string (C)      - Parameters that apply only in one mode; confusing
  List (D)             + Any shape; simplest Lua; cap = last step
                       - Hand-written lists are tedious; tiny step / large max -> huge list
  Mode objects (E)     + Readable: says linear or exponential, no hand-written list
                       + Each mode carries ONLY its own parameter
                       + Lua sees only the list: a new shape is a new Python mode class,
                         no Lua change
                       + Validation lives with each mode

Mode parameter vs subclasses (LinearEscalatingLockout, ...):
  Mode parameter  + One lockout class; shared parameters and validation written once
                  + Modes are tiny, testable alone
                  + Scales: a second kind of variation is another parameter, not N x M
                    classes
                  - One more object to build; nested call
  Subclasses      + Flat call; class name tells the shape
                  - Dataclass field order trap (required field after defaulted ones
                    -> needs kw_only)
                  - Classes multiply with each new shape / variation

DECIDED: E, as a mode parameter.
  EscalatingLockout(base, mode, max, reset_after, max_jitter=0.0, report_retry_after=True)
  Modes (classes LinearLockoutMode / ExponentialLockoutMode; step must be an int,
  factor may be a float > 1):
    LinearLockoutMode(step)         -> base, base+step, base+2 x step, ... last one = max
    ExponentialLockoutMode(factor)  -> base, base x factor, base x factor^2, ... last one = max
  Steps are whole seconds, computed ONCE when the lockout is created; the last step is
  clamped to max. Per call, Python applies the jitter and the script receives the
  resulting durations list (see REFINED below):
    strike   = min(strikes + 1, #durations)   (stays at the cap, 10B)
    duration = durations[strike]
  Validation (at creation):
    base > 0, base <= max, reset_after > 0, max_jitter between 0 and 0.5 (Decision 30)
    Linear: step > 0 (int)      Exponential: factor > 1
    at most 20 steps -> otherwise error ("use a larger step / factor or a lower max")
    (20 is enough: ExponentialLockoutMode(2) from 1 s reaches 1 day in 18 steps)
  Examples:
    EscalatingLockout(base=60, mode=LinearLockoutMode(30), max=150, reset_after=3600)
      -> 60, 90, 120, 150, 150, ...
    EscalatingLockout(base=60, mode=ExponentialLockoutMode(2), max=480, max_jitter=0.1, reset_after=3600)
      -> about 60, 120, 240, 480, 480, ... each +-10%, never above 480
  Not covered: irregular hand-picked sequences (e.g. 1 min, 5 min, 1 hour); can be
  added later as another mode, without a Lua change.
  Built in v1 with EscalatingLockout (20E, revised).
  REFINED (after a proposal to cache strikes in the Python object was rejected: one
  object serves every identity, each worker process would hold its own stale copy,
  strike expiry happens silently in Redis, parallel requests race): Python also
  applies the fresh jitter multiplier to every step before sending, so the escalate
  branch does no maths; it is the lockout branch plus the strike counter:
    Python, once:      steps[i] = min(round(<mode formula>), max), i = 1..n, n <= 20
    Python, per call:  m = uniform(1 - max_jitter, 1 + max_jitter)
                       sent[i] = max(1, min(round(steps[i] x m), max))
    Lua:               strike = min(strikes + 1, n); duration = sent[strike]
                       SET lockout EX duration; strikes TTL = duration + reset_after
```

## DECISION 30: Script argument format, jitter range, EscalatingLockout in v1

```text
30A - How are the actions passed to the script?
  Redis passes script arguments as a flat list of strings; a dict cannot be passed.
  Options:
    A) Flat positional list   - ["lockout", "900", "1", ...], read by position
    B) One JSON per policy    - ARGV = [json_policy_1, json_policy_2, ...];
                                Lua: cjson.decode(ARGV[i])
  Pros / Cons:
    Flat list (A)  + Slightly faster
                   - Fragile: one missing value shifts every later argument
    JSON (B)       + Named fields, readable, hard to get out of order
                   + Policies independent; ARGV order = order of their KEYS
                   - One small cjson.decode per policy per call (built into Redis Lua)
  DECIDED: B. action.script_json() builds the action's part; branch names:
    "reject"    Reject
    "lockout"   Lockout, RandomLockout (both: lock for <duration>, Decision 28)
    "escalate"  EscalatingLockout
  Every lockout sends report_retry_after and a durations list, so the script sees ONE
  shape for all lockouts:
    Lockout         {"lockout_name": "lockout",  "report_retry": .., "durations": [900]}
    RandomLockout   {"lockout_name": "lockout",  "report_retry": .., "durations": [<random>]}
    EscalatingLock. {"lockout_name": "escalate", "report_retry": .., "durations": [<jittered
                     steps>], "reset_after": ..}
    Reject          {"lockout_name": "reject"}
  lockout: lock for durations[1]; escalate: strike from Redis picks the entry.

30B - How large may jitter be?
  Jitter is small NOISE on a lock, not a second range: at 1.0 the multiplier spans
  0..2, so a lock could shrink to 0 seconds and the protection would vanish.
  DECIDED: parameter max_jitter, 0 <= max_jitter <= 0.5 (multiplier 0.5 .. 1.5),
  multiplier = uniform(1 - max_jitter, 1 + max_jitter), fresh per call.
  Replaces "jitter between 0 and 1" in 10B / 29.

30C - Is EscalatingLockout in v1?
  DECIDED: yes. It is fully designed (10B, 12, 29), and the script flow of Decision 11
  already has its branch; adding it is small. Replaces the "built later" in 20E.
```

## DECISION 31: Does the identity context know the policy?

```text
Problem: IdentityContext (9A) carried policy_name, "which policy / budget is asking".
  An identity only answers "whose counter is this?"; one identity object serves many
  policies. policy_name lets a resolver return different values per policy.

Options:
  A) Keep policy_name  - resolvers can log which policy asked
  B) Drop policy_name  - the context is fully policy-agnostic

Pros / Cons:
  Keep (A)  + Custom resolvers can mention the policy in their own logs
            - Context rebuilt or copied per policy
            - A resolver may behave differently per policy: surprising
  Drop (B)  + Matches what an identity is: independent of the policy
            + Built once per request, shared by every policy of the endpoint
            + Nothing lost for debugging: the library's own errors (MissingIdentity,
              IdentityResolverError) are reported by the decorator, which knows the
              policy
            - Custom resolvers cannot see the policy name (no known need)

DECIDED: B - drop policy_name.
  IdentityContext: request, route_path, method, client_ip, path_params, headers,
                   endpoint_kwargs.
  Built from: the Request (method, client_ip, path_params, headers: derived in
              __post_init__, not passed in), the wrapper's kwargs (endpoint_kwargs,
              without the hidden Request) and route_path, which the wrapper ALWAYS
              passes from the bind mapping (Decision 19): the same template that
              gives the endpoint code of the keys, never read again from the request.
  IdentityContext(request, endpoint_kwargs, route_path); the derived fields are
  field(init=False), so they can never disagree with the request.
```

## DECISION 32: What does the request id look like?

```text
Problem: every allowed request gets one id (5C), written as a field into every rule
  hash of every policy of the endpoint (up to 3 per policy), and removed again on a
  refund (13). The id needs to be unique only INSIDE ONE bucket while its entries live
  (at most one window, 1 day). A bucket never holds more entries than its rule's limit
  (Decision 7).
  A collision (two live requests with the same id in one bucket):
    - HSET overwrites the first entry -> undercount (limit slightly weaker)
    - a refund could remove the other request's entry
  So collisions must be practically impossible, at the smallest memory cost.

How the numbers are calculated:
  random bits  b = random bytes x 8 (uuid: 128 minus fixed version / variant bits;
                   uuid7: minus the 48-bit timestamp as well)
  characters     = b / bits per character, rounded up
                   hex: 4 bits per char; base64url: 6 bits per char (3 bytes -> 4 chars,
                   padding dropped)
  bytes stored   = characters (ASCII, 1 byte each), plus Redis's own per-entry overhead,
                   which is the same for every option
  collision      p ~ n^2 / 2^(b+1)   (birthday bound, n = live entries in ONE bucket)
                 collisions become likely only near n = 2^(b/2)

Options (p for n entries in one bucket; memory = id bytes only, for 100,000 entries):
  id                   bits  chars=bytes  p(10^3)    p(10^5)    p(10^7)    likely near  100k entries
  uuid4().hex           122      32       9.4e-32    9.4e-28    9.4e-24    2.3e18       3.2 MB
  uuid7().hex (*)        74      32       2.6e-17    2.6e-13    2.6e-09    1.4e11       3.2 MB
  token_hex(8)           64      16       2.7e-14    2.7e-10    2.7e-06    4.3e9        1.6 MB
  token_urlsafe(8)       64      11       2.7e-14    2.7e-10    2.7e-06    4.3e9        1.1 MB
  token_hex(16)         128      32       1.5e-33    1.5e-29    1.5e-25    1.8e19       3.2 MB
  token_urlsafe(16)     128      22       1.5e-33    1.5e-29    1.5e-25    1.8e19       2.2 MB
  token_urlsafe(6)       48       8       1.8e-09    1.8e-05    1.8e-01    1.7e7        0.8 MB
  (*) uuid7 worst case: all ids in the same millisecond (only its 74 random bits differ)

Pros / Cons:
  uuid4 / uuid7 hex     - 32 bytes; hex wastes half of every byte (4 of 8 bits used)
                        + uuid7 shows the creation time (Redis's HTTL gives it anyway)
  token_hex(n)          - same randomness as token_urlsafe(n), ~45% more bytes
  token_urlsafe(8)      + smallest safe option (11 bytes)
                        - 64 bits: safe for every realistic limit, smaller margin
  token_urlsafe(16)     + 128 bits: collisions impossible for any limit (2^64 entries in
                          one bucket before they become likely)
                        + base64url: 6 of 8 bits used per byte; 22 bytes, 31% fewer than
                          a uuid hex string with MORE randomness (128 vs 122 bits)
                        - 11 bytes more per entry than token_urlsafe(8)
  token_urlsafe(6)      - 48 bits: ~1 in 55,000 chance at 100,000 entries; too small

DECIDED (first): secrets.token_urlsafe(16).
  128 random bits, 22 characters = 22 bytes per entry, secure random source.
  Fewer characters than any hex form, and full 128-bit randomness: no realistic limit
  comes anywhere near a collision.

REVISED (chosen while writing the outcome record): uuid7().hex (Python 3.14 stdlib).
  - 74 random bits even in the worst case (all ids in one millisecond): collisions
    become likely only near 1.4e11 live entries in ONE bucket, and a bucket never holds
    more entries than its rule's limit (Decision 7)
  - time-ordered, and shows the creation time
  - cost: 32 bytes per entry instead of 22 (the table above)
  Fixed by the library, not configurable: users gain nothing noticeable and could pick
  an unsafe format.
```

## DECISION 33: How are identities built inside?

```text
Problem: Decisions 9-18A say WHAT identities are; building them raised questions about
  their internal structure, the hashed format, how they are compared and named.
```

### 33A: One public type, internal components

```text
Options:
  A) Components public, pipeable; | of components builds an Identity
  B) Only Identity public and pipeable; components internal

Pros / Cons:
  A  - two public types; | needs four combinations; Policy must accept both
  B  + one concept for users (Identity, |); Policy accepts exactly one type
     + a single identity and a composite behave the same (one or more components)

DECIDED: B.
  Identity = sorted tuple of internal components (by kind, then name; Decision 40).
  Public ways to make one: IP, IP.from_argument(x), Identity.from_*(...),
  Identity(name, resolver, *, shared=True, claimed=True) (flags keyword-only).
  Composites only with |, which always returns a plain Identity and refuses: more than
  MAX_COMPONENTS components, a component name used twice, a component used twice
  (Decision 40). Helpers called through IP still return a plain Identity.
```

### 33B: Component kinds

```text
Problem: components differ in where the value comes from, and in what a missing value
  means: library-written resolvers -> 401 (client did not send it), app-written
  resolvers -> 500 (bug in the app).

Options:
  A) One class with a kind field and if/else
  B) Two classes: inbuilt / custom, optional argument field
  C) Three classes by source: request_based / argument_based / custom

Pros / Cons:
  A  - behaviour switched by if/else; easy to swap branches by mistake
  B  - "argument" optional: some inbuilt components have it, some do not
  C  + each class has a strict rule: argument_based ALWAYS has an argument (required,
       a valid Python parameter name); model_based ALWAYS has a source_model
       (Decision 34); the others have neither
     + the startup check (17, 18A) covers exactly the argument_based components

DECIDED: C.
  request_based    IP, from_header, from_cookie, from_query, from_path,
                   from_authorization                       missing value -> 401
  argument_based   IP.from_argument, from_argument          missing value -> 401
  model_based      from_model (Decision 34)                 missing value -> 401
  argument_based and model_based share an abstract parent (an "endpoint argument"
  component) that carries the startup check (17, 18A, 34).
  custom           Identity(name, resolver)                 missing value -> 500
  kind is a class constant (not passed in); the 401 default lives in the base class,
  custom overrides it.
  from_path stays request_based (raw value); from_model is model_based (Decision 34).
```

### 33C: What is hashed, and is the kind part of it?

```text
Format of one component: kind[name]value     e.g. request_based[ip]1.2.3.4
Composite: components sorted by kind then name (Decision 40), joined by ":"
  e.g. request_based[ip]1.2.3.4:model_based[model.LoginRequest.username]alice
  Unambiguous enough: within a component the prefix kind[name] is fixed; across
  components a crafted value could only mimic parts the attacker could send anyway,
  because proven parts sit at fixed positions the attacker cannot change.
  REVISED by Decision 48: "unambiguous enough" is replaced by an exact encoding,
  and kind[name] moves out of the hash into the readable part of the key:
    key part:  r[ip]|m[model.LoginRequest.username]
    hashed:    7[1.2.3.4]|5[alice]    (<length>[<value>], joined by "|")
  The kind is still part of every key (now readable), so the reasons below hold.

Kind in the hash?
  Keep  + a change of source (IP -> IP.from_argument) is a config change: fresh keys
        + second line of defence: two limiters / apps sharing one Redis and prefix,
          one with custom "header.x-api-key", one with from_header("X-Api-Key"),
          never share counters
        - switching the source resets counters and drops lockouts
  Drop  + same IP value keeps its keys whatever the source
        - loses both protections above
DECIDED: keep. The kind is the SOURCE context of the value; it is hashed, so it is not
  readable in Redis (the readable part stays the identity name, 9D).
```

### 33D: How are identities compared, and named?

```text
Comparison:
  Options: by definition (helper kind + arguments, resolver reference) / by name
  DECIDED first: by sorted component NAMES.
  REVISED by Decision 40: identities are compared by class and components; components
    by the SOURCE of their value (library components by their generated name, which
    encodes the source; custom components by their name and resolver, revised in 40A).
    Inside one composite, names are still checked as well (a name may appear once).
    One name = one definition across the limiter is checked by the registry (Decision 9).
  Rejected: an index (even of sorted identities) instead of names - adding or removing
    one identity shifts the indexes of others, and old keys in Redis then belong to the
    wrong identity; rolling deploys number differently (same reason as Decision 19 D).

Naming:
  Library components: names generated from the helper and its input (15); users cannot
    give them a name. IP is "ip" (IdentityConstants.IP_NAME, the single source).
  Custom components: user-chosen name; allowed characters letters, digits, _ . -
  Reserved names:
    Options: one hard-coded name / a static set in the constants file / self-registering
             library identities / auto-prefixing custom names
    DECIDED: static set IdentityConstants.RESERVED_NAMES = {"ip"}, checked
    case-insensitively, ONLY for custom components (the only place a user types a name;
    library names always carry a prefix or are the reserved name itself).
```

### 33E: Custom resolvers

```text
  resolver(ctx) -> value: exactly one parameter, checked when the identity is created
    (callables whose signature cannot be read are accepted).
  Accepted values: the supported value types (Decision 36), turned into str.
  None or "" -> 500 (IdentityResolverError): an empty value would put every such
    request into ONE bucket.
  Any exception -> 500, except MissingIdentity raised on purpose -> 401.
  No dependency injection, no declared argument list: custom resolvers read ctx
  directly; their wrong lookups surface at request time (accepted trade-off).
```

## DECISION 34: What do from_path and the body helper read?

```text
Problem:
  from_path("item_id") reads the RAW path value: /items/042, /items/0042 and /items/42
    are item 42 for the endpoint (item_id: int = 42) but three different counters.
  from_body("username") SEARCHED every endpoint argument for a model with that field:
    two such models -> the first wins silently; none -> a 401 on every request.

Options (from_path):
  A) Keep raw, document it        - the validated value is available via from_argument
  B) Read the validated argument  - from_path becomes argument_based
DECIDED (from_path): A - raw value, documented.
  Docs: from_path gives the value exactly as written in the URL. For the validated,
  normalised value (042 -> 42, one counter) use from_argument("<path parameter name>"),
  which reads what the endpoint received. Default flags stay shared=True, claimed=True.

Options (body):
  A) Keep the field search
  B) Name the argument: from_body(field, argument="body")
  C) Name the model type: from_model(field, model=LoginRequest)
  D) C, plus a raw from_body(field) reading the request's JSON body
Pros / Cons:
  Search (A)     - ambiguous with two models; silent 401 when none matches
  Argument (B)   + exact
                 - the parameter name differs per endpoint, so one identity object
                   cannot serve login(body: ...) and reset(payload: ...)
  Model (C)      + the field is checked against model.model_fields when the identity
                   is created: a typo fails at import
                 + one identity serves every endpoint that takes that model, whatever
                   the parameter is called
                 + validated by FastAPI, startup-checkable
  Raw body (D)   - reading the body is async, resolvers are sync: the wrapper would
                   have to read it and the context would need a new field
                 - raw values are attacker-shaped (same issue as the raw path)
                 - nothing it covers that from_model does not: every FastAPI body has a
                   model; a dict body can use from_argument or a custom identity
DECIDED (body): C - from_model; from_body is dropped.
  Identity.from_model(field, model, *, field_type=None, shared=False, claimed=True)
    field, model required; field_type optional: the model field's declared type must be
    exactly this (looking through "| None"), checked when the identity is created
  Name:      model.<Model.__name__>.<field>   e.g. model.LoginRequest.username
             (two models with the same field are different identities; renaming the
              model class changes the keys and resets its counters, like a route rename)
  Kind:      model_based (its own kind, so its keys never mix with argument_based)
  Matching:  EXACT type only, no subclasses (endpoints declare concrete models; a base
             class could match several arguments of one request)
  At creation:     field must be in model.model_fields, else error; field_type (if given)
                   must match that field's declared type
  Startup check:   the endpoint must have EXACTLY ONE parameter whose annotation is the
                   model (looking through Annotated[...] and "| None"):
                   none -> error; two or more -> error (ambiguous)
  Request time:    the one argument whose type is exactly the model; read .<field>
                   None / "" -> 401 (MissingIdentity), as every library component

Components (implementation of 33B):
  _EndpointArgumentComponent (abstract)   reads a resolved endpoint argument; carries
                                          the startup check
  |-- argument_based   argument: str (required, a parameter name)
  |                    argument_type: type | None (optional: the parameter's annotation
  |                    must be exactly this type, checked at startup)
  |-- model_based      field: str (required, an attribute of the model)
  |                    source_model: pydantic model class (required)
  |                    field_type: type | None (optional: the field's declared type must
  |                    be exactly this, checked at creation)
  Identity.arguments lists the names, Identity.source_models lists the models.
  from_argument(name, *, argument_type=None, ...) exposes the type check,
  e.g. from_argument("user_id", argument_type=int, claimed=False).
```

## DECISION 35: Can from_argument read an attribute of an argument?

```text
Problem: from_argument(name, attribute=None) (Decision 17) could read a value inside an
  endpoint argument, e.g. current_user.id. The value then has a type of its own, which
  the type checks (argument_type, Decision 34) cannot see from the parameter's
  annotation (User) - the target value is current_user.id, not current_user.

Options:
  A) Keep attribute, and also check the attribute's declared type on the class
  B) Remove attribute: from_argument reads the WHOLE argument

Pros / Cons:
  Keep (A)    - the attribute's type is only readable for some classes (pydantic models,
                dataclasses, annotated classes); ORM models or plain classes cannot be
                checked
              - two ways to read inside a pydantic model (from_argument + attribute,
                from_model)
  Remove (B)  + from_argument picks simple values only: its type IS the parameter's
                annotation, so name and type checks are always exact
              + objects are covered elsewhere: pydantic models by from_model (with
                field and field_type checks), anything else by a custom identity
              - a dependency returning a whole user object needs either from_model
                (if it is a pydantic model), a custom identity, or a dependency that
                returns the id itself

DECIDED: B - from_argument(name, *, argument_type=None, shared=False, claimed=True)
  reads ctx.endpoint_kwargs[name]; name argument.<name>.
```

## DECISION 36: Which value types can an identity have?

```text
Problem: an identity value is turned into text and hashed into the key. The text must
  be ONE stable form per value: a repr with a memory address gives every request a new
  bucket (the limit never triggers); a float has several forms (1.0, 1, 1e0); a flag
  (bool) as an identity is almost always a mistake. Until now the rule was a hard-coded
  check in the value conversion only.

Options:
  A) Refuse what is known to be bad (a deny list)
  B) One list of supported types, used for values AND for declared types

Pros / Cons:
  Deny (A)      - every new kind of bad value needs a new rule; types are only checked
                  at request time
  Allow (B)     + one place to read and extend (the constants file)
                + the same list checks declared types early: argument_type / field_type
                  at creation, a model field's declared type at creation, an endpoint
                  parameter's annotation at startup

DECIDED: B.
  IdentityConstants.VALUE_CONVERTERS = {          type -> converter (one place, no if/else)
      StrEnum:   v.value,
      IntEnum:   str(v.value),
      str:       str.__str__(v)     plain text even for str subclasses
      int:       int.__repr__(v)    plain digits even for int subclasses
      UUID:      str(v),
  }
  IdentityConstants.SUPPORTED_VALUE_TYPES   = tuple(VALUE_CONVERTERS)   (the keys)
  IdentityConstants.UNSUPPORTED_VALUE_TYPES = (bool,)        (bool is a subclass of int)
  The converter is found by walking the value's class hierarchy (MRO): StrEnum / IntEnum
  are found before str / int. A type is supported if a converter is found and it is not
  an unsupported type. Plain Enum is not supported (its value can be anything, e.g. a
  tuple); StrEnum and IntEnum guarantee a str / int value.

  Conversion (request time, every component kind, custom included):
    None, or a converted value of "" -> missing (401 library, 500 custom, 9B)
    no converter found               -> 500

  Checks, in this order:
    argument_based (startup, the endpoint's parameter):
      1. the parameter exists
      2. if annotated: the annotation (through Annotated[...] and "| None") must be a
         supported type
      3. if argument_type is given: the annotation must be exactly argument_type;
         an unannotated parameter cannot be verified -> error
         (no argument_type and no annotation -> nothing to check)
    model_based (creation): the model field's declared type must be supported; if
      field_type is given it must be exactly that declared type
    argument_type / field_type themselves must be supported types (creation)

  IP (Decisions 18, 18A): the value must be a str and a valid IPv4 / IPv6 address
    (ipaddress.ip_address), else 500; IP.from_argument fixes argument_type=str, so the
    endpoint's parameter must be annotated str.
```

## DECISION 37: Rule shortcuts; who builds the resolvers?

### 37A: Rule shortcuts

```text
Problem: Rule(5, Window.HOUR) repeats the window on every rule.

Options:
  A) Rule(limit, window) only
  B) Subclasses with the window fixed: MinuteRule(5), HourRule(5), DayRule(5)

Pros / Cons:
  Rule only (A)    + one way to write a rule
  Shortcuts (B)    + shorter, reads like the limit it means
                   + the window cannot be passed (field(init=False)), so HourRule(5,
                     Window.DAY) is impossible
                   - HourRule(5) != Rule(5, Window.HOUR) (dataclass equality needs the
                     same class); harmless: policy checks compare WINDOWS, not rules

DECIDED: B, alongside Rule (both accepted wherever a Rule is).
```

### 37B: Who builds the resolvers of library components?

```text
Problem: request / argument / model components store their source (argument, field,
  source_model), so a component could build its own resolver from those fields instead
  of receiving one from the Identity factories (from_*, IP).

Options:
  A) Injected: each factory builds the resolver and passes it to the component
  B) Built by the component from its own fields; only custom components get a
     resolver from outside

Pros / Cons:
  Injected (A)   + a factory can add behaviour of its own without a new component class,
                   e.g. IP and IP.from_argument validate the value is an IP address
                   (Decision 36) while using the plain request / argument components
                 + components stay generic: one argument component serves from_argument
                   and IP.from_argument
                 - the resolver is a function, not visible as a field
  Built (B)      + the component fully describes itself
                 - every special behaviour (IP validation) needs its own component class

DECIDED: A - injected by the Identity factories. Components keep their source fields
  (argument, argument_type, field, field_type, source_model) for the checks.
  Value conversion (StrEnum / IntEnum / int / UUID -> str, Decision 36) is NOT part of
  the resolver: it is done by the component for every kind.
```

## DECISION 38: How is a Policy written and checked?

```text
Problem: Decisions 5A, 10, 13C, 13E and 14 say what a policy holds and which
  combinations are refused; the constructor, its defaults and its errors were open.

38A - Rules: one list argument or varargs?
  Options:
    A) rules=[...]   one argument, works directly with a dataclass, easy from config
    B) *rules        Policy("login_ip", IP, MinuteRule(5), HourRule(20), ...)
  Pros / Cons:
    A  + matches the older examples; - one more wrapper
    B  + reads like the list of limits it is; - name and key_by become positional,
         everything after the rules keyword-only; a list from config needs *unpacking
  DECIDED: B - Policy(name, key_by, *rules, on_limit_exceeded=Reject(),
                      on_cache_failure=OnCacheFailure.FAIL_CLOSED,
                      reset_on_success=False)
  REVISED by Decision 42: the name becomes optional and keyword-only:
    Policy(key_by, *rules, name=None, on_limit_exceeded=Reject(),
           on_cache_failure=OnCacheFailure.FAIL_CLOSED, reset_on_success=False)

38B - Defaults
  on_limit_exceeded = Reject()       (always allowed, Decision 14; Reject is frozen, so
                                      one shared default instance is safe)
  on_cache_failure  = FAIL_CLOSED    (protection is never bypassed by default;
                                      FAIL_OPEN must be chosen explicitly, Decision 2)
  reset_on_success  = False

38C - Checks at creation, in this order
  1. name: check_name (letters, digits, _ . -), the same rule as identity names;
     when not given, it defaults to key_by.name (Decision 42)
  2. rules: 1 to 3                                  -> RuleCountError
  3. each rule is a Rule (shortcuts included)       -> TypeError
  4. each window at most once                       -> DuplicateWindowError
  5. key_by is an Identity, on_limit_exceeded an Action, on_cache_failure an
     OnCacheFailure, reset_on_success a bool        -> TypeError
  6. reset_on_success on an identity shared in every part (13E)
                                                    -> SharedIdentityResetError
  7. a lockout (Lockout, RandomLockout, EscalatingLockout) on an identity claimed in
     every part (14); Reject always allowed          -> ClaimedIdentityLockoutError

38D - Errors (all ValueError subclasses; attributes for code that catches them)
  RuleCountError(policy_name, count)                         "between 1 and 3"
  DuplicateWindowError(policy_name, existing, duplicate)     the two Rule objects
  SharedIdentityResetError(policy_name, identity_name)
  ClaimedIdentityLockoutError(policy_name, identity_name, action)
  errors.py imports Rule only under TYPE_CHECKING (no runtime import, no circular
  import risk).

38E - Reading a policy
  Read-only properties: name, key_by, rules, on_limit_exceeded, on_cache_failure,
  reset_on_success. rules is a tuple, always in minute, hour, day order, whatever
  order the rules were given in.
```

## DECISION 39: What does a Budget hold?

```text
Problem: a budget (6A) owned ONE policy, so one identity. A shared limit could not do
  what an endpoint can (Decision 11): limit per IP AND per account at once, across
  /login, /login/otp and /forgot-password.

Options:
  A) One policy per budget (as before)
  B) Several budgets on one endpoint: @shared_rate_limit(auth_ip, auth_user)
  C) A budget holds a fixed set of policies: Budget("auth", auth_ip, auth_user)

Pros / Cons:
  One policy (A)     - shared limits cannot combine identities
  Several (B)        + each budget stays one identity
                     - two names to keep in step; endpoints can combine budgets
                       differently, so "the auth limit" means different things per door
  Set of policies (C)+ the same multi-identity protection @rate_limit has (11)
                     + the budget still means exactly ONE thing (6A): a fixed set,
                       owned by the budget; endpoints only join
                     + a budget is just a name that makes a set of policies shareable

DECIDED: C.

39A - PolicySet
  An immutable tuple of policies, used by budgets (and by the decorator / limiter for
  an endpoint's policies). Checks when created, in this order:
  On the whole set:
    1. at least one policy                       -> EmptyPolicySetError
    2. at most PolicyConstants.MAX_POLICIES (5)  -> PolicyCountError
       (every policy adds keys to the one atomic check each request runs)
    3. every item is a Policy (a Budget is not)  -> TypeError
       (all items first, so a later non-Policy never fails with AttributeError)
  For each pair of policies, in the order written:
    4. the same name                             -> DuplicatePolicyNameError
       (policy names are not in keys, but errors and logs must tell them apart;
        default names, 42, can collide: IP and IP.from_argument are both "ip")
    5. equal identities (Decision 40: class + components; any order)
                                                 -> DuplicateIdentityError
       (the same value would be limited twice on one endpoint)
    6. the same key signature: the identity's sorted (kind, name) pairs (42)
                                                 -> IdentityKeyClashError
       (identities that are not equal - e.g. two custom "tenant" over different
        functions - but write the same keys whenever their values are equal;
        IP vs IP.from_argument differ in kind, so allowed)
  Then stored SORTED by the identity's key order: its components' (kind order, name)
  pairs (kind order of 40C: request_based, argument_based, model_based, custom).
    - the key order is unique within a set (check 6), so the order is total: the
      same policies in any order give the same PolicySet, and == (plain tuple
      equality) is order-independent
    - every set iterates in one fixed order, so the keys passed to the script are
      always in the same order
    - the checks run before sorting, so errors name policies in the order written
    - iteration, identities and repr follow the sorted order, not the written one
    - Rejected: a custom __eq__ (tuple's __hash__ would then disagree) and frozenset
      comparison (needs Policy and every action to be hashable)
    Example: PolicySet(by_tenant, by_user_id, by_ip, by_device)
             -> (by_device [header.x-device], by_ip [ip], by_user_id
                 [argument.user_id], by_tenant [tenant])
  Policy and PolicySet are unhashable (Policy defines __eq__ without __hash__);
  nothing hashes them, the registry keys budgets by name.
  Helpers: identities; on_cache_failure (FAIL_CLOSED if any policy is FAIL_CLOSED, 11);
  check_signature(signature, endpoint_name) for every policy (17, 18A, 34).
  Not checked here: "one identity name = one definition" across the whole limiter
  (Decision 9) - a set never holds two equal names; the limiter registry (build step
  11) sees every policy of every endpoint and compares Identity.definitions there.

39B - Budget
  Budget(name, *policies, count=CountMode.ALL, failure_statuses={401, 403})
  - name: check_name (it goes into the keys: rl:{budget[<name>]}:<identity>:..., 6, 69)
  - policies: a PolicySet (39A); a budget is not a Policy and cannot hold a budget
  - count: a CountMode                           -> TypeError otherwise
  - failure_statuses: a collection (not a str) of int status codes, each 400-499,
    stored as a frozenset copy                   -> TypeError / InvalidFailureStatusError
    checked by validate_failure_statuses(statuses, count, owner) (statuses.py), shared
    with the decorator; owner is "budget 'auth'" or "endpoint 'login'"
    (a 5xx is never a failure, 13B, so it would silently never match)
  - empty failure_statuses with count=FAILURES   -> InvalidFailureStatusError
    (no request would ever count)
  - count / failure_statuses apply to all policies of the budget (26)
  - everything else stays per policy: reset_on_success, lockouts, on_cache_failure
    (FAIL_CLOSED wins), Retry-After (the longest reported lockout) - as in 11
  - read-only properties: name, policies, count, failure_statuses
  The same Policy object may also be used alone (@rate_limit(policy)) or in another
  budget: the keys differ (endpoint code vs budget name), so counters are never shared.
  Unique budget names per limiter: the limiter registry (6B, build step 11).

39C - Errors (all ValueError subclasses)
  EmptyPolicySetError()
  PolicyCountError(count)                          .count
  DuplicatePolicyNameError(first, second)          .name, .first, .second
  DuplicateIdentityError(first, second)            .first, .second
  IdentityKeyClashError(first, second)             .first, .second
  InvalidFailureStatusError(owner, statuses, detail)         .owner, .statuses
```

## DECISION 40: How are components and identities compared and ordered?

```text
Problem: identities were compared by their component NAMES only (33D). Two custom
  identities with different names over the same function, Identity("id1", f) and
  Identity("id2", f), read the same value but counted as different. And comparing by
  names made IP and IP.from_argument the same identity although they read different
  sources.
```

### 40A: Component equality

```text
Options:
  A) By name only
  B) By the SOURCE of the value: class + what defines the source

Pros / Cons:
  Name (A)    - custom names are free labels: one function can hide behind two names
  Source (B)  + equality means "reads the same value"
              + library components: the generated name IS the source
                (header.x-api-key, argument.user_id, model.LoginRequest.username)
              + custom components: the resolver function

DECIDED: B.
  request_based / argument_based / model_based   equal if same class and same name
  custom                                         equal if same class and same resolver
                                                 (==, so the same bound method counts)
  REVISED: custom components are equal if same class, same NAME and same resolver.
    Reason: equality now means "exactly the same component". The name is in the key,
    so a different name is a different counter; Identity("id1", f) and
    Identity("id2", f) are different (same value under two names is allowed, at worst
    redundant). The dangerous case - same name, different resolver, so the same keys -
    is not an equality question; PolicySet refuses it by (kind, name) (Decision 42).
  shared / claimed are NOT compared: they are safety labels, they do not change which
  value is read. __hash__ hashes the class and the resolver (the resolver's hash, or
  its id() if unhashable); it leaves out the name, which stays consistent with __eq__
  (equal components always hash equally).
  Limit: "same resolver" means the same function object; two separately written lambdas
  (or two partial(...) objects) that behave alike count as different.
```

### 40B: Identity equality

```text
DECIDED: equal if same class and same sorted components; __hash__ hashes the same
  (class, components).
  IP vs IP.from_argument(x)     different (different sources, different keys) - 18A
  Identity("id1", f) vs ("id2", f)   different (revised 40A: the name is compared)
  Identity("t", f) vs ("t", g)       different (but same keys -> PolicySet, 42)
  IP | user vs user | IP        equal (order-independent)
```

### 40C: Component order

```text
Options:
  A) By name
  B) By kind (request_based, argument_based, model_based, custom), then by name

DECIDED: B - components implement __lt__ on (kind order, name); the kind order is the
  declaration order of IdentityComponentKind (its order property). Keys read grouped:
  ip|header.x-device|argument.user_id|model.LoginRequest.username|tenant.
  Changes every key once (done before anything reached Redis).
  Two custom components with the same name and different resolvers are neither equal
  nor ordered (__lt__ false both ways); harmless, because | refuses equal names
  BEFORE sorting (40D, check 2).
```

### 40D: Checks when combining with |

```text
In this order:
  1. count: more than IdentityConstants.MAX_COMPONENTS (currently 5) components
                                                       -> IdentityComponentCountError
  2. for each pair of components (one from each side):
     a. an EQUAL component on both sides                -> DuplicateComponentError
        ("you combined the same thing twice": from_header("X") | from_header("X"),
         Identity("t", f) | Identity("t", f))
     b. otherwise the same NAME on both sides           -> DuplicateComponentNameError
        (two different components share a name, so they would write the same key
         part: Identity("t", f) | Identity("t", g); also refuses IP | IP.from_argument,
         both named "ip")
     Equal components always have equal names (40A), so a. is checked FIRST: with the
     name check first, a. could never trigger. Revised: first decided name check
     first, which left DuplicateComponentError unreachable; the order was swapped so
     each error has its own meaning.
  3. build: Identity._from_components checks the count again, then sorts (40C)
All errors are ValueError subclasses (HeimdallValueError, 52):
  IdentityComponentCountError(component_names, maximum)  .component_names, .maximum
  DuplicateComponentNameError(name)                      .name
  DuplicateComponentError(first, second)                 .first, .second
```

## DECISION 41: Must a custom identity have a name?

```text
Problem: every name the user must type makes the library harder to use. Components and
  library identities (IP, from_*) already get generated names; only custom identities
  (Identity(name, resolver)) need a user-given name. Could it be optional or removed?
  The name is part of every key (the key segment and the hashed kind[name]value, 33C),
  so whatever produces it must give the SAME name in every process and after every
  restart.

Options:
  A) Mandatory (as now)          Identity("tenant", get_tenant)
  B) Optional, default from the  Identity(get_tenant) -> "myapp.limits.get_tenant"
     function's module + qualname (lambdas / factory-made functions / bound methods
                                  must still pass name=)
  C) Removed, always derived     only module-level functions allowed
  Rejected outright: hash(resolver) or id(resolver) - based on the memory address, so
    they change on every restart and differ between worker processes: counters would
    be lost on restart and split per worker.

Pros / Cons:
  Mandatory (A)  + keys independent of refactoring: renaming the function or moving it
                   to another module changes nothing in Redis (counters and lockouts
                   survive the deploy)
                 + lambdas, factory-made functions and bound methods all work
                 + readable keys and errors (rl:{...}:...tenant...:..., MissingIdentity: tenant)
                 - one name to type per custom identity
  Optional (B)   + no name needed for module-level functions
                 - without a name, renaming or moving the function silently starts new
                   counters and frees locked-out clients on the next deploy
                 - two ways to name; lambdas and factories still need name=
  Removed (C)    - every refactor resets limits; lambdas, factories and bound methods
                   cannot be used at all

DECIDED: A - the name stays mandatory.
  The name is the identity's stable anchor in Redis, chosen by the user and independent
  of the code.
  Changing the resolver while keeping the name is an in-place update: keys depend on
  name, kind and VALUE, not on the function, so
    - where the new resolver returns the same values, the keys are the same and
      counters / lockouts carry over (usually what is wanted);
    - where it returns different values, those use new keys; the old keys expire by
      their own TTLs (rule windows, lockout durations).
  Changing the name (or the kind) starts new keys, by design.
  Two custom identities with different names over the same function are different
  identities (Decision 40A, revised) with different keys; both on one endpoint are
  allowed. Same name over different functions -> same keys -> refused by PolicySet
  (Decision 42).
```

## DECISION 42: How are a policy's keys kept apart, and must a policy have a name?

```text
Problem: since Decision 40 compares identities by the SOURCE of their value, two
  different identities can still have the same names, e.g. two custom identities named
  "tenant" over different functions. Keys hold the identity names (segment) and a hash
  of kind[name]value (33C), not the policy name (11), so such policies write the SAME
  keys whenever their values are equal: one counter instead of two, a lockout of one
  policy blocking the other. Separately: every name the user must type hurts usability;
  policies always needed a name.

Options (keeping keys apart):
  A) Identity-based keys (as now) + PolicySet refuses two identities with the same
     (kind, name) tuple
  B) Put the policy name into the key: rl:{<endpoint>:<policy>:<identity>:<hash>}
  C) Put the policy's index in the sorted PolicySet into the key
  D) Any of the above, plus flushing on start to "refresh" after config changes

Pros / Cons:
  Identity-based (A) + a policy's keys depend only on what it counts: adding, removing
                       or reordering policies never moves anyone's counters
                     + an in-place update (see below) keeps the same keys
                     + rolling deploys: old and new instances agree on every unchanged
                       policy's keys
                     + renaming a policy never touches Redis
                     - one more check in PolicySet
  Policy name (B)    + keys unique by construction
                     - renaming a policy resets its counters and lockouts; longer keys
  Index (C)          - stable only while the set never changes: adding a policy shifts
                       the indexes, so existing counters and lockouts end up under
                       ANOTHER policy (worse than a reset: a user can be locked by
                       someone else's history); during a rolling deploy old and new
                       instances number differently (same reason as 19 D, 33D)
                     - whatever the set is sorted by is already a stable unique
                       identifier, so the index adds nothing
  Flush on start (D) - rejected in 20D (wipes every instance's counters and lockouts on
                       every start, frees locked-out clients on deploy); and it cannot fix
                       a rolling deploy, where old instances keep writing with the old
                       numbering. Development uses limiter.flush() deliberately instead.

DECIDED: A.
  Keys: rl:{<endpoint_code>}:<identity names>:<hash>:<window> (unchanged, 11; layout: 69).
  PolicySet refuses a policy whose identity's sorted (kind, name) tuple is already in
  the set: same kinds and names -> same segment and same hash prefix -> the same keys
  whenever the values are equal (values are only known per request, so the tuple
  decides). IP and IP.from_argument differ in kind -> different hashes -> allowed.

Policy name:
  The name is no longer in any key, so it only serves errors and logs.
  DECIDED: optional and keyword-only, defaulting to key_by.name:
    Policy(key_by, *rules, name=None, on_limit_exceeded=Reject(),
           on_cache_failure=OnCacheFailure.FAIL_CLOSED, reset_on_success=False)
    Policy(IP, MinuteRule(5))                  -> name "ip"
    Policy(USERNAME, HourRule(20))             -> name "model.LoginRequest.username"
  Two policies defaulting to the same name in one set are caught by the name check
  (DuplicatePolicyNameError); the user then names one (e.g. IP and IP.from_argument).
  What the user names after this: custom identities (41) and budgets (6B), nothing else.

In-place updates of a policy (same identity -> same keys, reinterpreted):
  raise a limit          existing entries count against the new limit at once
  lower a limit          a client above the new limit is rejected until entries age out
  add a rule             a new, empty hash for that window (counts from the deploy)
  remove a rule          its hash is no longer read and expires by its TTL
  shorter / longer lock  existing locks keep their TTL; new locks use the new duration
  Lockout -> Reject      an existing lock key remains until it expires; whether it is
                         still honoured is decided with the script (build step 6)
  Escalating steps       the strikes key stays; the current strike uses the new list
  flags, on_cache_failure, reset_on_success, report_retry_after   no effect on keys
  new identity (key_by)  new keys; the old ones expire by their TTLs
  rename the policy      no effect on keys
  During a rolling deploy, old and new instances briefly apply different settings to
  the same keys - harmless, never a wrong attribution.
```

## DECISION 43: How does an endpoint join a budget, and must a budget be named?

```text
Problem: the budget name is in the key (rl:{budget[<name>]}:..., 6, 69) and must be unique
  per limiter (6B). Open: does an endpoint refer to a budget by its object or by its
  name, and could the library assign the name itself?
```

### 43A: How an endpoint refers to a budget

```text
Options:
  A) The Budget object only    - @limiter.shared_rate_limit(auth)
  B) The name only             - @limiter.shared_rate_limit("auth")
  C) Both

Pros / Cons:
  Object (A)  + a typo fails at import (NameError); the editor finds every use
              + the policies, count and failure_statuses come with the object;
                nothing to look up
              + sharing is visible in the code: the same object on every endpoint
  Name (B)    - a typo is only found at bind (or never, if it creates a new budget)
              - needs a lookup from name to Budget, so budgets must be registered
                before the decorators run
  Both (C)    - two ways to do one thing; carries all the cons of B

DECIDED: A - @limiter.shared_rate_limit(budget) takes only a Budget object; a name
  string is refused (TypeError). The name inside the Budget is used only for the key
  and the registry's uniqueness check.
  Looking a budget up by name is a separate limiter method, get_budget (Decision 44);
  the decorator's signature does not change.
```

### 43B: Must a budget have a name?

```text
Options:
  A) Mandatory, user-given            - Budget("auth", ...)
  B) Assigned by the library:
     B1) a counter (budget 1, 2, ...)
     B2) a hash of the budget's policies
     B3) the variable name

Pros / Cons:
  Mandatory (A)  + the same on every instance and across deploys: a stable anchor in
                   Redis (same reasoning as custom identity names, 41)
                 + readable in Redis
                 - one more name to type (budgets are few and deliberate)
  Counter (B1)   - depends on creation order: instances and deploys can disagree and
                   counters land under ANOTHER budget (as indexes, 19 and 42)
  Hash (B2)      - any change to a limit renames the budget: every counter and
                   lockout resets; two budgets with equal policies silently merge
  Variable (B3)  - not reliably readable in Python; renaming a variable resets
                   counters

DECIDED: A - the budget name stays mandatory and user-given, checked by check_name.
  Unique per limiter through the registry (6B, build step 11).
```

### 43C: Same name, different Budget object

```text
Options:
  A) Same object only - another object with the same name is an error,
                        even if its configuration is equal
  B) Equal configuration - another object is accepted if name, count,
                        failure_statuses and policies are equal (first one kept)
  C) First or last wins, silently

Pros / Cons:
  Same object (A)   + one rule: "a budget is one object; share it" - the same as
                      43A (decorators take the object)
                    + duplicated definitions (copy-paste, two modules) are caught the
                      day they are written, before they can drift apart
                    + a plain identity check (is); no Budget.__eq__ needed
                    + a simple error message: "another object named 'auth'"
                    - a budget factory (def auth_budget(): return Budget(...)) called
                      twice fails; so does re-importing the budget's module into the
                      same limiter (importlib.reload, a test importing the app twice)
  Equal config (B)  + tolerates factories, re-imports and copy-pasted definitions
                    - copies drift: editing one copy later fails at startup in a
                      module nobody touched
                    - needs Budget.__eq__; the error must explain WHAT differs
                    (the comparison cost is not an argument either way: at most
                     5 policies, once per registration, at startup)
  Silent (C)        - one budget's counters used with another budget's rules. Ruled out.

DECIDED: A - first decided as B, revised to A.
  Registering (add_budget or a decorator, 44A):
    same object                 -> nothing happens
    another object, same name   -> DuplicateBudgetNameError(name, existing, duplicate),
                                   a ValueError, at once (at import), even if the
                                   configuration is identical:
      "budget 'auth' is already registered with another Budget object; create the
       budget once and pass that same object to every endpoint"
  Copy-pasting Budget("auth", ...) into every decorator therefore fails; the docs
  show one shared definition, imported where it is used.
  Budget needs no __eq__.
```

## DECISION 44: How are budgets registered with the limiter, and found by name?

```text
Problem: budget names are unique per limiter (6B), so every budget must reach the
  limiter's registry. A budget can be created beforehand or inline in the decorator.
  When is it registered, and can code find a budget by its name (e.g. an admin route
  that receives the name as a string)?
```

### 44A: Registration

```text
Options:
  A) Automatic - the decorator registers the budget when it is first used
  B) Explicit  - limiter.add_budget(budget) / RateLimiter(budgets=[...]) before use;
                 an unregistered budget is an error
  C) Both      - automatic, and add_budget is also public

Pros / Cons:
  Auto (A)      + nothing extra to write; no step to forget
                + works with budgets created beforehand or inline
                - a budget no endpoint uses is never registered (harmless: no keys)
  Explicit (B)  + one place lists every budget
                - an extra step that adds no safety: the decorator has the object
  Both (C)      + add_budget exists anyway (auto-registration calls it); making it
                  public costs little
                + reserving names: a clash fails at the central add_budget call, not
                  wherever the second decorator happens to be
                + admin tooling (flush, unlock) sees every budget, even ones not yet
                  on a route
                - two paths; budgets may be registered but never used (-> warning)

DECIDED: C - documented way: automatic. limiter.add_budget(budget) is public as well.
  - registration runs at import (the decorator line); it needs only the Budget object,
    not the routes, so a clash fails before bind
  - registering the same object again does nothing (either order of add_budget and
    decorator)
  - another object with the same name -> DuplicateBudgetNameError at once, even if
    its configuration is identical (43C)
  - add_budget("auth") (a string) -> TypeError; objects only (43A)
  - inline budgets work, but no other endpoint can join them (a second inline
    Budget("x", ...) is another object); a plain @limiter.rate_limit does the same
    job for one endpoint, so the docs prefer budgets created beforehand
```

### 44B: Unused budgets

```text
Options:
  A) Error at bind
  B) Warning at bind
  C) Nothing

DECIDED: B - at bind (when every route is known), every registered budget that no
  endpoint uses is reported as a WARNING through the library's logger
  (logging.getLogger("fastapi_heimdall")), not warnings.warn, so it lands in the
  app's normal logs.
  Reason: an unused budget has no keys and does no harm, and may be intentional (an
  endpoint disabled by configuration); a warning still points at a forgotten
  decorator without breaking startup.
```

### 44C: Looking a budget up by name

```text
Options:
  A) Accept a name in the decorator: @limiter.shared_rate_limit("auth")
  B) A separate lookup on the limiter: limiter.get_budget("auth")
  C) No lookup

Pros / Cons:
  Name in decorator (A)  - changes the decorator signature; reverses 43A
                         - import order: add_budget must run before every router
                           module is imported, or it fails with "not registered"
  get_budget (B)         + decorator stays object-only (43A)
                         + admin routes receive names as strings from HTTP; the app
                           needs no own name -> budget mapping
                         - in a decorator it has the same import-order caveat, but the
                           call is explicit in the user's code, so the cause is visible
  None (C)               - every app keeps its own mapping for admin tools

DECIDED: B - limiter.get_budget(name) -> the registered Budget.
  - unknown name -> UnknownBudgetError(name), a KeyError subclass; its message lists
    the registered names. Never None (a silent None fails later, far from the cause).
  - finds only registered budgets: through add_budget, or auto-registered by a
    decorator that has already run.
  - the docs recommend passing the object in decorators; get_budget is mainly for
    admin tooling (e.g. unlock, after v1).
```

## DECISION 45: How is a locked-out client unlocked?

```text
Problem: a lockout (Lockout, RandomLockout, EscalatingLockout) blocks a client until
  its key expires. Support staff need to free one client early ("customer X was
  locked out by mistake"), on an endpoint or in a budget. Built AFTER v1.
```

### 45A: Who triggers it

```text
Options:
  A) A Python call on the limiter; the app exposes it through its own admin route
  B) A route defined by the library (body / query names the policies)

Pros / Cons:
  Python call (A)  + authentication stays the app's (library boundary: no app auth)
                   + the app chooses route, request format and who may call it
  Library route (B)- runs an admin endpoint inside every app; its auth is app-specific
                   - anyone reaching it can free locked-out attackers

DECIDED: A. The library defines no routes. It never unlocks "the caller of the
  request itself" (a locked-out client could free itself).
```

### 45B: How is the target named

```text
Options:
  A) One method, target = route string or Budget  - limiter.unlock(target, values)
  B) Two methods                                  - unlock_endpoint / unlock_budget

Pros / Cons:
  One (A)  + one API to learn
           - a budget NAME passed as a string reads as a route; the error must explain
  Two (B)  + mirrors the separate decorators (6C): each method takes one type
           + explicit; a budget name passed by mistake is a TypeError at once
           + no real branching in admin code: a caller always knows statically which
             one it needs (like pydantic's model_validate / model_validate_json)
           - two names for one operation (one shared internal function)

DECIDED: B.
  await limiter.unlock_endpoint(route_template, values, *, policies=None,
                                reset_counts=False)
    - route_template: the FULL URL TEMPLATE including every router prefix, as bind
      found it (19): "/users/{user_id}/export", not "/users/42/export" and not the
      path written in the decorator ("/{user_id}/export"). Prefixes are only added
      when a router is included, so the same suffix can exist under several routers
      (/users/... and /admin/...), each a separate endpoint with its own code and
      counters. An endpoint limit has no name of its own; the template identifies it
      (its code is the hash of the method and the template, 74). The endpoint FUNCTION
      is not accepted: one function mounted at two paths has two codes (19).
    - unknown template -> error, never a partial match. The message suggests:
        1. registered templates that END WITH the given path (a missing prefix):
           "no endpoint with route '/{user_id}/export'; did you mean
            '/users/{user_id}/export' or '/admin/{user_id}/export'?"
        2. otherwise close matches for typos (difflib.get_close_matches over the
           registered templates)
        3. otherwise none
      Suggestions are only text: the call never unlocks a guessed endpoint.
  await limiter.unlock_budget(budget, values, *, policies=None, reset_counts=False)
    - budget: the Budget OBJECT (as shared_rate_limit, 43A); a string -> TypeError.
      An admin route that receives a name uses limiter.get_budget(name) (44C).
```

### 45C: What gets unlocked

```text
  values: a mapping {Identity: value}, e.g. {IP: "1.2.3.4", USERNAME: "alice"}.
  1. Find the PolicySet and the key scope (endpoint code or budget[<name>]) through
     the registry.
  2. A policy is unlocked only if the values cover EVERY component of its identity:
     the key's hash covers all components together (33C), so without every value
     the key cannot be recomputed (and cannot be found by scanning).
       values {IP}            -> IP: yes;  IP | USERNAME: no;  USERNAME: no
       values {IP, USERNAME}  -> all three
     Extra values are ignored, so one call can unlock several policies.
  3. For each covered policy (optionally only those in policies=[...], given as
     Policy objects - no names needed): recompute the key with keys.py (the same
     code the script uses) and delete its :lockout key; with reset_counts=True also
     :strikes and the rule hashes.
  4. No policy covered -> error. Never "unlock all": a missing argument must fail
     safe; mass unlocking, if ever offered, is a separate explicit call.
  Limit of the key layout (one hash per identity, 33C): a composite can only be
  unlocked with all its values; lockouts mostly sit on single identities like IP.
```

## DECISION 46: Should an endpoint limit have its own object, like Budget?

```text
Problem: a shared limit is passed as an object (@limiter.shared_rate_limit(budget)),
  an endpoint limit as loose arguments (@limiter.rate_limit(*policies, count=...,
  failure_statuses=...)). Should endpoint limits get a public object too, e.g.
  @limiter.rate_limit(EndpointLimit(login_ip, login_user, count=...))?

Options:
  A) Keep the arguments: @limiter.rate_limit(*policies, count=..., failure_statuses=...)
  B) A public object:    @limiter.rate_limit(EndpointLimit(...))
  C) Accept both

Pros / Cons:
  Arguments (A)  + the common case is one short line; nothing new to learn
  Object (B)     + symmetric with Budget; one configuration reusable on several
                   endpoints
                 - confusing next to Budget: a reused Budget SHARES counters, a reused
                   EndpointLimit would not (each endpoint keeps its own) - two
                   look-alike objects with opposite behaviour
                 - one more class, one more wrapping step on every endpoint
  Both (C)       - two ways to do one thing

DECIDED: A.
  A Budget is an object because it is SHARED: several endpoints point to one thing,
  and that thing needs a name for the key. An endpoint limit belongs to one endpoint
  and its key comes from the route: nothing to share or name. Reuse already works:
  policies are objects; count / failure_statuses are two keyword arguments (an app
  may wrap them, e.g. functools.partial(limiter.rate_limit, count=..., ...)).
  Internally the decorator still records its settings on the function (the tag of
  Decision 19); that record is not public.
```

## DECISION 47: How are requests exempted from limits?

```text
Problem: some requests should never be limited: health checks, monitoring, internal
  networks, staff. Where is that set, how do the levels combine, and what does an
  exempt request do?
```

### 47A: What exempt does

```text
DECIDED: all-or-nothing. exempt is a predicate over the request; when it returns
  True the request skips the WHOLE limit: no identity is resolved, no script call,
  nothing counted, never a 429 or 401 from the limiter.
  Rejected: per-policy exempt (skip one policy, check the others). Well-defined
  (all-or-nothing then applies to the checked policies; refunds and resets only touch
  written counters) but "exempt" would have two meanings and the script partial key
  sets. Can be added later without changing anything else.
```

### 47B: Where it is set

```text
Options:
  A) Limit level only (decorators)
  B) Policy level only
  C) Limiter-wide and limit level
  D) Every level (limiter, limit, policy)
  E) On the Budget (for shared limits) instead of the decorator

Pros / Cons:
  Limit only (A)     - health checks / monitoring repeated on every decorator
  Policy only (B)    - "skip everything" needs exempt on every policy; partial key sets
  Limiter + limit (C)+ global cases in one place, precise cases per endpoint
  Every level (D)    - hardest to reason about ("why was this not limited?")
  On the Budget (E)  + every endpoint of a budget exempts alike
                     - who may use an endpoint is endpoint logic, not the budget's:
                       the budget limits HOW MUCH, exempt decides WHO is limited

DECIDED: C - limiter-wide and per decorator; not on Policy, not on Budget.
  RateLimiter(..., exempt=fn)                             default for every limit
  @limiter.rate_limit(*policies, ..., exempt=...)         endpoint limit
  @limiter.shared_rate_limit(budget, exempt=...)          shared limit, per endpoint
  For budgets this lets endpoints of one budget exempt differently. Safe: an exempt
  request is never written, so the shared counters only ever hold real, counted
  requests and keep one meaning - unlike count (26), which changes what the counters
  mean and therefore stays on the Budget.
```

### 47C: How the levels combine

```text
Options:
  A) OR       - exempt if any level says so
  B) Override - the most specific level that is set wins

Pros / Cons:
  OR (A)        + simple; a lower level can only add exemptions
                - an endpoint cannot opt out of the limiter-wide exemption
  Override (B)  + a sensitive endpoint (login, payment) can exempt nobody
                - three states to understand

DECIDED: B - default / override.
  decorator exempt=None (default)  -> inherit the limiter's predicate (none if unset)
  decorator exempt=fn              -> fn replaces the limiter's predicate
  decorator exempt=False           -> nobody is exempt here, not even the limiter's
                                      exemptions
```

### 47D: Security

```text
  The predicate must rely only on PROVEN values: the connection IP (proxies resolved
  by the server, 18), or a user the app's auth already verified. A header or cookie
  ("X-Internal: true") can be sent by anyone and turns exempt into a bypass of every
  limit - same reasoning as claimed identities (14). The library cannot check this
  (the predicate is arbitrary); the docs say it at every exempt parameter.
  The predicate (decided after 56):
    - receives the IdentityContext - the same data as identity resolvers: the
      Request, the route, and the endpoint's resolved arguments (so the result of
      FastAPI dependencies, e.g. the authenticated user, is already there)
    - may be sync OR async: the wrapper calls it and awaits the result if it is
      awaitable (inspect.isawaitable) - covers async def, plain functions and callable
      objects with an async __call__. Docs: keep sync predicates fast (they run on the
      event loop); use async def for I/O. (Identity resolvers stay sync only.)
      Options considered: sync only (consistent with resolvers; most work is already
      done by dependencies) / both (CHOSEN: an async allowlist lookup is a real need,
      and it costs one isawaitable check)
    - must return exactly True or False, so a truthy object (a user record, a
      non-empty string) can never exempt a request by accident
    - everything that goes wrong inside the predicate is ONE error type, like custom
      identity resolvers (IdentityResolverError, 9B):
        it raises        -> ExemptResolverError(owner, repr(exc)), raised FROM the
                            original (raise ... from exc), so its traceback stays
                            attached for logs
        it returns a non-bool -> ExemptResolverError(owner, "must return True or
                            False, got <type>")
      ExemptResolverError(owner, detail) is a HeimdallError; message
      "<owner>: exempt predicate failed: <detail>". No handler catches it: the client
      sees a generic 500 Internal Server Error - nothing from the predicate reaches
      the response.
      Options considered for an exception: propagate (CHOSEN, loud - the bug gets
      fixed) / fail closed (treat as not exempt - quieter, hides a broken predicate)
  Values: the limiter takes None or a function; a decorator takes None, a function
  or False; exempt=True is refused (TypeError) - removing the decorator is the
  honest way to switch a limit off.
```

### 47E: Per-policy exempt (planned, after v1)

```text
  Not in v1: every current case (health checks, monitoring, internal networks, staff)
  is covered by 47B, and it touches the script (partial key sets; refunds and resets
  must know which policies were written). Adding it later changes nothing in v1: a new
  optional Policy(..., exempt=...) argument; existing setups behave as before.
  Order when added:
    1. the limit-level gate (limiter -> decorator, 47C); exempt -> the whole limit is
       skipped, nothing below runs
    2. otherwise each policy's own exempt filters only that policy (not checked, not
       written)
    3. every policy filtered out -> treated as exempt (no script call)
    4. the remaining policies are checked all-or-nothing (2); refunds and
       reset_on_success only touch those
  A policy's exempt is a FILTER, not part of the override chain: it can only remove
  its own policy, never cancel the limit-level decision.
  For shared limits it sits inside the Budget (the budget owns its policies), so every
  endpoint of the budget applies it alike - consistent with 26.
```

## DECISION 48: How is the hashed identity string encoded?

```text
Problem: every key ends its hash tag with ONE hash over the identity's resolved
  string (9C, 33C). That string must be different for every different tuple of
  values, or two callers share one counter and one lockout. The 33C format
  kind[name]value joined by ":" is not exact: a value may contain text that looks
  like the joiner plus the next component's prefix.

  Example: identity from_header("X-A") | from_header("X-B")
    P1 = request_based[header.x-a]     P2 = request_based[header.x-b]
    Client 1: X-A = "a:request_based[header.x-b]b"   X-B = "c"
    Client 2: X-A = "a"                              X-B = "b:request_based[header.x-b]c"
    both  ->  request_based[header.x-a]a:request_based[header.x-b]b:request_based[header.x-b]c
  Different value pairs, the same string, the same key. Joining loses where a value
  ends; that is a property of the ENCODING, not of the identity the user built
  (the same values from two requests SHOULD share a key - that is unaffected).
  Severity: needs a composite whose parts are all client-controlled; then a client
  could send the other's values directly anyway, so it is a correctness gap, not a
  security hole.
```

### 48A: How each value is delimited

```text
Options:
  A) Bare values joined by "," (no kind, no name)
  B) kind[name]value joined by ":" (33C as first decided)
  C) Brackets around the value: {kind}[name](value)
  D) One length for the whole string
  E) Escaping (e.g. a JSON list of [kind, name, value])
  F) A length per value: kind[name]<length>:value

Pros / Cons:
  Bare values (A)   - IP and IP.from_argument (both named "ip") build the same keys:
                      the kind is in neither the readable part nor the hash
                    - ("a,b", "c") and ("a", "b,c") give the same string
  kind[name] (B)    + separates kinds and components in practice
                    - not exact (example above)
  Brackets (C)      - a value can contain the closing marker itself ("){"), so the
                      same collision returns:
                      {request_based}[header.x-a](a){request_based}[header.x-b](b)...
                      equals the string built from the other value split
                    - any delimiter fails while values may contain any character;
                      depth counting fails on unbalanced values ("a)")
  Total length (D)  - the colliding strings are identical, so their total lengths are
                      too: it only separates strings that already differ
  Escaping (E)      + exact by construction (the delimiter inside a value is rewritten)
                    - more text; hand-written escaping is easy to get subtly wrong
  Length per value  + exact: reading from the left, the length says how many
  (F)                 characters belong to the value, whatever they contain
                    + a few characters more in the hash INPUT; the key keeps its fixed
                      16 hex hash
                    + the same framing network protocols use

DECIDED: F - a length per value. (Where kind[name] goes - readable part or hash -
  is 48B: kind[name] is readable, the hash holds only the values.)
  One value:  <length>[<value>]
              length = len(value) in characters (Python str), value = the converted
              value (VALUE_CONVERTERS)
  Several:    in key order (kind order, then name; 40C), joined by "|"
  e.g.  5[alice]|7[1.2.3.4]
        the two-header example:
          28[a:request_based[header.x-b]b]|1[c]
          1[a]|28[b:request_based[header.x-b]c]
          -> different strings, different hashes
  Hashed once (SHA-256, first 16 hex, 9C).

  Decoding (why it is exact):
    1. digits up to "[" are the length ("[" is never a digit, so a value starting
       with digits - "1.2.3.4", "42" - cannot run into the length)
    2. exactly that many characters after "[" are the value, whatever they contain
       ("[", "]", "|", ":" are just counted characters): 3[a]b] -> "a]b"
    3. the next character MUST be "]" - it sits at a computed position, so the
       parser checks it rather than searching for it: a built-in end-of-value check
    4. then "|" or the end
  Boundary choices considered:
    <length>:<value>     exact, one character less per value; but ":" also separates
                         the key's sections, which is confusing wherever the string is
                         shown (debug logs); no end-of-value check
    {<length>}<value>    exact; one more character, no end check
    <length>|<value>|... exact, but "7|1.2.3.4|5|alice" reads like four values - one
                         character, two roles
    <length>[<value>]    exact; the closing "]" is checked at its computed position;
                         mirrors the readable part (r[ip] <-> 7[1.2.3.4]), so a debug
                         line reads naturally; no ":"                           CHOSEN
  Overhead: 1 character per value more than <length>:<value>; only in the hash INPUT,
    which is never stored - the key keeps its fixed 16 hex hash.
  Separator between values: "|". With a length on every value the separator plays no
    part in correctness; "|" matches the readable part, where "|" separates
    components.

  The order of values is fixed by the sorted components, so the same values always
  give the same string.
  Uniqueness then holds:
    - within one policy, between callers: the per-value length
    - between policies of one scope: the kind and name in the readable part (IP vs
      IP.from_argument: r[ip] vs a[ip]) plus PolicySet's key-signature check (42)
    - between scopes: the scope part of the key
    - left: SHA-256 truncated to 64 bits - negligible
  Changes every key once; safe now (nothing has reached Redis).
```

### 48B: What goes in the readable part, and what in the hash?

```text
Problem: the readable part of the key holds the identity names (9D); the hash holds
  what makes the key unique. Uniqueness only needs kinds, names and values to be
  covered SOMEWHERE in the key - the question is which part carries what.
  Readable names add nothing to uniqueness; they serve people, SCAN and monitoring.

Options:
  A) Names readable, kind[name] inside the hash
       {ip|header.x-user : hash(request_based[header.x-user]5:alice:request_based[ip]7:1.2.3.4)}
  B) Names readable, only kinds and values in the hash (names dropped from the hash)
       {ip|header.x-user : hash(request_based[5:alice]:request_based[7:1.2.3.4])}
  C) kind[name] readable, only the length-prefixed values in the hash
       {request_based[header.x-user]|request_based[ip] : hash(5:alice:7:1.2.3.4)}
  D) As C, with one-letter kind codes (r request_based, a argument_based,
     m model_based, c custom)
       {r[header.x-user]|r[ip] : hash(5:alice:7:1.2.3.4)}

Pros / Cons:
  Names + kind[name] in hash (A)
            + the hash alone identifies identity AND values; uniqueness does not
              depend on the readable part (a later layout change cannot weaken it)
            + the shortest readable part
            - IP and IP.from_argument look the same in Redis ("ip"); the kind is
              only inside the hash
            - SCAN cannot select by kind
  Names, kind in hash only (B)
            - several components share a kind (two headers are both request_based)
              and may carry the same value: inside the hash only kind[name] binds a
              value to its component; without the name the hash depends on the
              readable part to be unique. No gain over A (the key length is the same).
  kind[name] readable (C)
            + the kind is visible: IP vs IP.from_argument can be told apart in Redis
            + SCAN by kind (e.g. every argument_based[...] key)
            + uniqueness holds: the readable part carries kinds and names (distinct
              within a scope by PolicySet's key-signature check, 42), the hash over
              length-prefixed values is exact between callers
            - the hash is only unique TOGETHER with the readable part (reverses the
              self-contained hash of A)
            - longer keys: "request_based[...]" adds ~15 characters per component, in
              every key of every caller
  Short codes (D)
            + all the pros of C at a small cost (2-3 characters per component)
            - the codes need a legend (docs; the enum)

DECIDED first: A (the name stays inside the hash, so the hash is self-contained).
REVISED: D by default, C selectable per limiter.
  Key:  <prefix>:{<scope>}:<code>[<name>]|<code>[<name>]:<hash>:<suffix>   (layout: 69)
        rl:{7e93fba0bc7a}:r[header.x-user]|r[ip]:<hash>:minute
  Readable part: every component as <kind code>[<name>], in key order (40C), joined
    by "|". Kind codes: r request_based, a argument_based, m model_based, c custom
    (kept with IdentityComponentKind; a new kind needs a new, unused code).
  Hash input: only the values, each as <length>[<value>], in the same order, joined
    by "|" (48A); SHA-256, first 16 hex (9C).
    rl:{7e93fba0bc7a}:r[header.x-user]|r[ip]:<hash of "5[alice]|7[1.2.3.4]">:minute
  Uniqueness: the readable part separates the policies of one scope (kinds + names;
    PolicySet's key-signature check, 42); the hash separates callers (exact, 48A).
    The hash is only unique together with the readable part - any later change to the
    readable part must keep kinds and names in it.
  RateLimiter(..., long_keys=False)
    False (default) -> D: one-letter kind codes
    True            -> C: full kind words (request_based[ip]) - longer keys, no legend
    - one setting for the whole limiter, never per policy or endpoint: two layouts in
      one limiter would split counters
    - switching it changes EVERY key: all counters, lockouts and strikes restart (old
      keys expire by their TTLs); every instance must use the same value - during a
      rolling deploy old and new instances would count into different keys
    - the docs recommend choosing once; development can use limiter.flush()
```

## DECISION 49: What does a decorator record about an endpoint?

```text
Problem: the decorators run at import, routes are only known at bind (19), and many
  later steps need the same facts about a decorated endpoint: the stacking guard (6C),
  bind, the request path, the outcome middleware, flush, unlock (45), the
  unused-budget warning (44B). Loose attributes on the user's function would make
  every step know which attributes exist for which kind of limit.

Options:
  A) Loose attributes on the function
  B) One internal object per decorated function, two kinds with a common base

Pros / Cons:
  Loose (A)    - every reader knows the attribute set of both kinds; easy to drift
  Object (B)   + one typed place to read from; the two kinds differ only in where
                 policies, counting and scope come from
               + validation happens once, at decoration (import)

DECIDED: B - internal, not public (Decision 46 keeps endpoint limits object-free for
  users). In limits.py:
  _Route             one served (template, method): the full route template (checked
                     by validate_endpoint_url) and one HTTP method, stored as a plain
                     upper-case str and validated as an HTTP token (custom methods such
                     as PURGE allowed); hashable, equal by (template, method)
  _Limit (base)      function, qualname (module.qualname), owner ("endpoint
                     '<qualname>'", the prefix of every error message), exempt,
                     routes (a set of _Route), templates, frozen;
                     add_route(template, method), freeze(), inject_self();
                     abstract: scope, scope_value(route), policies, count,
                     failure_statuses
  _EndpointLimit     @limiter.rate_limit: its own PolicySet, count, failure_statuses
                     (validate_failure_statuses); scope KeyScopes.ENDPOINT;
                     scope_value(route) = the route's template, raw - only after
                     checking the route is one of the limit's routes
  _SharedLimit       @limiter.shared_rate_limit: a Budget object only (43A); policies,
                     count, failure_statuses come from the budget; scope
                     KeyScopes.BUDGET; scope_value(route) = budget[<name>] for every
                     route
  exempt: None, False or a callable (47C); True -> TypeError ("would switch the limit
  off; remove the decorator instead"); anything else -> TypeError.
  Default identity equality (no custom __eq__ / __hash__): "this exact limit".

  Function <-> routes is many-to-many:
    - one function can serve several templates (stacked route decorators,
      include_router under two prefixes) and several methods per template; one limit
      holds all of them as _Route objects
    - an endpoint limit counts SEPARATELY per template (the scope value is the
      template, hashed by keys.py - 19); sharing across paths is what a Budget is for
    - hashing happens only in keys.py; the limit hands over the raw scope value

  Tagging (replaces an id-based registry):
    - inject_self() sets the limit itself on the function as the attribute
      LimitConstants.ENDPOINT_METHOD_TAG_NAME ("__heimdall_limit__"); bind finds a
      route's limit with getattr(route.endpoint, tag)
    - called by the decorator once the limit is fully built, so a limit that fails
      validation never leaves a tag; the tag must end on the function FastAPI
      registers (the decorator's wrapper)
    - stacking guard (6C): the function already tagged by ANOTHER limit -> ValueError
      ("already has a rate limit; an endpoint can have only one @rate_limit or
      @shared_rate_limit decorator"); tagging the same limit again is harmless
    - after freeze -> RuntimeError ("cannot tag the endpoint after bind")
    - Rejected: a module-level registry with per-instance ids - it mixed limiters and
      apps (6B / 44 put the registry on the limiter), grew across tests, needed locks
      and custom equality; the attribute itself is the link

  bind (build step 11):
    - walks app.routes in order; for each route whose endpoint carries a tag, adds one
      _Route per method (Starlette adds HEAD to every GET route; both share the limit)
    - shadowed duplicates: a (template, method) already added by an EARLIER route is
      skipped - Starlette answers with the first match, the later function never runs;
      warning, or error with strict=True
    - then freeze() on every limit: no routes -> UnboundEndpointError (a
      HeimdallRuntimeError, 52); add_route after freeze -> RuntimeError ("routes
      cannot be added after bind")
    - bind(app, strict=False): unbound limits are logged as warnings (an unbound
      function is not reachable, so not a security gap - and legitimate for
      conditional routes, one limiter shared by two apps, partial test apps);
      strict=True collects every unbound endpoint and raises once listing them all
      REVISED by Decision 58: strict defaults to True again (as Decision 19 first had
      it); strict=False is the explicit opt-out for those legitimate cases
    - strict lives on bind, not on the limiter: one limiter shared by two apps can be
      strict for one and lenient for the other
    - logger_name=False (51) also silences these warnings - use strict=True to catch
      them anyway
```

## DECISION 50: What does keys.py receive from the limiter?

```text
Problem: keys.py is the glue between the Python side and Redis. It needs a few
  limiter-wide settings, but importing the limiter would make keys.py and limiter.py
  import each other, and every key test would need a full limiter.

Options:
  A) Pass the limiter object
  B) Pass loose values (prefix, long_keys, ...) to every function
  C) One small frozen settings object, created by the limiter

Pros / Cons:
  Limiter (A)   - circular import; key tests need Redis and a whole limiter
  Loose (B)     - every signature grows with each new setting
  Settings (C)  + keys.py stays independent; tests build one in a line
                + one object for everything the keys need

DECIDED: C - KeySettings, in settings.py (no limiter import):
  KeySettings(prefix, long_keys=False)   (prefix required: Decision 70)
    prefix      the key prefix; check_name (no ":", "{", "}" can reach the key)
    long_keys   48B: False -> one-letter kind codes (r[ip]); True -> full kind words
    use_code    property: not long_keys
  The identity values are always hashed (9C, 48A). A hash_value setting (False =
  raw values, readable in Redis while debugging) was planned and removed by 73.
  KeySettings holds Redis / key settings only; logging has its own settings (51).
  Every field changes the keys: one setting per limiter, the same on every instance;
  switching restarts all counters and lockouts (as long_keys, 48B).
  Raw values - OPEN, for a later setting: a raw value can contain the key's own
    structure characters ("{", "}", ":", "|", "["), so the unhashed form needs an
    encoding (e.g. percent-encoding) to keep keys readable and the hash tag intact;
    keys grow with the values; values (tokens, emails) become visible in Redis.
  keys.py builds every key of a request from (route, settings, policy, limit, ctx):
  scope from limit.scope_value(route) (49, 62), key part from
  policy.key_by.key_name(settings.use_code), the value part per request, suffixes in
  builder order (_PolicyKeyOrders).
```

## DECISION 51: How does the library log?

```text
Problem: the library has things to report (resolved values and keys while debugging,
  unused budgets (44B), Redis failures with FAIL_OPEN). Apps use different logging
  tools (stdlib logging, structlog, loguru, OpenTelemetry, cloud loggers) and must
  decide where logs go, their format and level.

Options:
  A) Configure logging in the library (handlers, format)
  B) Log through a stdlib logger; the app configures it
  C) B, plus the app may name the logger or switch logging off

Pros / Cons:
  Configure (A)  - fights the app's own setup; the library convention is never to
  Stdlib (B)     + every tool plugs into stdlib logging (structlog's stdlib
                   integration, loguru's InterceptHandler, OTel / Sentry handlers)
                 + the log level is the switch for debug output: no library flag
  Named / off (C)+ the app can route the library's logs under its own logger
                   (e.g. "myapp.ratelimit" inherits the app's handlers and level)

DECIDED: C - LogSettings, in settings.py:
  LogSettings(logger_name=None, log_values=False)
    logger_name  None   -> logging.getLogger("fastapi_heimdall") (LogConstants)
                 False  -> logging off: an internal no-op logger (_NoOpLogger) - no
                           global logging state is touched (stdlib loggers are global
                           and shared by name, so a disabled one could affect the app)
                 "name" -> logging.getLogger("name")
                 True / non-str -> TypeError; "" -> ValueError (getLogger("") is the
                 ROOT logger; pass "root" to use it on purpose)
    log_values   False (default): log lines never contain resolved identity values
                 (they can be tokens, emails, API keys); True: values are logged at
                 DEBUG, in the form chosen by log_hash_values
    log_hash_values  None (default) / True / False - only meaningful with
                 log_values=True:
                   log_values=False, None        -> no values
                   log_values=False, True/False  -> ValueError ("has no effect unless
                     log_values=True") - a flag set explicitly without effect fails
                     instead of being silently ignored; None is what tells "not set"
                     apart from a chosen value
                   log_values=True, True         -> values logged HASHED (the same
                     16 hex as in the Redis key: log lines can be matched to keys)
                   log_values=True, False        -> values logged RAW (debugging
                     resolvers)
                   log_values=True, None         -> ValueError: the form must be
                     chosen explicitly - no default between hashed and raw, so
                     turning value logging on is always a conscious choice of what
                     the logs will contain
                 Options considered: a three-mode enum (NONE / HASHED / RAW); two
                 bools with the second silently ignored; two bools with None + error
                 (CHOSEN: no silent misconfiguration)
                 Note: a hash is not anonymous for guessable values (IPs, emails can
                 be recovered by trying candidates) - HASHED hides values from casual
                 readers only, exactly like the Redis keys themselves.
    use_hash_values / use_raw_values   properties: what the log lines will contain
                 (both False when log_values is False)
    logger       built once from logger_name (not passed by the user)
    enabled      property: logger_name is not False
  The default logger gets a logging.NullHandler once (library convention): nothing
  prints unless the app configures logging. The library never adds handlers, levels
  or formats.
  Every log call is ONE finished string (an f-string) through debug / info / warning /
  error only - no %-arguments, no extra=, no exception() / log() / isEnabledFor():
  stdlib formats with %, loguru with {}, structlog prefers keywords; a finished
  string works the same everywhere.
  Levels: DEBUG resolved keys (values only with log_values=True); WARNING unused
  budgets (44B), Redis failures with FAIL_OPEN; ERROR real failures.
  logger_name=False also silences warnings - documented.
  Not built yet: the DEBUG lines (resolved keys) and the unused-budget warning (44B).
  Until the DEBUG lines exist, log_values and log_hash_values stay in LogSettings (with
  their validation) but RateLimiter does not take them: an option that changes nothing
  is not offered; they return as RateLimiter arguments with the DEBUG logging.
  The NullHandler means a library warning is only seen once the app configures logging
  (uvicorn configures its own loggers, not the root one) - documented.
  Logging is independent of the keys: values are always hashed in Redis (73), and
  log_values decides separately whether logs show them (hashed or raw).
  Later: RateLimiter(logger=...) may also take a logger OBJECT satisfying the
  LoggerLike protocol (debug / info / warning / error); a str keeps meaning
  logging.getLogger(name).
```

## DECISION 52: How can an app tell the library's errors from its own?

```text
Problem: the library raised plain TypeError / ValueError / RuntimeError in many places
  (about 90) next to its own error classes. An app catching RuntimeError around its
  startup or request code cannot tell whether an error came from the rate limiter or
  from its own business logic, and there is no single way to catch "anything from
  fastapi-heimdall".

Options:
  A) Custom classes only for runtime errors (HeimdallRuntimeError)
  B) One root for EVERY library error, with category classes for the built-ins
  C) B, converting the plain raises gradually

Pros / Cons:
  Runtime only (A)  + small change
                    - except HeimdallError would miss the library's TypeError /
                      ValueError, so users could not rely on it
  Root for all (B)  + except HeimdallError means exactly "anything from this library"
                    + still caught by except TypeError / ValueError / RuntimeError
                      (multiple inheritance), so existing handlers keep working
                    - touches every raise once (mechanical)
  Gradual (C)       - the root is incomplete until every file is converted

DECIDED: B (the same pattern as requests.RequestException, httpx.HTTPError,
  sqlalchemy.exc.SQLAlchemyError).
  errors.py:
    class HeimdallError(Exception)
    class HeimdallTypeError(HeimdallError, TypeError)
    class HeimdallValueError(HeimdallError, ValueError)
    class HeimdallRuntimeError(HeimdallError, RuntimeError)
  Rules:
    - every error class in errors.py subclasses HeimdallError, through the category
      that matches its built-in: the ValueError-like errors (DuplicateWindowError,
      IdentityKeyClashError, InvalidFailureStatusError, ...) -> HeimdallValueError;
      UnboundEndpointError -> HeimdallRuntimeError; MissingIdentity,
      IdentityResolverError, InvalidIdentityResolverError -> HeimdallError
    - a plain check in library code raises HeimdallTypeError / HeimdallValueError /
      HeimdallRuntimeError, never the bare built-in
    - a specific error worth catching on its own gets its own class (as
      UnboundEndpointError, caught by bind for strict mode)
    - NotImplementedError stays a built-in (a programming placeholder, not a library
      error); except clauses are unaffected
    - names end in "Error" (PEP 8): RateLimitedError, UnboundEndpointError, ...
      MissingIdentity is the one exception without it; renaming it to
      MissingIdentityError is parked with the display-name refactor (after the
      non-Redis core is stable)
  Configuration errors (raised at import / decoration) are developer mistakes fixed in
  code; runtime errors (bind, later Redis failures and RateLimitedError) are the ones apps
  catch - both share the root.
```

## DECISION 53: How do users import the library?

```text
Problem: the public classes live in many modules and two subpackages. Users need a
  predictable import path for each name, and the library needs to be free to move
  internal code without breaking user imports.

Options:
  A) Flat: everything from the root   - from fastapi_heimdall import Policy, IP, Lockout
  B) By namespace                     - from fastapi_heimdall.actions import Lockout
  C) Both

Pros / Cons:
  Flat (A)       + one place to remember (as FastAPI, Pydantic)
                 - the root grows with every feature; unrelated names side by side
  Namespace (B)  + related names grouped (all actions together, all errors together)
                 + each namespace is small and self-explanatory
                 - users import from several modules
  Both (C)       - two paths per name; docs, reprs and user code drift between them

DECIDED: B - one documented path per public name.
  fastapi_heimdall.actions    Reject, Lockout, RandomLockout, EscalatingLockout,
                              LinearLockoutMode, ExponentialLockoutMode (+ the base
                              classes and type aliases, kept public for type hints:
                              Action, LockoutAction, EscalatingLockoutMode,
                              LockoutMode, OnLimitExceeded)
  fastapi_heimdall.identity   Identity, IP, IdentityContext
  fastapi_heimdall.rules      Rule, MinuteRule, HourRule, DayRule, Window
                              (Window re-exported: it belongs with the rules)
  fastapi_heimdall.policy     Policy, OnCacheFailure (re-exported: a Policy option)
  fastapi_heimdall.budget     Budget, CountMode (re-exported: a Budget option)
  fastapi_heimdall.settings   KeySettings, LogSettings, LoggerLike
  fastapi_heimdall.errors     every error class (HeimdallError root, 52)
  fastapi_heimdall (root)     RateLimiter only, once limiter.py exists; empty until then
  Rules:
    - every namespace declares its public names in __all__; internal modules (keys,
      limits, utils, constants, enums, policy_set, statuses, windows) have none and
      are not part of the public API
    - __module__ of a re-exported class matches its namespace (52's sibling rule:
      fastapi_heimdall.identity.Identity, fastapi_heimdall.actions.Lockout), so
      reprs and tracebacks show the documented path
    - library code never imports from the root package (it would import everything
      and create import cycles); it always imports from the defining module
    - imports inside the library follow PEP 8 groups (standard library, third
      party, fastapi_heimdall), absolute only
```

## DECISION 54: Must the limiter always use Redis?

```text
Problem: the design was Redis-only (20A: RateLimiter(redis=...)). That forces a Redis
  server on small single-process apps and on every test of the decorator, bind and the
  401 / 429 handling. A dedicated key-value store is also planned for later.

Options:
  A) Redis only (as before)
  B) A Storage interface; v1 ships RedisStorage and InMemoryStorage; others later
  C) The interface now, Redis only in v1

Pros / Cons:
  Redis only (A)   + one implementation
                   - tests need Redis; no option for small apps
  Storage (B)      + tests of everything above storage run without Redis
                   + small single-process apps work out of the box
                   + the planned key-value store (or any other) plugs in later
                   - two implementations of the same logic that must behave
                     identically: one shared behaviour test suite runs against both
  Interface (C)    - no Redis-free testing in v1

DECIDED: B.
  RateLimiter(storage=RedisStorage(<async Redis client>), ...)
  RateLimiter(storage=InMemoryStorage(), ...)
  Name: "storage" (a backend that stores counters), not "memory" - InMemoryStorage
  is one kind of storage.

  The interface is HIGH-LEVEL. A check must be atomic (read the counters, decide,
  write - no other request in between, Decision 2). Redis does that with the Lua
  script, memory by running each call without any await (REVISED by Decision 65;
  first "with a lock"). Low-level get / set would let a caller combine them
  and lose atomicity, so each operation is complete and atomic inside the backend:
    class Storage(Protocol):
        async def check_and_record(request_keys, policies, request_id) -> Decision
              # the atomic check-then-write; allowed / rejected + retry_after
        async def refund(request_keys, request_id) -> None        # count=FAILURES (24)
        async def reset(request_keys) -> None                     # reset_on_success
        (REVISED by Decision 60: refund and reset are ONE method, settle; the
         arguments are plain-data PolicyCheck objects - see 60)
        async def unlock(keys) -> None                            # Decision 45
        async def flush(prefix) -> None                           # development
  (exact signatures: when the storage layer is built)
  The key strings of KeySettings / keys.py stay the same for every backend (the
  in-memory backend uses them as dict keys).
  OnCacheFailure (fail open / closed) applies to any backend that can fail.

  InMemoryStorage - for development, tests and single-process apps; built in Decision
  65 and imported from fastapi_heimdall.storage. Documented:
    - counters live in ONE process: with several workers (uvicorn --workers 4) each
      has its own counters, so the effective limit is multiplied
    - everything (counters, lockouts) is lost on restart
  Build order: the interface and InMemoryStorage come with the non-Redis core (they
  make the decorator, exempt, bind, 401 and 429 testable); RedisStorage (keys.py, the
  Lua script, scripts.py) comes last.
  Redis 6.2+ is needed for RedisStorage only (REVISED by Decisions 59 and 71: sorted
  sets, no HEXPIRE).
```

## DECISION 55: One or two leading underscores for non-public members?

```text
Problem: the code mixes "_name" and "__name". Policy, RateLimiter, identity and
  _Route use "__" (name mangling: inside class C, self.__x becomes self._C__x);
  limits, settings and storage use "_". The suggestion was "__" everywhere in public
  classes, since they will rarely be subclassed.

Options:
  A) One "_" for every non-public attribute and method (PEP 8); classes not meant for
     subclassing marked @typing.final
  B) "__" everywhere in public classes
  C) Leave it mixed

Pros / Cons:
  One "_" (A)    + the Python convention (PEP 8: one underscore for non-public;
                   two only to avoid name clashes with subclasses)
                 + no mangling bugs; tests and debugging read obj._x
                 + @final states "do not subclass" explicitly; type checkers enforce it
                 - attributes stay reachable (as they are with "__" too)
  "__" (B)       - mangling is not privacy (obj._C__x still works)
                 - cannot apply to dataclass fields (the field name is the constructor
                   argument): KeySettings, Rule, the actions would stay "_"/public,
                   so the code would remain mixed
                 - slot names must be written in the mangled form; easy to get wrong
                 - blocks legitimate subclassing (test doubles, extensions)
  Mixed (C)      - the inconsistency is what produced the bugs below

  Bugs mangling has already caused here:
    _Limit.__build_scope_code never overridden by subclasses (abstract, uninstantiable);
    __scope class attributes unreadable from the base class; __instance_id and
    self.__routes AttributeErrors; RateLimiter.__budgets vs the "_budgets" slot.

DECIDED: A.
  - every non-public attribute and method: one leading underscore
  - @typing.final on classes not meant for subclassing (RateLimiter, Policy, Budget,
    PolicySet, ...); which classes are open is settled by Decision 63 (only Storage
    and the error classes)
  - mechanical refactor (mainly Policy, RateLimiter, identity, _Route); parked with
    the naming refactor (display_name / label, MissingIdentity -> MissingIdentityError)
    until the non-Redis core is stable
```

## DECISION 56: What does RateLimiter take, and may shared_rate_limit have a default?

```text
Problem: the limiter's constructor grew settings (Decisions 50, 51) and the
  implementation took them flat; and grouping many endpoints under one budget meant
  repeating the budget in every @shared_rate_limit(...).
```

### 56A: The constructor

```text
Options:
  A) Settings objects  - RateLimiter(storage, key_settings=KeySettings(...),
                                     log_settings=LogSettings(...))
  B) Flat arguments    - RateLimiter(storage, prefix=..., long_keys=..., logger_name=...)

Pros / Cons:
  Objects (A)  + one argument per concern
               - users build two extra objects for a couple of options
  Flat (B)     + the common case reads in one line; every option is visible in the
                 signature and in IDE completion
               - a longer signature

DECIDED: B.
  RateLimiter(
      storage,                          required (Decision 54)
      prefix,                           required, no default (REVISED by Decision 70)
      *,
      default_policy=None,              @rate_limit() without policies (6D, 27)
      default_budget=None,              @shared_rate_limit() without a budget (56B)
      exempt=None,                      None or a callable (47)
      long_keys=False,                                        -> KeySettings (50)
      logger_name=None,                                       -> LogSettings (51)
  )
  - KeySettings / LogSettings are still built inside (keys.py takes KeySettings);
    their own checks raise their own errors - not re-wrapped: wrapping would hide the
    precise message and downgrade HeimdallTypeError / HeimdallValueError to a plain
    HeimdallError (52)
  - storage first, everything else keyword-only: RateLimiter(InMemoryStorage()) is a
    complete setup
  - exempt (47): utils.check_exempt_value accepts None, False or a callable; True ->
    HeimdallValueError ("would exempt every request"), anything else ->
    HeimdallTypeError. The limiter additionally refuses False (HeimdallValueError:
    "only meaningful on a decorator"); a decorator refuses True first with its own
    message ("remove the decorator instead")
```

### 56B: May shared_rate_limit() have a default budget?

```text
Options:
  A) No default (6C as first decided)
  B) The limiter's default_budget when no budget is passed

Pros / Cons:
  No default (A)    + the budget is visible at every call site
                    - a group of endpoints sharing one budget repeats it everywhere
  Default (B)       + like a router's shared prefix: one limiter for a group, its
                      endpoints share its budget without repeating it
                    + the same trade-off default_policy already makes for rate_limit()
                    + sharing itself stays explicit: the decorator still says
                      shared_rate_limit; only WHICH budget moves to the limiter
                    - the reader looks at the limiter to see which budget

DECIDED: B.
  @limiter.shared_rate_limit()            -> limiter.default_budget
  @limiter.shared_rate_limit(budget)      -> that budget (explicit always wins)
  - no budget and no default_budget -> error at decoration (import), never silently
    unlimited
  - default_budget is registered at construction (same registry rules, 43C / 44)
  - limiters are not nested: each has its own default_budget, default_policy,
    registries and bind
  - several limiters on ONE storage with the SAME prefix: budget names must differ
    across them (each registry only sees its own budgets, 6B) - or give each limiter
    its own prefix
```

## DECISION 57: Who binds the limiters to the app?

```text
Problem: bind(app) (Decisions 19, 49) attaches a limiter to an app: it finds the
  routes, freezes the limits, checks endpoint signatures and installs the default
  handlers. With several limiters (56B: e.g. one per group of endpoints), should every
  limiter be bound by the user, or should the library bind them all?

Options:
  A) Explicit, per limiter           - auth_limiter.bind(app); api_limiter.bind(app)
  B) Library-wide                    - fastapi_heimdall.bind_all(app) binds every
                                       limiter ever created
  C) Automatic                       - on app startup or the first request
  D) Explicit, several at once       - fastapi_heimdall.bind(app, l1, l2, strict=...)

Pros / Cons:
  Explicit (A)    + visible; each limiter picks its own strict; works with several
                    apps (each limiter binds to the app it belongs to); no global state
                  + the standard extension pattern (Flask-Limiter init_app, slowapi,
                    FastAPI include_router)
                  - one line per limiter; a forgotten bind leaves endpoints unbound
                    (covered by the safety net below)
  Library (B)     - needs a global list of all limiters: the module-level registry
                    rejected in 49 (mixes apps, grows across tests, keeps limiters
                    alive)
                  - with two apps in one process a limiter is bound to an app it does
                    not belong to; one strict for all
  Automatic (C)   - the limiter does not know the app unless it is handed over, so a
                    call is needed anyway; first-request binding hides configuration
                    errors until traffic arrives (against fail-at-startup)
  Several (D)     + one line for many limiters, still explicit, no global state
                  - a second way to do the same thing

DECIDED: A.
  limiter.bind(app, strict=False)
  - one call per limiter, after all routers are included
  - strict (49): False -> unbound endpoints and shadowed duplicate routes are logged
    as warnings; True -> collected and raised once (for CI / production startup)
  - safety net (never-bound limiter): a decorated endpoint whose limiter was never
    bound (limit not frozen) raises a clear error on its FIRST REQUEST, e.g.
      "endpoint 'login' is rate-limited but its limiter was never bound; call
       limiter.bind(app)"
    A forgotten bind is loud, never silently unlimited (exact error class: with the
    decorators, build step E). It cannot fail at startup: a never-bound limiter runs
    no code at startup (its decorators ran at import, before the app existed; bind is
    its only link to the app).
  - kept simple - considered and NOT done:
      * a cross-limiter startup check (one limiter's bind reporting endpoints of
        other, never-bound limiters it sees in the app's routes)
      * a per-limiter flag choosing between failing and running UNLIMITED when
        unbound - "misconfigured means unprotected" is the riskiest behaviour for a
        rate limiter
  - a bound limiter: strict=True requires every limit to have a route (and refuses
    shadowed duplicate routes) - errors at startup; strict=False warns and ignores
    them, since they can never be reached
  - D can be added later as a convenience without changing A
  REVISED by Decision 58: bind is ONE library-level call per app,
  fastapi_heimdall.bind(app, strict=True), not limiter.bind(app); strict now
  defaults to True. The rules above (what strict covers, the safety net) carry over.
```

## DECISION 58: One bind per app, storage location, shared budgets, disabling

```text
Problem: per-limiter bind (57) walks the app's routes once per limiter, and makes the
  user call bind for every limiter. Limiters are independent of apps: what decides the
  bookkeeping is the keys (prefix + scope). Some limiters must be switchable off while
  still sharing a budget with others.
```

### 58A: Who binds

```text
Options:
  A) Per limiter (57)                - limiter.bind(app)
  B) One library call per app        - fastapi_heimdall.bind(app, strict=False)
  C) One library call + per-limiter start() for the limiters that should run

Pros / Cons:
  Per limiter (A)   - one walk per limiter; a forgotten limiter.bind leaves that
                      limiter's endpoints unbound
  Library (B)       + ONE walk over app.routes finds every tagged endpoint of every
                      limiter - the tags are the source, so no global registry (the
                      reason 57 rejected a library-wide bind does not apply)
                    + no limiter can be forgotten
  Start (C)         - "not started on purpose" and "forgot start()" look the same:
                      either both run unlimited (silent gap) or both fail (cannot
                      switch off on purpose)

DECIDED: B.
  fastapi_heimdall.bind(app, strict=True)  - exported from the root (53)
  strict DEFAULTS TO TRUE (revised): configuration problems fail at startup by
  default; the legitimate exceptions (conditional routes, a partial test app) opt out
  with bind(app, strict=False), which turns them into warnings
  - one call per app. REVISED by Decision 64: bind(app) only prepares the app; the
    binding itself (walk, checks, freeze) runs at startup (lifespan) or, if lifespan
    does not run, on the first request. So bind may come before the routers are
    included; it must still come after every app.add_middleware(...) (24). A second
    bind(app) call is a no-op.
  - each limit gets a back-reference to its limiter (set by the decorator), so bind
    reaches each limiter's settings, budgets and enabled state
  - strict per call (49, 57): identity arguments missing from an endpoint's signature,
    unbound limits, shadowed duplicate routes, a route reachable under two paths (64)
    and the budget conflicts of 58C -> one HeimdallRuntimeError listing all of them
    (True, default) or one RuntimeWarning per problem (False). A failed binding is not
    recorded, so it runs again on the next attempt
  - the safety net stays (57): if bind is never called, a rate-limited endpoint fails
    loudly on its first request
  - ONE APP PER LIMITER (a permanent rule, not a v1 restriction): a limiter - and
    every endpoint it decorates - belongs to the first app it is bound to. A later
    bind that finds an endpoint of an already-bound limiter raises (in both strict
    modes):
      "limiter (RateLimiter(prefix='rl', ...)) is already bound to another app; a
       limiter and the endpoints it decorates belong to one app. Use separate limiters
       (and separately decorated endpoints) per app. or bind has been called on this
       app (...) multiple times"
    Why: a limiter is configuration for one app. Sharing one across two binds breaks
    in two ways - the second bind cannot add routes to an already-bound limiter, and
    the unbound check of the first bind reports endpoints that only the second app
    serves (depending on bind order).
    Consequence: a router with rate-limited endpoints cannot be included in two apps
    (its endpoints carry one limiter's tags). Revisit only if real use cases need it.
    Options considered:
      error (CHOSEN) / duplicate the limiter automatically (impossible: the endpoints'
      tags still point at the original) / limiter.copy() (only helps endpoints
      decorated separately per app - where a second RateLimiter(...) does the same;
      the shared-router case stays unsolved)
  - bind walks into mounted sub-apps (app.mount("/admin", admin_app)): a Mount's
    routes are part of the same bind, with the mount path as the template prefix
    (/admin/users) - a mounted sub-app belongs to the same app for the limiter.
    It also walks into included routers on every FastAPI version, and in Starlette's
    matching order (64). Rate limits apply to FastAPI routes only (Decision 67).
```

### 58B: Can the library tell whether two storages are the same store?

```text
Problem: two limiters collide only if they write to the SAME store. A first idea was
  a Storage.location property (InMemoryStorage: unique per instance; RedisStorage:
  host, port, db) to compare stores.

Why it does not work: location can say "definitely the same" (same host, port, db),
  never "definitely different". Different-looking locations can be one database:
  DNS aliases / load balancers / localhost vs 127.0.0.1, a proxy (twemproxy, Envoy, a
  cloud endpoint) in front of a Redis another limiter reaches directly, Redis Cluster
  seed nodes, managed services. A check trusting location MISSES exactly those
  collisions (false negatives - the unsafe direction).

Options:
  A) location as a best-effort hint     - misses proxies, aliases, clusters silently
  B) ask Redis who it is (INFO run_id)  - a network call at startup (bind is sync);
                                          proxies often refuse INFO; one run_id per
                                          cluster node; still not airtight
  C) never compare storages: assume any two limiters MIGHT share a store

DECIDED: C. The library does not try to know where data lives. Storage.location was
  added and removed again; the Storage interface keeps its five operations only.
  Describing a storage (logs, error messages) uses __repr__, not a protocol member:
    InMemoryStorage()        -> InMemoryStorage()
    RedisStorage(client)     -> RedisStorage(host='cache.internal', port=6379, db=0)
  - every object already has __repr__, so nothing is required of custom storages
    (they fall back to Python's default repr)
  - a "location" property would suggest the library compares storages, which it never
    does (C)
  - a repr NEVER contains secrets: no password, token or full connection URL
    (redis://user:secret@host/0 -> host, port and db only)
  - written with each storage (storage code comes last)
```

### 58C: Limiters sharing a prefix and a budget name

```text
  Keys are <prefix>:<scope>:{...}. Under one prefix the budget NAME decides the keys
  (<prefix>:budget[auth]:...). Scopes that match share counters whenever the stores
  are the same - across limiters too. The prefix is the limiter namespace: different
  prefixes keep limiters apart (a separate "limiter name" would be a second prefix).

Options:
  A) Docs only - "use a unique prefix per limiter"
  B) bind refuses two limiters with the same prefix
  C) bind flags only real conflicts, whatever the storages are

Pros / Cons:
  Docs (A)   - the failure is silent and subtle: limits "feel wrong", hard to trace
  Refuse (B) - blocks a real setup: two limiters sharing one budget so each can be
               disabled on its own (58D) need the same prefix
  Real (C)   + deterministic: never relies on guessing whether two stores are isolated
             + allows deliberate sharing

DECIDED: C - the 43C rule ("another object with the same name is an error") applied
  ACROSS limiters, among the limiters found in one bind, whatever their storages:

    same prefix, budget name used by both limiters:
      the SAME Budget object       -> allowed in both modes, no message
                                      (same storage: deliberate sharing; different
                                       storages: same policies, isolated counts)
      DIFFERENT Budget objects     -> flagged in both modes: warning (strict=False),
                                      error (strict=True)
    same template served by two limiters -> already reported as a shadowed duplicate
    nothing in common                    -> allowed

  Why different objects are flagged even on (seemingly) separate stores: the library
  cannot prove isolation, and stores that are separate today get merged later. Two
  budgets with the same name and different policies would then count on ONE counter
  with two sets of rules - neither limit would mean what it says.
  The only "false alarm" - two truly separate stores, same prefix, same budget name,
  different objects - is fixed by giving one limiter another prefix (good practice
  anyway).

  Message (strict error / warning):
    "budget 'auth' is defined twice with different Budget objects under the same
     prefix 'rl' (limiters A and B); if they are meant to be separate, give the
     limiters different prefixes or the budgets different names; if they are meant to
     be shared, pass the same Budget object to both"
  To share: pass the same Budget object (no flag needed). To keep separate: different
  prefixes or different budget names. To accept the risk knowingly: strict=False
  (a warning remains).
  Docs: services sharing a store (other processes, which no check can see) should use
  different prefixes unless they are meant to share counters.
```

### 58D: Switching a limiter off

```text
Options:
  A) bind(app, disabled=[...])
  B) Methods on the limiter: limiter.disable() / limiter.enable()
  C) A library function: fastapi_heimdall.disable(l1, l2)

Pros / Cons:
  bind list (A)  - suggests a relationship between apps and limiters that does not
                   exist (limiters are independent of apps)
  Methods (B)    + the limiter owns its own state; called where the limiter is
                   configured (if not settings.AI_LIMITS: ai_limiter.disable())
  Function (C)   - a loop over B; a second way to do one thing

DECIDED: B.
  - enabled by default: forgetting can never switch protection off; disabling is
    always explicit
  - BEFORE BIND ONLY (revised; first decided "any time, also after bind"):
      * disable() / enable() may be called any number of times before bind; the LAST
        call before bind wins - the state at bind is what counts. To keep a limiter
        off, the last call before bind must be disable()
      * after bind both raise HeimdallRuntimeError ("cannot call disable(): the rate
        limiter is frozen after bind", and the same for enable())
      * "bind" here is the moment binding RUNS: at startup or on the first request,
        not the bind(app) line (64). Calls between bind(app) and startup still count
      * enabled: a read-only property with the current state
      * enable() is kept although limiters start enabled: the pair reads naturally
        and lets configuration code state both outcomes explicitly
        (if settings.X: limiter.enable() else: limiter.disable())
    Why not "any time": production runs several processes (uvicorn --workers,
    gunicorn, several pods), each with its own limiter objects. A runtime switch (e.g.
    an admin endpoint calling disable()) flips only the worker that handled that
    request - a limit "off" for one request in four, worse than on or off. Switching is
    configuration: decided at startup from settings, the same in every worker, locked
    by bind. A real runtime kill switch would have to live in the shared storage -
    a separate feature, after v1 if needed.
    Options considered: any time (per process, inconsistent across workers) / before
    bind only (CHOSEN) / any time but documented as per process (the trap remains)
  - bind still binds a disabled limiter's endpoints (routes, freeze, signature checks)
    and logs a warning, through the limiter's logger, for every disabled limiter
    ("limiter disabled: N endpoint(s) run without limits (RateLimiter(...))") and every
    disabled limit of an enabled limiter ("endpoint '...': limit disabled, runs without
    limits") - an intentional gap stays visible; enabling later cannot reveal hidden
    configuration errors
  - the safety net is not affected: a disabled endpoint was bound, so it never raises
    "never bound"
  - the wrapper asks "is this limit active?" in ONE place (limit.is_enabled: the
    limit's own flag AND its limiter's), so finer switches can be added there later.
    The limit's own switch (_Limit.enable() / disable(), frozen after bind like the
    limiter's) is internal; the public per-endpoint switch is the planned
    disable_endpoint below

  Finer switches - PLANNED, after v1:
    limiter.disable_endpoint(route_template) / limiter.enable_endpoint(route_template)
    - the same handle as unlock_endpoint (45): the full route template (str), so the
      list can come straight from settings / environment variables, and a function
      served at two templates can be switched off on one path only
    - templates are known only after bind: a call before bind is kept as pending and
      checked at bind; after bind it is checked at once. Unknown template -> error
      (warning with strict=False), with "did you mean ...?" suggestions as in 45 -
      never silently nothing
    - the template must be served by THIS limiter's limits -> otherwise
      HeimdallValueError; a non-str -> HeimdallTypeError
    - the limiter switch wins: limiter disabled -> all its endpoints off; limiter
      enabled -> each endpoint follows its own switch
    - before bind only (like disable / enable); bind logs every disabled endpoint
    - state: a set of disabled templates per limiter (checked by _is_active)
    - a small change: one attribute, two methods, _is_active grows - no storage, key
      or design change
    Rejected: disable_budget(budget). A budget is the LEDGER, an endpoint is a PARTY
    writing to it: switching off means "this party stops writing", never "close the
    ledger", which other endpoints (of this and other limiters) still share.
    disable_budget is ambiguous (every endpoint using it, or only this limiter's? what
    about an endpoint that stays enabled?) and the counters are not "off" anyway. To
    stop everything using a budget: disable those endpoints, or group them under one
    limiter and disable it.
    Rejected: disable_limit(endpoint function or budget) - a function reference needs
    endpoint imports in configuration code, and the budget part is ambiguous as above.
    Rejected: an enabled=... flag on the decorator - enabled=False is simply "do not
    decorate", and switches would be scattered across endpoint files instead of
    central.
```

## DECISION 59: How are a rule's entries stored?

```text
Problem: the design so far keeps one Redis HASH per rule key, one field per request
  id, each field expiring on its own with HEXPIRE (Decisions 1, 8) - which is why
  Redis 7.4+ is required. Direction decided for the storage work; details are settled
  when the storage code is written.

Options:
  A) Hash with per-field expiry (HEXPIRE)  - as designed; needs Redis 7.4+
  B) One sorted set per rule key           - member = request id, score = timestamp
  C) One Redis key per request with a TTL of the window - Redis expires entries itself
  D) Sliding window counter                - two fixed-window counters, weighted

Pros / Cons:
  Hash (A)        + exact; refund = HDEL of the request id
                  - needs HEXPIRE (Redis 7.4+)
  Sorted set (B)  + exact; refund = ZREM of the request id
                  + works on much older Redis versions
                  + cleanup is ONE command, not a loop:
                    ZREMRANGEBYSCORE key -inf <now - window>, inside the same atomic
                    script, then ZCARD counts what is left - O(log N + removed)
  Key per request (C)
                  + no cleanup step at all
                  - the BALANCE is the problem: counting means finding keys by
                    pattern - SCAN walks the whole keyspace in batches (slow, NOT
                    atomic: two concurrent requests both see "4"), KEYS blocks the
                    server, and a Lua script cannot search for keys at all (keys are
                    declared up front) - the atomic check-then-write (2) is impossible
                  - a separate INCR counter does not help: Redis does not decrement it
                    when a key expires (keyspace notifications are fire-and-forget)
                  - memory: every key has its own overhead (~50-100 bytes + TTL
                    entry), several times a sorted-set member
  Counter (D)     + O(1) memory per caller, only INCR / EXPIRE, no cleanup
                  - approximate (assumes requests spread evenly over the previous
                    window)
                  - no refund by request id - only decrementing a counter, which can
                    undercount at window edges
                  Worth knowing if memory ever becomes the constraint.

DECIDED: B (first planned; built in Decision 71).
  - one sorted set per rule key: member = request id, score = timestamp
  - per check (one atomic script): remove expired entries by score, count, decide,
    add the request id on success
  - idle keys: EVERY successful write sets the key's TTL to its window (EXPIRE key
    <window>) in the same atomic step. Exact: the newest entry was added at the last
    write t, so every entry has left the window by t + window - the TTL never deletes
    an entry that still counts, and the key disappears exactly when it is empty.
    A rejected request writes nothing and does not extend the TTL; a refund only
    removes a member and does not touch the TTL.
  - each key gets its own window's TTL (minute 60 s, hour 3600 s, day 86400 s);
    lockout / strikes keys keep their own TTLs (12, 28-30)
  - round the TTL UP to whole seconds (or use PEXPIRE with milliseconds) so a key
    never expires a fraction early
  - one clock for scores: Redis's own TIME inside the script, so app servers with
    slightly different clocks cannot disagree about what has expired
  - consequence: Redis 7.4+ (HEXPIRE) is no longer required; Redis 6.2+ (Decision 71;
    the script itself runs on 5.0+)
```

## DECISION 60: What does the limiter hand the storage, and what does it get back?

```text
Problem: the storage methods need exact arguments. A first version passed Policy
  objects (the storage would read policy.rules and policy.on_limit_exceeded).

Options:
  A) Pass Policy objects
  B) Pass plain data prepared by the limiter

Pros / Cons:
  Policy (A)       - every storage depends on the policy / action classes and must
                     compute durations, jitter and escalation steps itself
                   - randomness (RandomLockout, jitter) is drawn per call: every storage
                     would have to repeat that logic correctly
  Plain data (B)   + the storage only counts and stores - a dumb, atomic counter
                   + exactly what the Lua script needs (KEYS + JSON ARGV, Decision 2):
                     RedisStorage just serialises it
                   + a custom storage needs no knowledge of policies, actions or jitter
                   + all rate-limiting logic stays in one place, the library

DECIDED: B. (REVISED by Decision 61: the check classes live in checks.py, keys are
  held once per policy in PolicyKeys, and there is one class per rule window and per
  action kind. The shape below is the current one.)

  Rule checks: MinuteRuleCheck(limit) / HourRuleCheck(limit) / DayRuleCheck(limit)
    limit   the rule's limit (positive int)
    window  property: the window in SECONDS (60 / 3600 / 86400)

  Action checks (one class per kind, each carrying exactly its own fields):
    RejectActionCheck()
    LockoutActionCheck(durations, report_retry_after=True)
        durations  exactly one, already drawn (RandomLockout is a LOCKOUT)
    EscalateActionCheck(durations, reset_after, report_retry_after=True)
        durations  one per strike step, jitter applied, already drawn
    kind    property: ActionKind.REJECT / LOCKOUT / ESCALATE (enums.py)

  PolicyCheck(name, keys, rules, action, reset_on_success=False)
    name    the policy's name (policy.name), a non-empty str; it names the policy
            in the results (65). Not re-validated: Policy already checked it, and a
            composite default name holds "|" (header.x-user|ip)
    keys    the policy's PolicyKeys (keys.py)
    rules   tuple of rule checks, at least one, at most one per window; sorted
            into minute -> hour -> day order
    action  an action check
    checked: the keys match the rules and the action exactly (a lockout needs a
             lockout key, an escalate also a strikes key, a reject neither)
    reset_on_success  lets the outcome record pick the policies to reset

  CheckResult(allowed, policy_check_results=())   (REVISED by Decision 65)
    allowed      True = within every limit AND recorded; False = rejected, nothing
                 written
    policy_check_results  one PolicyCheckResult per policy, in the order of checks:
                 PolicyCheckResult(name, rules, action, reset_on_success=False)
                   rules   one result per rule: MinuteRuleCheckResult /
                           HourRuleCheckResult / DayRuleCheckResult(limit, remaining,
                           reset_after); remaining 0..limit; reset_after = seconds
                           until the oldest entry leaves the window, 0 if empty
                   action  RejectActionCheckResult() /
                           LockoutActionCheckResult(locked_for=0, report_retry_after) /
                           EscalateActionCheckResult(strikes, locked_for=0,
                           report_retry_after); locked_for = seconds left on the lock,
                           0 = not locked
    retry_after  a PROPERTY, computed from the results: the longest locked_for > 0
                 among the policies that report it (20B, 11); None if none
    action_check_results  a property: the action result of every policy
    The per-rule results are what RateLimitInfo is built from (72).

  Storage (Protocol):
    check_and_record(checks, request_id) -> CheckResult
        atomic, all-or-nothing for all policies (2): a lockout key exists -> reject;
        any rule at its limit (after removing expired entries) -> reject and apply
        that policy's action (lockout from durations / a strike and its step);
        otherwise add request_id to every rule key, refreshing each key's TTL to its
        window (59) -> allowed
    settle(checks, request_id, *, refund, reset) -> None
        the after-phase as ONE atomic call (13D): refund=True removes request_id from
        every rule key of checks; reset deletes the rule keys and strikes keys of
        those policies (the reset_on_success ones, on success only)
        - replaces the separate refund / reset of Decision 54, which could leave a
          partial after-phase (refunded but not reset, or the other way round)
    unlock(keys) -> None       delete lockout (and strikes) keys (45, after v1)
    flush(prefix) -> None      delete everything under the prefix (dev / tests)
    check_storage / is_storage require these four methods.
    A storage that cannot reach its backend (connection refused, timeout) raises
    StorageUnavailableError, wrapping the original error with "from"; nothing else
    counts as an outage, and a storage without a backend (InMemoryStorage) never
    raises it (Decision 68).

  The limiter builds one PolicyCheck per policy with PolicyCheck.new (61); the Policy
  object never reaches the storage. The storage uses its OWN clock (Redis TIME, or
  time.time() in memory) - the limiter never sends timestamps (59).
  The request id is created once per request, with the request's outcome record (24),
  and used for both check_and_record and settle; its format is uuid7().hex (32).
```

## DECISION 61: How do the checks hold their keys, and what are they called?

```text
Problem: Decision 60 copied every key into its check (a key per rule check, the
  lockout and strikes keys in the action check). keys.py already builds all keys of
  a policy as one PolicyKeys, in one fixed order.

Options:
  A) Copy each key into its rule / action check   - Decision 60 as first written
  B) Keep PolicyKeys whole: PolicyCheck holds it; the rule and action checks hold
     only their metadata, and PolicyCheck hands out each key by reference

Pros / Cons:
  Copy (A)        + every check is complete on its own
                  - the keys are spread over several objects; their order for the
                    Lua script (KEYS) has to be rebuilt by every storage
  Reference (B)   + the keys are built and kept in ONE place, in ONE order;
                    script_keys gives the Lua KEYS directly
                  + the checks only describe limits and actions
                  - a storage must ask PolicyCheck for a key; it never reads the
                    private lookup (_PolicyKeyOrders) itself

DECIDED: B, in checks.py (storage.py keeps only the Storage protocol):
  - Names end in "Check" (not "Dto"): they are what the storage must check and
    record for a request, and match check_and_record and CheckResult.
  - One class per rule window (MinuteRuleCheck / HourRuleCheck / DayRuleCheck) and
    one per action kind (RejectActionCheck / LockoutActionCheck /
    EscalateActionCheck); each kind has exactly its own fields, so an invalid
    combination cannot be built. Shapes in Decision 60.
  - PolicyCheck helpers for storages: rule_key(rule), rule_keys (the same order as
    rules), rules_with_keys ((rule, key) pairs, the same order), lockout_key,
    strikes_key, script_keys (every key in key order: minute, hour, day, lockout,
    strikes).
  - PolicyCheck.new(route, key_settings, policy, limit, ctx) builds a check: the keys
    through PolicyKeys.new, the rule checks from policy.rules, the action check from
    policy.on_limit_exceeded (durations drawn here, once per request). The limiter
    calls it once per policy of the limit.
```

## DECISION 62: What scope goes into a key?

```text
Problem: a key holds the scope of its limit - the endpoint's route template, or the
  budget name. Templates are written by the app and can contain the key's own
  structure characters: "{" "}" in path parameters (/users/{user_id}), ":" in
  converters (/files/{path:path}). With long_keys, a readable template was considered
  (e.g. endpoint[<template>]).

Options:
  A) Endpoint templates always hashed, budget names readable
  B) Readable templates with long_keys (endpoint[<template>])
  C) Both hashed

Pros / Cons:
  Always hashed (A)  + no template character can reach the key; fixed length
                     + budget names are safe as they are: check_name allows only
                       A-Z a-z 0-9 _ . - (max 64), and budget[ never looks like
                       a 12-hex code
                     - the endpoint is not readable in Redis
  Readable (B)       - the brackets only label the template, they do not protect it:
                       the first {...} becomes the Redis Cluster hash tag (all
                       callers of an endpoint on one slot), ":" shifts the sections
                     - safe only with an encoding, the same open question as
                       raw identity values (50, 73)
  Both hashed (C)    - budget keys lose readability for nothing

DECIDED: A.
  - The scope comes from limit.scope_value(route): METHOD[/template] for an endpoint (74),
    budget[<name>] for a budget (49). keys.py hashes only the endpoint scope
    (endpoint_scope_hash of METHOD[/template], 74: 12 hex); the budget scope is used as it is.
  - long_keys switches only the identity kind words (48B); it never changes the scope.
  - Rule keys end in the window name (:minute, :hour, :day).
  - A Reject policy has no lockout key; after switching a policy from Lockout to
    Reject, an existing lock is no longer honoured.
  - The scope IS the hash tag: <prefix>:{<scope>}:<key part>:<hash>:<suffix>
    (Decision 69; first built as <prefix>:<scope>:{<key part>:<hash>}:<suffix>).
  - Planned after v1: a debugging helper that maps an endpoint code back to its
    template (every template is known at bind).
```

## DECISION 63: Which library classes may an app subclass?

```text
Problem: Python lets any class be subclassed. A subclass depends on internals
  (private attributes, __post_init__ checks, slot layouts) and can bypass
  validation, so every class that is open becomes something to keep stable.

Options:
  A) Everything open (the Python default)
  B) Closed with @typing.final, extension points documented
  C) Blocked at runtime (__init_subclass__ raises outside the library)
  D) Everything closed, no extension points

Pros / Cons:
  Open (A)      - every internal becomes a promise; subclasses can skip validation
  final (B)     + Pylance / pyright / mypy flag a subclass in the app's own editor
                + nothing blocked at runtime: tests and mocks keep working
                + the usual Python convention (Decision 55)
  Runtime (C)   + a hard guarantee
                - unusual in Python; breaks mocking and test doubles; code per class
  Closed (D)    - would also close Storage, which must stay open (54)

  Every intended extension already works without inheritance: a custom store
  through the Storage protocol (54), a custom identity through
  Identity(name, resolver), exemptions through any exempt callable (47).

DECIDED: closed for now with @typing.final (B), except:
  - Storage: a Protocol; any class with its four methods is a storage (54, 60)
  - the error classes: subclassing an exception is harmless, and the library raises
    and catches its own errors by their exact classes
  Everything else is final: RateLimiter, Policy, PolicySet, Budget, the rules, the
  actions (LockoutAction too), Identity, the settings classes.
  - Opening a class in a later version breaks nothing; closing one later would, so
    classes start closed and are opened when there is a need.
  - LockoutAction is not an extension point, so its report_retry_after is only
    declared (an annotation for the type checker), not an abstract property.
  - Applied together with the Decision 55 refactor (parked).
```

## DECISION 64: When does binding run, and how does a request find its route?

```text
Problem: bind (58A) did its work at the line where it was called, so it had to come
  after every include_router and mount; called earlier, it silently missed endpoints.
  Separately, a request must find the full path bind stored for its route, but inside
  a mount (every FastAPI version) and inside an included router (FastAPI 0.137+)
  request.scope["route"].path does not hold the full path (/users/{id} instead of
  /admin/users/{id}).
```

### 64A: When binding runs

```text
Options:
  A) At the bind(app) line (58A as first written)
  B) In the app's lifespan only
  C) bind(app) prepares; the binding runs at startup (lifespan), or on the first
     request when lifespan does not run

Pros / Cons:
  Line (A)      - must come after every include_router / mount
  Lifespan (B)  + routers may be added after bind
                - lifespan does not always run (TestClient without "with", servers run
                  with lifespan off): the app would never be bound
  Both (C)      + routers may be added after bind
                + works without lifespan
                - without lifespan, a strict configuration error surfaces on the first
                  request (and on every request until it is fixed), not at startup

DECIDED: C. bind(app, strict=True):
  - refuses an app that already started ("bind(app) must be called before the
    application starts (outside of lifespan or startup events).")
  - wraps app.router.lifespan_context: binding runs before the app's own lifespan
  - adds the lazy-bind middleware (binds on an http / websocket request if binding has
    not completed), then the outcome middleware (24) - both at the bind(app) line,
    since middleware cannot be added after the app starts. So bind must still come
    after every app.add_middleware(...)
  - module-level app states (two WeakSets, no strong references to apps): "bind
    called" and "binding complete". bind(app) on an app already prepared or bound is a
    no-op; a binding that completed is never repeated (restarts, later requests); a
    binding that failed is not recorded, so it runs again
  - the binding is fully synchronous, so two first requests cannot both run it
  Binding, in order: one app per limiter (58A, an error in both strict modes) -> attach
  every route -> signature checks -> unbound limits -> shadowed routes -> budget
  conflicts (58C) -> the strict error or the warnings -> freeze the limiters -> log the
  disabled ones (58D) -> mark the app bound.
```

### 64B: Finding every endpoint (the walk)

```text
  FastAPI stores included routers in two ways:
    up to 0.136   include_router copies each route (APIRoute, full path) into app.routes
    0.137+        include_router adds one internal _IncludedRouter object; its
                  effective_route_contexts() gives each route with its full path

DECIDED: one walk for both:
  - a route with effective_route_contexts() -> each context's original route, with
    the context's full path; any other route -> itself, with its path
  - a Mount -> its routes, with the mount path as prefix, walked IN PLACE of the mount
    (depth-first): the walk follows Starlette's matching order, so "only the first one
    ever receives requests" (shadowed routes) names the endpoint that really answers
  - only Route objects (APIRoute included) are rate-limited endpoints; Host routes and
    websocket routes are not walked. A rate-limited endpoint on a plain Starlette
    Route is refused (Decision 67)
  Checked on every FastAPI minor release from 0.100 to 0.168: direct routes,
  add_api_route / add_route, several methods, path converters, nested routers, the
  same router under two prefixes, mounted FastAPI / Starlette apps and Routers, mounts
  three levels deep, a root mount, custom route classes.
  Risk: effective_route_contexts belongs to a private FastAPI class; a test binds an
  included-router endpoint, so a rename shows up as a failing test.
```

### 64C: How a request finds its full path

```text
Options:
  A) Rebuild the path from the request (root_path, mount prefixes)
  B) Remember, at bind, the full path of each route OBJECT and look it up by the
     request's route object

Pros / Cons:
  Rebuild (A)  - depends on scope keys that differ across Starlette versions; repeats
                 work bind already did, on every request
  Lookup (B)   + the request's route object is the same object the walk found
                 (checked on 0.100, 0.136, 0.137, 0.168)
               + one dict lookup per request, nothing to rebuild or validate

DECIDED: B.
  - each limit keeps {(id(route), method): _Route(full_path, method, route)}; the key
    uses id() because Starlette routes are not hashable
  - the _Route keeps a reference to the route object, so the route stays alive and its
    id cannot be reused by another object; _Route equality and hash still use only the
    path and the method
  - __enforce: limit.contains_route(request.scope["route"], request.method) gives the
    stored _Route; not a Starlette route, or a route bind never saw -> a
    HeimdallRuntimeError
  - ONE ROUTE UNDER TWO PATHS: on FastAPI 0.137+, a router included twice under two
    prefixes serves both paths through one route object, so the paths cannot be told
    apart at request time. bind reports it as a problem ("GET is reachable under two
    paths through one route (/v1/shared and /v2/shared); include the router once"):
    an error, or with strict=False a warning - then both paths share one counter.
    Up to FastAPI 0.136 the two paths are two route objects and are counted separately.
```

## DECISION 65: How does InMemoryStorage work, and what does a check return?

```text
Problem: the first real storage. It implements Decision 60 / 11 (all policies checked,
  counting all-or-nothing, actions per policy) in one process, and is the faithful
  stand-in for RedisStorage in tests.
```

### 65A: One rule key

```text
Needs: count the entries inside the window, add one per request id, remove ONE
  given request id (refund), delete a whole key, know the oldest entry.

Options:
  A) dict  request_id -> time added
  B) deque (time, request_id), oldest first
  C) a plain counter
  D) heap (expiry, request_id) + dict request_id -> expiry
  E) OrderedDict  request_id -> time added

Pros / Cons:
  dict (A)          + refund O(1)
                    - removing the FIRST item repeatedly gets slower (gaps)
  deque (B)         + dropping expired entries is cheap
                    - refund must search for the id
  counter (C)       - no sliding window, no refund of one request (5, 59)
  heap + dict (D)   + works
                    - two structures to keep in sync; a refunded id stays in the heap
                      (lazy deletion)
  OrderedDict (E)   + one window per key, so entries expire in insertion order: the
                      oldest is always first; no sorting needed
                    + add, refund, drop-oldest, count and oldest are all O(1)
                    + behaves like the planned sorted set (59)

DECIDED: E.
  - expired entries are dropped from the front until the first one inside the
    window; never capped: a cap would leave expired entries in the count and reject
    requests that should pass. A key never holds more than its rule's limit
    (Decision 7), so a cleanup removes at most that many
  - lockouts: lockout key -> the time the lock ENDS; strikes: strikes key ->
    (count, the time the strikes expire); end times, so one subtraction gives both
    "still active?" and "how long is left"
```

### 65B: The clock

```text
Options:
  A) time.time()       - wall clock; jumps when the system clock is adjusted, which
                         breaks the insertion order = expiry order rule (65A) and
                         stretches or cuts locks
  B) time.monotonic()  + never goes backwards; differences are real elapsed time
                       - meaningful inside one process only (fine: in-memory is per
                         process)
  C) configurable (a clock= argument)
                       - a wrong clock (time.time, milliseconds, ...) silently breaks
                         windows and locks; an extra public API

DECIDED: B, not configurable. InMemoryStorage() takes no arguments; the clock is the
  private _clock slot (time.monotonic). Tests replace storage._clock on their own
  instance to move time instantly - never time.monotonic itself, which asyncio uses.
  RedisStorage uses Redis TIME instead (59).
```

### 65C: Atomicity

```text
DECIDED: every method is async but contains NO await, so in one event loop nothing
  else runs inside a call: each check_and_record / settle is atomic, as the Lua
  script is in Redis. No lock is needed. Any await added inside a method later would
  break this.
```

### 65D: Expiry and memory

```text
DECIDED (v1): lazy only. Expired entries, ended locks and expired strikes are removed
  when their key is next used; an emptied rule key is deleted.
  Accepted: keys of callers who never come back stay in memory, so a long-running
  single process slowly accumulates them. A periodic sweep is a possible later
  addition.
  Documented with the class (54): per process, lost on restart, no background sweep.
```

### 65E: What a check returns

```text
DECIDED: CheckResult(allowed, policy_check_results) with one PolicyCheckResult per
  policy (shapes in Decision 60), in every response, allowed or rejected:
    a policy locked before this request -> its real rule counts; locked_for = the
                                           remaining lock, rounded up
    a policy over its limit now          -> its action applied now; locked_for = the
                                           new lock's duration (escalate: strikes
                                           after the +1); the full rule remaining 0
    a policy that passes                 -> its counts after this request if the
                                           request was recorded, without it if
                                           another policy rejected it; locked_for 0
  - one class per window and per action kind, like the checks (61): an invalid
    combination cannot be built
  - locked_for = 0 means "not locked" (like reset_after = 0 for an empty rule): real
    locks are rounded up, so they are always at least 1
  - retry_after is computed from the action results (60), so storages cannot get
    Decision 11's rule wrong
  - reset_after in a rule result means "seconds until a slot frees up", the same name
    as EscalatingLockout's reset_after (strikes forgiveness, 12). CLOSED by 72: the
    public RateLimitInfo calls it reset (the IETF RateLimit name); the internal result
    keeps reset_after, which apps never see
```

## DECISION 66: How does a 429 raised inside a mounted app become a response?

```text
Problem: a mounted FastAPI / Starlette app (app.mount("/admin", admin)) has its OWN
  error handling. A RateLimitedError (or MissingIdentity) raised by an endpoint inside
  it is not handled there; the sub-app's ServerErrorMiddleware sends a 500, and the
  main app's handler can no longer answer ("response already started"). Bind walked
  into mounts to find and count their endpoints (58A, 64B), but rejecting inside a
  mount was never covered: the tests only exercised allowed requests there.
  Included routers and mounted plain Routers are not affected: they run inside the
  main app's error handling.

Options:
  A) Documentation only     - the app calls install_default_handlers(sub_app) for
                              every mounted app
  B) install_default_handlers(app) also walks into mounts
  C) Binding gives every mounted app the main app's handlers
  D) The app installs them; binding only checks and reports

Pros / Cons:
  Docs (A)      - forgetting shows only when a limit is hit inside the mount, often in
                  production, as a 500; custom handlers copied by hand
  Walk (B)      - misses mounts added after the call; installs the defaults, not the
                  app's own handlers
  Binding (C)   + order-independent: binding runs after every mount exists (64)
                + mounted apps answer exactly like the main app, custom handlers
                  included
                - binding changes the mounted apps' handlers
  Check (D)     + nothing changed behind the app's back; forgetting fails at startup
                - one call per mounted app; custom handlers copied by hand

DECIDED: C. During binding:
  - every mounted app (FastAPI / Starlette, any depth, also inside included routers)
    is collected; a mounted plain Router is skipped (it has no handlers of its own)
  - for every library error with a default handler (RateLimitedError, MissingIdentity,
    StorageUnavailableError - one list, from handlers.py), the main app's handler (the default from
    25, or the app's own) is added to every mounted app that has none; a mounted app's
    own handler is kept
  - this happens AFTER the strict check: a failed strict binding changes nothing
  - checked (with the other bind problems, error or warning per strict):
      * the main app has no handler for one of the two errors ("the app has no
        exception handler for RateLimitedError, so it would answer 500; ...") - with
        bind installing the defaults (25) only reachable when the binding step runs on
        its own
      * a mounted app that already started before binding ("the app mounted at '/sub'
        already started before binding, so the rate-limit handlers cannot be added to
        it"): its handlers were already copied into its stack
  Why it works at binding time: an app copies its exception handlers into its stack
  when the stack is built; mounted apps build theirs on their own first request, and
  binding always completes before a request reaches them (lifespan, or the lazy-bind
  middleware before routing). The main app's stack is already built by then, so its
  defaults are installed earlier, by bind(app) at the call line (25).
```


## DECISION 67: Which routes can carry a rate limit?

```text
Problem: @rate_limit on an endpoint served by a plain Starlette Route (Route("/ping",
  ping), Mount(routes=[...]), Router(routes=[...]), a mounted Starlette app, FastAPI's
  app.add_route) failed on every request with KeyError: 'heimdall_request'. FastAPI
  calls an endpoint with keyword arguments from its dependency injection; Starlette
  calls endpoint(request) with one positional argument and no dependency injection.

Options:
  A) FastAPI routes only (v1), refused clearly at bind
  B) Support both: the wrapper detects a plain Starlette call and reads the request
     from the positional argument

Pros / Cons:
  FastAPI only (A)  + the library is fastapi-heimdall: argument and model identities
                      (from_argument, from_model) need FastAPI's resolved arguments,
                      which plain Starlette endpoints never have
                    + the per-request crash becomes one clear message at startup
                    - plain Starlette routes cannot be limited in v1
  Both (B)          - would only half-work: request-based identities only

DECIDED: A, for v1.
  - detected while collecting the rate-limited endpoints: the route must be an
    fastapi.routing.APIRoute (every FastAPI way of adding an endpoint creates one, and
    custom route classes subclass it; on 0.137+ the walk takes the included router's
    original route, still an APIRoute)
  - ALWAYS an error, in both strict modes (like one app per limiter, 58A): strict=False
    is for configuration that can be legitimate; this can never work, so a warning
    would only move the crash to the first request
    HeimdallTypeError: "endpoint '...': is served by a plain Starlette route at
    '/plain/ping'; rate limits support FastAPI routes only (@app.get, APIRouter,
    add_api_route), not starlette.routing.Route"
  - plain Starlette routes WITHOUT @rate_limit stay allowed (static files, health
    checks, mounted Starlette apps)
  - to be documented for users: rate limits work on FastAPI routes - @app.get /
    @router.post, add_api_route, api_route, included routers, mounted FastAPI apps
  - revisit after v1 if needed, with request-based identities only
```

## DECISION 68: How is a storage failure recognised and answered?

```text
Problem: on_cache_failure existed on every policy and PolicySet combined it (FAIL_CLOSED
  wins, 11), but the limiter never used it: an exception from check_and_record was a
  500 whatever the setting. Two questions were open: which errors count as "the
  storage failed", and what a fail-closed rejection looks like (Decision 2 only says
  "block all requests").
```

### 68A: Which errors count as a storage failure

```text
Options:
  A) Any exception raised by the storage call
  B) One specific class, raised by storages for real outages only

Pros / Cons:
  Any (A)       + nothing required from storage authors
                - a BUG in a storage (TypeError, KeyError, a wrong script) is treated
                  as an outage: with FAIL_OPEN every request is silently allowed and
                  protection disappears unnoticed
  Specific (B)  + only real outages trigger on_cache_failure; a bug stays a visible 500
                + a custom storage that forgets the contract fails BLOCKED (a 500),
                  never as a silent bypass
                - one more rule in the storage contract (60)

DECIDED: B - StorageUnavailableError(reason=None), a HeimdallRuntimeError.
  - raised by storages with a real backend (RedisStorage: the outage errors listed in
    76 - connection errors, timeouts, failover, cluster down, out of memory), wrapping
    the original error with "from"; a wrong password or ACL is a configuration error,
    not an outage, and is raised as it is (76)
  - never raised by InMemoryStorage: it has no backend, so any exception inside it is
    a bug (a version that wrapped every exception was reverted for exactly this reason)
  - message (logs): "the rate-limit storage is unavailable" + ": <reason>"; the
    storage keeps secrets out of reason (as for its repr, 58B)
  - the limiter catches ONLY this class around check_and_record; the after-phase
    (settle) stays best effort (13D)
```

### 68B: What the response is

```text
Options:
  A) 503 Service Unavailable, from StorageUnavailableError itself
  B) 429 Too Many Requests, reusing RateLimitedError

Pros / Cons:
  503 (A)  + correct meaning: the limiter could not check - a server problem, not the
             client sending too much; monitoring counts it as a server error
  429 (B)  - tells the client it sent too much; clients back off for the wrong reason

DECIDED: A.
  - FAIL_CLOSED: the limiter re-raises StorageUnavailableError; its default handler
    answers 503 with {"error": "service_unavailable", "error_description": "The service
    is temporarily unavailable. Please try again later."}; the reason never reaches
    the response
  - the handler is one of the default handlers (25): installed by bind on the main app
    and copied into mounted apps (66)
  - FAIL_OPEN: the request goes through WITHOUT rate limiting and is not recorded; the
    outcome record stays unfilled, so there is no after-phase
  - the limit's setting: limit.on_cache_failure (an endpoint's PolicySet, a budget's
    policies), FAIL_CLOSED winning (11); FAIL_CLOSED is the default (20A)
  - a warning per affected request, through the limiter's logger, without identity
    values (51):
      "endpoint '...': the rate-limit storage is unavailable: <reason>; FAIL_CLOSED:
       the request is rejected with 503"
      "...; FAIL_OPEN: the request is allowed without rate limiting"
    During a long outage this logs once per request; rate-limiting the log itself is a
    possible later addition.
```

## DECISION 69: What goes inside the hash tag braces?

```text
Problem: in Redis Cluster, a Lua script (and MULTI / EXEC) runs on ONE node and every
  key it touches must hash to the same slot, otherwise the call fails with CROSSSLOT.
  Redis never splits a script across nodes; allow-cross-slot-keys (Redis 7) only
  allows several slots on the SAME node, which a rebalance can change. check_and_record
  is one script for ALL policies of a request (all-or-nothing, Decisions 7, 11), so
  every key of a request must share one slot. The braces {...} decide the slot.
  The layout must be fixed before RedisStorage stores anything: changing it later
  resets every counter and lockout.

Options:
  A) <prefix>:<scope>:{<key part>:<hash>}:<suffix>      the identity is the tag (as
                                                        first built)
  B) <prefix>:{<scope>:<key part>:<hash>}:<suffix>      scope and identity are the tag
  C) <prefix>:{<scope>}:<key part>:<hash>:<suffix>      the scope is the tag
  D) no braces                                          single Redis only

Pros / Cons:
  A  - policies of one request have different identities -> different slots ->
       CROSSSLOT; Cluster would need one script per policy (no all-or-nothing)
     - one very active caller puts all their keys, for every endpoint, on one node
  B  + the best spread: by endpoint AND caller
     + atomic per policy (its rules, lockout and strikes share the tag)
     - the same cross-policy problem as A: different identities, different slots
  C  + every policy of an endpoint or budget shares its scope, so ALL keys of one
       request share one slot: one script, all-or-nothing, in Cluster too
     + keys of one endpoint / budget are grouped (easy to scan)
     - all callers of one endpoint (or budget) sit on one node: a hot spot only for
       extremely busy endpoints (a node handles roughly 100k simple operations / s)
  D  - no Cluster without changing the layout later (every counter reset)

  The rule behind it: the tag may only contain what EVERY key of the request has in
  common. The policies of a request share only the scope; their identities differ by
  design (a PolicySet refuses duplicate identities), so any identity part in the tag
  splits them.
  On a single Redis all four behave the same: the braces are ordinary characters.

DECIDED: C.
  <prefix>:{<scope>}:<key part>:<hash>:<suffix>
    scope     endpoint code (12 hex, 62) or budget[<name>] (58)
    key part  kind codes and names (48B), e.g. r[ip] or r[header.x-user]|r[ip]
    hash      16 hex of the framed values (48A)
    suffix    minute / hour / day / lockout / strikes
  Different endpoints and budgets still spread across nodes; one limit is atomic.
  keys.py moves the braces from the identity part to the scope.
```

## DECISION 70: Does the key prefix have a default?

```text
Problem: RateLimiter(storage) used a default prefix ("h_rl" in the code; Decision 20A
  first said "rl"). The prefix is the limiter's namespace in the store: every key
  starts with it.
  Within one app a shared prefix is safe: endpoint keys carry the endpoint code and an
  endpoint has one limit, and the only overlap - a budget name - is a bind problem
  (58C). Across apps or services sharing ONE Redis, it is not: two services that both
  keep the default and both serve e.g. /login write the SAME keys and silently share
  counters, lockouts and strikes. Bind sees only its own app, so nothing can detect it.
  (With InMemoryStorage there is no risk: each process has its own memory.)

Options:
  A) Keep the default
  B) Make the prefix required
  C) Keep the default and document the risk

Pros / Cons:
  Default (A)    + one argument less for the common one-app case
                 - the cross-service collision is silent and security-relevant
  Required (B)   + every limiter gets a namespace chosen on purpose; services sharing
                   a Redis cannot collide by accident
                 + no hidden value in the keys; ends the "rl" / "h_rl" question
                 - one more argument, also for in-memory users who do not need it
  Docs (C)       - the protection depends on users reading the docs

DECIDED: B.
  - RateLimiter(storage, prefix, *, ...): prefix is required and, like storage,
    positional or keyword (RateLimiter(InMemoryStorage(), "auth-api") or
    prefix="auth-api"); the required arguments come first, every optional setting stays
    keyword-only. Swapping the two cannot pass silently: a storage object fails the
    prefix check, a string fails the storage check, both at startup
  - KeySettings(prefix, ...): required there too, so no default prefix exists anywhere
  - KeyConstants.DEFAULT_PREFIX is removed
  - the prefix is still checked by check_name (no ":", "{", "}" can reach a key)
  - documented: services sharing one store use different prefixes unless they are
    meant to share counters (58C)
```

## DECISION 71: How does RedisStorage work?

```text
Problem: the shared storage for production: limits that hold across worker
  processes and servers. It implements the Storage contract (60) with the sorted-set
  layout (59) and the key layout (69), and must behave exactly like InMemoryStorage
  (65), only shared.

DECIDED:
  RedisStorage(client) in redis_storage.py, exported from fastapi_heimdall.storage.
  - client: an asyncio redis client (redis.asyncio.Redis or RedisCluster), created and
    configured by the app (URL, pool, TLS, timeouts); anything else (a sync client, a
    URL) -> HeimdallTypeError. The library never builds connections.
  - repr: RedisStorage(host='...', port=..., db=...) - never a password or URL (58B)

  check_and_record: ONE Lua script per request (EVALSHA)
    KEYS  every key of every policy in key order (rules, lockout, strikes - 61); all
          share the scope hash tag, so one slot, Cluster too (69)
    ARGV  the request id and a JSON description of the policies: [limit, window ms]
          per rule, the action kind, the drawn durations in ms, reset_after in ms
    flow  (Decision 11): now = Redis TIME in milliseconds (one clock for all servers);
          per policy: trim each rule (ZREMRANGEBYSCORE -inf now-window), count (ZCARD),
          read the oldest entry; lockout key alive (PTTL > 0) -> rejected, no action;
          else a full rule -> its action: SET lockout PX duration; escalate: strikes
          + 1 capped at the last step, SET strikes PX duration + reset_after (12)
          nothing rejected -> ZADD now request_id + PEXPIRE window on every rule key
    reply  allowed, now, and per policy: lock time, strikes, per rule count and oldest
           score; Python builds the same CheckResult as InMemoryStorage (shared
           helpers in checks.py, so the two storages cannot drift apart)
  settle: a second small Lua script - ZREM the request id (refund), DEL the reset
    policies' rule and strikes keys - one atomic call. (A script rather than MULTI /
    EXEC: it runs the same way on a Cluster client; all keys share one slot.)
  unlock: DEL of the given keys.
  flush(prefix): SCAN MATCH "<prefix>:*" + UNLINK in batches (20D) - for development
    and tests: not atomic, and on a Cluster client per node.
  scripts: registered with register_script (EVALSHA, reload on NOSCRIPT - 20C)
  script files: src/fastapi_heimdall/lua/check_and_record.lua and settle.lua, shipped
    in the wheel and read ONCE at import with importlib.resources - no cost per
    request (Redis still receives each script once, then only its hash)
  errors (68, 76): the outage errors (76) -> StorageUnavailableError
    ("<error type> talking to RedisStorage(host=..., port=..., db=...)"), raised from
    the original; authentication / authorization errors and every other error stay
    themselves (a wrong password, a script error, a missing permission are bugs)

  Units: scores, windows, durations and TTLs in milliseconds inside Redis; results
  rounded UP to whole seconds (a lock is never reported shorter than it is).
  Redis versions: 6.2+ documented (sorted sets, Lua, TIME, PEXPIRE; the script runs
  on 5.0+, where scripts may write after reading TIME); HEXPIRE is not used.

  Tests: one behaviour suite runs against BOTH storages (same results); Redis-only
  tests cover the hash tag, TTLs, escalation and locks in real time, old entries
  leaving the window, NOSCRIPT recovery, a server that is down (503 / FAIL_OPEN), and
  the repr. They are skipped when no Redis is reachable (HEIMDALL_TEST_REDIS_URL).
  Checked: 4 uvicorn workers, 60 simultaneous requests, limit 10 -> exactly 10
  allowed with RedisStorage (40 with InMemoryStorage: one count per worker).
```


## DECISION 72: How does an endpoint learn its rate-limit usage?

```text
Problem: an endpoint may want to know how much room the caller has left, e.g. to
  answer "2 attempts left" or to set its own RateLimit headers. The storages already
  return the per-rule counts in every CheckResult (65E); the question is how the app
  gets them, in which shape, and what it gets when nothing was checked.

72A: How does the information reach the app?
  A) Injected into the endpoint by type annotation
  B) Automatic response headers (RateLimit-Limit / -Remaining / -Reset)
  C) On the request (request.state)
  D) A and B, headers opt-in per limit
  A  + explicit: only endpoints that ask for it get it, usable in their own logic
     + the library never changes a response on its own
  B  + standard for public APIs, no endpoint code
     - shows attackers how much room they have (login, OTP endpoints)
  C  - invisible in the signature, untyped, easy to miss
  D  - a header option to design, document and test, for what one line of app code
       already does
  DECIDED: A. The app gets the full object and decides what, if anything, reaches
  the client (its own header names and format). A header helper can be added later
  without breaking anything.

72B: What does it contain?
  A) Only the tightest rule
  B) Every policy and rule, as the storage returned them
  C) Both: everything, plus a shortcut to the tightest rule
  DECIDED: C, in fastapi_heimdall.info (one public path, 53):
    RuleInfo(window, limit, remaining, reset)      window in seconds (60 / 3600 /
                                                   86400); reset = seconds until a
                                                   slot frees up, 0 = nothing counted
    PolicyInfo(name, rule_infos)                   rule_infos sorted tightest first
    RateLimitInfo(policy_infos)                    policy_infos sorted by their
                                                   tightest rule
    RateLimitInfo.tightest -> Tightest(policy, rule)   a NamedTuple: unpacks, and
                                                   has names
  - tightest = the rule that will reject soonest: the fewest remaining across all
    policies; on a tie, the larger reset (the longer wait)
  - sorted once, in __post_init__ (frozen, slotted dataclasses, validated), so
    tightest is policy_infos[0].rule_infos[0]: O(1), no search, and it cannot
    disagree with the data (nothing stored twice)
  - top-level limit / remaining / reset fields were rejected: they read like the
    whole endpoint's limit, when they are one rule's
  - no lock or strike fields: the endpoint only runs for an allowed request, where
    no policy is locked, so they would always be 0; strike counts stay internal
  - reset, not reset_after: the IETF RateLimit name, and it closes 65E's naming
    clash with EscalatingLockout's reset_after
  - its own classes, not the CheckResult: the storage contract (60) can change
    without changing what apps see
  - one object, not a minimal and a full mode: both levels come from the same
    storage result, so a mode would add API without saving anything

72C: What does the endpoint get when nothing was checked?
  Cases: an exempt request; FAIL_OPEN during a storage outage (68); a disabled
  limiter or limit. (A rejected request never reaches the endpoint.)
  A) None
  B) An "unchecked" RateLimitInfo with a flag
  C) "Unlimited" values
  B  - tightest has nothing to return; forgetting the flag shows made-up numbers
  C  - misleading: not counted is not unlimited
  DECIDED: A, None.

72D: The annotation and its rules (checked when the decorator is applied)
  - RateLimitInfo | None (any spelling: None | RateLimitInfo, Optional[...],
    Union[...], or a string annotation - read with inspect.signature(eval_str=True))
    -> injected; detected by comparing the union's members as a set
  - plain RateLimitInfo -> HeimdallTypeError: the hint would claim it is never None
  - two such parameters -> HeimdallTypeError (ambiguous)
  - a default: none, or exactly None; any other -> HeimdallValueError (the library
    always passes a value; = None also satisfies Python's parameter-order rule)
  - any other annotation that mentions RateLimitInfo anywhere (a union with other
    types, Annotated[...], list[...]; found by walking get_args) -> HeimdallTypeError:
    it must be exactly RateLimitInfo | None
  - positional-only, *args or **kwargs -> HeimdallTypeError: the wrapper passes the
    value by keyword

72E: Wiring
  - the parameter is removed from the wrapper's __signature__, so FastAPI never
    reads it from the request and OpenAPI does not show it
  - __enforce returns the CheckResult, or None (exempt, FAIL_OPEN); the wrapper
    builds the RateLimitInfo and passes it by keyword under the endpoint's own name,
    AFTER the check, so identity resolvers never see it
  - endpoints without the parameter never build it (known at decoration time)

  Tests: the classes (validation, sorting, ties, tightest), building from a
  CheckResult, injection in a real app (allowed, exempt, disabled, FAIL_OPEN, a
  rejected request, a sync endpoint with a body), hidden from FastAPI and OpenAPI,
  and every annotation rule.
```


## DECISION 73: Does the limiter offer unhashed identity values?

```text
Problem: RateLimiter and KeySettings took hash_value (Decision 50), but raw values were
  never built: their encoding is open (50). hash_value=False was accepted at
  construction and refused when keys were built, so an app with it started normally
  and then answered every rate-limited request with a 500. Every other bad setting
  fails at startup.

Options:
  A) Refuse hash_value=False at construction (in KeySettings)
  B) Remove hash_value until raw values are built
  C) Build raw values now (an encoding such as percent-encoding)
  D) Keep it as it is
Pros / Cons:
  A  + fails at startup; the parameter is ready for later
     - a public parameter with one legal value and no effect
  B  + the API only offers what works; less code
     + adding the keyword later is not a breaking change
     - Decisions 50 / 56 change
  C  - an open design question (readable tokens and emails in Redis) for a debugging
       convenience
  D  - a setting that silently breaks every request

DECIDED: B. hash_value is removed from RateLimiter and KeySettings; identity values
  are always hashed. RateLimiter(..., hash_value=...) is a TypeError (unexpected
  keyword) at startup. Raw values return as a new decision once their encoding is
  designed. Logging (51: log_values, log_hash_values) is unaffected.
```


## DECISION 74: Is the HTTP method part of an endpoint's counters?

```text
Problem: the endpoint scope was the hash of the route template alone (19). Two
  endpoints on the same path with different methods - @app.get("/items") and
  @app.post("/items"), each with its own rate_limit - got the SAME keys when their
  policies used the same identity: three GETs used up a POST limit of 3, and a strict
  POST limit capped a generous GET limit. Nobody asked them to share; sharing is what
  budgets are for, and a budget is named on purpose.

Options:
  A1) The request's method in the scope: METHOD[/template]
  A2) The route's method set in the scope: GET,POST[/template] for one route serving
      both
  B)  Keep it, and document it
  C)  Refuse two rate_limits on one path with the same identity, at bind
Pros / Cons:
  A1 + every (method, template) pair has its own counters; one small change
     - one route serving several methods (api_route(..., methods=["GET", "POST"])) gets
       a count per method, so its limit applies to each method; GET + HEAD declared on
       one route count separately
  A2 + one rate_limit = exactly one ledger, also for multi-method routes
     - the methods come from the route, not the request: more code
  B  - limits break silently in a common REST shape
  C  - GET and POST on one path could never have separate limits on one identity

DECIDED: A1.
  - _EndpointLimit.scope_value(route) -> "METHOD[/template]"
    (LimitConstants.ENDPOINT_SCOPE_VALUE_PATTERN); the method comes from the _Route,
    which stores it upper-cased
  - keys.py: validate_endpoint_scope checks the value against
    LimitConstants.ENDPOINT_SCOPE_VALUE_REGEX (an HTTP token in upper case, then a path
    in brackets; the path characters contain no brackets, so the split is
    unambiguous) and validates the path with validate_endpoint_url (no full URL, no
    "..") before endpoint_scope_hash hashes it: 12 hex, as before
  - a bad scope -> HeimdallValueError("invalid endpoint scope ...: expected
    METHOD[/path]"); a non-str -> HeimdallTypeError
  - budgets are unchanged: budget[<name>] holds every method of every endpoint that
    uses the budget - the budget is the ledger
  - accepted: a multi-method route counts per method; an app wanting one count across
    methods uses a budget
  - every endpoint key changes once (no release had shipped)
```



## DECISION 75: Which Python versions does 0.1.0 support?

```text
Problem: requires-python is >=3.14 and everything is tested on 3.14 only. Many
  production apps run 3.12 or 3.13 (Ubuntu 24.04 LTS ships 3.12, Debian 13 ships 3.13).
  The code depends on two 3.14-only features: lazy annotations (annotations name classes
  defined later, e.g. _IdentityComponent in its own methods) and uuid.uuid7 for the
  request id (outcome.py).

Measured on a throwaway copy:
  3.13 - from __future__ import annotations in the 31 modules + uuid4 for the request
         id -> all 1158 tests pass (and still on 3.14)
  3.12 - additionally fails on zero-argument super() inside slotted dataclasses
         (components.py __post_init__; 33 super() calls to review)

Options:
  A) Keep >=3.14
  B) Support >=3.13 (the two changes)
  C) Support >=3.12 (B + the super() fixes)
Pros / Cons:
  A  + no change before the first release, everything already tested
     - the smallest audience
  B  + proven on 3.13, a small change
     - the request id changes from uuid7 to uuid4 (its time order is unused: the
       sorted-set score holds the time)
  C  + the largest audience
     - the most changes, unknown extent, the most risk before a release

DECIDED: A for 0.1.0; B in the next version (widening requires-python never breaks
  an existing user). C when users ask for it.
```


## DECISION 76: Which Redis errors are outages?

```text
Problem: RedisStorage wrapped (ConnectionError, TimeoutError) as StorageUnavailableError
  (68, 71). Checked against every exception in redis-py 4.3.0 and 8.2.0, that was wrong
  in both directions:
  - over-wrapped: AuthenticationError and AuthorizationError are subclasses of
    ConnectionError, so a wrong password or a refused ACL user counted as an outage -
    with FAIL_OPEN, the endpoints ran unlimited forever, logged as "storage
    unavailable"
  - under-wrapped: real outage states are not ConnectionErrors - a failover writing to
    a read-only replica (ReadOnlyError), a cluster down or without a master
    (ClusterDownError, MasterDownError), resharding (TryAgainError), maxmemory with no
    eviction (OutOfMemoryError), no reachable cluster node
    (RedisClusterUnreachableError), part of the cluster missing (SlotNotCoveredError) -
    they were answered with a 500 even on a FAIL_OPEN policy

Options:
  A) Keep (ConnectionError, TimeoutError)
  B) Wrap every RedisError
  C) An explicit list of outage errors, with the configuration errors excluded
Pros / Cons:
  A  - both problems above stay
  B  - script errors, a missing permission, data errors - real bugs - would be hidden
       behind on_cache_failure
  C  + only "Redis cannot serve right now" triggers on_cache_failure; mistakes stay loud
     - a list to keep current with redis-py

DECIDED: C.
  outages -> StorageUnavailableError:
    ConnectionError (with its subclasses BusyLoadingError, MaxClientsReachedError,
    MaxConnectionsError, ExternalAuthProviderError - a failing token provider is
    transient), TimeoutError, ReadOnlyError, ClusterDownError (and MasterDownError),
    TryAgainError, OutOfMemoryError, RedisClusterUnreachableError, SlotNotCoveredError
  configuration errors -> raised as they are, caught BEFORE the outage clause (they are
    ConnectionErrors): AuthenticationError, AuthorizationError
  everything else -> raised as it is (ResponseError, NoPermissionError, DataError,
    ClusterCrossSlotError, ...): bugs, answered with a 500
  - the classes are looked up by name (getattr on redis.exceptions): a name a redis-py
    version does not have is skipped (redis-py 4.3.0 has no OutOfMemoryError,
    RedisClusterUnreachableError, MaxClientsReachedError, ExternalAuthProviderError),
    so the module imports on every supported version
  - checked with a real password-protected Redis: a wrong password -> 500 with
    FAIL_OPEN and FAIL_CLOSED; an unreachable server -> 200 / 503 as before
  - tests inject every error into a real client (no Redis needed), on redis-py 4.3.0
    and 8.2; they fail against the old tuple
```
