# Security checklist

A rate limiter that is configured wrongly gives a false sense of safety. Check these
before going live.

## The real client IP

- [ ] Behind a proxy or load balancer, the server is configured to trust **only your
      proxies'** headers (see [Behind a proxy](proxies.md)).
- [ ] No custom identity reads `X-Forwarded-For` or similar headers directly.

Otherwise every user shares the proxy's counter, or anyone can get a fresh counter by
sending a fake header.

## Claimed identities

- [ ] Policies that lock out use an identity with a **proven** part, such as `IP | EMAIL`.

The library refuses a lockout on an identity that is entirely claimed, since anyone
could lock out the real owner by sending their email. But it can only check what you
told it: an identity marked `claimed=False` must really be proven, for example an API
key the caller must possess, or a user id from real authentication.

## Exemptions

- [ ] No `exempt` function trusts something the client can send: a header, a query
      parameter, a cookie that isn't verified.

An exemption based on `X-Internal: true` is a bypass of every limit for anyone who
reads your docs.

## Storage outages

- [ ] Sign-in, OTP, password-reset and other abusable endpoints use `FAIL_CLOSED` (the
      default).
- [ ] The Redis client has short socket timeouts.

With `FAIL_OPEN` on a sign-in endpoint, an attacker who can disrupt Redis gets
unlimited attempts.

## Sign-in style endpoints

- [ ] Failed attempts are counted per IP, per account and per IP and account pair, as in
      the [sign-in example](../index.md#a-real-example-a-sign-in-endpoint).
- [ ] `count=CountMode.FAILURES` with the right `failure_statuses`, so that real users
      aren't slowed down by their successes.
- [ ] Responses don't reveal whether an account exists, and don't send remaining
      attempts to the client unless you mean to (see
      [Reading the usage](../tutorial/rate-limit-info.md)).

## Hashes are not anonymity

Identity values are hashed in Redis, so they aren't readable at a glance. But a hash of
a guessable value (an IPv4 address, a common email) can be recovered by trying
candidates. Treat Redis access as access to personal data, and protect it accordingly
(authentication, TLS, network rules).

## Startup checks

- [ ] `bind(app)` runs with `strict=True` (the default), so configuration problems stop
      the app instead of being warnings.
- [ ] No "limiter disabled" warning appears in production logs.
