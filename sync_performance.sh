#!/usr/bin/env bash
set -euo pipefail

BENCH="${1:-bench/v0.1.0}"
VERSION="${2:-0.1.0}"
SOURCE="benchmarks/results/$VERSION"
OUT="docs/performance"
SUMMARY_URL="https://github.com/Achyut-sudo/fastapi-heimdall/blob/$BENCH/$SOURCE/summary.json"

cd "$(git rev-parse --show-toplevel)"

if [ "$(git branch --show-current)" = "$BENCH" ]; then
    echo "sync_performance.sh: run this on the docs branch, not on $BENCH" >&2
    exit 2
fi
for file in analysis.md performance-site.md; do
    if ! git cat-file -e "$BENCH:$SOURCE/$file" 2>/dev/null; then
        echo "sync_performance.sh: $BENCH has no $SOURCE/$file" >&2
        exit 2
    fi
done

mkdir -p "$OUT"

git show "$BENCH:$SOURCE/analysis.md" > "$OUT/index.md"
python3 - "$OUT/index.md" "$SUMMARY_URL" <<'PYTHON'
import sys
from pathlib import Path

path, summary_url = Path(sys.argv[1]), sys.argv[2]
lines = path.read_text().split("\n")
found = [index for index, line in enumerate(lines) if line.startswith("The full tables and charts are in `")]
if len(found) != 1:
    sys.exit("sync_performance.sh: the last line of analysis.md has changed; update this script")
lines[found[0]] = f"The full tables and charts are in the [full report](report.md), and every figure is in [summary.json]({summary_url})."
path.write_text("\n".join(lines))
PYTHON

site="$(mktemp)"
trap 'rm -f "$site"' EXIT
git show "$BENCH:$SOURCE/performance-site.md" > "$site"
{
    head -n 1 "$site"
    echo
    echo "The short version: [the performance analysis](index.md)."
    tail -n +2 "$site"
} > "$OUT/report.md"

rm -f "$OUT/report.html"

echo "sync_performance.sh: $OUT/index.md and $OUT/report.md now match $BENCH ($VERSION)"
