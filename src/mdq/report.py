"""Static report for GitHub Pages: one HTML file, inline SVG. Only series whose licence allows redistribution are charted; the quality strip
shows statuses only (no values), so it covers every series."""
import io
import json
from html import escape
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from jinja2 import Template

from . import calendars

ROOT = Path(__file__).resolve().parents[2]
COLORS = {"OK": "#2da44e", "FILLED": "#54aeff", "WARN": "#d4a72c", "ERROR": "#cf222e", "OVERRIDDEN": "#8c959f"}

PAGE = Template("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Market data quality report</title>
<style>body{font:16px/1.5 system-ui,sans-serif;max-width:64rem;margin:2rem auto;padding:0 1rem;color:#1c1c1c}
.s{display:inline-block;padding:.2rem .7rem;border-radius:.3rem;font-weight:600;color:#fff;background:{{color}}}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{border-bottom:1px solid #ddd;padding:.3rem .5rem;text-align:left}
svg{max-width:100%;height:auto}small{color:#555}.late{color:#cf222e;font-weight:600}.k i{display:inline-block;width:.8rem;height:.8rem;margin:0 .2rem 0 .8rem;vertical-align:-1px}</style>
<h1>Market data quality report</h1>
<p>Run date {{doc.date}}: <span class="s">{{doc.status}}</span>
&nbsp;{{doc.errors}} errors, {{doc.warnings}} warnings, {{doc.overridden}} reviewed overrides, {{doc.info}} confirmed market moves,
over {{doc.series}} series (findings of the last {{doc.window_days}} days).</p>
{% if doc.blocking %}<h2>Blocking</h2><table><tr><th>Series<th>Date<th>Check<th>Detail</tr>
{% for b in doc.blocking %}<tr><td>{{b.series}}<td>{{b.date}}<td>{{b.check}}<td>{{b.detail}}</tr>{% endfor %}</table>{% endif %}
{% if doc.reservations %}<h2>Reservations</h2><table><tr><th>Series<th>Date<th>Check<th>Detail</tr>
{% for b in doc.reservations %}<tr><td>{{b.series}}<td>{{b.date}}<td>{{b.check}}<td>{{b.detail}}</tr>{% endfor %}</table>{% endif %}
{% if infos %}<h2>Confirmed market moves (last 30 days)</h2><p><small>Large moves that an independent neighbouring series shows the same day. Reported, never blocking.</small></p>
<table><tr><th>Series<th>Date<th>Detail</tr>{% for b in infos %}<tr><td>{{b.series}}<td>{{b.date}}<td>{{b.detail}}</tr>{% endfor %}</table>{% endif %}
<h2>Quality strip, last {{days}} days</h2>
<p class="k"><small>One row per series, one column per day.{% for k, c in colors %}<i style="background:{{c}}"></i>{{k}}{% endfor %}<i style="background:#eaeef2"></i>closed</small></p>
{{strip|safe}}
<h2>Sign-off history</h2><p>{{history|safe}}</p>
<h2>Freshness</h2>
<table><tr><th>Series<th>Last value<th>Due<th>Source</tr>{% for r in fresh %}<tr><td>{{r.id}}<td>{{r.last}}<td{% if r.late %} class="late"{% endif %}>{{r.due}}<td>{{r.source}}</tr>{% endfor %}</table>
<h2>Source incidents (latest {{incidents|length}})</h2>
{% if incidents %}<table><tr><th>When (UTC)<th>Series<th>Message</tr>{% for i in incidents %}<tr><td>{{i.logged_at}}<td>{{i.series}}<td>{{i.message}}</tr>{% endfor %}</table>
{% else %}<p>None recorded.</p>{% endif %}
<h2>Findings over the whole history, by check</h2>
<table><tr><th>Check<th>Errors<th>Warnings<th>Confirmed market moves</tr>{% for r in by_check %}<tr><td>{{r.check}}<td>{{r.ERROR}}<td>{{r.WARN}}<td>{{r.INFO}}</tr>{% endfor %}</table>
<h2>Published series</h2>{% for title, svg in charts %}<h3>{{title}}</h3>{{svg|safe}}{% endfor %}
<p><small>Sources: ECB (free, cite ECB), U.S. Treasury and Federal Reserve H.15 (public domain). Yahoo Finance series are used for checks only and are not redistributed.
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


def strip(g: pd.DataFrame, asof, days=120, cell=7, label=110) -> str:
    """Gold qc_status of every series on every day of the window; days a calendar is closed stay grey."""
    cal = pd.date_range(pd.Timestamp(asof) - pd.Timedelta(days=days - 1), pd.Timestamp(asof))
    g = g[pd.to_datetime(g.date) >= cal[0]]
    rects = []
    for r, sid in enumerate(sorted(g.series.unique())):
        sub = g[g.series == sid]
        st = dict(zip(pd.to_datetime(sub.date), sub.qc_status))
        rects.append(f'<text x="0" y="{r * (cell + 1) + cell - 1}" font-size="7" fill="#555">{escape(sid)}</text>')
        for c, d in enumerate(cal):
            rects.append(f'<rect x="{label + c * (cell + 1)}" y="{r * (cell + 1)}" width="{cell}" height="{cell}" fill="{COLORS.get(st.get(d), "#eaeef2")}">'
                         f'<title>{escape(sid)} {d.date()} {st.get(d, "closed")}</title></rect>')
    h = (len(g.series.unique())) * (cell + 1)
    return f'<svg viewBox="0 0 {label + days * (cell + 1)} {h}" role="img" aria-label="Quality status per series and day">{"".join(rects)}</svg>'


def history(root=ROOT / "signoff", n=60) -> str:
    docs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(root).glob("*.json"))[-n:]]
    if not docs:
        return "No sign-off recorded yet."
    c = {"VALID": "#2da44e", "WITH RESERVATIONS": "#d4a72c", "BLOCKED": "#cf222e"}
    return "".join(f'<span title="{d["date"]}: {d["status"]}" style="display:inline-block;width:10px;height:10px;margin:1px;background:{c[d["status"]]}"></span>' for d in docs)


def freshness(wide: pd.DataFrame, series: dict, asof) -> list:
    rows = []
    for sid, s in series.items():
        if sid not in wide or wide[sid].dropna().empty:
            continue
        last, due = wide[sid].dropna().index.max(), calendars.last_expected(s.calendar, asof, s.lag)
        rows.append({"id": sid, "last": str(last.date()), "due": str(due.date()), "late": last < due, "source": s.source})
    return rows


def build(doc: dict, findings: pd.DataFrame, wide: pd.DataFrame, series: dict, g: pd.DataFrame | None = None, con=None,
          out=ROOT / "site" / "index.html") -> Path:
    public = [i for i, s in series.items() if s.license.startswith(("free", "public"))]
    charts = [("Euro area spot curve", curve_chart(wide, [c for c in public if c.startswith("ECB_YC_")], "ECB spot rates, % (last 750 days)")),
              ("US Treasury par yields", curve_chart(wide, [c for c in public if c.startswith("UST_")], "Treasury par yields, % (last 750 days)")),
              ("ECB reference rates", curve_chart(wide, [c for c in public if c in ("ECB_EURUSD",)], "EUR/USD ECB reference rate"))]
    t = findings.pivot_table(index="check", columns="severity", values="series", aggfunc="count", fill_value=0).reset_index()
    for c in ("ERROR", "WARN", "INFO"):
        if c not in t:
            t[c] = 0
    color = {"VALID": "#1a7f37", "WITH RESERVATIONS": "#9a6700", "BLOCKED": "#cf222e"}[doc["status"]]
    asof, days = pd.Timestamp(doc["date"]), 120
    recent = findings[(findings.severity == "INFO") & (pd.to_datetime(findings.date) >= asof - pd.Timedelta(days=30))].sort_values("date", ascending=False)
    incidents = (con.execute("SELECT strftime(logged_at, '%Y-%m-%d %H:%M') AS logged_at, series, message FROM incidents ORDER BY logged_at DESC LIMIT 10")
                 .df().to_dict("records") if con is not None else [])
    out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(PAGE.render(doc=doc, color=color, charts=charts, by_check=t.to_dict("records"), infos=recent.head(30).astype(str).to_dict("records"),
                               strip=strip(g, asof, days) if g is not None else "", days=days, colors=list(COLORS.items()), history=history(),
                               fresh=freshness(wide, series, asof), incidents=incidents), encoding="utf-8")
    return out
