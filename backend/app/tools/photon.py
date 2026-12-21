"""Photon: crawls a website and collects what its pages expose.

Photon starts from the home page (https, or http when https does not answer) and from the
addresses listed in robots.txt and sitemap.xml, follows the links of the same site up to the
chosen depth, then reads the JavaScript files it found. It writes everything to an
`exported.json` file in the job folder, which is read at the end:

- intel: emails, IP addresses, hashes and links written in the text of the pages, each as
  "<page>:<KIND>:<value>", plus the links to social profiles;
- internal / fuzzable / external: pages of the site, pages with parameters, links to other sites;
- files / scripts / endpoints / robots: documents, JavaScript files, addresses found in the
  JavaScript code, entries of robots.txt;
- keys (with --keys): high-entropy strings that may be API keys or tokens, as "<page>: <value>".

Keys and card numbers are masked by default, like the secrets of TruffleHog and Gitleaks.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from urllib.parse import urljoin, urlsplit

from .base import CliTool, Option, ToolError
from .trufflehog import mask_secret, show_secret

MAX_FINDINGS = 2000
THREADS = "4"
REQUEST_TIMEOUT = "10"

# Groups, in the order they are shown (the most useful first)
G_EMAILS = "Emails"
G_SOCIAL = "Social profiles"
G_KEYS = "Possible keys"
G_DATA = "Other data in the pages"
G_TEXT_LINKS = "Links in the text"
G_PARAMS = "Pages with parameters"
G_ENDPOINTS = "JavaScript endpoints"
G_FILES = "Files"
G_SCRIPTS = "JavaScript files"
G_ROBOTS = "robots.txt"
G_EXTERNAL = "External links"
G_PAGES = "Pages"

# Kinds of "intel" written by Photon (core/regex.py)
URL_KINDS = {"GENERIC_URL", "BRACKET_URL", "BACKSLASH_URL", "HEXENCODED_URL", "URLENCODED_URL", "B64ENCODED_URL"}
DATA_KINDS = {
    "IPV4": "IPv4 address",
    "IPV6": "IPv6 address",
    "MD5": "MD5 hash",
    "SHA1": "SHA-1 hash",
    "SHA256": "SHA-256 hash",
    "SHA512": "SHA-512 hash",
    "YARA_PARSE": "YARA rule",
    "CREDIT_CARD": "Card number",
}
KINDS = URL_KINDS | set(DATA_KINDS) | {"EMAIL"}
_KIND = "|".join(sorted(KINDS, key=len, reverse=True))
# "<page>:<KIND>:<value>" - the page has colons of its own (https://, a port): the first known kind wins
_INTEL_WITH_PAGE = re.compile(rf"^(?P<page>https?://.+?):(?P<kind>{_KIND}):(?P<value>.+)$", re.S)
_INTEL_BARE = re.compile(rf"^(?P<kind>{_KIND}):(?P<value>.+)$", re.S)

# Sites whose links are profiles of a person or an organization
SOCIAL_HOSTS = {
    "facebook.com", "fb.com", "instagram.com", "x.com", "twitter.com", "linkedin.com", "youtube.com",
    "youtu.be", "tiktok.com", "github.com", "gitlab.com", "t.me", "telegram.me", "pinterest.com",
    "reddit.com", "threads.net", "threads.com", "bsky.app", "wa.me", "whatsapp.com", "discord.gg",
    "discord.com", "twitch.tv", "medium.com", "vk.com", "tumblr.com", "flickr.com", "vimeo.com",
    "soundcloud.com", "snapchat.com", "mastodon.social", "patreon.com", "behance.net", "dribbble.com",
}
# Share buttons and other links that are not the profile of anybody
_SOCIAL_NOISE = re.compile(r"/(sharer|share|intent|dialog|plugins|hashtag|search|login|signup|watch|embed)\b|[?&](u|url|text)=", re.I)

# Banner and separator lines printed by Photon: hidden from the log
_BANNER = re.compile(r"^[\s/\\_|()v.\d-]*$")


def _host(url: str) -> str:
    try:
        host = (urlsplit(url if "://" in url else "https://" + url.lstrip("/")).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def is_social(url: str) -> bool:
    host = _host(url)
    if not host or _SOCIAL_NOISE.search(url):
        return False
    path = urlsplit(url if "://" in url else "https://" + url.lstrip("/")).path.strip("/")
    return bool(path) and any(host == h or host.endswith("." + h) for h in SOCIAL_HOSTS)


def _short(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url).rstrip("/") or url


def _strings(data: dict, key: str) -> list[str]:
    items = data.get(key)
    if not isinstance(items, list):
        return []
    return sorted({str(x).strip() for x in items if isinstance(x, str) and str(x).strip()})


def site_root(data: dict, target: str) -> str:
    """The address Photon crawled (https://target or http://target), for the relative links."""
    for url in _strings(data, "internal"):
        for scheme in ("https", "http"):
            if url.rstrip("/") == f"{scheme}://{target}":
                return f"{scheme}://{target}/"
    return f"https://{target}/"


def site_pages(data: dict) -> list[str]:
    """The pages of the site, the home page listed once (Photon may keep it with and without the final slash)."""
    return sorted({u.rstrip("/") if urlsplit(u).path in ("", "/") else u for u in _strings(data, "internal")})


def parse_intel(items: list[str]) -> list[dict]:
    """Photon "intel" -> [{kind, value, pages}], one entry per kind and value (pages where it was seen)."""
    out: dict[tuple[str, str], dict] = {}
    for raw in items:
        m = _INTEL_WITH_PAGE.match(raw) or _INTEL_BARE.match(raw)
        if m:
            kind, value = m["kind"], m["value"].strip()
            page = m.groupdict().get("page")
        elif raw.startswith(("http://", "https://")):
            kind, value, page = "SOCIAL", raw, None  # a link to a social network found among the external links
        else:
            continue
        if kind == "EMAIL":
            value = value.lower().strip(".")
        if not value:
            continue
        entry = out.setdefault((kind, value), {"kind": kind, "value": value, "pages": []})
        if page and page not in entry["pages"]:
            entry["pages"].append(page)
    for entry in out.values():
        entry["pages"].sort(key=lambda p: (len(p), p))  # the home page first
    return list(out.values())


def parse_keys(items: list[str]) -> list[dict]:
    """Photon "keys" ("<page>: <value>") -> [{value, pages}]."""
    out: dict[str, dict] = {}
    for raw in items:
        page, sep, value = raw.rpartition(": ")
        if not sep:
            page, value = "", raw
        value = value.strip()
        if not value:
            continue
        entry = out.setdefault(value, {"value": value, "pages": []})
        if page and page not in entry["pages"]:
            entry["pages"].append(page)
    for entry in out.values():
        entry["pages"].sort(key=lambda p: (len(p), p))
    return list(out.values())


def _where(pages: list[str]) -> str | None:
    if not pages:
        return None
    first = _short(pages[0])
    more = len(pages) - 1
    return f"on {first}" + (f" and {more} more page{'s' if more > 1 else ''}" if more else "")


def build_results(data: dict, target: str, *, full: bool) -> list[dict]:
    """exported.json -> results [{group, label, value, url}], most useful groups first."""
    root = site_root(data, target)
    show = show_secret if full else mask_secret
    results: list[dict] = []
    add = lambda group, label, value=None, url=None: results.append({"group": group, "label": label, "value": value, "url": url})  # noqa: E731

    internal = site_pages(data)
    external = _strings(data, "external")
    known_links = {u.rstrip("/") for u in internal + external}

    intel = parse_intel(_strings(data, "intel"))
    for e in sorted((e for e in intel if e["kind"] == "EMAIL"), key=lambda e: e["value"]):
        add(G_EMAILS, e["value"], _where(e["pages"]), e["pages"][0] if e["pages"] else None)

    social = {e["value"].rstrip("/") for e in intel if e["kind"] == "SOCIAL" and is_social(e["value"])}
    social |= {u.rstrip("/") for u in external if is_social(u)}
    for url in sorted(social, key=lambda u: (_host(u), u.lower())):
        full_url = url if url.startswith(("http://", "https://")) else "https:" + url if url.startswith("//") else url
        add(G_SOCIAL, _short(url), _host(url), full_url)

    for k in sorted(parse_keys(_strings(data, "keys")), key=lambda k: k["value"]):
        add(G_KEYS, show(k["value"]), _where(k["pages"]), k["pages"][0] if k["pages"] else None)

    for e in sorted((e for e in intel if e["kind"] in DATA_KINDS), key=lambda e: (e["kind"], e["value"])):
        value = show(e["value"]) if e["kind"] == "CREDIT_CARD" else e["value"]
        where = _where(e["pages"])
        add(G_DATA, value, DATA_KINDS[e["kind"]] + (f" · {where}" if where else ""), e["pages"][0] if e["pages"] else None)

    text_links = sorted({e["value"] for e in intel if e["kind"] in URL_KINDS})
    for link in text_links:
        if link.rstrip("/") in known_links or link.rstrip("/") in social:
            continue  # already listed as a page, an external link or a profile
        add(G_TEXT_LINKS, link, None, link if link.startswith(("http://", "https://")) else None)

    for url in _strings(data, "fuzzable"):
        params = sorted({p.split("=", 1)[0] for p in urlsplit(url).query.split("&") if p})
        add(G_PARAMS, _short(url), ("parameters: " + ", ".join(params)) if params else None, url)

    for ep in _strings(data, "endpoints"):
        url = ep if ep.startswith(("http://", "https://")) else urljoin(root, ep) if ep.startswith("/") and not ep.startswith("//") else None
        add(G_ENDPOINTS, ep, None, url)

    for f in _strings(data, "files"):
        url = urljoin(root, f)
        add(G_FILES, f.rsplit("/", 1)[-1] or f, _short(url), url)

    for s in _strings(data, "scripts"):
        add(G_SCRIPTS, _short(s), None, s)

    for r in _strings(data, "robots"):
        add(G_ROBOTS, _short(r), None, r)

    for url in external:
        if url.rstrip("/") in social:
            continue
        full_url = "https:" + url if url.startswith("//") else url
        add(G_EXTERNAL, _short(url), _host(url) or None, full_url)

    for url in internal:
        add(G_PAGES, _short(url), None, url)
    return results


class Photon(CliTool):
    id = "photon"
    name = "Photon"
    binary = "photon"
    description = (
        "Crawls the website of a domain and collects what its pages expose: emails, links to social "
        "profiles, files, JavaScript files and endpoints, pages with parameters, external links and "
        "strings that look like API keys."
    )
    accepts = ("domain",)
    homepage = "https://github.com/s0md3v/Photon"
    options = (
        Option(
            "level",
            "Depth",
            "select",
            "2",
            (
                ("1", "Home page only (with robots.txt and sitemap.xml)"),
                ("2", "Pages linked from the home page (recommended)"),
                ("3", "One more level (slower)"),
            ),
            help="How many links away from the home page to go. Every level can multiply the pages to visit.",
        ),
        Option(
            "keys",
            "Look for keys",
            "select",
            "yes",
            (
                ("yes", "Yes"),
                ("no", "No"),
            ),
            help="High-entropy strings in the pages that may be API keys or tokens: useful, with false positives.",
        ),
        Option(
            "secrets",
            "Keys and card numbers",
            "select",
            "masked",
            (
                ("masked", "Masked (recommended)"),
                ("full", "Shown in full"),
            ),
            help="In full the values are also saved in the history and in the reports.",
        ),
    )

    def command(self, ctx, target, options):
        argv = [
            "-u", target,
            "-l", options["level"],
            "-t", THREADS,
            "--timeout", REQUEST_TIMEOUT,
            "-o", str(ctx.workdir / "photon"),
            "-e", "json",
        ]
        if options["keys"] == "yes":
            argv.append("--keys")
        return argv

    def new_state(self):
        return {"tail": []}

    def parse_line(self, ctx, line, state):
        state["tail"] = (state["tail"] + [line])[-20:]

    def log_line(self, line):
        return None if _BANNER.match(line) else line

    async def after(self, ctx, code, state, target, options):
        report = ctx.workdir / "photon" / "exported.json"
        try:
            data = json.loads(report.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            data = None
        if not isinstance(data, dict):
            tail = "\n".join(state["tail"]).lower()
            if "connectionerror" in tail or "max retries" in tail or "name or service not known" in tail or "timed out" in tail:
                raise ToolError(f"Photon could not reach the website of {target} (neither https nor http answered).")
            raise ToolError(f"Photon stopped with an error (code {code}) before saving its results. Open the log for details.")

        results = build_results(data, target, full=options["secrets"] == "full")
        hidden = 0
        counts: Counter = Counter()
        for r in results:
            if len(ctx.findings) >= MAX_FINDINGS:
                hidden += 1
                continue
            if ctx.finding(r["label"], value=r["value"], url=r["url"], group=r["group"]):
                counts[r["group"]] += 1
        if hidden:
            ctx.log(f"[i] {hidden} more results not shown (limit of {MAX_FINDINGS}): the pages come last.")
        failed = len(_strings(data, "failed"))
        if failed:
            ctx.log(f"[i] {failed} pages could not be read.")

        pages = len(site_pages(data))
        if not ctx.findings:
            ctx.set_summary(f"Nothing found on {target}")
            return
        parts = [f"{pages} pages" if pages != 1 else "1 page"]
        for group, word in ((G_EMAILS, "email"), (G_SOCIAL, "social profile"), (G_KEYS, "possible key"), (G_FILES, "file"), (G_ENDPOINTS, "endpoint")):
            if counts[group]:
                parts.append(f"{counts[group]} {word}" + ("s" if counts[group] > 1 else ""))
        ctx.set_summary(", ".join(parts))
