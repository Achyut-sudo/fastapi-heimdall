import argparse
import sys

import catalogue
from orchestrator.matrix import Options, describe, expand


def _names(text : str) -> tuple[str, ...] :
    return tuple(part.strip() for part in text.split(",") if part.strip())


def _numbers(text : str) -> tuple[int, ...] :
    try :
        return tuple(int(part) for part in _names(text))
    except ValueError :
        raise argparse.ArgumentTypeError(f"expected comma-separated whole numbers, got {text!r}")


def build_parser() -> argparse.ArgumentParser :
    parser = argparse.ArgumentParser(prog="orchestrator", description="Run the fastapi-heimdall benchmarks.")
    parser.add_argument("--scenarios", type=_names, default=(), help="names or prefixes, comma-separated")
    parser.add_argument("--groups", type=_names, default=(), help="groups, comma-separated")
    parser.add_argument("--storages", type=_names, default=(), help="storages, comma-separated")
    parser.add_argument("--workers", type=_numbers, default=(), help="worker counts, comma-separated")
    parser.add_argument("--concurrency", type=_numbers, default=(), help="concurrency levels, comma-separated")
    parser.add_argument("--runs", type=int, default=None, help="measured runs per target (default: the catalogue's timing)")
    parser.add_argument("--duration", type=int, default=None, help="exact seconds per measured run, for every group (cannot be combined with --profile)")
    parser.add_argument("--profile", choices=("full", "half"), default="full", help="full: the catalogue's timing; half: every warm-up and run halved")
    parser.add_argument("--dry-run", action="store_true", help="list the runs and the expected time, and stop")
    return parser


def main(argv : list[str] | None = None) -> int :
    args = build_parser().parse_args(argv)
    try :
        options = Options(
            scenarios=args.scenarios,
            groups=args.groups,
            storages=args.storages,
            workers=args.workers,
            concurrency=args.concurrency,
            runs=args.runs,
            duration=args.duration,
            profile=args.profile,
        )
        runs, skipped = expand(catalogue.load(), options)
    except catalogue.CatalogueError as error :
        print(f"error: {error}", file=sys.stderr)
        return 2
    if args.dry_run :
        print(describe(runs, skipped, options))
        return 0
    print("error: only --dry-run is available so far", file=sys.stderr)
    return 2


if __name__ == "__main__" :
    sys.exit(main())
