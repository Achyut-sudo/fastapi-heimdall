import html
import statistics

from report.tables import STORAGE_ORDER, Table, failover_key, failover_title, failovers, slice_label, storage

TITLE = "fastapi-heimdall 0.1.0: performance"
LEAD = (
    "Measured on Google Cloud with three separate machines (the app, Redis, the load generator; c3-standard-4, one zone), "
    "the released package from PyPI, and every number checked for correct behaviour before it counts. "
    "Each figure is the median of 3 runs (configuration: 3 runs of 30 s; the rest: 3 runs of 60 s), after a warm-up. "
    "The endpoint itself does nothing, so the figures show the limiter's own cost at its largest share: "
    "in an endpoint with real work, the same added milliseconds are a far smaller share."
)

READING = [
    ("p50, p99", "half of the requests were answered faster than p50, and 99 % faster than p99: p99 is the slowest 1 %."),
    ("with, without", "the same endpoint with the limiter and without it, measured in the same run; Added is with minus without, the limiter's own cost."),
    ("Concurrency", "the requests in flight at once. At 1 nothing waits, so the times are the limiter's cost; at 50 or 200 the app is full and the times include queueing."),
    ("Workers", "the uvicorn worker processes, on the app's machine with 4 CPUs."),
    ("Requests/s", "the requests answered per second at full speed; Change compares it with the endpoint without the limiter."),
    ("Storage", "memory (inside the app's process), Redis VM (Redis on its own machine in the same zone), Memorystore (Google's managed Redis), with or without TLS."),
    ("Checks", "PASS means the limiter behaved correctly in that run (see Behaviour checks); a row marked * had repeats more than 10 % apart."),
]


def _cell_md(text : str) -> str :
    return text.replace("|", "\\|").replace("\n", " ")


def markdown(tables : list[Table], generated : str, draft : bool, drawn : dict[str, list[str]] | None = None) -> str :
    lines = [f"# {TITLE}", ""]
    if draft :
        lines += ["> **Draft:** this report includes sessions that ran uncommitted or local code. It is for checking only, not for publishing.", ""]
    lines += [LEAD, "", f"Generated {generated}. How the benchmark works: `benchmarks/PLAN.md`.", ""]
    lines += ["## How to read this report", ""] + [f"- **{term}:** {meaning}" for term, meaning in READING] + [""]
    for table in tables :
        lines += [f"## {table.title}", "", table.intro, ""]
        for chart in (drawn or {}).get(table.key, []) :
            lines += [f"<div class=\"heimdall-chart\">{chart}</div>", ""]
        if table.rows :
            lines.append("| " + " | ".join(table.headers) + " |")
            lines.append("|" + "|".join(" --- " for _ in table.headers) + "|")
            lines += ["| " + " | ".join(_cell_md(cell) for cell in row) + " |" for row in table.rows]
            lines.append("")
        lines += [f"{note}" for note in table.notes]
        if table.notes :
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


COLOURS = ["var(--c1)", "var(--c2)", "var(--c3)", "var(--c4)", "var(--c5)", "var(--c6)"]


def _nice_max(value : float) -> float :
    if value <= 0 :
        return 1.0
    for power in range(-3, 8) :
        for step in (1, 2, 2.5, 5) :
            candidate = step * 10 ** power
            if candidate >= value :
                return candidate
    return value


def axis_number(value : float) -> str :
    if value >= 100 :
        return f"{value:,.0f}"
    return f"{value:.3g}"


