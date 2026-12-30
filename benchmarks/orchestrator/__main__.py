import argparse
import json
import sys
from pathlib import Path

import catalogue
from orchestrator.matrix import Options, describe, expand

RESULTS = Path(__file__).resolve().parent.parent / "results"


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
    parser.add_argument("--burst-repeat", type=int, default=None, help="bursts per burst run (default: the catalogue's), for investigations")
    parser.add_argument("--dry-run", action="store_true", help="list the runs and the expected time, and stop")
    parser.add_argument("--verify-only", action="store_true", help="run the behaviour checks only, without load tests")
    parser.add_argument("--json", action="store_true", help="with --dry-run: print the runs, storages and seconds as JSON")
    parser.add_argument("--target", choices=("local", "cloud"), default=None, help="where to run: local (this machine; its numbers are never published) or cloud (the benchmark VMs)")
    parser.add_argument("--cloud-config", type=Path, default=None, help="cloud: the JSON file naming the control services and the Redis URLs")
    parser.add_argument("--sync", default=None, help="copy the results here after every run: a gs:// bucket path or a local folder")
    parser.add_argument("--results", type=Path, default=None, help="the results folder (default: results/<target>)")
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
            burst_repeat=args.burst_repeat,
        )
        runs, skipped = expand(catalogue.load(), options)
    except catalogue.CatalogueError as error :
        print(f"error: {error}", file=sys.stderr)
        return 2
    if args.dry_run :
        if args.json :
            print(json.dumps({
                "runs": [run.path for run in runs],
                "skipped": [{"name": item.name, "reason": item.reason} for item in skipped],
                "storages": sorted({run.storage for run in runs}),
                "seconds": sum(run.estimated_seconds(options) for run in runs),
            }))
        else :
            print(describe(runs, skipped, options))
        return 0
    if args.target is None :
        print("error: choose where to run with --target local (or use --dry-run)", file=sys.stderr)
        return 2
    from orchestrator import runner
    from orchestrator.sync import make_sync
    if args.target == "cloud" :
        if args.cloud_config is None :
            print("error: --target cloud needs --cloud-config", file=sys.stderr)
            return 2
        from orchestrator.cloud import CloudTarget
        target = CloudTarget.from_file(args.cloud_config)
    else :
        from orchestrator.local import LocalTarget
        target = LocalTarget()
    for item in skipped :
        print(f"skipped {item.name}: {item.reason}")
    outcome = runner.execute(runs, options, target, args.results or RESULTS / args.target, verify_only=args.verify_only, sync=make_sync(args.sync))
    runner.print_summary(outcome)
    return runner.exit_code(outcome)


if __name__ == "__main__" :
    sys.exit(main())
