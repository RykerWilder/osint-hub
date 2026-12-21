"""Toutatis: the data of an Instagram account, including the contacts that Instagram half-hides.

It does not run the `toutatis` command (text for people) but the small `toutatis-check` script,
which calls Toutatis' two functions and prints one JSON object per line:

- the account data seen by Instagram's app (with the public email and phone of business accounts),
  which needs INSTAGRAM_SESSIONID, the same session used by Instaloader;
- the masked email and phone tied to the account (e.g. j***e@g***.com, +39 *** ****67), the ones
  Instagram shows when you recover the password. No reset message is sent. It works without a session.
"""
from __future__ import annotations

import json
import re

from .base import CliTool, ToolError

IG = "https://www.instagram.com"
_IG_USERNAME = re.compile(r"^[a-z0-9._]{1,30}$")
GROUP_PROFILE = "Highlights"
GROUP_CONTACTS = "Contacts"
GROUP_ACCOUNT = "Profiles"

NOTE_TEXT = {
    "no_session": "Without INSTAGRAM_SESSIONID only the masked email and phone can be read, when Instagram shows them: set it in the .env file for the account data (see the README).",
    "session_invalid": "Instagram did not accept INSTAGRAM_SESSIONID (expired or logged out): only the masked email and phone are read.",
    "rate_limited": "Instagram is limiting the requests from this network: try again later.",
    "no_lookup": "Instagram did not show a masked email or phone for this account (not every account has them, and Instagram may hide them from requests without a session).",
    "connection": "Instagram could not be reached",
}


def _num(n) -> str:
    return f"{n:,}".replace(",", ".") if isinstance(n, int) else "?"


def _flatten(text: str, limit: int = 600) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= limit else t[: limit - 1] + "…"


def format_phone(code: str | None, number: str | None) -> str | None:
    """'+39 333 123 4567 (IT)' from Instagram's country code and number; the raw digits if unknown."""
    if not number:
        return None
    raw = f"+{code} {number}" if code and not str(number).startswith("+") else str(number)
    try:
        import phonenumbers

        pn = phonenumbers.parse(raw, None)
        region = phonenumbers.region_code_for_number(pn)
        text = phonenumbers.format_number(pn, phonenumbers.PhoneNumberFormat.INTERNATIONAL)
        return f"{text} ({region})" if region else text
    except Exception:
        return raw


def profile_findings(p: dict) -> list[tuple[str, str | None, str | None, str]]:
    """(label, value, url, group) for the account data."""
    user = p.get("username") or ""
    url = f"{IG}/{user}/"
    hl = GROUP_PROFILE
    out: list[tuple[str, str | None, str | None, str]] = []
    flags = [w for w, on in (("private", p.get("is_private")), ("verified", p.get("is_verified")), ("business", p.get("is_business"))) if on]
    if p.get("full_name"):
        out.append(("Full name", p["full_name"], None, hl))
    out.append(("Username", user, url, hl))
    if p.get("userid"):
        out.append(("User ID", str(p["userid"]), None, hl))
    out.append(("Followers", _num(p.get("followers")), None, hl))
    out.append(("Following", _num(p.get("following")), None, hl))
    out.append(("Posts", _num(p.get("posts")), None, hl))
    out.append(("Account", ", ".join(flags) if flags else "public", None, hl))
    if p.get("category"):
        out.append(("Category", str(p["category"]), None, hl))
    extra = [w for w, on in (("WhatsApp linked", p.get("whatsapp_linked")), ("memorial account", p.get("memorialized")), ("new to Instagram", p.get("new_user"))) if on]
    if extra:
        out.append(("Other", ", ".join(extra), None, hl))
    if p.get("external_url"):
        out.append(("Link in bio", str(p["external_url"]), str(p["external_url"]), hl))
    if p.get("biography"):
        out.append(("Biography", _flatten(p["biography"]), None, hl))
    if p.get("profile_pic"):
        out.append(("Profile picture", "full size (the link expires after some days)", str(p["profile_pic"]), hl))

    c = GROUP_CONTACTS
    if p.get("public_email"):
        out.append(("Public email", str(p["public_email"]), None, c))
    if phone := format_phone(p.get("phone_country_code"), p.get("public_phone")):
        out.append(("Public phone", phone, None, c))
    place = ", ".join(x for x in (p.get("address"), p.get("city")) if x)
    if place:
        out.append(("Address", place, None, c))

    summary = [f"username: {user}"]
    if p.get("full_name"):
        summary.append(f"full name: {p['full_name']}")
    if p.get("userid"):
        summary.append(f"user id: {p['userid']}")
    if p.get("public_email"):
        summary.append(f"email: {p['public_email']}")
    # One "account" row: in an analysis it links Instagram to the other data of the target.
    out.append(("Instagram", "; ".join(summary), url, GROUP_ACCOUNT))
    return out


