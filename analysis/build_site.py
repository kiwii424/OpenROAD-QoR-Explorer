"""Build the static report page: docs/index.html.

Single source of truth: docs/FINDINGS.md (converted to html), analysis/summary.json
(headline stats), data/runs.csv (full table). Stdlib only.
"""

import csv
import html
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DOCS = REPO / "docs"

sys.path.insert(0, str(REPO / "sweep"))
from orfs_docker import orfs_image  # noqa: E402 - path setup must come first

CSS = """
:root { color-scheme: light dark;
  --bg: #f9f9f7; --card: #fcfcfb; --ink: #0b0b0b; --ink2: #52514e;
  --muted: #898781; --line: #e1e0d9; --accent: #2a78d6; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #0d0d0d; --card: #1a1a19; --ink: #ffffff; --ink2: #c3c2b7;
    --line: #2c2c2a; }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink);
  font: 15px/1.6 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 880px; margin: 0 auto; padding: 2.5rem 1.25rem 4rem; }
h1 { font-size: 1.6rem; margin: 0 0 .25rem; }
h2 { font-size: 1.15rem; margin: 2.2rem 0 .6rem; }
p { margin: .6rem 0; color: var(--ink2); }
h1 + p { font-size: 1rem; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
code { background: color-mix(in srgb, var(--line) 55%, transparent);
  padding: .1em .35em; border-radius: 4px; font-size: .9em; }
.stats { display: flex; flex-wrap: wrap; gap: .75rem; margin: 1.4rem 0; }
.stat { background: var(--card); border: 1px solid var(--line); border-radius: 8px;
  padding: .7rem 1.1rem; min-width: 128px; }
.stat b { display: block; font-size: 1.45rem; font-weight: 600; }
.stat span { color: var(--muted); font-size: .8rem; }
figure { margin: 1.2rem 0; background: #fcfcfb; border: 1px solid var(--line);
  border-radius: 8px; padding: .6rem; overflow-x: auto; }
figure img { max-width: 100%; height: auto; display: block; }
.tablewrap { overflow-x: auto; border: 1px solid var(--line); border-radius: 8px; }
table { border-collapse: collapse; width: 100%; font-size: .82rem; }
th, td { padding: .3rem .55rem; text-align: right;
  font-variant-numeric: tabular-nums; white-space: nowrap; }
th { color: var(--muted); font-weight: 500; border-bottom: 1px solid var(--line);
  position: sticky; top: 0; background: var(--bg); }
td:first-child, th:first-child { text-align: left; }
tr:nth-child(even) td { background: color-mix(in srgb, var(--line) 22%, transparent); }
.md table { width: auto; }
.md .tablewrap { margin: .8rem 0; }
footer { margin-top: 3rem; color: var(--muted); font-size: .8rem; }
"""


def md_to_html(md: str) -> str:
    """Small converter for the subset of markdown FINDINGS.md uses:
    #/## headings, pipe tables, inline code, paragraphs."""
    def inline(s: str) -> str:
        s = html.escape(s, quote=False)
        return re.sub(r"`([^`]+)`", r"<code>\1</code>", s)

    out, table, para = [], [], []

    def flush_para():
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()

    def flush_table():
        if table:
            # a real table needs a header and a |---| separator row
            if len(table) < 2 or not re.match(r"^\|[\s:|-]+\|$", table[1].strip()):
                para.extend(t.strip() for t in table)
                table.clear()
                flush_para()
                return
            head, _, *body = table
            def cells(row):
                return [c.strip() for c in row.strip("|").split("|")]
            out.append('<div class="tablewrap"><table>')
            out.append("<tr>" + "".join(f"<th>{inline(c)}</th>" for c in cells(head)) + "</tr>")
            for row in body:
                out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in cells(row)) + "</tr>")
            out.append("</table></div>")
            table.clear()

    for line in md.splitlines():
        if line.startswith("|"):
            flush_para()
            table.append(line)
        elif line.startswith("## "):
            flush_para()
            flush_table()
            out.append(f"<h2>{inline(line[3:])}</h2>")
        elif line.startswith("# ") or line.strip() == "":
            flush_para()
            flush_table()
        else:
            para.append(line.strip())
    flush_para()
    flush_table()
    return "\n".join(out)


def runs_table() -> str:
    with open(REPO / "data" / "runs.csv") as f:
        rows = list(csv.DictReader(f))
    cols = [("run_id", "run"), ("kind", "kind"), ("period_ps", "period ps"),
            ("util", "util"), ("density", "density"), ("aspect", "aspect"),
            ("ws_ps", "WNS ps"), ("tns_ps", "TNS ps"), ("power_total_w", "power W"),
            ("area_um2", "area um2"), ("instances", "cells"),
            ("wirelength_um", "wire um"), ("drc_errors", "DRC")]
    parts = ['<div class="tablewrap"><table>']
    parts.append("<tr>" + "".join(f"<th>{h}</th>" for _, h in cols) + "</tr>")
    for r in rows:
        parts.append("<tr>" + "".join(f"<td>{html.escape(r[c])}</td>" for c, _ in cols) + "</tr>")
    parts.append("</table></div>")
    return "\n".join(parts)


def main():
    with open(REPO / "analysis" / "summary.json") as f:
        summary = json.load(f)
    findings = md_to_html((DOCS / "FINDINGS.md").read_text())
    image = orfs_image()

    stats = [
        (summary["n_runs"], "flow runs"),
        (summary["n_timing_met"], "meet timing"),
        (summary["n_drc_clean"], "DRC clean"),
        (len(summary["pareto_run_ids"]), "Pareto points"),
        (f"{summary['power_mw_max'] / summary['power_mw_min']:.2f}x", "power range"),
    ]
    stat_html = "\n".join(
        f'<div class="stat"><b>{v}</b><span>{label}</span></div>' for v, label in stats)

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OpenROAD QoR Explorer</title>
<style>{CSS}</style>
</head>
<body>
<main>
<h1>OpenROAD QoR Explorer</h1>
<p>A 34-run parameter sweep of the full RTL-to-GDS flow for <code>aes</code> on ASAP7,
driven by Tcl + Python over <a href="https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts">OpenROAD-flow-scripts</a>.
Source, dataset and methodology: <a href="https://github.com/kiwii424/OpenROAD-QoR-Explorer">github.com/kiwii424/OpenROAD-QoR-Explorer</a>.</p>

<div class="stats">
{stat_html}
</div>

<figure><img src="img/pareto.svg" alt="Power versus effective clock period for all 34 runs, with the 13-point Pareto front and the ORFS default marked"></figure>
<figure><img src="img/sensitivity.svg" alt="Spearman correlation magnitude of each knob against WNS, power, area and wirelength; clock period dominates every metric"></figure>
<figure><img src="img/oat_trends.svg" alt="One-at-a-time sweeps of each knob around the ORFS default, showing WNS and power trends"></figure>

{findings}

<h2>All Runs</h2>
{runs_table()}

<footer>
<p>Flow: {html.escape(image)} (pinned). Host: Apple M3 under Rosetta 2 emulation.
Every number on this page is reproducible from <code>data/runs.csv</code> in the repo.
Parts of this project were built with help from an AI coding agent (Claude Code).</p>
</footer>
</main>
</body>
</html>
"""
    out = DOCS / "index.html"
    out.write_text(page)
    print(f"wrote {out} ({len(page)} bytes)")


if __name__ == "__main__":
    main()
