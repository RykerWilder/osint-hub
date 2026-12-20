"""Instaloader: public profile, posts and metadata of an Instagram account.

It does not run the `instaloader` command (which downloads photos and videos to disk) but the
small `instaloader-check` script, which uses the library and prints one JSON object per line
with the metadata only: nothing is downloaded.

From the posts it also gathers what is useful for an investigation: the accounts tagged or
mentioned most often, the hashtags and the places (the places only with a logged-in session,
because Instagram hides them from logged-out visitors).
"""
from __future__ import annotations

import json
import re
from collections import Counter
from urllib.parse import quote

from .base import CliTool, Option, ToolError

IG = "https://www.instagram.com"
_IG_USERNAME = re.compile(r"^[a-z0-9._]{1,30}$")
GROUP_PROFILE = "Highlights"
GROUP_ACCOUNT = "Profiles"
GROUP_POSTS = "Posts"
GROUP_PEOPLE = "Tagged and mentioned accounts"
GROUP_TAGS = "Hashtags"
GROUP_PLACES = "Places"
TOP_PEOPLE = 50
TOP_TAGS = 40

ERROR_TEXT = {
    "rate_limited": "Instagram is limiting the requests from this network (429). Try again later, or set INSTAGRAM_SESSIONID.",
    "login_required": "Instagram asks to log in to show this profile. Set INSTAGRAM_SESSIONID in the .env file (see the README).",
    "blocked": "Instagram refused the request (403). Try again later, or set INSTAGRAM_SESSIONID.",
    "connection": "Instagram could not be reached",
}
NOTE_TEXT = {
    "private": "Private profile: the posts are visible only to its followers.",
    "rate_limited": "Instagram stopped answering (rate limit 429): the posts read so far are kept.",
    "login_required": "Instagram asks to log in to read more posts: set INSTAGRAM_SESSIONID to read them.",
}


def _num(n) -> str:
    return f"{n:,}".replace(",", ".") if isinstance(n, int) else "?"


def _flatten(text: str, limit: int = 300) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= limit else t[: limit - 1] + "…"


def profile_findings(p: dict) -> list[tuple[str, str | None, str | None, str]]:
    """(label, value, url, group) for the profile data."""
    user = p.get("username") or ""
    url = f"{IG}/{user}/"
    out: list[tuple[str, str | None, str | None, str]] = []
    flags = [w for w, on in (("private", p.get("is_private")), ("verified", p.get("is_verified")), ("business", p.get("is_business"))) if on]
    summary = [f"username: {user}"]
    if p.get("full_name"):
        summary.append(f"full name: {p['full_name']}")
    summary.append(f"followers: {_num(p.get('followers'))}")
    if flags:
        summary.append(", ".join(flags))

    hl = GROUP_PROFILE
    if p.get("full_name"):
        out.append(("Full name", p["full_name"], None, hl))
    out.append(("Username", user, url, hl))
    if p.get("userid"):
        out.append(("User ID", str(p["userid"]), None, hl))
    out.append(("Followers", _num(p.get("followers")), None, hl))
    out.append(("Following", _num(p.get("followees")), None, hl))
    out.append(("Posts", _num(p.get("posts")), None, hl))
    out.append(("Account", ", ".join(flags) if flags else "public", None, hl))
    if p.get("business_category"):
        out.append(("Category", str(p["business_category"]), None, hl))
    if p.get("external_url"):
        out.append(("Link in bio", str(p["external_url"]), str(p["external_url"]), hl))
    if p.get("biography"):
        out.append(("Biography", _flatten(p["biography"], 600), None, hl))
    if p.get("profile_pic_url"):
        out.append(("Profile picture", "full size (the link expires after some days)", str(p["profile_pic_url"]), hl))
    # One "account" row: in an analysis it links Instagram to the other data of the target.
    out.append(("Instagram", "; ".join(summary), url, GROUP_ACCOUNT))
    return out