def line_chart(title : str, x_labels : list[str], series : list[dict], y_label : str, x_label : str = "") -> str :
    width, height, left, right, y0, bottom = 720, 340, 64, 160, 48, 52
    plot_w, plot_h = width - left - right, height - y0 - bottom
    values = [value for item in series for value in item["values"] if value is not None]
    if not values :
        return ""
    top = _nice_max(max(values) * 1.08)
    x = lambda index : left + (plot_w * index / max(1, len(x_labels) - 1) if len(x_labels) > 1 else plot_w / 2)
    y = lambda value : y0 + plot_h - plot_h * value / top
    parts = [f"<svg viewBox='0 0 {width} {height}' role='img' aria-label='{html.escape(title)}'>", f"<text x='{left}' y='24' class='title'>{html.escape(title)}</text>"]
    for step in range(5) :
        value = top * step / 4
        parts.append(f"<line x1='{left}' x2='{left + plot_w}' y1='{y(value):.1f}' y2='{y(value):.1f}' class='grid'/>")
        parts.append(f"<text x='{left - 8}' y='{y(value) + 4:.1f}' text-anchor='end' class='tick'>{axis_number(value)}</text>")
    for index, label in enumerate(x_labels) :
        parts.append(f"<text x='{x(index):.1f}' y='{y0 + plot_h + 20}' text-anchor='middle' class='tick'>{html.escape(label)}</text>")
    parts.append(f"<text x='16' y='{y0 + plot_h / 2:.0f}' transform='rotate(-90 16 {y0 + plot_h / 2:.0f})' text-anchor='middle' class='axis'>{html.escape(y_label)}</text>")
    if x_label :
        parts.append(f"<text x='{left + plot_w / 2:.0f}' y='{height - 8}' text-anchor='middle' class='axis'>{html.escape(x_label)}</text>")
    for number, item in enumerate(series) :
        colour = COLOURS[item.get("colour", number) % len(COLOURS)]
        points = [(x(index), y(value)) for index, value in enumerate(item["values"]) if value is not None]
        if not points :
            continue
        dash = " stroke-dasharray='5 4'" if item.get("dashed") else ""
        parts.append(f"<polyline points='{' '.join(f'{px:.1f},{py:.1f}' for px, py in points)}' fill='none' stroke='{colour}' stroke-width='2'{dash}/>")
        parts += [f"<circle cx='{px:.1f}' cy='{py:.1f}' r='3' fill='{colour}'/>" for px, py in points]
        legend_y = y0 + 8 + number * 20
        parts.append(f"<line x1='{left + plot_w + 16}' x2='{left + plot_w + 36}' y1='{legend_y}' y2='{legend_y}' stroke='{colour}' stroke-width='2'{dash}/>")
        parts.append(f"<text x='{left + plot_w + 42}' y='{legend_y + 4}' class='legend'>{html.escape(item['name'])}</text>")
    parts.append("</svg>")
    return "".join(parts)


def hbar_chart(title : str, categories : list[str], series : list[dict], x_label : str) -> str :
    row, left, width, right = 22, 250, 720, 40
    y0 = 64
    height = y0 + row * len(categories) * max(1, len(series)) + 16 * len(categories) + 40
    values = [value for item in series for value in item["values"] if value is not None]
    if not values :
        return ""
    top = _nice_max(max(max(values), 0.001) * 1.1)
    plot_w = width - left - right
    xs = lambda value : left + plot_w * max(0.0, value) / top
    parts = [f"<svg viewBox='0 0 {width} {height}' role='img' aria-label='{html.escape(title)}'>", f"<text x='24' y='24' class='title'>{html.escape(title)}</text>"]
    for number, item in enumerate(series) :
        colour = COLOURS[item.get("colour", number) % len(COLOURS)]
        parts.append(f"<rect x='{24 + number * 170}' y='38' width='12' height='12' fill='{colour}'/><text x='{42 + number * 170}' y='48' class='legend'>{html.escape(item['name'])}</text>")
    for step in range(5) :
        value = top * step / 4
        parts.append(f"<line x1='{xs(value):.1f}' x2='{xs(value):.1f}' y1='{y0}' y2='{height - 36}' class='grid'/><text x='{xs(value):.1f}' y='{height - 20}' text-anchor='middle' class='tick'>{axis_number(value)}</text>")
    cursor = y0
    for index, category in enumerate(categories) :
        parts.append(f"<text x='{left - 8}' y='{cursor + row * len(series) / 2 + 4:.1f}' text-anchor='end' class='tick'>{html.escape(category)}</text>")
        for number, item in enumerate(series) :
            value = item["values"][index]
            if value is not None :
                colour = COLOURS[item.get("colour", number) % len(COLOURS)]
                parts.append(f"<rect x='{left}' y='{cursor + 3}' width='{xs(value) - left:.1f}' height='{row - 6}' fill='{colour}' rx='2'/><text x='{xs(value) + 4:.1f}' y='{cursor + row / 2 + 4}' class='value'>{value:.2f}</text>")
            cursor += row
        cursor += 16
    parts.append(f"<text x='{left + plot_w / 2:.0f}' y='{height - 4}' text-anchor='middle' class='axis'>{html.escape(x_label)}</text></svg>")
    return "".join(parts)


