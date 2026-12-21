"""Analyses: automatic correlation (unit) and the HTTP API (with the fake tools)."""
import json
import time

from app.correlate import correlate, extract_finding, norm, platform_key
from test_api import call, read_sse, server, api  # noqa: F401  (shared fixtures)


def src(id_, type_, target, *jobs):
    return {"id": id_, "type": type_, "target": target, "jobs": [{"tool": t, "tool_name": t, "findings": f} for t, f in jobs]}


def F(label, value=None, url=None, group=None):
    return {"label": label, "value": value, "url": url, "group": group}


# ---------------------------------------------------------------- unit
def test_normalisation():
    assert norm("email", "Mario.Rossi@Example.COM") == "mario.rossi@example.com"
    assert norm("phone", "+39 333 123 4567") == "+393331234567"
    assert norm("domain", "WWW.Example.com.") == "example.com"
    assert norm("domain", "photo.png") is None
    assert norm("ip", "8.8.8.8") == "8.8.8.8" and norm("ip", "999.1.1.1") is None
    assert norm("username", "@Mario") == "mario"
    assert platform_key("instagram.com", None) == platform_key("Instagram", None) == "instagram"
    assert platform_key("", "https://www.reddit.com/user/x") == "reddit"


def test_extract_finding():
    found, platform = extract_finding(F("GitHub", "uid: 1; fullname: Mario Rossi; image: https://avatars.example/x.png", "https://github.com/mario", "Profiles"))
    assert platform == "github"
    assert ("username", "mario", "mario") in found
    assert ("name", "mario rossi", "Mario Rossi") in found
    assert not any(t == "domain" for t, _, _ in found)  # the avatar host and the file name are noise
    found, _ = extract_finding(F("mail.example.com", "1.2.3.4", group="Hosts"))
    assert ("ip", "1.2.3.4", "1.2.3.4") in found and ("domain", "mail.example.com", "mail.example.com") in found
    found, _ = extract_finding(F("Registrant", "Contact admin@example.com or +39 06 1234 5678", group="WHOIS"))
    kinds = {t for t, _, _ in found}
    assert {"email", "phone"} <= kinds


def test_correlate_links():
    sources = [
        src("a", "email", "mario@example.com", ("holehe", [F("instagram.com", url="https://instagram.com", group="Linked accounts")])),
        src("b", "domain", "example.com", ("theharvester", [F("mail.example.com", "93.184.216.34", group="Hosts")])),
        src("c", "ip", "93.184.216.34", ("ip", [F("Reverse DNS", "mail.example.com", group="Network")])),
        src("d", "username", "mario", ("maigret", [F("Instagram", None, "https://www.instagram.com/mario", "Profiles")])),
        src("e", "phone", "+393331234567", ("ignorant", [F("instagram.com", "registration found", "https://instagram.com", "Linked accounts")])),
    ]
    c = correlate(sources)
    kinds = {(l["kind"], l.get("entity", {}).get("value") or l.get("platform")) for l in c["links"]}
    assert ("shared", "93.184.216.34") in kinds  # found in the domain search, searched directly
    assert ("shared", "mail.example.com") in kinds  # host of the domain = reverse DNS of the IP
    assert ("email_domain", "mario@example.com") in kinds
    assert ("email_username", "mario@example.com") in kinds
    assert ("platform", "instagram") in kinds
    ip_link = next(l for l in c["links"] if l.get("entity", {}).get("value") == "93.184.216.34")
    assert ip_link["strength"] == "strong" and set(ip_link["sources"]) == {"b", "c"}
    insta = next(p for p in c["platforms"] if p["key"] == "instagram")
    assert {h["source"] for h in insta["hits"]} == {"a", "d", "e"}
    assert c["links"][0]["strength"] == "strong"
    assert c["stats"]["sources"] == 5


