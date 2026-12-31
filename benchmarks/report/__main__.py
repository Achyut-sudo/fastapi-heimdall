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


def build_parser() -> argparse.ArgumentParser :
    parser = argparse.ArgumentParser(prog="report", description="Build the performance report from the fetched benchmark sessions.")
    parser.add_argument("run_ids", nargs="*", help="the sessions to use, by run id (default: every session in the --from folder)")
    parser.add_argument("--from", dest="source", type=Path, default=BENCHMARKS / "results" / "cloud", help="the folder holding one folder per session (default: results/cloud)")
    parser.add_argument("--out", type=Path, default=None, help=f"where to write the report (default: results/{LIBRARY_VERSION}, or results/draft with --allow-unclean)")
    parser.add_argument("--format", choices=("markdown", "html", "both"), default="both", help="the pages to write (default: both)")
    parser.add_argument("--allow-unclean", action="store_true", help="also use sessions that ran local or uncommitted code: a draft, never written to the published folder")
    return parser


def main(argv : list[str] | None = None) -> int :
    args = build_parser().parse_args(argv)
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
    published = BENCHMARKS / "results" / LIBRARY_VERSION
    out = args.out or (BENCHMARKS / "results" / "draft" if draft else published)
    if draft and out.resolve() == published.resolve() :
        print(f"report: a draft (with unclean sessions) is never written to {published}", file=sys.stderr)
        return 2
    summaries, replaced = latest_runs([summary for session in used for summary in compute.run_summaries(session)])
    built = tables.build(summaries, used, excluded, replaced)
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    out.mkdir(parents=True, exist_ok=True)
    written = []
    if args.format in ("markdown", "both") :
        (out / "performance.md").write_text(render.markdown(built, generated, draft))
        written.append("performance.md")
    if args.format in ("html", "both") :
        (out / "performance.html").write_text(render.html_page(built, summaries, generated, draft))
        written.append("performance.html")
    summary = {
        "library_version": LIBRARY_VERSION,
        "generated": generated,
        "draft": draft,
        "sessions": {
            "used": [{"run_id": session.run_id, "source": session.source} for session in used],
            "excluded": [{"run_id": session.run_id, "problems": session.problems} for session in excluded],
        },
        "environment": sessions.fingerprint(used[0].environment) if used else None,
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
