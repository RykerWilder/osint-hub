"""Reads what Google makes public about an email address with GHunt and prints one JSON object per line.

Usage: ghunt_check.py <email> <max calendar events>      (e.g. name@gmail.com 10; 0 = no events)

It does not run the `ghunt email` command (its text output is for people, and its --json option
breaks in some versions) but calls GHunt's Python modules directly, so the output does not depend
on GHunt's text format. Lines printed:

  {"type": "login", "ok": true, "source": "env"|"file"}      the Google session in use
  {"type": "profile", ...}                                   the Google account
  {"type": "games", ...}                                     the Play Games profile, if any
  {"type": "maps", ...}                                      the Google Maps contributions
  {"type": "calendar", ...}                                  the public Google Calendar, if any
  {"type": "event", ...}                                     one per calendar event, newest first
  {"type": "note", "code": "...", "message": "..."}          one section could not be read
  {"type": "error", "code": "...", "message": "..."}         the account could not be read
  {"type": "done"}

GHunt needs a logged-in Google account (best a secondary one). The session is read from:
  1. GHUNT_CREDS: the content of GHunt's credentials file (the base64 text of creds.m);
  2. otherwise the file written by `ghunt-login` (`docker compose exec -it backend ghunt-login`),
     under GHUNT_HOME (/data/ghunt by default, kept in the data volume).
It must be run with the Python in which GHunt is installed.
"""
import asyncio
import base64
import contextlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from ghunt import errors as gerr
from ghunt.apis.peoplepa import PeoplePaHttp
from ghunt.apis.playgames import PlayGames
from ghunt.helpers import auth, gmaps, playgames
from ghunt.helpers import calendar as gcalendar
from ghunt.helpers.knowledge import get_user_type_definition
from ghunt.helpers.utils import get_httpx_client
from ghunt.objects.base import GHuntCreds

EMAIL = re.compile(r"^[^\s@]{1,64}@[^\s@]{1,253}$")
MAX_EVENTS = 200
TEXT_MAX = 300
OUT = sys.stdout  # the JSON lines always go here, also while GHunt's own prints are sent to stderr


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False, default=str), file=OUT, flush=True)


@contextlib.contextmanager
def quiet():
    """GHunt prints progress for people on stdout: here it goes to stderr, so stdout carries only JSON."""
    with contextlib.redirect_stdout(sys.stderr):
        yield


def creds_file() -> Path:
    home = Path(os.environ.get("GHUNT_HOME") or "/data/ghunt")
    return home / ".malfrats" / "ghunt" / "creds.m"


def load_creds(workdir: Path):
    """Returns (GHuntCreds, source) or (None, error code)."""
    raw = (os.environ.get("GHUNT_CREDS") or "").strip().strip('"\'')
    if raw:
        # A copy in the job folder: GHunt rewrites the file when it refreshes the cookies.
        path = workdir / "creds.m"
        try:
            json.loads(base64.b64decode(raw))
        except ValueError:
            return None, "bad_creds"
        path.write_text(raw, encoding="utf-8")
        source = "env"
    else:
        path = creds_file()
        if not path.is_file():
            return None, "no_session"
        source = "file"
    creds = GHuntCreds(str(path))
    try:
        with quiet():
            creds.load_creds(silent=True)
    except gerr.GHuntInvalidSession:
        return None, "bad_creds"
    return creds, source


def _iso(dt):
    if not dt:
        return None
    if isinstance(dt, datetime):
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt.strftime("%Y-%m-%d %H:%M UTC")
    return str(dt)


def _short(text, limit=TEXT_MAX):
    t = " ".join(str(text or "").split())
    return t if len(t) <= limit else t[: limit - 1] + "…"


def _user_type(t):
    try:
        return get_user_type_definition(t)
    except Exception:
        return ""


def profile_data(person, email):
    c = "PROFILE"
    photo = person.profilePhotos.get(c)
    cover = person.coverPhotos.get(c)
    src = person.sourceIds.get(c)
    info = person.profileInfos.get(c)
    apps = person.inAppReachability.get(c)
    ext = person.extendedData
    return {
        "type": "profile",
        "gaia_id": person.personId,
        "email": person.emails[c].value if c in person.emails else email,
        "last_edit": _iso(src.lastUpdated) if src else None,
        "photo": None if not photo else {"url": photo.url, "default": bool(photo.isDefault)},
        "cover": None if not cover else {"url": cover.url, "default": bool(cover.isDefault)},
        "user_types": [{"type": t, "definition": _user_type(t)} for t in (info.userTypes if info else [])],
        "entity_type": getattr(ext.dynamiteData, "entityType", None),
        "customer_id": getattr(ext.dynamiteData, "customerId", None) or None,
        "enterprise": bool(getattr(ext.gplusData, "isEntrepriseUser", False)),
        "services": list(apps.apps) if apps else [],
        "containers": sorted(person.sourceIds.keys()),
    }