def test_no_links_in_a_single_source():
    c = correlate([src("a", "domain", "example.com", ("dns", [F("A", "1.2.3.4", group="A"), F("A", "1.2.3.4", group="A")]))])
    assert c["links"] == [] and c["stats"]["entities"] == 2


# ---------------------------------------------------------------- API
def _finished_scan(base, type_, target, tools):
    status, _, body = call(base, "POST", "/api/scans", {"type": type_, "target": target, "tools": tools})
    assert status == 201, body
    scan = json.loads(body)
    read_sse(base, scan["id"])
    return scan["id"]


def test_analysis_api(api):
    s_email = _finished_scan(api, "email", "mario@example.com", ["holehe", "blackbird"])
    s_user = _finished_scan(api, "username", "mario", ["maigret", "blackbird"])

    assert call(api, "POST", "/api/analyses", {"name": "  "})[0] == 422
    assert call(api, "POST", "/api/analyses", {"name": "x", "sources": [{"scan_id": "0123456789"}]})[0] == 422
    assert call(api, "POST", "/api/analyses", {"name": "x", "sources": [{"scan_id": s_email, "tools": ["maigret"]}]})[0] == 422

    status, _, body = call(api, "POST", "/api/analyses", {"name": "Caso   Mario", "sources": [{"scan_id": s_email, "tools": ["holehe"]}]})
    assert status == 201
    a = json.loads(body)
    assert a["name"] == "Caso Mario" and len(a["sources"]) == 1
    assert [j["tool"] for j in a["sources"][0]["jobs"]] == ["holehe"]
    assert a["correlation"]["links"] == []

    status, _, body = call(api, "POST", f"/api/analyses/{a['id']}/sources", {"sources": [{"scan_id": s_user}]})
    assert status == 200
    a = json.loads(body)
    links = a["correlation"]["links"]
    assert any(l["kind"] == "platform" and l["platform"] == "github" for l in links)
    assert any(l["kind"] == "email_username" for l in links)

    # the analysis keeps its copy even when the search is deleted
    assert call(api, "DELETE", f"/api/scans/{s_user}")[0] == 204
    a = json.loads(call(api, "GET", f"/api/analyses/{a['id']}")[2])
    assert len(a["sources"]) == 2

    a = json.loads(call(api, "PATCH", f"/api/analyses/{a['id']}", {"name": "Mario", "notes": "same person?"})[2])
    assert a["name"] == "Mario" and a["notes"] == "same person?"

    listing = json.loads(call(api, "GET", "/api/analyses")[2])
    assert listing[0]["id"] == a["id"] and len(listing[0]["sources"]) == 2 and "jobs" not in listing[0]["sources"][0]

    status, headers, body = call(api, "GET", f"/api/analyses/{a['id']}/report.txt")
    assert status == 200 and "attachment" in headers["Content-Disposition"]
    assert "LINKS FOUND" in body.decode() and "same person?" in body.decode()

    # every export format, and an unknown one
    for fmt, magic in {"pdf": b"%PDF", "html": b"<!DOCTYPE html>", "md": b"# Mario", "txt": b"====", "xlsx": b"PK", "csv": b"PK",
                       "json": b"{", "graphml": b"<?xml", "stix": b"{"}.items():
        status, headers, body = call(api, "GET", f"/api/analyses/{a['id']}/export/{fmt}")
        assert status == 200 and body.startswith(magic), fmt
        assert headers["Content-Disposition"].startswith("attachment") and "script-src" not in headers["Content-Security-Policy"]
    status, headers, _ = call(api, "GET", f"/api/analyses/{a['id']}/export/html?inline=1")
    assert headers["Content-Disposition"].startswith("inline")
    assert call(api, "GET", f"/api/analyses/{a['id']}/export/docx")[0] == 404

    a = json.loads(call(api, "DELETE", f"/api/analyses/{a['id']}/sources/{s_user}")[2])
    assert len(a["sources"]) == 1
    assert call(api, "DELETE", f"/api/analyses/{a['id']}/sources/{s_user}")[0] == 404
    assert call(api, "DELETE", f"/api/analyses/{a['id']}")[0] == 204
    assert call(api, "GET", f"/api/analyses/{a['id']}")[0] == 404
    assert call(api, "GET", "/api/analyses/zzz")[0] == 404


