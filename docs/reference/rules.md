# `fastapi_heimdall.rules`

| Class | Window |
|---|---|
| `MinuteRule(limit)` | 60 seconds |
| `HourRule(limit)` | 3600 seconds |
| `DayRule(limit)` | 86 400 seconds |

`limit` is a positive `int`. Windows slide: a request counts for exactly one window
length after it was made. `Rule(limit, window)` with a `Window` member is the general
form.
