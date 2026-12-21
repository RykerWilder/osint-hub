"""Exports of an analysis, in several formats.

Reports to read, share or print: **PDF**, **HTML** (self-contained, prints well) and **Markdown**
(the plain-text .txt stays in ``analyses.render_text``). Data for other tools: **Excel** (.xlsx, one
sheet per table), **CSV** (a .zip with one file per table, nodes and edges ready for Gephi),
**JSON** (everything, including the copies of the results), **GraphML** (the entity graph for
Gephi, yEd, Cytoscape, Maltego) and **STIX 2.1** (observables and relationships for threat
intelligence platforms such as OpenCTI or MISP).

Every format is built from the same data (the correlation and its graph), with no network access.
"""
from __future__ import annotations

import csv
import html
import io
import json
import re
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from xml.sax.saxutils import escape as xml_escape

from . import graph as graph_mod

TYPE_LABEL = {"email": "Email", "phone": "Phone", "username": "Username", "name": "Name", "domain": "Domain", "ip": "IP", "platform": "Account", "file": "File", "repo": "Repository"}
STRENGTH_LABEL = {"strong": "Strong", "medium": "Likely", "weak": "Possible", "ref": "Source"}
CONF_LABEL = {"high": "High", "medium": "Medium", "low": "Low"}
RELATION_LABEL = {"account": "Account on", "found_in": "Found in", "email_domain": "Email of domain", "email_username": "Same name as", "shared": "Shared"}
# Print colours (light background): the same hues as the page, stepped for paper
PRINT_COLOR = {"email": "#257de0", "phone": "#f47230", "username": "#00a383", "name": "#d9558c", "domain": "#6a4ce2", "ip": "#c98a00", "platform": "#7d8f92"}
SEARCHED_RING = "#0b8a55"

DISCLAIMER = (
    "Data collected from public sources by automated tools and correlated automatically. Links are "
    "hypotheses to verify, not proof of identity. Use this report only for lawful and proportionate "
    "purposes, respecting other people's privacy."
)
METHOD = [
    "Entities (emails, phone numbers, usernames, names, domains, IPs) are recognised in every result kept in the analysis; values are normalised before being compared (lower case, phone numbers in international format, www. removed).",
    "Strong link: a value searched directly also appears in the results of another search, or an email belongs to a searched domain.",
    "Likely link: the same value appears in the results of two or more searches, or an account on the same platform was found from different data.",
    "Possible link: the part before the @ of an email equals a username.",
    "Score (0-100): how much an entity ties the searches together. It grows with the number of searches it appears in, with being a searched value found elsewhere, with the links that involve it and with the number of results that mention it. Confidence: high from 70, medium from 40, low below.",
]

FORMATS: dict[str, dict[str, str]] = {
    "pdf": {"media": "application/pdf", "ext": "pdf", "label": "PDF report"},
    "html": {"media": "text/html; charset=utf-8", "ext": "html", "label": "HTML report"},
    "md": {"media": "text/markdown; charset=utf-8", "ext": "md", "label": "Markdown report"},
    "txt": {"media": "text/plain; charset=utf-8", "ext": "txt", "label": "Text report"},
    "xlsx": {"media": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "ext": "xlsx", "label": "Excel workbook"},
    "csv": {"media": "application/zip", "ext": "csv.zip", "label": "CSV tables"},
    "json": {"media": "application/json", "ext": "json", "label": "JSON data"},
    "graphml": {"media": "application/graphml+xml", "ext": "graphml", "label": "GraphML graph"},
    "stix": {"media": "application/stix+json;version=2.1", "ext": "stix.json", "label": "STIX 2.1 bundle"},
}


# ---------------------------------------------------------------- shared helpers
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _fmt(iso: str | None) -> str:
    if not iso:
        return "-"
    try:
        return datetime.fromisoformat(iso).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return iso