def test_dorks_are_ignored():
    found, platform = extract_finding(F("Social networks", 'site:facebook.com intext:"+393331234567"', "https://www.google.com/search?q=site%3Afacebook.com", "Google searches"))
    assert found == [] and platform is None


def test_maigret_style_usernames():
    found, _ = extract_finding(F("Twitch", "twitch_channel_id: 1; twitch_username: rykerwilder", "https://twitch.tv/RykerWilder", "Profiles"))
    assert ("username", "rykerwilder", "rykerwilder") in found


def test_single_records(api):
    s_user = _finished_scan(api, "username", "luigi", ["maigret", "blackbird"])
    scan = json.loads(call(api, "GET", f"/api/scans/{s_user}")[2])
    maigret = next(j for j in scan["jobs"] if j["tool"] == "maigret")
    github = next(f for f in maigret["findings"] if f["label"] == "GitHub")
    rec = {"tool": "maigret", **github}

    assert call(api, "POST", "/api/analyses", {"name": "x", "sources": [{"scan_id": s_user, "records": [{**rec, "label": "Nope"}]}]})[0] == 422
    status, _, body = call(api, "POST", "/api/analyses", {"name": "Records", "sources": [{"scan_id": s_user, "records": [rec]}]})
    assert status == 201
    a = json.loads(body)
    assert [(j["tool"], len(j["findings"])) for j in a["sources"][0]["jobs"]] == [("maigret", 1)]

    # adding another record of the same search keeps the first one
    blackbird = next(j for j in scan["jobs"] if j["tool"] == "blackbird")
    rec2 = {"tool": "blackbird", **blackbird["findings"][0]}
    a = json.loads(call(api, "POST", f"/api/analyses/{a['id']}/sources", {"sources": [{"scan_id": s_user, "records": [rec2, rec]}]})[2])
    assert sorted((j["tool"], len(j["findings"])) for j in a["sources"][0]["jobs"]) == [("blackbird", 1), ("maigret", 1)]

    record = {k: github[k] for k in ("group", "label", "value", "url")}
    a = json.loads(call(api, "POST", f"/api/analyses/{a['id']}/records/remove", {"source_id": s_user, "tool": "maigret", "record": record})[2])
    assert [j["tool"] for j in a["sources"][0]["jobs"]] == ["blackbird"]
    assert call(api, "POST", f"/api/analyses/{a['id']}/records/remove", {"source_id": s_user, "tool": "maigret", "record": record})[0] == 404


# ---------------------------------------------------------------- graph, scores and exports
def _case():
    return [
        src("a", "email", "mario@example.com", ("holehe", [F("instagram.com", url="https://instagram.com", group="Linked accounts")])),
        src("b", "domain", "example.com", ("theharvester", [F("Email", "mario@example.com", group="Emails"), F("Email", "info@example.com", group="Emails"), F("mail.example.com", "93.184.216.34", group="Hosts")])),
        src("d", "username", "mario", ("maigret", [F("Instagram", "fullname: Mario Rossi", "https://www.instagram.com/mario", "Profiles")])),
    ]