def _by_storage(summaries : list[dict]) -> list[str] :
    return sorted({summary["storage"] for summary in summaries}, key=lambda name : STORAGE_ORDER.get(name, 9))


def charts(summaries : list[dict]) -> dict[str, list[str]] :
    found = {}
    config = [summary for summary in summaries if summary["group"] == "configuration" and summary["kind"] == "steady" and summary["load"] == ["concurrency", 1] and summary.get("difference")]
    if config :
        names = sorted({(summary["name"].split("/", 1)[1], summary["phase"]) for summary in config})
        categories = [name + ("" if phase == "steady" else f" ({phase})") for name, phase in names]
        series = []
        for number, name in enumerate(_by_storage(config)) :
            lookup = {(summary["name"].split("/", 1)[1], summary["phase"]): summary["difference"]["p50"] for summary in config if summary["storage"] == name}
            series.append({"name": storage(name), "values": [lookup.get(key) for key in names], "colour": STORAGE_ORDER.get(name, number)})
        found["configuration"] = [hbar_chart("Added p50 per request, one request at a time", categories, series, "milliseconds added by the limiter (p50, concurrency 1)")]
    levels = [summary for summary in summaries if summary["name"] == "load/concurrency/levels" and summary.get("limited")]
    if levels :
        concurrency = sorted({summary["load"][1] for summary in levels})
        labels = [str(value) for value in concurrency]
        for metric, title, axis in (("rps", "Throughput against concurrency", "requests per second"), ("p99", "p99 latency against concurrency", "p99 (ms)")) :
            for workers in sorted({summary["workers"] for summary in levels}) :
                rows = [summary for summary in levels if summary["workers"] == workers]
                series = []
                for name in _by_storage(rows) :
                    lookup = {summary["load"][1]: summary["limited"][metric] for summary in rows if summary["storage"] == name}
                    series.append({"name": f"{storage(name)}, with", "values": [lookup.get(value) for value in concurrency], "colour": STORAGE_ORDER.get(name, 0)})
                baseline = {value: statistics.median([summary["baseline"][metric] for summary in rows if summary["load"][1] == value]) for value in concurrency if any(summary["load"][1] == value for summary in rows)}
                series.append({"name": "without the limiter", "values": [baseline.get(value) for value in concurrency], "colour": 5, "dashed": True})
                found.setdefault("concurrency", []).append(line_chart(f"{title}, {workers} worker{'s' if workers > 1 else ''}", labels, series, axis))
    rate = [summary for summary in summaries if summary["kind"] == "rate" and summary.get("limited")]
    if rate :
        shares = sorted({summary["load"][1] for summary in rate})
        labels = [f"{value * 100:.0f} %" for value in shares]
        for workers in sorted({summary["workers"] for summary in rate}) :
            rows = [summary for summary in rate if summary["workers"] == workers]
            series = []
            for name in _by_storage(rows) :
                lookup = {summary["load"][1]: summary for summary in rows if summary["storage"] == name}
                series.append({"name": f"{storage(name)}, with", "values": [lookup[value]["limited"]["p99"] if value in lookup else None for value in shares], "colour": STORAGE_ORDER.get(name, 0)})
                series.append({"name": f"{storage(name)}, without", "values": [lookup[value]["baseline"]["p99"] if value in lookup else None for value in shares], "colour": STORAGE_ORDER.get(name, 0), "dashed": True})
            found.setdefault("rate", []).append(line_chart(f"p99 at a fixed rate, {workers} worker{'s' if workers > 1 else ''}", labels, series, "p99 (ms)"))
    soak = [summary for summary in summaries if summary["kind"] == "soak"]
    if soak :
        segments = max(summary["soak"]["segments"] for summary in soak)
        series = [{"name": storage(summary["storage"]), "values": summary["soak"]["p99_by_segment"], "colour": STORAGE_ORDER.get(summary["storage"], 0)} for summary in sorted(soak, key=lambda item : STORAGE_ORDER.get(item["storage"], 9))]
        found["soak"] = [line_chart("p99 over the 45-minute soak, per 5-minute segment", [str((index + 1) * 5) for index in range(segments)], series, "p99 (ms)", "minutes into the soak (end of each segment)")]
    for summary in failovers(summaries) :
        timeline = summary["outage_result"]["failover"]["timeline"]
        labels = [slice_label(entry) for entry in timeline]
        series = [{"name": "answered", "values": [sum(entry["statuses"].values()) for entry in timeline], "colour": 0}]
        if not summary["name"].endswith("fail-open") :
            series.append({"name": "refused (503)", "values": [entry["statuses"].get("503", 0) for entry in timeline], "colour": 3})
        found[failover_key(summary)] = [line_chart(failover_title(summary), labels, series, "requests per 5 s", "seconds into the failover")]
    return found


