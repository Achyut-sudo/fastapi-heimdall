# fastapi-heimdall

A Redis-backed rate limiter for FastAPI / Starlette: per-endpoint policies with sliding-window rules, several identities per endpoint (IP, headers, cookies, verified users, custom), lockouts, shared budgets, and failure-only counting, all checked atomically in a single Lua script (Redis 7.4+). Install as `fastapi-heimdall`, import as `fastapi_heimdall`.

The full design, with every decision, its options and the reasons, is in [docs/design.md](docs/design.md) (the live document). Plain-text versions: [docs/design_v2.txt](docs/design_v2.txt) (version 2 as written, snapshot) and [docs/design_v1.txt](docs/design_v1.txt) (the original first version).