def post_finding(post: dict) -> tuple[str, str | None, str | None, str]:
    label = " · ".join(x for x in (post.get("date") or "no date", post.get("kind") or "post") if x)
    bits = []
    if post.get("pinned"):
        bits.append("pinned")
    if post.get("sponsored"):
        bits.append("sponsored")
    if post.get("caption"):
        bits.append(f"caption: {_flatten(post['caption'])}")
    counts = [f"{_num(post.get('likes'))} likes", f"{_num(post.get('comments'))} comments"]
    if post.get("views") is not None:
        counts.append(f"{_num(post.get('views'))} views")
    bits.append(", ".join(counts))
    loc = post.get("location")
    if loc and loc.get("name"):
        bits.append(f"place: {loc['name']}")
    if post.get("tagged"):
        bits.append("tagged: " + ", ".join("@" + u for u in post["tagged"][:15]))
    if post.get("accessibility") and not post.get("caption"):
        bits.append(f"image description: {_flatten(post['accessibility'], 200)}")
    url = f"{IG}/p/{post['shortcode']}/" if post.get("shortcode") else None
    return label, "; ".join(bits), url, GROUP_POSTS


def place_url(loc: dict) -> str | None:
    lat, lng = loc.get("lat"), loc.get("lng")
    if isinstance(lat, (int, float)) and isinstance(lng, (int, float)):
        return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lng}#map=16/{lat}/{lng}"
    if loc.get("id"):
        return f"{IG}/explore/locations/{loc['id']}/{quote(str(loc.get('slug') or ''))}"
    return None


def _times(n: int) -> str:
    return "1 post" if n == 1 else f"{n} posts"