def test_graph_scores_and_pivots():
    c = correlate(_case())
    g = c["graph"]
    ids = {n["id"]: n for n in g["nodes"]}
    # a searched value is one node, with the searches where it appears
    email = ids["email:mario@example.com"]
    assert email["kind"] == "target" and email["searched"] and set(email["sources"]) == {"a", "b"}
    assert email["score"] >= 70 and email["confidence"] == "high"
    assert ids["platform:instagram"]["shared"] and ids["platform:instagram"]["degree"] == 2
    edge = next(e for e in g["edges"] if {e["source"], e["target"]} == {"domain:example.com", "email:mario@example.com"})
    # found by theHarvester in the domain search and an email of the domain: one strong edge with both reasons
    assert edge["strength"] == "strong" and "theharvester" in edge["label"] and "belongs to the domain" in edge["label"]
    assert any(e["relation"] == "email_username" and e["strength"] == "weak" for e in g["edges"])
    assert g["stats"]["components"] == 1 and g["stats"]["nodes"] == len(g["nodes"])
    # leads: not searched, searchable, best first
    pivots = [p["value"] for p in c["pivots"]]
    assert "info@example.com" in pivots and "mario@example.com" not in pivots and "93.184.216.34" not in pivots
    assert all(c["pivots"][i]["score"] >= c["pivots"][i + 1]["score"] for i in range(len(pivots) - 1))
    assert c["stats"]["by_strength"]["strong"] >= 2 and c["stats"]["findings"] == 5


def test_exports_content():
    import csv
    import io
    import xml.etree.ElementTree as ET
    import zipfile

    from app import export
    from app.analyses import render_text

    sources = _case()
    sources[2]["jobs"][0]["findings"].append(F("Bio", "=HYPERLINK(\"http://x\")", group="Profile"))
    a = {"id": "abcdef0123", "name": "Caso <Mario>", "notes": "note <b>here</b>", "created_at": "2026-12-01T10:00:00+00:00", "updated_at": "2026-12-01T11:00:00+00:00", "sources": sources}
    c = correlate(sources)
    render = lambda fmt: export.render(fmt, a, c, "osint-hub", render_text)  # noqa: E731

    html = render("html").decode()
    assert "<script" not in html and "Caso &lt;Mario&gt;" in html and "note &lt;b&gt;here&lt;/b&gt;" in html and "<svg" in html
    assert render("pdf").startswith(b"%PDF")
    md = render("md").decode()
    assert md.startswith("# Caso <Mario>") and "## Key findings" in md

    with zipfile.ZipFile(io.BytesIO(render("csv"))) as z:
        assert {"entities.csv", "links.csv", "accounts.csv", "findings.csv", "nodes.csv", "edges.csv"} <= set(z.namelist())
        findings = list(csv.reader(io.StringIO(z.read("findings.csv").decode("utf-8-sig"))))
        cells = [x for row in findings for x in row]
        assert "'=HYPERLINK(\"http://x\")" in cells  # a formula is neutralised
    with zipfile.ZipFile(io.BytesIO(render("xlsx"))) as z:
        assert "xl/workbook.xml" in z.namelist() and "xl/worksheets/sheet3.xml" in z.namelist()
        ET.fromstring(z.read("xl/worksheets/sheet3.xml"))

    root = ET.fromstring(render("graphml"))
    ns = {"g": "http://graphml.graphdrawing.org/xmlns"}
    assert len(root.findall(".//g:node", ns)) == len(c["graph"]["nodes"]) and len(root.findall(".//g:edge", ns)) == len(c["graph"]["edges"])

    data = json.loads(render("json"))
    assert data["analysis"]["name"] == "Caso <Mario>" and data["correlation"]["graph"]["nodes"]

    bundle = json.loads(render("stix"))
    types = {o["type"] for o in bundle["objects"]}
    assert {"email-addr", "domain-name", "ipv4-addr", "user-account", "relationship", "report", "note"} <= types
    ids = {o["id"] for o in bundle["objects"]}
    for o in bundle["objects"]:
        if o["type"] == "relationship":
            assert o["source_ref"] in ids and o["target_ref"] in ids
    # observables get the deterministic id of the STIX specification: the same value has the same id in every export
    import uuid

    email = next(o for o in bundle["objects"] if o["type"] == "email-addr" and o["value"] == "mario@example.com")
    assert email["id"] == "email-addr--" + str(uuid.uuid5(uuid.UUID("00abedb4-aa42-466c-9c01-fed23315a9b7"), '{"value":"mario@example.com"}'))