async def games_data(creds, client, email):
    results = await playgames.search_player(creds, client, email)
    if not results:
        return {"type": "games", "found": False}
    p = results[0]
    row = {"type": "games", "found": True, "name": p.name, "id": p.id, "avatar": p.avatar_url}
    try:
        found, prof = await PlayGames(creds).get_profile(client, p.id)
    except Exception:  # the search result alone is still worth showing
        found, prof = False, None
    if found and prof is not None:
        visible = bool(prof.profile_settings.profile_visible)
        row["visible"] = visible
        if visible:
            row["gamertag"] = prof.gamertag or None
            row["title"] = prof.title or None
            row["level"] = getattr(prof.experience_info.current_level, "level", None)
            row["achievements"] = prof.experience_info.total_unlocked_achievements
            if prof.last_played_app.app_name:
                row["last_game"] = prof.last_played_app.app_name
                row["last_played"] = _iso(prof.last_played_app.timestamp_millis)
    return row


async def maps_data(client, gaia_id):
    status, stats = await gmaps.get_reviews(client, gaia_id)
    return {
        "type": "maps",
        "status": status or "ok",
        "stats": {str(k): v for k, v in (stats or {}).items() if v},
        "url": f"https://www.google.com/maps/contrib/{gaia_id}/reviews",
    }


def _duration(start, end):
    if isinstance(start, datetime) and isinstance(end, datetime):
        return max(0, int((end - start).total_seconds() // 60))
    return None


async def calendar_data(creds, client, email, max_events, display_names):
    found, cal, events = await gcalendar.fetch_all(creds, client, email)
    if not found:
        emit({"type": "calendar", "found": False})
        return
    items = list(events.items) if events else []
    names = sorted({
        e.creator.display_name
        for e in items
        if e.creator.email == email and e.creator.display_name and e.creator.display_name not in display_names
    })
    emit({
        "type": "calendar",
        "found": True,
        "id": cal.id,
        "summary": cal.summary if cal.summary != cal.id else None,
        "time_zone": cal.time_zone,
        "events": len(items),
        "names": names,
        "ics": f"https://calendar.google.com/calendar/ical/{email}/public/basic.ics",
    })
    for e in list(reversed(items))[:max_events]:
        emit({
            "type": "event",
            "summary": _short(e.summary, 200) or None,
            "start": _iso(e.start.date_time),
            "minutes": _duration(e.start.date_time, e.end.date_time),
            "location": _short(e.location, 200) or None,
            "description": _short(e.description) or None,
            "link": e.html_link or None,
        })


# Errors that mean the Google session is missing a piece, expired or was revoked
SESSION_ERRORS = tuple(
    getattr(gerr, n) for n in (
        "GHuntInvalidSession", "GHuntLoginError", "GHuntInsufficientCreds", "GHuntCredsNotLoaded",
        "GHuntAndroidAppOAuth2Error", "GHuntAndroidMasterAuthError", "GHuntOSIDAuthError", "GHuntNotAuthenticated",
    ) if hasattr(gerr, n)
)


def code_of(exc):
    if isinstance(exc, SESSION_ERRORS):
        return "session_invalid"
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    if "429" in text or "sorry/index" in text or "rate" in text:
        return "rate_limited"
    if any(k in name for k in ("connect", "timeout", "network")):
        return "connection"
    return "error"


async def section(code, coro):
    """Runs one optional part: a failure there is a note, the rest goes on."""
    try:
        with quiet():
            row = await coro
        if row:
            emit(row)
    except (Exception, SystemExit) as exc:  # GHunt calls exit() on some answers
        emit({"type": "note", "code": code, "message": _short(exc, 200) or type(exc).__name__})


async def run(email, max_events, workdir):
    creds, source = load_creds(workdir)
    if creds is None:
        emit({"type": "error", "code": source, "message": "no usable Google session"})
        return
    client = get_httpx_client()
    try:
        try:
            with quiet():
                await auth.check_and_gen(client, creds)
        except (Exception, SystemExit) as exc:
            emit({"type": "error", "code": "session_invalid", "message": _short(exc, 200)})
            return
        emit({"type": "login", "ok": True, "source": source})

        try:
            with quiet():
                found, person = await PeoplePaHttp(creds).people_lookup(client, email, params_template="max_details")
        except (Exception, SystemExit) as exc:
            emit({"type": "error", "code": code_of(exc), "message": _short(exc, 200) or type(exc).__name__})
            return
        if not found:
            emit({"type": "error", "code": "not_found", "message": "no Google account with this address"})
            return
        if "PROFILE" not in person.sourceIds:
            emit({"type": "error", "code": "not_public", "message": "the address does not match a public Google account"})
            return
        profile = profile_data(person, email)
        emit(profile)

        await section("games", games_data(creds, client, email))
        if profile["gaia_id"]:
            await section("maps", maps_data(client, profile["gaia_id"]))
        names = {n.fullname for n in person.names.values() if getattr(n, "fullname", "")}
        await section("calendar", calendar_data(creds, client, email, max_events, names))
    finally:
        with contextlib.suppress(Exception):
            await client.aclose()


def main():
    if len(sys.argv) != 3 or not EMAIL.match(sys.argv[1]) or not sys.argv[2].isdigit():
        print("usage: ghunt_check.py <email> <max calendar events>", file=sys.stderr)
        return 2
    workdir = Path(os.environ.get("GHUNT_WORKDIR") or tempfile.mkdtemp(prefix="ghunt-"))
    asyncio.run(run(sys.argv[1].lower(), min(int(sys.argv[2]), MAX_EVENTS), workdir))
    emit({"type": "done"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