class Instaloader(CliTool):
    id = "instaloader"
    name = "Instaloader"
    binary = "instaloader-check"
    description = (
        "Reads the public Instagram profile (name, bio, link, counters) and the metadata of its "
        "latest posts: captions, dates, tagged and mentioned accounts, hashtags and places."
    )
    accepts = ("username",)
    homepage = "https://github.com/instaloader/instaloader"
    options = (
        Option(
            "posts",
            "Posts to read",
            "select",
            "12",
            (
                ("0", "Profile only"),
                ("12", "Latest 12"),
                ("50", "Latest 50"),
                ("200", "Latest 200 (slow)"),
            ),
            help="Every post is one request to Instagram: many posts without a session quickly hit its rate limit.",
        ),
    )

    async def run(self, ctx, target, options):
        # A username that cannot exist on Instagram is an answer, not an error (the other tools go on).
        if not _IG_USERNAME.match(target.lstrip("@").lower()):
            ctx.log("[i] Instagram usernames use only letters, numbers, dots and underscores (at most 30): nothing to look up.")
            ctx.set_summary("Not a valid Instagram username")
            return
        await super().run(ctx, target, options)

    def command(self, ctx, target, options):
        return [target.lstrip("@").lower(), options["posts"]]

    def env(self, ctx):
        # Instaloader keeps its cache under HOME/.config: the job folder, deleted at the end.
        return {"HOME": str(ctx.workdir), "XDG_CONFIG_HOME": str(ctx.workdir)}

    def new_state(self):
        return {
            "profile": None,
            "posts": 0,
            "error": None,
            "notes": [],
            "people": Counter(),
            "tagged": Counter(),
            "mentioned": Counter(),
            "tags": Counter(),
            "places": {},
            "place_count": Counter(),
            "dates": [],
        }

    def log_line(self, line):
        row = _load(line)
        if row is None:
            return line
        kind = row.get("type")
        if kind == "profile":
            return f"[+] Profile @{row.get('username')}: {_num(row.get('followers'))} followers, {_num(row.get('posts'))} posts"
        if kind == "post":
            return f"[+] Post {row.get('shortcode')} ({row.get('date') or 'no date'})"
        if kind == "login":
            return f"[i] Logged in as @{row.get('user')}" if row.get("ok") else f"[!] Instagram session not used: {row.get('message')}"
        if kind in ("error", "note"):
            return f"[!] {row.get('code')}: {row.get('message')}"
        if kind == "done":
            return f"[i] Done: {row.get('posts')} posts read"
        return line

    def parse_line(self, ctx, line, state):
        row = _load(line)
        if row is None:
            return
        kind = row.get("type")
        if kind == "error":
            state["error"] = row
        elif kind == "note":
            state["notes"].append(row)
        elif kind == "profile":
            state["profile"] = row
            for label, value, url, group in profile_findings(row):
                ctx.finding(label, value=value, url=url, group=group)
            for u in row.get("bio_mentions") or []:
                state["mentioned"][u.lower()] += 0  # listed even with no post
            for t in row.get("bio_hashtags") or []:
                state["tags"][t.lower()] += 0
        elif kind == "post":
            state["posts"] += 1
            label, value, url, group = post_finding(row)
            ctx.finding(label, value=value, url=url, group=group)
            if row.get("date"):
                state["dates"].append(row["date"])
            for u in set(x.lower() for x in row.get("tagged") or []):
                state["tagged"][u] += 1
            for u in set(x.lower() for x in row.get("mentions") or []):
                state["mentioned"][u] += 1
            for t in set(x.lower() for x in row.get("hashtags") or []):
                state["tags"][t] += 1
            loc = row.get("location")
            if loc and loc.get("name"):
                key = str(loc.get("id") or loc["name"])
                state["places"].setdefault(key, loc)
                state["place_count"][key] += 1

    def _aggregates(self, ctx, state, owner: str):
        people = set(state["tagged"]) | set(state["mentioned"])
        people.discard(owner)
        ranked = sorted(people, key=lambda u: (-(state["tagged"][u] + state["mentioned"][u]), u))
        for u in ranked[:TOP_PEOPLE]:
            if not _IG_USERNAME.match(u):
                continue
            bits = [f"username: {u}"]
            if state["tagged"][u]:
                bits.append(f"tagged in {_times(state['tagged'][u])}")
            if state["mentioned"][u]:
                bits.append(f"mentioned in {_times(state['mentioned'][u])}")
            elif u in state["mentioned"]:
                bits.append("mentioned in the bio")
            ctx.finding("@" + u, value="; ".join(bits), url=f"{IG}/{u}/", group=GROUP_PEOPLE)
        tags = sorted(state["tags"], key=lambda t: (-state["tags"][t], t))
        for t in tags[:TOP_TAGS]:
            n = state["tags"][t]
            ctx.finding("#" + t, value=f"in {_times(n)}" if n else "in the bio", url=f"{IG}/explore/tags/{quote(t)}/", group=GROUP_TAGS)
        for key, n in state["place_count"].most_common():
            loc = state["places"][key]
            coords = f"; coordinates: {loc['lat']}, {loc['lng']}" if loc.get("lat") is not None and loc.get("lng") is not None else ""
            ctx.finding(loc["name"], value=f"{_times(n)}{coords}", url=place_url(loc), group=GROUP_PLACES)

    async def after(self, ctx, code, state, target, options):
        p = state["profile"]
        if p is None:
            err = state["error"] or {}
            if err.get("code") == "not_found":
                ctx.set_summary("No Instagram profile with this username")
                return
            text = ERROR_TEXT.get(err.get("code"))
            if err.get("code") == "connection":
                text = f"{text}: {err.get('message', '')[:160]}"
            if text:
                raise ToolError(text)
            if err.get("message"):
                raise ToolError(f"Instaloader could not read the profile: {err['message'][:200]}")
            raise ToolError(f"Instaloader exited with an error (code {code}). Open the log for details.")
        self._aggregates(ctx, state, (p.get("username") or "").lower())

        summary = [f"{_num(p.get('followers'))} followers"]
        n = state["posts"]
        if options.get("posts") != "0":
            summary.append(f"{n} posts read" if n != 1 else "1 post read")
            if state["dates"]:
                summary.append(f"from {min(state['dates'])[:10]} to {max(state['dates'])[:10]}")
        if p.get("is_private"):
            summary.append("private")
        for note in state["notes"]:
            text = NOTE_TEXT.get(note.get("code")) or f"The posts could not be read: {str(note.get('message'))[:200]}"
            ctx.log(f"[i] {text}")
            if note.get("code") == "private":
                continue
            summary.append("stopped early" if n else "posts not readable")
        ctx.set_summary("@" + str(p.get("username")) + ": " + ", ".join(summary))


def _load(line: str) -> dict | None:
    if not line.startswith("{"):
        return None
    try:
        row = json.loads(line)
    except ValueError:
        return None
    return row if isinstance(row, dict) else None
