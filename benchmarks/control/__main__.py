import argparse
import os
from pathlib import Path

from control.service import AppRole, RedisRole, serve


def main(argv : list[str] | None = None) -> None :
    parser = argparse.ArgumentParser(prog="control", description="The benchmark's control service for the app or the redis machine.")
    parser.add_argument("--role", choices=("app", "redis"), required=True)
    parser.add_argument("--listen", required=True, help="host:port to listen on (the machine's internal address)")
    parser.add_argument("--app-host", help="app: the address uvicorn listens on")
    parser.add_argument("--app-port", type=int, default=8000, help="app: the port uvicorn listens on")
    parser.add_argument("--trusted-proxy", help="app: the load machine's address, trusted for X-Forwarded-For")
    parser.add_argument("--work", type=Path, default=Path("/var/lib/heimdall-bench"), help="app: where the spec and the app's errors are written")
    parser.add_argument("--redis-backend", help="redis: systemd:<service> or docker:<container>")
    parser.add_argument("--redis-url", help="redis: the URL to check that Redis answers after a restore")
    parser.add_argument("--allow-no-token", action="store_true", help="accept calls without a token (local testing only)")
    args = parser.parse_args(argv)
    if args.role == "app" :
        if not args.app_host or not args.trusted_proxy :
            parser.error("--role app needs --app-host and --trusted-proxy")
        role = AppRole(args.app_host, args.app_port, args.trusted_proxy, args.work)
    else :
        if not args.redis_backend or not args.redis_url :
            parser.error("--role redis needs --redis-backend and --redis-url")
        role = RedisRole(args.redis_backend, args.redis_url)
    token = os.environ.get("HEIMDALL_CONTROL_TOKEN") or None
    if token is None and not args.allow_no_token :
        parser.error("set HEIMDALL_CONTROL_TOKEN, or pass --allow-no-token for local testing")
    host, _, port = args.listen.rpartition(":")
    server = serve(role, host, int(port), token)
    try :
        server.serve_forever()
    finally :
        server.server_close()


if __name__ == "__main__" :
    main()
