import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from report import compute, render, sessions, tables

BENCHMARKS = Path(__file__).resolve().parent.parent
LIBRARY_VERSION = "0.1.0"


def latest_runs(summaries : list[dict]) -> tuple[list[dict], list[dict]] :
    newest = {}
    for summary in summaries :
        current = newest.get(summary["path"])
        if current is None or summary["session"] > current["session"] :
            newest[summary["path"]] = summary
    kept = [summary for summary in summaries if newest[summary["path"]] is summary]
    replaced = [{"path": summary["path"], "session": summary["session"], "status": summary["status"], "by": newest[summary["path"]]["session"]} for summary in summaries if newest[summary["path"]] is not summary]
    return kept, replaced


def from_summary(path : Path) -> tuple[list[dict], list, list, list[dict], bool] :
    saved = json.loads(path.read_text())
    environment = dict(saved["environment"] or {})
    environment["redis"] = {name: {"version": version} for name, version in (environment.get("redis") or {}).items()}
    used = [sessions.Session(item["run_id"], path.parent, item["source"], environment | {"round_trip_ms": item.get("round_trip_ms")}) for item in saved["sessions"]["used"]]
    excluded = [sessions.Session(item["run_id"], path.parent, item.get("source") or {}, {}, list(item["problems"])) for item in saved["sessions"]["excluded"]]
    return saved["runs"], used, excluded, saved["replaced"], saved["draft"]


def combined_environment(used : list) -> dict | None :
    if not used :
        return None
    found = sessions.fingerprint(used[0].environment)
    for session in used[1:] :
        other = sessions.fingerprint(session.environment)
        found["redis"] = other["redis"] | found["redis"]
        found["tools"] = other["tools"] | found["tools"]
    return found


def build_parser() -> argparse.ArgumentParser :
    parser = argparse.ArgumentParser(prog="report", description="Build the performance report from the fetched benchmark sessions.")
    parser.add_argument("run_ids", nargs="*", help="the sessions to use, by run id (default: every session in the --from folder)")
    parser.add_argument("--from", dest="source", type=Path, default=BENCHMARKS / "results" / "cloud", help="the folder holding one folder per session (default: results/cloud)")
    parser.add_argument("--out", type=Path, default=None, help=f"where to write the report (default: results/{LIBRARY_VERSION}, or results/draft with --allow-unclean)")
    parser.add_argument("--format", choices=("markdown", "html", "both"), default="both", help="the pages to write (default: both)")
    parser.add_argument("--from-summary", dest="summary", type=Path, default=None, help="rebuild the pages from a saved summary.json instead of the session folders")
    parser.add_argument("--allow-unclean", action="store_true", help="also use sessions that ran local or uncommitted code: a draft, never written to the published folder")
    return parser


def main(argv : list[str] | None = None) -> int :
    args = build_parser().parse_args(argv)
    if args.summary is not None :
        if not args.summary.is_file() :
            print(f"report: no summary file at {args.summary}", file=sys.stderr)
            return 2
        summaries, used, excluded, replaced, draft = from_summary(args.summary)
    else :
        missing = [run_id for run_id in args.run_ids if not (args.source / run_id).is_dir()]
        if missing :
            print(f"report: no session folder for {', '.join(missing)} in {args.source}", file=sys.stderr)
            return 2
        found = sessions.discover(args.source, args.run_ids)
        if not found :
            print(f"report: no sessions in {args.source}", file=sys.stderr)
            return 2
        used, excluded = sessions.validate(found, allow_unclean=args.allow_unclean)
        draft = any(not session.clean for session in used)
        summaries, replaced = latest_runs([summary for session in used for summary in compute.run_summaries(session)])
    published = BENCHMARKS / "results" / LIBRARY_VERSION
    out = args.out or (BENCHMARKS / "results" / "draft" if draft else published)
    if draft and out.resolve() == published.resolve() :
        print(f"report: a draft (with unclean sessions) is never written to {published}", file=sys.stderr)
        return 2
    built = tables.build(summaries, used, excluded, replaced)
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    out.mkdir(parents=True, exist_ok=True)
    written = []
    if args.format in ("markdown", "both") :
        (out / "performance.md").write_text(render.markdown(built, generated, draft))
        (out / "performance-site.md").write_text(render.markdown(built, generated, draft, render.charts(summaries)))
        written += ["performance.md", "performance-site.md"]
    if args.format in ("html", "both") :
        (out / "performance.html").write_text(render.html_page(built, summaries, generated, draft))
        written.append("performance.html")
    summary = {
        "library_version": LIBRARY_VERSION,
        "generated": generated,
        "draft": draft,
        "sessions": {
            "used": [{"run_id": session.run_id, "source": session.source, "round_trip_ms": session.environment.get("round_trip_ms")} for session in used],
            "excluded": [{"run_id": session.run_id, "source": session.source, "problems": session.problems} for session in excluded],
        },
        "environment": combined_environment(used),
        "runs": summaries,
        "replaced": replaced,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    written.append("summary.json")
    failed = sum(1 for item in summaries if item["status"] == "FAIL")
    print(f"report: {len(summaries)} runs from {len(used)} sessions ({len(excluded)} excluded, {len(replaced)} runs replaced by a later rerun), {failed} with failed checks; wrote {', '.join(written)} to {out}")
    for session in excluded :
        print(f"  excluded {session.run_id}: {'; '.join(session.problems)}")
    return 0


if __name__ == "__main__" :
    sys.exit(main())
