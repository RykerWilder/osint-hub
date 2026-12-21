"""Automatic correlation of the results grouped in an analysis.

Every source (a copy of a past search) is read in full: its target and every finding of every tool.
From that text the module pulls out the *entities* (emails, phone numbers, usernames, names,
domains, IP addresses) and the *platforms* where an account was found. Then it looks for what
the sources have in common:

- **shared entities**: the same value seen in two or more sources (e.g. the IP found by
  theHarvester in a domain search is the target of an IP search);
- **derived links**: values that are not identical but point to each other (the domain of an
  email is a domain that was searched, the part before the @ is a known username);
- **shared platforms**: the same service where an account was found starting from different
  data (Instagram linked to the email, to the phone and to the username).

Everything works offline on data already collected: nothing is sent anywhere.
"""
from __future__ import annotations

import ipaddress
import re
from collections import defaultdict
from typing import Any, Iterable

from .graph import SEARCHABLE, build_graph, score_entities

ENTITY_TYPES = ("email", "phone", "username", "name", "domain", "ip")

# Groups whose findings are accounts on a platform: the label is the platform, not a domain to study
ACCOUNT_GROUPS = {"linked accounts", "accounts found", "profiles"}
# Prepared web searches (dorks): they name sites to look at, not data about the target
SKIP_GROUPS = {"google searches"}
_SEARCH_URL = re.compile(r"^https?://(www\.)?(google|bing|duckduckgo|yandex)\.[a-z.]+/(search|html)", re.I)

_EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+\-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}(?![\w-])")
_IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
_IPV6 = re.compile(r"(?<![\w:])(?:[0-9a-fA-F]{1,4}:){2,7}[0-9a-fA-F]{0,4}(?![\w:])")
_PHONE = re.compile(r"(?<![\w+])\+\d[\d\s().\-]{6,20}\d(?!\d)")
_URL = re.compile(r"https?://[^\s<>\"';,]+", re.I)
_DOMAIN = re.compile(r"(?<![\w@.\-])(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}(?![\w\-])", re.I)
_PAIR = re.compile(r"(?:^|;\s*)([A-Za-z_ ]{2,40}):\s*([^;]+)")

# Look like domains but are file names or noise
_NOT_TLD = {
    "png", "jpg", "jpeg", "gif", "webp", "bmp", "svg", "ico", "pdf", "txt", "json", "xml", "html", "htm",
    "php", "asp", "aspx", "js", "css", "zip", "rar", "gz", "tar", "exe", "dll", "mp3", "mp4", "mov", "avi",
    "doc", "docx", "xls", "xlsx", "ppt", "pptx", "csv", "log", "md", "py", "heic", "tif", "tiff", "jsp",
}
_USERNAME_KEYS = {"username", "user name", "login", "nickname", "nick", "handle", "screen name", "preferred username"}
_NAME_KEYS = {"fullname", "full name", "name", "display name", "displayname", "real name", "author", "creator", "owner name", "registrant name"}
# Path segments of profile URLs that are never usernames
_PATH_NOISE = {"user", "users", "u", "profile", "profiles", "people", "member", "members", "channel", "c", "in", "add", "@", "id", "www"}

TYPE_LABELS = {"email": "Email", "phone": "Phone", "username": "Username", "name": "Name", "domain": "Domain", "ip": "IP"}


# ---------------------------------------------------------------- normalisation
def norm(type_: str, value: str) -> str | None:
    """Canonical form used to compare values; None if the value is not valid for the type."""
    v = (value or "").strip().strip(".,;:()[]<>\"'")
    if not v:
        return None
    if type_ == "email":
        return v.lower() if _EMAIL.fullmatch(v) else None
    if type_ == "phone":
        digits = re.sub(r"\D", "", v)
        return "+" + digits if 7 <= len(digits) <= 15 else None
    if type_ == "ip":
        try:
            return str(ipaddress.ip_address(v))
        except ValueError:
            return None
    if type_ == "domain":
        d = v.lower().rstrip(".")
        if d.startswith("www."):
            d = d[4:]
        if not _DOMAIN.fullmatch(d) or d.rsplit(".", 1)[-1] in _NOT_TLD:
            return None
        return d
    if type_ == "username":
        u = v.lstrip("@").lower()
        return u if re.fullmatch(r"[\w.\-]{2,64}", u) else None
    if type_ == "name":
        n = " ".join(v.split())
        return n.lower() if 3 <= len(n) <= 80 and any(c.isalpha() for c in n) else None
    return None


def platform_key(label: str, url: str | None) -> str | None:
    """'instagram.com', 'Instagram', 'https://www.instagram.com/x' -> 'instagram'."""
    raw = (label or "").strip().lower()
    if not raw and url:
        raw = url
    if "://" in raw:
        raw = raw.split("://", 1)[1].split("/", 1)[0]
    raw = raw.removeprefix("www.").removeprefix("m.")
    if "." in raw and " " not in raw:
        parts = raw.split(".")
        raw = parts[-2] if len(parts) >= 2 else parts[0]
    raw = re.sub(r"[^a-z0-9]+", "", raw)
    return raw or None