def filename(app_name: str, a: dict[str, Any], fmt: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", a["name"]).strip("-").lower()[:40] or "analysis"
    app = re.sub(r"[^A-Za-z0-9_-]+", "-", app_name).strip("-").lower() or "osint-hub"
    return f"{app}-analysis-{slug}.{FORMATS[fmt]['ext']}"


def narrative(corr: dict[str, Any]) -> str:
    """A few sentences that sum up the analysis (shown on the page and at the top of every report)."""
    st = corr["stats"]
    n = st["sources"]
    bs = st["by_strength"]
    if n == 0:
        return "The analysis holds no searches yet."
    parts = [f"The analysis groups {n} {'search' if n == 1 else 'searches'} with {st.get('findings', 0)} results in total."]
    parts.append(f"{st['entities']} distinct entities and {len(corr['platforms'])} accounts were recognised.")
    if st["links"]:
        parts.append(
            f"The correlation found {st['links']} {'link' if st['links'] == 1 else 'links'} between the searches: "
            f"{bs['strong']} strong, {bs['medium']} likely and {bs['weak']} possible."
        )
    elif n > 1:
        parts.append("No link between the searches was found: they may concern different people or need more data.")
    g = corr["graph"]["stats"]
    if n > 1 and g["components"] > 1:
        parts.append(f"The graph has {g['components']} separate groups, so not everything is connected.")
    top = corr["pivots"][:3]
    if top:
        parts.append("The leads most worth a new search are " + ", ".join(p["display"] for p in top) + ".")
    return " ".join(parts)


class Report:
    """Everything a report shows, computed once and shared by the formats."""

    def __init__(self, a: dict[str, Any], corr: dict[str, Any], app_name: str):
        self.a = a
        self.corr = corr
        self.app = app_name
        self.generated = _now()
        self.sources = a["sources"]
        self.src_name = {s["id"]: s["target"] for s in self.sources}
        st = corr["stats"]
        self.kpis = [
            ("Searches", len(self.sources)),
            ("Results", st.get("findings", 0)),
            ("Accounts", len(corr["platforms"])),
            ("Entities", st["entities"]),
            ("Strong links", st["by_strength"]["strong"]),
            ("Likely links", st["by_strength"]["medium"]),
            ("Possible links", st["by_strength"]["weak"]),
            ("In common", st.get("shared_entities", 0) + st["shared_platforms"]),
        ]
        self.key_findings = [l for l in corr["links"] if l["strength"] in ("strong", "medium")][:10]
        self.selection = graph_mod.select(corr["graph"])

    def between(self, ids: list[str]) -> str:
        return ", ".join(self.src_name.get(i, i) for i in ids)

    def narrative(self) -> str:
        return narrative(self.corr)

    def scope_rows(self) -> list[list[str]]:
        return [
            [TYPE_LABEL.get(s["type"], s["type"]), s["target"], _fmt(s.get("scan_created_at")), ", ".join(j["tool_name"] for j in s["jobs"]), str(sum(len(j["findings"]) for j in s["jobs"]))]
            for s in self.sources
        ]

    def link_rows(self) -> list[list[str]]:
        return [[STRENGTH_LABEL[l["strength"]], l["reason"], self.between(l["sources"])] for l in self.corr["links"]]

    def pivot_rows(self) -> list[list[str]]:
        return [[TYPE_LABEL[p["type"]], p["display"], str(p["score"]), CONF_LABEL[p["confidence"]], str(p["sources"])] for p in self.corr["pivots"]]

    def entity_rows(self) -> list[list[str]]:
        rows = []
        for e in sorted(self.corr["entities"], key=lambda e: (-e["score"], e["type"], e["value"])):
            tools = ", ".join(dict.fromkeys(h["tool_name"] for h in e["seen"] if h.get("tool_name")))
            rows.append([TYPE_LABEL[e["type"]], e["display"], str(e["score"]), CONF_LABEL[e["confidence"]], "yes" if e["targets"] else "", self.between(e["sources"]), tools])
        return rows

    def account_matrix(self) -> tuple[list[str], list[list[str]]]:
        head = ["Platform"] + [s["target"] for s in self.sources] + ["Searches"]
        rows = []
        for p in self.corr["platforms"]:
            found = {h["source"] for h in p["hits"]}
            rows.append([p["label"]] + ["x" if s["id"] in found else "" for s in self.sources] + [str(len(found))])
        return head, rows


# ---------------------------------------------------------------- graph picture (SVG, for HTML)
def graph_svg(rep: Report, width: int = 1000, height: int = 620) -> str:
    sel = rep.selection
    if len(sel["nodes"]) < 2:
        return ""
    pos = graph_mod.layout(sel["nodes"], sel["edges"], width, height)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-label="Entity graph" font-family="IBM Plex Sans, Helvetica, Arial, sans-serif">',
           f'<rect width="{width}" height="{height}" fill="#fbfcfc"/>']
    for e in sorted(sel["edges"], key=lambda e: -graph_mod.RANK[e["strength"]]):
        (x1, y1), (x2, y2) = pos[e["source"]], pos[e["target"]]
        stroke, w, dash = {"strong": ("#0b8a55", 2.2, ""), "medium": ("#55666a", 1.5, ""), "weak": ("#8a9a9d", 1.2, ' stroke-dasharray="5 4"'), "ref": ("#aab6b8", 1, "")}[e["strength"]]
        if e["relation"] in ("email_domain", "email_username"):
            dash = ' stroke-dasharray="5 4"'
        out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{w}"{dash}><title>{html.escape(e["label"])}</title></line>')
    for n in sel["nodes"]:
        x, y = pos[n["id"]]
        r = _radius(n)
        color = PRINT_COLOR.get(n["type"], "#7d8f92")
        out.append("<g>")
        if n["searched"]:
            out.append(f'<circle cx="{x}" cy="{y}" r="{r + 5}" fill="none" stroke="{SEARCHED_RING}" stroke-width="2.2"/>')
        if n["kind"] == "platform":
            out.append(f'<rect x="{x - r}" y="{y - r}" width="{2 * r}" height="{2 * r}" rx="3" fill="{color}" stroke="#fff" stroke-width="1.5"/>')
        else:
            out.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}" stroke="#fff" stroke-width="1.5"/>')
        if n["shared"] and not n["searched"]:
            out.append(f'<circle cx="{x}" cy="{y}" r="{r + 4}" fill="none" stroke="#1d2a2e" stroke-width="1" stroke-dasharray="2 2"/>')
        label = html.escape(_short(n["label"], 30 if n["searched"] else 24))
        weight = ' font-weight="600"' if n["searched"] else ""
        size = 12.5 if n["searched"] else 10.5
        out.append(f'<text x="{x}" y="{y + r + 13}" text-anchor="middle" font-size="{size}"{weight} fill="#1d2a2e" stroke="#fbfcfc" stroke-width="3" paint-order="stroke">{label}</text>')
        out.append(f'<title>{html.escape(TYPE_LABEL.get(n["type"], n["type"]))}: {html.escape(n["label"])} (score {n["score"]})</title></g>')
    out.append("</svg>")
    return "".join(out)


def _radius(n: dict[str, Any]) -> float:
    base = 11 if n["searched"] else 6.5 if n["kind"] == "platform" else 5
    return round(base + n["score"] / 100 * 6, 1)


