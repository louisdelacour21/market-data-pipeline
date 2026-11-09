"""Static report for GitHub Pages: one HTML file, inline SVG charts. Only series whose licence allows redistribution are drawn."""
import io
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from jinja2 import Template

ROOT = Path(__file__).resolve().parents[2]

PAGE = Template("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Market data quality report</title>
<style>body{font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;color:#1c1c1c}
.s{display:inline-block;padding:.2rem .7rem;border-radius:.3rem;font-weight:600;color:#fff;background:{{color}}}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{border-bottom:1px solid #ddd;padding:.3rem .5rem;text-align:left}
svg{max-width:100%;height:auto}small{color:#555}</style>
<h1>Market data quality report</h1>
<p>Run date {{doc.date}}: <span class="s">{{doc.status}}</span>
&nbsp;{{doc.errors}} errors, {{doc.warnings}} warnings, {{doc.overridden}} reviewed overrides, over {{doc.series}} series (findings of the last {{doc.window_days}} days).</p>
{% if doc.blocking %}<h2>Blocking</h2><table><tr><th>Series<th>Date<th>Check<th>Detail</tr>
{% for b in doc.blocking %}<tr><td>{{b.series}}<td>{{b.date}}<td>{{b.check}}<td>{{b.detail}}</tr>{% endfor %}</table>{% endif %}
{% if doc.reservations %}<h2>Reservations</h2><table><tr><th>Series<th>Date<th>Check<th>Detail</tr>
{% for b in doc.reservations %}<tr><td>{{b.series}}<td>{{b.date}}<td>{{b.check}}<td>{{b.detail}}</tr>{% endfor %}</table>{% endif %}
<h2>Findings over the whole history, by check</h2>
<table><tr><th>Check<th>Errors<th>Warnings</tr>{% for r in by_check %}<tr><td>{{r.check}}<td>{{r.ERROR}}<td>{{r.WARN}}</tr>{% endfor %}</table>
<h2>Published series</h2>{% for title, svg in charts %}<h3>{{title}}</h3>{{svg|safe}}{% endfor %}
<p><small>Sources: ECB (free, cite ECB), U.S. Treasury (public domain). Yahoo Finance series are used for checks only and are not redistributed.
Backfill is as-of the run date, not point-in-time.</small></p></html>""")


def _svg(fig) -> str:
    b = io.StringIO()
    fig.savefig(b, format="svg", bbox_inches="tight")
    plt.close(fig)
    return b.getvalue()[b.getvalue().index("<svg"):]


def curve_chart(wide: pd.DataFrame, cols: list, title: str, days=750) -> str:
    fig, ax = plt.subplots(figsize=(8, 3))
    for c in cols:
        if c in wide:
            ax.plot(wide[c].dropna().tail(days), label=c, lw=1)
    ax.set_title(title, fontsize=10); ax.legend(fontsize=7, ncol=3); ax.grid(alpha=.3)
    return _svg(fig)


def build(doc: dict, findings: pd.DataFrame, wide: pd.DataFrame, series: dict, out=ROOT / "site" / "index.html") -> Path:
    public = [i for i, s in series.items() if s.license.startswith(("free", "public"))]
    charts = [("Euro area spot curve", curve_chart(wide, [c for c in public if c.startswith("ECB_YC_")], "ECB spot rates, % (last 750 days)")),
              ("US Treasury par yields", curve_chart(wide, [c for c in public if c.startswith("UST_")], "Treasury par yields, % (last 750 days)")),
              ("ECB reference rates", curve_chart(wide, [c for c in public if c in ("ECB_EURUSD",)], "EUR/USD ECB reference rate"))]
    t = findings.pivot_table(index="check", columns="severity", values="series", aggfunc="count", fill_value=0).reset_index()
    for c in ("ERROR", "WARN"):
        if c not in t:
            t[c] = 0
    color = {"VALID": "#1a7f37", "WITH RESERVATIONS": "#9a6700", "BLOCKED": "#cf222e"}[doc["status"]]
    out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(PAGE.render(doc=doc, color=color, charts=charts, by_check=t.to_dict("records")), encoding="utf-8")
    return out