def _username_from_url(url: str) -> str | None:
    m = re.match(r"https?://[^/]+/(.+)", url or "")
    if not m:
        return None
    segments = [s for s in re.split(r"[/?#]", m.group(1)) if s]
    for seg in segments:
        seg = seg.lstrip("@")
        if seg.lower() in _PATH_NOISE:
            continue
        return norm("username", seg)
    return None


# ---------------------------------------------------------------- extraction
def _from_text(text: str) -> Iterable[tuple[str, str, str]]:
    """(type, canonical, as written) for every entity found in free text."""
    if not text:
        return
    for m in _URL.finditer(text):
        host = m.group(0).split("://", 1)[1].split("/", 1)[0].split(":")[0]
        if (ip := norm("ip", host)) is not None:
            yield "ip", ip, host
    without_urls = _URL.sub(" ", text)
    emails = set()
    for m in _EMAIL.finditer(without_urls):
        if (e := norm("email", m.group(0))) is not None:
            emails.add(e)
            yield "email", e, m.group(0)
    for m in _IPV4.finditer(without_urls):
        if (ip := norm("ip", m.group(0))) is not None:
            yield "ip", ip, m.group(0)
    for m in _IPV6.finditer(without_urls):
        if (ip := norm("ip", m.group(0))) is not None:
            yield "ip", ip, m.group(0)
    for m in _PHONE.finditer(without_urls):
        if (p := norm("phone", m.group(0))) is not None:
            yield "phone", p, m.group(0).strip()
    scrubbed = _EMAIL.sub(" ", without_urls)
    for m in _DOMAIN.finditer(scrubbed):
        if (d := norm("domain", m.group(0))) is not None and norm("ip", m.group(0)) is None:
            yield "domain", d, m.group(0)


def _from_pairs(key: str, value: str) -> Iterable[tuple[str, str, str]]:
    k = key.strip().lower().replace("_", " ")
    if (k in _USERNAME_KEYS or k.endswith(" username") or k.endswith(" handle")) and (u := norm("username", value)):
        yield "username", u, value.strip()
    elif k in _NAME_KEYS and (n := norm("name", value)) and not _EMAIL.search(value):
        yield "name", n, " ".join(value.split())


def extract_finding(finding: dict[str, Any]) -> tuple[list[tuple[str, str, str]], str | None]:
    """Entities in one finding, and the platform if the finding is an account."""
    label = str(finding.get("label") or "")
    value = str(finding.get("value") or "")
    url = str(finding.get("url") or "")
    group = str(finding.get("group") or "").lower()
    out: list[tuple[str, str, str]] = []
    platform = None
    if group in SKIP_GROUPS or _SEARCH_URL.match(url):
        return out, None

    if group in ACCOUNT_GROUPS:
        platform = platform_key(label, url)
        if url and (u := _username_from_url(url)):
            out.append(("username", u, u))
        out += list(_from_text(value))
        for k, v in _PAIR.findall(value):
            out += list(_from_pairs(k, v))
        return out, platform

    out += list(_from_pairs(label, value))
    for k, v in _PAIR.findall(value):
        out += list(_from_pairs(k, v))
    out += list(_from_text(label))
    out += list(_from_text(value))
    if url:
        out += [e for e in _from_text(url) if e[0] == "ip"]
    return out, platform


def _target_entity(source: dict[str, Any]) -> tuple[str, str] | None:
    type_ = source.get("type")
    if type_ not in ENTITY_TYPES:
        return None
    c = norm(type_, str(source.get("target") or ""))
    return (type_, c) if c else None


