# Behind a proxy

`IP` is the client address **as the server sees it** (`request.client.host`). Behind a
reverse proxy or a load balancer (nginx, Traefik, a cloud load balancer), that address
is the **proxy's**, unless the server is told to trust the proxy's headers.

!!! danger "Without this, everyone shares one counter"
    If every request seems to come from the proxy, all your users share a single IP
    counter: one busy user, or one attacker, gets everyone else rate limited.

## Tell the server to trust your proxy

The proxy adds the real client address in a header (`X-Forwarded-For`, or the standard
`Forwarded`). The server must be told **which proxies to trust**, so that it reads the
header only from them.

With uvicorn (and `fastapi run`, which uses it):

```console
$ uvicorn main:app --proxy-headers --forwarded-allow-ips="10.0.0.10"
```

`--forwarded-allow-ips` lists your proxies' addresses. Requests from them have their
client address replaced by the one in the header; everyone else's address is kept as it
is.

With Gunicorn and uvicorn workers, pass `--forwarded-allow-ips` to Gunicorn the same way.
For other servers, see their documentation on proxy headers.

## Never read the header yourself

!!! danger
    Don't write a custom identity that reads `X-Forwarded-For`:

    ```python
    Identity("forwarded_ip", lambda ctx: ctx.headers["x-forwarded-for"])   # don't
    ```

    Anyone can send that header, with any value, a different one on every request, and
    get a fresh counter each time. The header can only be trusted when it was set by
    *your* proxy, which is exactly what the server's proxy settings check.

## Check it

Add a temporary endpoint that returns `request.client.host`, call it through the proxy,
and make sure you see your own address, not the proxy's.