def lookup_findings(row: dict) -> list[tuple[str, str | None, str | None, str]]:
    out: list[tuple[str, str | None, str | None, str]] = []
    if row.get("obfuscated_email"):
        out.append(("Masked email", str(row["obfuscated_email"]), None, GROUP_CONTACTS))
    if row.get("obfuscated_phone"):
        out.append(("Masked phone", str(row["obfuscated_phone"]), None, GROUP_CONTACTS))
    return out


class Toutatis(CliTool):
    id = "toutatis"
    name = "Toutatis"
    binary = "toutatis-check"
    description = (
        "Reads an Instagram account: user ID, counters, public email and phone of business accounts, "
        "and the masked email and phone tied to it (as shown by password recovery, without sending anything)."
    )
    accepts = ("username",)
    homepage = "https://github.com/megadose/toutatis"

    async def run(self, ctx, target, options):
        # A username that cannot exist on Instagram is an answer, not an error (the other tools go on).
        if not _IG_USERNAME.match(target.lstrip("@").lower()):
            ctx.log("[i] Instagram usernames use only letters, numbers, dots and underscores (at most 30): nothing to look up.")
            ctx.set_summary("Not a valid Instagram username")
            return
        await super().run(ctx, target, options)

    def command(self, ctx, target, options):
        return [target.lstrip("@").lower()]

    def new_state(self):
        return {"profile": None, "lookup": None, "notes": [], "error": None}

    def log_line(self, line):
        row = _load(line)
        if row is None:
            return line
        kind = row.get("type")
        if kind == "profile":
            return f"[+] Account @{row.get('username')}: {_num(row.get('followers'))} followers, user ID {row.get('userid')}"
        if kind == "lookup":
            found = [x for x, k in (("email", "obfuscated_email"), ("phone", "obfuscated_phone")) if row.get(k)]
            return "[+] Masked " + " and ".join(found) + " found" if found else "[-] No masked email or phone"
        if kind == "note" and row.get("code") == "no_lookup":
            extra = f" (status: {row['status']}; fields: {row.get('fields')})" if row.get("status") or row.get("fields") else ""
            return f"[-] No masked email or phone: {row.get('message')}{extra}"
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
        elif kind == "lookup":
            state["lookup"] = row
            found = lookup_findings(row)
        for label, value, url, group in found:
            ctx.finding(label, value=value, url=url, group=group)

    async def after(self, ctx, code, state, target, options):
        err = state["error"] or {}
        if err.get("code") == "not_found":
            ctx.set_summary("No Instagram profile with this username")
            return
        p, lk = state["profile"], state["lookup"] or {}
        for note in state["notes"]:
            text = NOTE_TEXT.get(note.get("code")) or f"Instagram answered: {str(note.get('message'))[:200]}"
            if note.get("code") == "connection":
                text = f"{text}: {str(note.get('message'))[:160]}"
            ctx.log(f"[i] {text}")
        masked = [x for x, k in (("email", "obfuscated_email"), ("phone", "obfuscated_phone")) if lk.get(k)]
        if p is None and not masked:
            # A real failure (network, rate limit, unexpected answer) is an error; "nothing to show" is not.
            failure = next((n for n in state["notes"] if n.get("code") not in ("no_session", "no_lookup", "session_invalid")), None)
            if failure:
                text = NOTE_TEXT.get(failure.get("code")) or f"Toutatis could not read the account: {str(failure.get('message'))[:200]}"
                if failure.get("code") == "connection":
                    text = f"{text}: {str(failure.get('message'))[:160]}"
                raise ToolError(text)
            codes = {n.get("code") for n in state["notes"]}
            if "no_session" in codes:
                ctx.set_summary("No masked contacts shown; set INSTAGRAM_SESSIONID for the account data")
            elif "session_invalid" in codes:
                ctx.set_summary("No masked contacts shown; INSTAGRAM_SESSIONID was not accepted")
            else:
                ctx.set_summary("No data from Instagram")
            return

        parts = []
        if p is not None:
            parts.append(f"@{p.get('username')}: {_num(p.get('followers'))} followers")
            public = [x for x, k in (("email", "public_email"), ("phone", "public_phone")) if p.get(k)]
            if public:
                parts.append("public " + " and ".join(public))
        else:
            parts.append("account data not read (session)")
        if masked:
            parts.append("masked " + " and ".join(masked))
        ctx.set_summary(", ".join(parts))


def _load(line: str) -> dict | None:
    if not line.startswith("{"):
        return None
    try:
        row = json.loads(line)
    except ValueError:
        return None
    return row if isinstance(row, dict) else None