# ---------------------------------------------------------------- correlation
def correlate(sources: list[dict[str, Any]]) -> dict[str, Any]:
    entities: dict[tuple[str, str], dict[str, Any]] = {}

    def add(type_, canon, display, source, tool=None, tool_name=None, label=None, group=None, is_target=False):
        key = (type_, canon)
        e = entities.get(key)
        if e is None:
            e = entities[key] = {"type": type_, "value": canon, "display": display, "sources": [], "targets": [], "seen": []}
        if source["id"] not in e["sources"]:
            e["sources"].append(source["id"])
        if is_target:
            if source["id"] not in e["targets"]:
                e["targets"].append(source["id"])
            e["display"] = display
            return
        hit = {"source": source["id"], "tool": tool, "tool_name": tool_name, "label": label, "group": group}
        if hit not in e["seen"] and len(e["seen"]) < 50:
            e["seen"].append(hit)

    platforms: dict[str, dict[str, Any]] = {}

    for s in sources:
        t = _target_entity(s)
        if t:
            add(t[0], t[1], s["target"], s, is_target=True)
        for job in s.get("jobs", []):
            for f in job.get("findings", []):
                found, platform = extract_finding(f)
                for type_, canon, display in found:
                    if t and (type_, canon) == t:
                        continue  # the target repeated inside its own results adds nothing
                    add(type_, canon, display, s, job.get("tool"), job.get("tool_name"), f.get("label"), f.get("group"))
                if platform:
                    p = platforms.setdefault(platform, {"key": platform, "label": str(f.get("label") or platform), "hits": []})
                    hit = {"source": s["id"], "tool": job.get("tool"), "tool_name": job.get("tool_name"), "url": f.get("url")}
                    if not any(h["source"] == s["id"] for h in p["hits"]):
                        p["hits"].append(hit)

    # ---- links
    links: list[dict[str, Any]] = []
    for e in entities.values():
        if len(e["sources"]) < 2:
            continue
        strength = "strong" if e["targets"] else "medium"
        links.append({"kind": "shared", "strength": strength, "entity": _ref(e), "sources": list(e["sources"]), "reason": _shared_reason(e)})

    by_type: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for e in entities.values():
        by_type[e["type"]][e["value"]] = e

    seen_pairs: set[tuple] = set()
    for email in list(by_type["email"].values()):
        local, domain = email["value"].split("@", 1)
        d = by_type["domain"].get(domain)
        if d and not set(email["sources"]) <= set(d["sources"]):
            pair = ("email-domain", email["value"], domain)
            if pair not in seen_pairs:
                seen_pairs.add(pair)
                links.append({
                    "kind": "email_domain",
                    "strength": "strong" if d["targets"] else "medium",
                    "entity": _ref(email),
                    "related": _ref(d),
                    "sources": sorted(set(email["sources"]) | set(d["sources"])),
                    "reason": f"The email {email['value']} belongs to the domain {domain}.",
                })
        u = by_type["username"].get(local.lower())
        if u and len(local) >= 4 and not set(email["sources"]) <= set(u["sources"]):
            links.append({
                "kind": "email_username",
                "strength": "weak",
                "entity": _ref(email),
                "related": _ref(u),
                "sources": sorted(set(email["sources"]) | set(u["sources"])),
                "reason": f"The part before the @ of {email['value']} is the same as the username {u['value']}: possibly the same person.",
            })

    shared_platforms = [p for p in platforms.values() if len(p["hits"]) >= 2]
    for p in shared_platforms:
        links.append({
            "kind": "platform",
            "strength": "medium",
            "platform": p["key"],
            "platform_label": p["label"],
            "sources": [h["source"] for h in p["hits"]],
            "reason": f"An account on {p['label']} was found starting from {len(p['hits'])} different data: it may be the same account.",
        })

    rank = {"strong": 0, "medium": 1, "weak": 2}
    links.sort(key=lambda l: (rank[l["strength"]], -len(l["sources"]), l.get("entity", {}).get("value", l.get("platform", ""))))

    ent_list = sorted(entities.values(), key=lambda e: (-len(e["sources"]), ENTITY_TYPES.index(e["type"]), e["value"]))
    counts = {t: len(by_type[t]) for t in ENTITY_TYPES}
    result = {
        "entities": ent_list,
        "links": links,
        "platforms": sorted(platforms.values(), key=lambda p: (-len(p["hits"]), p["key"])),
        "stats": {
            "sources": len(sources),
            "entities": len(entities),
            "by_type": counts,
            "links": len(links),
            "by_strength": {k: sum(1 for l in links if l["strength"] == k) for k in ("strong", "medium", "weak")},
            "shared_platforms": len(shared_platforms),
            "shared_entities": sum(1 for e in entities.values() if len(e["sources"]) > 1),
            "findings": sum(len(j.get("findings", [])) for s in sources for j in s.get("jobs", [])),
        },
    }
    score_entities(result)
    # Leads worth a new search: values not searched yet, the ones that tie the searches together first
    result["pivots"] = [
        _ref(e) | {"score": e["score"], "confidence": e["confidence"], "sources": len(e["sources"])}
        for e in sorted(ent_list, key=lambda e: (-e["score"], e["value"]))
        if e["type"] in SEARCHABLE and not e["targets"]
    ][:12]
    result["graph"] = build_graph(sources, result)
    return result


def _ref(e: dict[str, Any]) -> dict[str, Any]:
    return {"type": e["type"], "value": e["value"], "display": e["display"]}


def _shared_reason(e: dict[str, Any]) -> str:
    what = f"{TYPE_LABELS[e['type']].lower()} {e['display']}"
    if e["targets"]:
        others = len(set(e["sources"]) - set(e["targets"]))
        return f"The {what} was searched directly and also shows up in the results of {others} other {'search' if others == 1 else 'searches'}."
    return f"The {what} shows up in the results of {len(e['sources'])} different searches."
