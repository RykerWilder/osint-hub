"""GHunt: what Google makes public about an email address (Google account, Maps, Play Games, Calendar).

It does not run the `ghunt email` command (text for people) but the small `ghunt-check` script,
which uses GHunt's Python modules and prints one JSON object per line.

GHunt needs a logged-in Google account: either GHUNT_CREDS in the .env file, or a session saved once
with `docker compose exec -it backend ghunt-login` (see the README).
"""
from __future__ import annotations

import json
import os

from .base import CliTool, Option, ToolError

GROUP_ACCOUNT = "Google account"
GROUP_PROFILES = "Profiles"
GROUP_GAMES = "Play Games"
GROUP_MAPS = "Google Maps"
GROUP_CALENDAR = "Google Calendar"
GROUP_EVENTS = "Calendar events"

LOGIN_HELP = (
    "Log GHunt in to a Google account once with: docker compose exec -it backend ghunt-login "
    "(or set GHUNT_CREDS in the .env file, see the README)."
)
ERROR_TEXT = {
    "no_session": "GHunt has no Google session. " + LOGIN_HELP,
    "bad_creds": "The saved GHunt session is not readable. " + LOGIN_HELP,
    "session_invalid": "The Google session of GHunt expired or was revoked. " + LOGIN_HELP,
    "rate_limited": "Google is limiting the requests from this network. Try again later.",
    "connection": "Google could not be reached",
}
NOTE_TEXT = {
    "games": "Play Games could not be read",
    "maps": "Google Maps could not be read",
    "calendar": "Google Calendar could not be read",
}
# Names of the Maps counters, as Google sends them, in the order shown
MAPS_ORDER = ("Reviews", "Ratings", "Photos", "Videos", "Answers", "Edits", "Places added", "Roads added", "Facts checked", "Q&A", "Published lists")


def _minutes(n) -> str | None:
    if not isinstance(n, int) or n <= 0:
        return None
    if n % 1440 == 0:
        d = n // 1440
        return "1 day" if d == 1 else f"{d} days"
    h, m = divmod(n, 60)
    parts = ([f"{h} h"] if h else []) + ([f"{m} min"] if m else [])
    return " ".join(parts)


def profile_findings(p: dict) -> list[tuple[str, str | None, str | None, str]]:
    """(label, value, url, group) for the Google account."""
    out: list[tuple[str, str | None, str | None, str]] = []
    g = GROUP_ACCOUNT
    gaia = p.get("gaia_id") or ""
    email = p.get("email") or ""
    out.append(("Email", email, None, g))
    if gaia:
        out.append(("Gaia ID", gaia, None, g))
    if p.get("last_edit"):
        out.append(("Last profile edit", p["last_edit"], None, g))
    for key, label in (("photo", "Profile picture"), ("cover", "Cover picture")):
        ph = p.get(key)
        if ph and ph.get("url"):
            if ph.get("default"):
                out.append((label, "default (none set)", None, g))
            else:
                out.append((label, "custom", ph["url"], g))
    kind = "Google Workspace (company or school)" if p.get("enterprise") or p.get("customer_id") else "personal"
    out.append(("Account type", kind, None, g))
    if p.get("customer_id"):
        out.append(("Workspace customer ID", str(p["customer_id"]), None, g))
    for t in p.get("user_types") or []:
        out.append(("User type", f"{t.get('type')}: {t['definition']}" if t.get("definition") else str(t.get("type")), None, g))
    if p.get("services"):
        out.append(("Active Google services", ", ".join(p["services"]), None, g))
    # One "account" row: in an analysis it links Google to the other data of the target.
    summary = [f"email: {email}"]
    if gaia:
        summary.append(f"gaia id: {gaia}")
    out.append(("Google", "; ".join(summary), None, GROUP_PROFILES))
    return out


def games_findings(row: dict) -> list[tuple[str, str | None, str | None, str]]:
    if not row.get("found"):
        return []
    g = GROUP_GAMES
    out = [("Player", f"username: {row.get('name')}; player ID: {row.get('id')}", None, g)]
    if row.get("visible") is False:
        out.append(("Profile", "private", None, g))
    if row.get("gamertag") and row["gamertag"] != row.get("name"):
        out.append(("Gamer tag", row["gamertag"], None, g))
    if row.get("title"):
        out.append(("Title", row["title"], None, g))
    if row.get("level"):
        out.append(("Level", str(row["level"]), None, g))
    if isinstance(row.get("achievements"), int):
        out.append(("Achievements", str(row["achievements"]), None, g))
    if row.get("last_game"):
        when = f" ({row['last_played']})" if row.get("last_played") else ""
        out.append(("Last game played", f"{row['last_game']}{when}", None, g))
    if row.get("avatar"):
        out.append(("Avatar", "picture", row["avatar"], g))
    out.append(("Google Play Games", f"username: {row.get('name')}", None, GROUP_PROFILES))
    return out


def maps_findings(row: dict) -> list[tuple[str, str | None, str | None, str]]:
    stats = row.get("stats") or {}
    if not stats:
        return []
    order = {k: i for i, k in enumerate(MAPS_ORDER)}
    counts = ", ".join(f"{k}: {v}" for k, v in sorted(stats.items(), key=lambda kv: (order.get(kv[0], 99), kv[0])))
    return [
        ("Contributions", counts, row.get("url"), GROUP_MAPS),
        ("Google Maps", f"contributions: {counts}", row.get("url"), GROUP_PROFILES),
    ]