STYLE = """
:root { --bg: #ffffff; --fg: #1d1d1f; --muted: #5f6368; --rule: #e3e3e3; --grid: #ececec; --head: #f6f6f6;
  --c1: #2f6fd6; --c2: #d9822b; --c3: #2e9b6b; --c4: #b34aa8; --c5: #7a7a7a; --c6: #8a8a8a; }
@media (prefers-color-scheme: dark) { :root { --bg: #161618; --fg: #ececec; --muted: #a0a0a5; --rule: #333336; --grid: #2a2a2d; --head: #1f1f22;
  --c1: #6ea0ff; --c2: #f0a35e; --c3: #5ccf9a; --c4: #d985cf; --c5: #9a9a9a; --c6: #b0b0b0; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--fg); font: 15px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
main { max-width: 1040px; margin: 0 auto; padding: 32px 16px 64px; }
h1 { font-size: 26px; margin: 0 0 12px; } h2 { font-size: 19px; margin: 40px 0 8px; }
p { color: var(--fg); max-width: 760px; } .muted { color: var(--muted); } .draft { border-left: 4px solid var(--c2); padding: 8px 12px; background: var(--head); }
.scroll { overflow-x: auto; } table { border-collapse: collapse; font-size: 13px; margin: 8px 0 4px; }
th, td { border-bottom: 1px solid var(--rule); padding: 6px 10px; text-align: left; vertical-align: top; white-space: nowrap; }
th { background: var(--head); font-weight: 600; } td.wrap { white-space: normal; min-width: 260px; }
.reading { max-width: 760px; padding-left: 20px; } .reading li { margin: 4px 0; }
svg { width: 100%; max-width: 760px; height: auto; display: block; margin: 16px 0; font-family: inherit; }
svg .title { font-size: 15px; font-weight: 600; fill: var(--fg); } svg .tick, svg .legend, svg .value { font-size: 12px; fill: var(--muted); }
svg .axis { font-size: 12px; fill: var(--muted); } svg .grid { stroke: var(--grid); }
"""


def html_page(tables : list[Table], summaries : list[dict], generated : str, draft : bool) -> str :
    drawn = charts(summaries)
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>heimdall performance</title><style>{STYLE}</style></head><body><main>",
        f"<h1>{html.escape(TITLE)}</h1>",
    ]
    if draft :
        parts.append("<p class='draft'><strong>Draft:</strong> this report includes sessions that ran uncommitted or local code. It is for checking only, not for publishing.</p>")
    parts += [f"<p>{html.escape(LEAD)}</p>", f"<p class='muted'>Generated {html.escape(generated)}. How the benchmark works: <code>benchmarks/PLAN.md</code>.</p>"]
    parts += ["<h2>How to read this report</h2><ul class='reading'>"] + [f"<li><strong>{html.escape(term)}:</strong> {html.escape(meaning)}</li>" for term, meaning in READING] + ["</ul>"]
    for table in tables :
        parts += [f"<h2>{html.escape(table.title)}</h2>", f"<p>{html.escape(table.intro)}</p>"]
        parts += drawn.get(table.key, [])
        if table.rows :
            wide = {index for index, header in enumerate(table.headers) if header in ("Expected", "Seen", "Reason", "During")}
            parts.append("<div class='scroll'><table><thead><tr>" + "".join(f"<th>{html.escape(header)}</th>" for header in table.headers) + "</tr></thead><tbody>")
            for row in table.rows :
                parts.append("<tr>" + "".join(f"<td{' class=wrap' if index in wide else ''}>{html.escape(cell)}</td>" for index, cell in enumerate(row)) + "</tr>")
            parts.append("</tbody></table></div>")
        parts += [f"<p class='muted'>{html.escape(note)}</p>" for note in table.notes]
    parts.append("</main></body></html>")
    return "".join(parts)