def _short(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def _legend_items() -> list[tuple[str, str, str]]:
    return [(TYPE_LABEL[t], PRINT_COLOR[t], "square" if t == "platform" else "circle") for t in ("email", "phone", "username", "name", "domain", "ip", "platform")]


# ---------------------------------------------------------------- HTML
_CSS = """
:root{--ink:#14201f;--ink2:#4b5d5f;--ink3:#77898b;--line:#dfe6e7;--bg:#fff;--soft:#f4f7f7;--accent:#0b8a55}
*{box-sizing:border-box}body{margin:0;background:#eef2f2;color:var(--ink);font:14px/1.5 "IBM Plex Sans",-apple-system,"Segoe UI",Helvetica,Arial,sans-serif}
.page{max-width:1040px;margin:24px auto;background:var(--bg);padding:48px 56px;box-shadow:0 1px 3px rgba(0,0,0,.08)}
header{border-bottom:3px solid var(--ink);padding-bottom:18px;margin-bottom:8px}
.eyebrow{font:600 11px/1 "IBM Plex Mono",monospace;letter-spacing:.12em;text-transform:uppercase;color:var(--ink3)}
h1{font-size:30px;line-height:1.15;margin:10px 0 6px;letter-spacing:-.01em}h2{font-size:18px;margin:34px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line)}
h2 .n{font:500 12px "IBM Plex Mono",monospace;color:var(--ink3);margin-left:6px}
.meta{color:var(--ink2);font-size:12.5px}.meta b{color:var(--ink);font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:var(--line);border:1px solid var(--line);margin:18px 0}
.kpi{background:var(--bg);padding:12px 14px}.kpi .v{font:600 24px/1.1 "IBM Plex Mono",monospace}.kpi .l{color:var(--ink2);font-size:12px;margin-top:4px}
.lead{font-size:15px;color:var(--ink)}
ul.findings{padding:0;list-style:none;margin:8px 0}ul.findings li{display:flex;gap:10px;align-items:baseline;padding:6px 0;border-bottom:1px solid var(--line)}
.tag{display:inline-block;min-width:66px;text-align:center;font:600 10.5px/18px "IBM Plex Mono",monospace;text-transform:uppercase;letter-spacing:.05em;border:1px solid;border-radius:2px;padding:0 5px}
.tag.strong{color:#0b6b43;border-color:#0b8a55;background:#e9f7f0}.tag.medium{color:#7a5200;border-color:#d59b1a;background:#fdf5e3}.tag.weak{color:var(--ink2);border-color:#b7c3c5}
.tag.high{color:#0b6b43;border-color:#0b8a55}.tag.low{color:var(--ink3);border-color:#ccd5d6}
table{width:100%;border-collapse:collapse;font-size:12.5px;margin:8px 0}th{text-align:left;font-weight:600;color:var(--ink2);background:var(--soft);border-bottom:1px solid var(--line);padding:6px 8px;white-space:nowrap}
td{border-bottom:1px solid var(--line);padding:6px 8px;vertical-align:top}td.mono,.mono{font-family:"IBM Plex Mono",ui-monospace,monospace;word-break:break-all}td.num{text-align:right;font-variant-numeric:tabular-nums}td.c{text-align:center;color:var(--accent);font-weight:700}
.bar{display:inline-block;height:6px;background:#dfe6e7;width:60px;vertical-align:middle;margin-right:6px;border-radius:3px;overflow:hidden}.bar i{display:block;height:100%;background:var(--ink2)}
figure{margin:10px 0;border:1px solid var(--line)}figure svg{display:block;width:100%;height:auto}figcaption{font-size:12px;color:var(--ink2);padding:8px 10px;border-top:1px solid var(--line);display:flex;flex-wrap:wrap;gap:6px 16px}
.sw{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px;vertical-align:-1px}.sw.sq{border-radius:2px}.sw.ring{background:none;border:2px solid #0b8a55}
.notes{white-space:pre-wrap;background:var(--soft);border-left:3px solid var(--ink3);padding:12px 14px}
.method li{margin:4px 0;color:var(--ink2)}footer{margin-top:36px;padding-top:12px;border-top:1px solid var(--line);font-size:11.5px;color:var(--ink3)}
.toolbar{max-width:1040px;margin:16px auto 0;text-align:right}.toolbar button{font:500 13px sans-serif;padding:7px 14px;border:1px solid #9aa9ab;background:#fff;border-radius:3px;cursor:pointer}
@media print{body{background:#fff}.page{box-shadow:none;margin:0;max-width:none;padding:0}.toolbar{display:none}h2{break-after:avoid}tr,figure,li{break-inside:avoid}@page{size:A4;margin:16mm 14mm}}
"""


def _table(head: list[str], rows: list[list[str]], mono: set[int] = frozenset(), num: set[int] = frozenset(), center: set[int] = frozenset(), raw: set[int] = frozenset()) -> str:
    h = "".join(f"<th>{html.escape(x)}</th>" for x in head)
    body = []
    for r in rows:
        cells = []
        for i, v in enumerate(r):
            cls = "mono" if i in mono else "num" if i in num else "c" if i in center else ""
            val = v if i in raw else html.escape(v)
            cells.append(f'<td class="{cls}">{val}</td>' if cls else f"<td>{val}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f"<table><thead><tr>{h}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def _score_cell(score: str) -> str:
    return f'<span class="bar"><i style="width:{int(score)}%"></i></span>{html.escape(score)}'


def render_html(rep: Report) -> str:
    a, c = rep.a, rep.corr
    e = html.escape
    kpis = "".join(f'<div class="kpi"><div class="v">{v}</div><div class="l">{e(k)}</div></div>' for k, v in rep.kpis)
    findings = "".join(f'<li><span class="tag {l["strength"]}">{STRENGTH_LABEL[l["strength"]]}</span><span>{e(l["reason"])}</span></li>' for l in rep.key_findings) or "<li>No strong or likely link yet.</li>"
    svg = graph_svg(rep)
    legend = "".join(f'<span><i class="sw{" sq" if shape == "square" else ""}" style="background:{col}"></i>{e(lbl)}</span>' for lbl, col, shape in _legend_items())
    legend += '<span><i class="sw ring"></i>Searched value</span>'
    hidden = rep.selection["hidden"]
    caption = legend + (f'<span>{hidden} accounts and entities with a lower score are not drawn (see the tables).</span>' if hidden else "")
    acc_head, acc_rows = rep.account_matrix()
    conf_cls = {v: k for k, v in CONF_LABEL.items()}
    ent_rows = [
        [e(r[0]), e(r[1]), _score_cell(r[2]), f'<span class="tag {conf_cls[r[3]]}">{e(r[3])}</span>', *(e(x) for x in r[4:])]
        for r in rep.entity_rows()
    ]
    pivot_rows = [[e(r[0]), e(r[1]), _score_cell(r[2]), e(r[3]), e(r[4])] for r in rep.pivot_rows()]

    parts = [
        "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">",
        f"<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>{e(a['name'])} - analysis report</title><style>{_CSS}</style></head><body>",
        '<div class="toolbar"><span class="meta">To save as PDF use your browser\'s Print (Ctrl+P / Cmd+P).</span></div>',
        '<div class="page"><header>',
        f'<div class="eyebrow">{e(rep.app)} · OSINT analysis report</div><h1>{e(a["name"])}</h1>',
        f'<div class="meta">Generated <b>{rep.generated.strftime("%Y-%m-%d %H:%M UTC")}</b> · analysis created {_fmt(a["created_at"])}, updated {_fmt(a["updated_at"])} · ID <span class="mono">{e(a["id"])}</span></div>',
        "</header>",
        f'<h2>Executive summary</h2><div class="kpis">{kpis}</div><p class="lead">{e(rep.narrative())}</p>',
        f'<h2>Key findings<span class="n">{len(rep.key_findings)}</span></h2><ul class="findings">{findings}</ul>',
        f'<h2>Scope<span class="n">{len(rep.sources)}</span></h2>',
        _table(["Type", "Searched value", "Date", "Tools", "Results"], rep.scope_rows(), mono={1}, num={4}),
    ]
    if svg:
        parts.append(f'<h2>Entity graph<span class="n">{len(rep.selection["nodes"])} nodes · {len(rep.selection["edges"])} edges</span></h2><figure>{svg}<figcaption>{caption}</figcaption></figure>')
    if c["links"]:
        parts.append(f'<h2>Links<span class="n">{len(c["links"])}</span></h2>')
        rows = [[f'<span class="tag {l["strength"]}">{STRENGTH_LABEL[l["strength"]]}</span>', e(l["reason"]), e(rep.between(l["sources"]))] for l in c["links"]]
        parts.append(_table(["Strength", "Finding", "Between"], rows, raw={0, 1, 2}))
    if acc_rows:
        parts.append(f'<h2>Accounts by searched value<span class="n">{len(acc_rows)}</span></h2>')
        parts.append(_table(acc_head, [[r[0]] + ["✓" if x == "x" else "" for x in r[1:-1]] + [r[-1]] for r in acc_rows], center=set(range(1, len(acc_head) - 1)), num={len(acc_head) - 1}))
    if pivot_rows:
        parts.append(f'<h2>Leads to follow<span class="n">{len(pivot_rows)}</span></h2><p class="meta">Values not searched yet, ranked by how much they tie the searches together.</p>')
        parts.append(_table(["Type", "Value", "Score", "Confidence", "Searches"], pivot_rows, mono={1}, num={4}, raw={0, 1, 2, 3, 4}))
    if ent_rows:
        parts.append(f'<h2>Entities<span class="n">{len(ent_rows)}</span></h2>')
        parts.append(_table(["Type", "Value", "Score", "Confidence", "Searched", "Seen in", "Tools"], ent_rows, mono={1}, raw=set(range(7))))
    if a.get("notes"):
        parts.append(f'<h2>Analyst notes</h2><div class="notes">{e(a["notes"])}</div>')
    parts.append('<h2>Method and limits</h2><ul class="method">' + "".join(f"<li>{e(m)}</li>" for m in METHOD) + "</ul>")
    parts.append(f"<footer>{e(DISCLAIMER)}</footer></div></body></html>")
    return "".join(parts)


# ---------------------------------------------------------------- Markdown
def _md_cell(s: str) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def _md_table(head: list[str], rows: list[list[str]]) -> list[str]:
    out = ["| " + " | ".join(_md_cell(h) for h in head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(_md_cell(x) for x in r) + " |" for r in rows]
    return out + [""]


def render_markdown(rep: Report) -> str:
    a, c = rep.a, rep.corr
    out = [f"# {a['name']}", "", f"*{rep.app} · OSINT analysis report · generated {rep.generated.strftime('%Y-%m-%d %H:%M UTC')}*", ""]
    out += ["## Executive summary", "", rep.narrative(), ""]
    out += _md_table([k for k, _ in rep.kpis], [[str(v) for _, v in rep.kpis]])
    out += ["## Key findings", ""]
    out += [f"- **{STRENGTH_LABEL[l['strength']]}**: {l['reason']}" for l in rep.key_findings] or ["- No strong or likely link yet."]
    out += ["", "## Scope", ""] + _md_table(["Type", "Searched value", "Date", "Tools", "Results"], rep.scope_rows())
    if c["links"]:
        out += [f"## Links ({len(c['links'])})", ""] + _md_table(["Strength", "Finding", "Between"], rep.link_rows())
    head, rows = rep.account_matrix()
    if rows:
        out += [f"## Accounts by searched value ({len(rows)})", ""] + _md_table(head, [[r[0]] + ["✓" if x == "x" else "" for x in r[1:-1]] + [r[-1]] for r in rows])
    if c["pivots"]:
        out += ["## Leads to follow", ""] + _md_table(["Type", "Value", "Score", "Confidence", "Searches"], rep.pivot_rows())
    if c["entities"]:
        out += [f"## Entities ({len(c['entities'])})", ""] + _md_table(["Type", "Value", "Score", "Confidence", "Searched", "Seen in", "Tools"], rep.entity_rows())
    if a.get("notes"):
        out += ["## Analyst notes", "", a["notes"], ""]
    out += ["## Method and limits", ""] + [f"- {m}" for m in METHOD] + ["", f"> {DISCLAIMER}", ""]
    return "\n".join(out)


# ---------------------------------------------------------------- PDF
_FONT_DIRS = [Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/dejavu")]


def render_pdf(rep: Report) -> bytes:
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    a, c = rep.a, rep.corr

    class PDF(FPDF):
        def header(self) -> None:
            if self.page_no() == 1:
                return
            self.set_font(SANS, "", 7.5)
            self.set_text_color(119, 137, 139)
            self.cell(0, 5, clean(f"{rep.app} · {a['name']}"), new_x="LMARGIN", new_y="NEXT")
            self.ln(2)

        def footer(self) -> None:
            self.set_y(-12)
            self.set_font(SANS, "", 7.5)
            self.set_text_color(119, 137, 139)
            self.cell(0, 5, clean(f"Generated {rep.generated.strftime('%Y-%m-%d %H:%M UTC')} · open sources, verify before use"), align="L")
            self.cell(0, 5, f"{self.page_no()} / {{nb}}", align="R")

    pdf = PDF(format="A4")
    pdf.set_auto_page_break(True, margin=16)
    pdf.set_margins(15, 14, 15)
    pdf.alias_nb_pages()
    pdf.set_title(f"{a['name']} - analysis report")
    pdf.set_creator(rep.app)

    fonts = next((d for d in _FONT_DIRS if (d / "DejaVuSans.ttf").exists()), None)
    if fonts:
        pdf.add_font("Sans", "", str(fonts / "DejaVuSans.ttf"))
        pdf.add_font("Sans", "B", str(fonts / "DejaVuSans-Bold.ttf"))
        pdf.add_font("Mono", "", str(fonts / "DejaVuSansMono.ttf"))
        SANS, MONO = "Sans", "Mono"

        def clean(s: Any) -> str:
            return str(s)
    else:  # no Unicode font installed: the built-in fonts only know Latin-1
        SANS, MONO = "helvetica", "courier"

        def clean(s: Any) -> str:
            return str(s).replace("·", "-").replace("…", "...").replace("✓", "x").encode("latin-1", "replace").decode("latin-1")

    ink, ink2, line = (20, 32, 31), (75, 93, 95), (223, 230, 231)

    def h2(text: str) -> None:
        if pdf.get_y() > 250:
            pdf.add_page()
        pdf.ln(5)
        pdf.set_font(SANS, "B", 12.5)
        pdf.set_text_color(*ink)
        pdf.cell(0, 7, clean(text), new_x="LMARGIN", new_y="NEXT")
        pdf.set_draw_color(*line)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
        pdf.ln(2.5)

    def para(text: str, size: float = 9.5, color=ink2) -> None:
        pdf.set_font(SANS, "", size)
        pdf.set_text_color(*color)
        pdf.multi_cell(0, size * 0.5, clean(text), new_x="LMARGIN", new_y="NEXT")

    def table(head: list[str], rows: list[list[str]], widths: tuple, mono_cols: set[int] = frozenset(), align: str = "LEFT") -> None:
        pdf.set_font(SANS, "", 8)
        pdf.set_text_color(*ink)
        pdf.set_draw_color(*line)
        pdf.set_fill_color(255, 255, 255)
        style = FontFace(emphasis="BOLD", color=ink2, fill_color=(244, 247, 247))
        with pdf.table(col_widths=widths, headings_style=style, line_height=4.2, padding=1.4, borders_layout="HORIZONTAL_LINES", text_align=align, first_row_as_headings=True) as t:
            r = t.row()
            for h in head:
                r.cell(clean(h))
            for row in rows:
                r = t.row()
                for i, v in enumerate(row):
                    r.cell(clean(v), style=FontFace(family=MONO) if i in mono_cols else None)

    # ---- cover block
    pdf.add_page()
    pdf.set_font(MONO, "", 8)
    pdf.set_text_color(119, 137, 139)
    pdf.cell(0, 5, clean(f"{rep.app.upper()} · OSINT ANALYSIS REPORT"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(SANS, "B", 22)
    pdf.set_text_color(*ink)
    pdf.multi_cell(0, 10, clean(a["name"]), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(SANS, "", 8.5)
    pdf.set_text_color(*ink2)
    pdf.cell(0, 5, clean(f"Generated {rep.generated.strftime('%Y-%m-%d %H:%M UTC')} · created {_fmt(a['created_at'])} · updated {_fmt(a['updated_at'])} · ID {a['id']}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*ink)
    pdf.set_line_width(0.8)
    pdf.line(pdf.l_margin, pdf.get_y() + 2, pdf.w - pdf.r_margin, pdf.get_y() + 2)
    pdf.set_line_width(0.2)
    pdf.ln(6)

    # ---- KPIs
    h2("Executive summary")
    cw = (pdf.w - pdf.l_margin - pdf.r_margin) / 4
    y0 = pdf.get_y()
    for i, (k, v) in enumerate(rep.kpis):
        x = pdf.l_margin + (i % 4) * cw
        y = y0 + (i // 4) * 15
        pdf.set_draw_color(*line)
        pdf.rect(x, y, cw, 15)
        pdf.set_xy(x + 3, y + 2)
        pdf.set_font(MONO, "", 15)
        pdf.set_text_color(*ink)
        pdf.cell(cw - 6, 7, str(v))
        pdf.set_xy(x + 3, y + 9)
        pdf.set_font(SANS, "", 7.5)
        pdf.set_text_color(*ink2)
        pdf.cell(cw - 6, 4, clean(k))
    pdf.set_y(y0 + 32)
    para(rep.narrative(), 9.5, ink)

    h2(f"Key findings ({len(rep.key_findings)})")
    if not rep.key_findings:
        para("No strong or likely link yet.")
    for l in rep.key_findings:
        col = {"strong": (11, 138, 85), "medium": (213, 155, 26)}[l["strength"]]
        pdf.set_font(MONO, "", 7)
        pdf.set_text_color(*col)
        pdf.set_draw_color(*col)
        pdf.cell(18, 4.6, STRENGTH_LABEL[l["strength"]].upper(), border=1, align="C")
        pdf.set_x(pdf.l_margin + 21)
        pdf.set_font(SANS, "", 8.8)
        pdf.set_text_color(*ink)
        pdf.multi_cell(0, 4.6, clean(l["reason"]), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.2)

    h2(f"Scope ({len(rep.sources)})")
    table(["Type", "Searched value", "Date", "Tools", "Results"], rep.scope_rows(), (14, 34, 22, 42, 12), {1})

    # ---- graph
    sel = rep.selection
    if len(sel["nodes"]) >= 2:
        pdf.add_page()
        h2(f"Entity graph ({len(sel['nodes'])} nodes, {len(sel['edges'])} edges)")
        gw = pdf.w - pdf.l_margin - pdf.r_margin
        gh = gw * 0.66
        pos = graph_mod.layout(sel["nodes"], sel["edges"], 1000, 660)
        sx, sy = gw / 1000, gh / 660
        ox, oy = pdf.l_margin, pdf.get_y()
        pdf.set_draw_color(*line)
        pdf.set_fill_color(251, 252, 252)
        pdf.rect(ox, oy, gw, gh, style="DF")

        def P(nid: str) -> tuple[float, float]:
            x, y = pos[nid]
            return ox + x * sx, oy + y * sy

        for e in sorted(sel["edges"], key=lambda e: -graph_mod.RANK[e["strength"]]):
            col, w = {"strong": ((11, 138, 85), 0.55), "medium": ((85, 102, 106), 0.4), "weak": ((138, 154, 157), 0.3), "ref": ((168, 181, 184), 0.3)}[e["strength"]]
            pdf.set_draw_color(*col)
            pdf.set_line_width(w)
            (x1, y1), (x2, y2) = P(e["source"]), P(e["target"])
            if e["strength"] == "weak" or e["relation"] in ("email_domain", "email_username"):
                pdf.set_dash_pattern(dash=1.2, gap=1)
            pdf.line(x1, y1, x2, y2)
            pdf.set_dash_pattern()
        pdf.set_line_width(0.3)
        for n in sel["nodes"]:
            x, y = P(n["id"])
            r = _radius(n) * sx
            rgb = _rgb(PRINT_COLOR.get(n["type"], "#7d8f92"))
            if n["searched"]:
                pdf.set_draw_color(*_rgb(SEARCHED_RING))
                pdf.set_line_width(0.6)
                pdf.circle(x, y, r + 1.3, style="D")
                pdf.set_line_width(0.3)
            pdf.set_fill_color(*rgb)
            pdf.set_draw_color(255, 255, 255)
            if n["kind"] == "platform":
                pdf.rect(x - r, y - r, 2 * r, 2 * r, style="DF", round_corners=True, corner_radius=0.6)
            else:
                pdf.circle(x, y, r, style="DF")
            pdf.set_font(SANS, "B" if n["searched"] else "", 6.4 if n["searched"] else 5.2)
            pdf.set_text_color(*ink)
            text = clean(_short(n["label"], 30 if n["searched"] else 24))
            tw = pdf.get_string_width(text)
            pdf.text(x - tw / 2, y + r + 2.6, text)
        pdf.set_y(oy + gh + 3)
        pdf.set_font(SANS, "", 7.5)
        for lbl, col, shape in _legend_items():
            pdf.set_fill_color(*_rgb(col))
            yy = pdf.get_y() + 1.5
            if shape == "square":
                pdf.rect(pdf.get_x(), yy - 1.1, 2.2, 2.2, style="F")
            else:
                pdf.circle(pdf.get_x() + 1.1, yy, 1.1, style="F")
            pdf.set_x(pdf.get_x() + 3)
            pdf.set_text_color(*ink2)
            pdf.cell(pdf.get_string_width(lbl) + 4, 3, clean(lbl))
        pdf.set_draw_color(*_rgb(SEARCHED_RING))
        pdf.circle(pdf.get_x() + 1.1, pdf.get_y() + 1.5, 1.1, style="D")
        pdf.set_x(pdf.get_x() + 3)
        pdf.cell(30, 3, "Searched value", new_x="LMARGIN", new_y="NEXT")
        if sel["hidden"]:
            pdf.ln(1)
            para(f"{sel['hidden']} accounts and entities with a lower score are not drawn: they are listed in the tables.", 7.5)

    if c["links"]:
        h2(f"Links ({len(c['links'])})")
        table(["Strength", "Finding", "Between"], rep.link_rows(), (14, 66, 40))
    head, rows = rep.account_matrix()
    if rows:
        h2(f"Accounts by searched value ({len(rows)})")
        n = len(head) - 2
        if n <= 6:
            widths = (30,) + (max(10, 80 // n),) * n + (12,)
            table(head, [[r[0]] + ["✓" if x == "x" else "" for x in r[1:-1]] + [r[-1]] for r in rows], widths)
        else:  # too many columns for a page: one line per account
            table(["Platform", "Found from", "Searches"], [[p["label"], rep.between([h["source"] for h in p["hits"]]), str(len(p["hits"]))] for p in c["platforms"]], (30, 80, 14))
    if c["pivots"]:
        h2("Leads to follow")
        para("Values not searched yet, ranked by how much they tie the searches together.", 8.5)
        pdf.ln(1)
        table(["Type", "Value", "Score", "Confidence", "Searches"], rep.pivot_rows(), (16, 70, 12, 18, 14), {1})
    if c["entities"]:
        h2(f"Entities ({len(c['entities'])})")
        table(["Type", "Value", "Score", "Conf.", "Searched", "Seen in", "Tools"], rep.entity_rows(), (15, 42, 12, 13, 16, 36, 30), {1})
    if a.get("notes"):
        h2("Analyst notes")
        para(a["notes"], 9.5, ink)
    h2("Method and limits")
    for m in METHOD:
        para(f"•  {m}", 8.3)
        pdf.ln(0.8)
    pdf.ln(2)
    para(DISCLAIMER, 8, (119, 137, 139))
    return bytes(pdf.output())


def _rgb(hexcol: str) -> tuple[int, int, int]:
    h = hexcol.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


# ---------------------------------------------------------------- tables (CSV, Excel)
def tables(rep: Report) -> dict[str, tuple[list[str], list[list[Any]]]]:
    a, c = rep.a, rep.corr
    t: dict[str, tuple[list[str], list[list[Any]]]] = {}
    t["summary"] = (["Field", "Value"], [
        ["Analysis", a["name"]], ["ID", a["id"]], ["Created", _fmt(a["created_at"])], ["Updated", _fmt(a["updated_at"])],
        ["Generated", rep.generated.strftime("%Y-%m-%d %H:%M UTC")], *[[k, v] for k, v in rep.kpis],
        ["Graph nodes", c["graph"]["stats"]["nodes"]], ["Graph edges", c["graph"]["stats"]["edges"]], ["Graph groups", c["graph"]["stats"]["components"]],
        ["Summary", rep.narrative()], ["Notes", a.get("notes") or ""],
    ])
    t["sources"] = (["Source ID", "Type", "Searched value", "Search date", "Added", "Tools", "Results"], [
        [s["id"], s["type"], s["target"], s.get("scan_created_at") or "", s.get("added_at") or "", ", ".join(j["tool_name"] for j in s["jobs"]), sum(len(j["findings"]) for j in s["jobs"])]
        for s in a["sources"]
    ])
    t["entities"] = (["Type", "Value", "Display", "Score", "Confidence", "Searched", "Searches", "Mentions", "Seen in", "Tools"], [
        [e["type"], e["value"], e["display"], e["score"], e["confidence"], "yes" if e["targets"] else "no", len(e["sources"]), e["mentions"], rep.between(e["sources"]),
         ", ".join(dict.fromkeys(h["tool_name"] for h in e["seen"] if h.get("tool_name")))]
        for e in c["entities"]
    ])
    t["links"] = (["Strength", "Kind", "Entity", "Related", "Finding", "Between"], [
        [l["strength"], l["kind"], (l.get("entity") or {}).get("value") or l.get("platform_label", ""), (l.get("related") or {}).get("value", ""), l["reason"], rep.between(l["sources"])]
        for l in c["links"]
    ])
    t["accounts"] = (["Platform", "Key", "Score", "Searches", "Found from", "Tools", "URL"], [
        [p["label"], p["key"], p["score"], len(p["hits"]), rep.between([h["source"] for h in p["hits"]]),
         ", ".join(dict.fromkeys(h["tool_name"] for h in p["hits"] if h.get("tool_name"))), next((h["url"] for h in p["hits"] if h.get("url")), "") or ""]
        for p in c["platforms"]
    ])
    t["findings"] = (["Searched value", "Tool", "Group", "Label", "Value", "URL"], [
        [s["target"], j["tool_name"], f.get("group") or "", f.get("label") or "", f.get("value") or "", f.get("url") or ""]
        for s in a["sources"] for j in s["jobs"] for f in j["findings"]
    ])
    g = c["graph"]
    t["nodes"] = (["Id", "Label", "Kind", "Type", "Score", "Confidence", "Searched", "Degree", "Searches"], [
        [n["id"], n["label"], n["kind"], n["type"], n["score"], n["confidence"], "yes" if n["searched"] else "no", n["degree"], len(n["sources"])] for n in g["nodes"]
    ])
    weight = {"strong": 3, "medium": 2, "weak": 1, "ref": 1}
    t["edges"] = (["Source", "Target", "Type", "Relation", "Strength", "Weight", "Label"], [
        [e["source"], e["target"], "Undirected", e["relation"], e["strength"], weight[e["strength"]], e["label"]] for e in g["edges"]
    ])
    return t


_NUMBERISH = re.compile(r"^[+\-][\d\s().\-]*$")


def _csv_safe(v: Any) -> Any:
    """Spreadsheets run cells that start with = + - @ as formulas: neutralise them (phone numbers stay as they are)."""
    if not isinstance(v, str) or not v:
        return v
    if v[0] in "=@\t\r" or (v[0] in "+-" and not _NUMBERISH.match(v)):
        return "'" + v
    return v


def render_csv_zip(rep: Report) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, (head, rows) in tables(rep).items():
            s = io.StringIO()
            w = csv.writer(s, lineterminator="\r\n")
            w.writerow(head)
            for r in rows:
                w.writerow([_csv_safe(x) for x in r])
            z.writestr(f"{name}.csv", "\ufeff" + s.getvalue())  # BOM: Excel opens UTF-8 correctly
    return buf.getvalue()


_XML_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _x(s: Any) -> str:
    return xml_escape(_XML_BAD.sub("", str(s)), {'"': "&quot;"})


def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def render_xlsx(rep: Report) -> bytes:
    """A real .xlsx (Office Open XML) written by hand: one sheet per table, header row frozen and filterable."""
    sheets = [(name.capitalize(), *tbl) for name, tbl in tables(rep).items()]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, len(sheets) + 1))
                   + '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
                   "</Types>")
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                   "</Relationships>")
        z.writestr("docProps/core.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                   f"<dc:title>{_x(rep.a['name'])}</dc:title><dc:creator>{_x(rep.app)}</dc:creator>"
                   f'<dcterms:created xsi:type="dcterms:W3CDTF">{rep.generated.strftime("%Y-%m-%dT%H:%M:%SZ")}</dcterms:created>'
                   "</cp:coreProperties>")
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{_x(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, (n, _, _) in enumerate(sheets, 1))
                   + "</sheets><definedNames>"
                   + "".join(f'<definedName name="_xlnm._FilterDatabase" localSheetId="{i}" hidden="1">\'{_x(n)}\'!$A$1:${_col(len(h) - 1)}${max(1, len(r)) + 1}</definedName>' for i, (n, h, r) in enumerate(sheets) if r)
                   + "</definedNames></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1))
                   + f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                   "</Relationships>")
        z.writestr("xl/styles.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
                   '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
                   '<fill><patternFill patternType="solid"><fgColor rgb="FF1D2A2E"/><bgColor indexed="64"/></patternFill></fill></fills>'
                   '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
                   '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                   '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
                   '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
                   '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs>'
                   '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
                   "</styleSheet>")
        for i, (_, head, rows) in enumerate(sheets, 1):
            widths = [min(60, max(10, len(str(h)) + 2, *(min(60, len(str(r[c]))) + 2 for r in rows[:500]))) for c, h in enumerate(head)]
            xml = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
                   "<cols>" + "".join(f'<col min="{c + 1}" max="{c + 1}" width="{w}" customWidth="1"/>' for c, w in enumerate(widths)) + "</cols><sheetData>"]
            for r_i, row in enumerate([head] + rows, 1):
                cells = []
                for c_i, v in enumerate(row):
                    ref = f"{_col(c_i)}{r_i}"
                    style = ' s="1"' if r_i == 1 else ' s="2"' if isinstance(v, str) and len(v) > 60 else ""
                    if isinstance(v, (int, float)) and not isinstance(v, bool) and r_i > 1:
                        cells.append(f'<c r="{ref}"{style}><v>{v}</v></c>')
                    else:
                        cells.append(f'<c r="{ref}" t="inlineStr"{style}><is><t xml:space="preserve">{_x(str(v)[:32000])}</t></is></c>')
                xml.append(f'<row r="{r_i}">' + "".join(cells) + "</row>")
            xml.append("</sheetData>")
            if rows:
                xml.append(f'<autoFilter ref="A1:{_col(len(head) - 1)}{len(rows) + 1}"/>')
            xml.append("</worksheet>")
            z.writestr(f"xl/worksheets/sheet{i}.xml", "".join(xml))
    return buf.getvalue()


# ---------------------------------------------------------------- JSON, GraphML, STIX
def render_json(rep: Report) -> bytes:
    a = rep.a
    doc = {
        "format": "osint-hub-analysis",
        "version": 1,
        "generated_at": rep.generated.isoformat(),
        "generator": rep.app,
        "analysis": {k: a.get(k) for k in ("id", "name", "notes", "created_at", "updated_at")},
        "summary": {"text": rep.narrative(), **{k.lower().replace(" ", "_"): v for k, v in rep.kpis}},
        "correlation": rep.corr,
        "sources": a["sources"],
    }
    return json.dumps(doc, ensure_ascii=False, indent=2).encode("utf-8")


def render_graphml(rep: Report) -> bytes:
    g = rep.corr["graph"]
    # Coordinates for the viewers that read them (yEd, Cytoscape); skipped on big graphs, where Gephi lays them out better
    pos = graph_mod.layout(g["nodes"], g["edges"], 1600, 1000) if len(g["nodes"]) <= 150 else {}
    keys = [("node", "label", "string"), ("node", "kind", "string"), ("node", "type", "string"), ("node", "value", "string"), ("node", "score", "int"),
            ("node", "confidence", "string"), ("node", "searched", "boolean"), ("node", "degree", "int"), ("node", "searches", "int"), ("node", "url", "string"),
            ("node", "color", "string"), ("node", "x", "double"), ("node", "y", "double"),
            ("edge", "relation", "string"), ("edge", "strength", "string"), ("edge", "weight", "double"), ("edge", "label", "string")]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<graphml xmlns="http://graphml.graphdrawing.org/xmlns" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
           'xsi:schemaLocation="http://graphml.graphdrawing.org/xmlns http://graphml.graphdrawing.org/xmlns/1.0/graphml.xsd">',
           f"<!-- {_x(rep.app)}: analysis {_x(rep.a['name'])}, generated {rep.generated.isoformat()} -->"]
    out += [f'<key id="{w}_{n}" for="{w}" attr.name="{n}" attr.type="{t}"/>' for w, n, t in keys]
    out.append('<graph id="analysis" edgedefault="undirected">')
    for n in g["nodes"]:
        data = {"label": n["label"], "kind": n["kind"], "type": n["type"], "value": n["value"], "score": n["score"], "confidence": n["confidence"],
                "searched": "true" if n["searched"] else "false", "degree": n["degree"], "searches": len(n["sources"]), "url": n.get("url") or "",
                "color": PRINT_COLOR.get(n["type"], "#7d8f92")}
        if n["id"] in pos:
            data["x"], data["y"] = pos[n["id"]]
        out.append(f'<node id="{_x(n["id"])}">' + "".join(f'<data key="node_{k}">{_x(v)}</data>' for k, v in data.items() if v != "") + "</node>")
    weight = {"strong": 3, "medium": 2, "weak": 1, "ref": 1}
    for e in g["edges"]:
        data = {"relation": e["relation"], "strength": e["strength"], "weight": weight[e["strength"]], "label": e["label"]}
        out.append(f'<edge id="{_x(e["id"])}" source="{_x(e["source"])}" target="{_x(e["target"])}">' + "".join(f'<data key="edge_{k}">{_x(v)}</data>' for k, v in data.items()) + "</edge>")
    out += ["</graph>", "</graphml>"]
    return "\n".join(out).encode("utf-8")


_SCO_NS = uuid.UUID("00abedb4-aa42-466c-9c01-fed23315a9b7")  # namespace fixed by the STIX 2.1 specification
_SDO_NS = uuid.UUID("8f6cc5d0-5a1b-4f69-9b1c-6c0e8a7d3e21")  # this application's namespace for its own objects


def _sco_id(type_: str, props: dict[str, Any]) -> str:
    canon = json.dumps(props, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return f"{type_}--{uuid.uuid5(_SCO_NS, canon)}"


def render_stix(rep: Report) -> bytes:
    """STIX 2.1 bundle: one observable per node, a relationship per edge, a report that holds them and a note."""
    a, g = rep.a, rep.corr["graph"]
    ts = rep.generated.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    sdo = lambda kind, key: f"{kind}--{uuid.uuid5(_SDO_NS, a['id'] + ':' + key)}"  # noqa: E731
    identity = {"type": "identity", "spec_version": "2.1", "id": sdo("identity", "author"), "created": ts, "modified": ts, "name": rep.app, "identity_class": "system"}
    objects: list[dict[str, Any]] = [identity]
    ids: dict[str, str] = {}
    conf = {"high": 85, "medium": 60, "low": 30}

    for n in g["nodes"]:
        t, v = n["type"], n["value"]
        if t == "email":
            obj = {"type": "email-addr", "value": v}
            obj["id"] = _sco_id("email-addr", {"value": v})
        elif t == "domain":
            obj = {"type": "domain-name", "value": v}
            obj["id"] = _sco_id("domain-name", {"value": v})
        elif t == "ip":
            kind = "ipv6-addr" if ":" in v else "ipv4-addr"
            obj = {"type": kind, "value": v}
            obj["id"] = _sco_id(kind, {"value": v})
        elif t == "username":
            obj = {"type": "user-account", "account_login": v}
            obj["id"] = _sco_id("user-account", {"account_login": v})
        elif t == "platform":
            obj = {"type": "user-account", "account_type": v, "display_name": n["label"]}
            obj["id"] = _sco_id("user-account", {"account_type": v})
        elif t == "name":
            obj = {"type": "identity", "id": sdo("identity", f"name:{v}"), "created": ts, "modified": ts, "name": n["label"], "identity_class": "individual", "created_by_ref": identity["id"]}
        elif t == "phone":
            obj = {"type": "identity", "id": sdo("identity", f"phone:{v}"), "created": ts, "modified": ts, "name": v, "identity_class": "unknown", "contact_information": f"Phone: {v}", "created_by_ref": identity["id"]}
        else:  # a searched file or repository has no matching STIX object
            continue
        obj["spec_version"] = "2.1"
        if obj["type"] == "identity":
            obj["confidence"] = conf[n["confidence"]]
        obj["x_osint_score"] = n["score"]
        obj["x_osint_searched"] = n["searched"]
        ids[n["id"]] = obj["id"]
        if not any(o["id"] == obj["id"] for o in objects):
            objects.append(obj)

    strength_conf = {"strong": 85, "medium": 60, "weak": 30, "ref": 50}
    for e in g["edges"]:
        if e["source"] not in ids or e["target"] not in ids:
            continue
        objects.append({
            "type": "relationship", "spec_version": "2.1", "id": sdo("relationship", e["source"] + "|" + e["target"]), "created": ts, "modified": ts,
            "relationship_type": "related-to", "source_ref": ids[e["source"]], "target_ref": ids[e["target"]], "description": e["label"],
            "confidence": strength_conf[e["strength"]], "created_by_ref": identity["id"],
            "x_osint_relation": e["relation"], "x_osint_strength": e["strength"],
        })
    report = {
        "type": "report", "spec_version": "2.1", "id": sdo("report", "report"), "created": ts, "modified": ts, "name": a["name"],
        "description": rep.narrative(), "report_types": ["identity"], "published": ts, "created_by_ref": identity["id"],
        "object_refs": [o["id"] for o in objects if o is not identity] or [identity["id"]],
    }
    objects.append(report)
    if a.get("notes"):
        objects.append({"type": "note", "spec_version": "2.1", "id": sdo("note", "notes"), "created": ts, "modified": ts, "content": a["notes"],
                        "authors": ["analyst"], "object_refs": [report["id"]], "created_by_ref": identity["id"]})
    bundle = {"type": "bundle", "id": f"bundle--{uuid.uuid4()}", "objects": objects}
    return json.dumps(bundle, ensure_ascii=False, indent=2).encode("utf-8")


# ---------------------------------------------------------------- entry point
def render(fmt: str, a: dict[str, Any], corr: dict[str, Any], app_name: str, text_renderer: Callable[[dict[str, Any], dict[str, Any], str], str]) -> bytes:
    if fmt == "txt":
        return text_renderer(a, corr, app_name).encode("utf-8")
    rep = Report(a, corr, app_name)
    if fmt == "pdf":
        return render_pdf(rep)
    if fmt == "html":
        return render_html(rep).encode("utf-8")
    if fmt == "md":
        return render_markdown(rep).encode("utf-8")
    if fmt == "xlsx":
        return render_xlsx(rep)
    if fmt == "csv":
        return render_csv_zip(rep)
    if fmt == "json":
        return render_json(rep)
    if fmt == "graphml":
        return render_graphml(rep)
    if fmt == "stix":
        return render_stix(rep)
    raise ValueError(f"Unknown format: {fmt}")