def calendar_findings(row: dict) -> list[tuple[str, str | None, str | None, str]]:
    if not row.get("found"):
        return []
    g = GROUP_CALENDAR
    out: list[tuple[str, str | None, str | None, str]] = [("Public calendar", row.get("id") or "public", row.get("ics"), g)]
    if row.get("summary"):
        out.append(("Calendar name", row["summary"], None, g))
    if row.get("time_zone"):
        out.append(("Time zone", row["time_zone"], None, g))
    out.append(("Events", str(row.get("events") or 0), None, g))
    for name in row.get("names") or []:
        out.append(("Name used in events", f"name: {name}", None, g))
    return out


def event_finding(e: dict) -> tuple[str, str | None, str | None, str]:
    label = " · ".join(x for x in (e.get("start") or "no date", e.get("summary") or "(no title)") if x)
    bits = []
    if d := _minutes(e.get("minutes")):
        bits.append(f"duration: {d}")
    if e.get("location"):
        bits.append(f"place: {e['location']}")
    if e.get("description"):
        bits.append(f"description: {e['description']}")
    return label, "; ".join(bits) or None, e.get("link"), GROUP_EVENTS


class GHunt(CliTool):
    id = "ghunt"
    name = "GHunt"
    binary = "ghunt-check"
    description = (
        "Reads what Google makes public about a Gmail or Google Workspace address: the Google account "
        "(Gaia ID, profile picture, active services), Maps reviews and photos, Play Games and a public Calendar."
    )
    accepts = ("email",)
    homepage = "https://github.com/mxrch/GHunt"
    options = (
        Option(
            "events",
            "Calendar events",
            "select",
            "10",
            (
                ("0", "None (calendar details only)"),
                ("10", "Latest 10"),
                ("50", "Latest 50"),
                ("200", "Latest 200"),
            ),
            help="Shown only when the address has a public Google Calendar.",
        ),
    )

    def command(self, ctx, target, options):
        return [target.lower(), options["events"]]

    def env(self, ctx):
        # The temporary copy of the session and GHunt's own files stay in the job folder, deleted at the end.
        env = {"HOME": str(ctx.workdir), "GHUNT_WORKDIR": str(ctx.workdir)}
        env["GHUNT_HOME"] = os.environ.get("GHUNT_HOME") or "/data/ghunt"
        return env

    def new_state(self):
        return {"profile": None, "error": None, "notes": [], "games": None, "maps": None, "calendar": None, "events": 0}

    def log_line(self, line):
        row = _load(line)
        if row is None:
            return line
        kind = row.get("type")
        if kind == "login":
            return "[i] Google session loaded" + (" from GHUNT_CREDS" if row.get("source") == "env" else "")
        if kind == "profile":
            return f"[+] Google account found: Gaia ID {row.get('gaia_id')}"
        if kind == "games":
            return f"[+] Play Games player: {row.get('name')}" if row.get("found") else "[-] No Play Games profile"
        if kind == "maps":
            return "[+] Google Maps contributions found" if row.get("stats") else "[-] No Google Maps contributions"
        if kind == "calendar":
            return f"[+] Public calendar: {row.get('events')} events" if row.get("found") else "[-] No public Google Calendar"
        if kind == "event":
            return None
        if kind in ("error", "note"):
            return f"[!] {row.get('code')}: {row.get('message')}"
        if kind == "done":
            return "[i] Done"
        return line

    def parse_line(self, ctx, line, state):
        row = _load(line)
        if row is None:
            return
        kind = row.get("type")
        found: list[tuple[str, str | None, str | None, str]] = []
        if kind == "error":
            state["error"] = row
        elif kind == "note":
            state["notes"].append(row)
        elif kind == "profile":
            state["profile"] = row
            found = profile_findings(row)
        elif kind == "games":
            state["games"] = row
            found = games_findings(row)
        elif kind == "maps":
            state["maps"] = row
            found = maps_findings(row)
        elif kind == "calendar":
            state["calendar"] = row
            found = calendar_findings(row)
        elif kind == "event":
            state["events"] += 1
            found = [event_finding(row)]
        for label, value, url, group in found:
            ctx.finding(label, value=value, url=url, group=group)

    async def after(self, ctx, code, state, target, options):
        p = state["profile"]
        if p is None:
            err = state["error"] or {}
            c = err.get("code")
            if c == "not_found":
                ctx.set_summary("No Google account with this address")
                return
            if c == "not_public":
                ctx.set_summary("Not a public Google account")
                return
            text = ERROR_TEXT.get(c)
            if c == "connection":
                text = f"{text}: {str(err.get('message', ''))[:160]}"
            if text:
                raise ToolError(text)
            if err.get("message"):
                raise ToolError(f"GHunt could not read the account: {str(err['message'])[:200]}")
            raise ToolError(f"GHunt exited with an error (code {code}). Open the log for details.")

        parts = ["Google account found"]
        if (g := state["games"]) and g.get("found"):
            parts.append("Play Games profile")
        m = state["maps"] or {}
        if m.get("stats"):
            parts.append("Maps contributions")
        elif m.get("status") == "failed":
            ctx.log("[i] Google blocked the Maps request from this network (try again later).")
        if (cal := state["calendar"]) and cal.get("found"):
            parts.append(f"public calendar ({cal.get('events') or 0} events)")
        for note in state["notes"]:
            ctx.log(f"[i] {NOTE_TEXT.get(note.get('code'), 'A section could not be read')}: {str(note.get('message'))[:200]}")
        if state["notes"]:
            parts.append(f"{len(state['notes'])} section{'s' if len(state['notes']) > 1 else ''} not readable")
        ctx.set_summary(", ".join(parts))


def _load(line: str) -> dict | None:
    if not line.startswith("{"):
        return None
    try:
        row = json.loads(line)
    except ValueError:
        return None
    return row if isinstance(row, dict) else None
