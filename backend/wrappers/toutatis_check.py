"""Reads an Instagram account with Toutatis and prints one JSON object per line.

Usage: toutatis_check.py <username>

It does not run the `toutatis` command (text for people, which stops at the first error) but calls
its two functions directly:

  getInfo          the account data that Instagram's app shows, including the public email and
                   phone of business accounts; it needs INSTAGRAM_SESSIONID
  advanced_lookup  the masked email and phone tied to the account (the ones Instagram shows when
                   you recover the password: no reset message is sent); it works without a session

Lines printed:

  {"type": "profile", ...}                                   the account data
  {"type": "lookup", ...}                                    the masked email and phone
  {"type": "note", "code": "...", "message": "..."}          one of the two parts could not be read
  {"type": "error", "code": "not_found", ...}                no account with this username
  {"type": "done"}

It must be run with the Python in which Toutatis is installed.
"""
import functools
import json
import os
import re
import sys

import requests
from toutatis import core

USERNAME = re.compile(r"^[A-Za-z0-9._]{1,30}$")
TIMEOUT = 30
BIO_MAX = 1000


class _Requests:
    """Toutatis calls requests without a timeout: a hung connection would stop the tool until TOOL_TIMEOUT."""

    get = functools.partial(requests.get, timeout=TIMEOUT)
    post = functools.partial(requests.post, timeout=TIMEOUT)


core.requests = _Requests


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False, default=str), flush=True)


def _code(exc):
    if isinstance(exc, requests.exceptions.RequestException):
        return "connection"
    text = str(exc).lower()
    if "rate" in text or "429" in text:
        return "rate_limited"
    return "error"


def profile(username, session):
    try:
        res = core.getInfo(username, session)
    except (KeyError, TypeError):
        # Instagram answered without the account data: the session is expired or not valid.
        return {"type": "note", "code": "session_invalid", "message": "Instagram did not accept the session"}
    except ValueError:
        return {"type": "note", "code": "rate_limited", "message": "Instagram did not answer with data (rate limit)"}
    except Exception as exc:
        return {"type": "note", "code": _code(exc), "message": str(exc)[:200]}
    err = (res or {}).get("error")
    if err:
        if "not found" in str(err).lower():
            return {"type": "error", "code": "not_found", "message": "no Instagram account with this username"}
        return {"type": "note", "code": "rate_limited" if "rate" in str(err).lower() else "error", "message": str(err)[:200]}
    u = res.get("user") or {}
    pic = (u.get("hd_profile_pic_url_info") or {}).get("url") or u.get("profile_pic_url")
    return {
        "type": "profile",
        "username": u.get("username") or username,
        "userid": str(u.get("userID") or u.get("pk") or "") or None,
        "full_name": u.get("full_name") or "",
        "biography": (u.get("biography") or "")[:BIO_MAX],
        "external_url": u.get("external_url") or None,
        "followers": u.get("follower_count"),
        "following": u.get("following_count"),
        "posts": u.get("media_count"),
        "igtv": u.get("total_igtv_videos"),
        "is_private": u.get("is_private"),
        "is_verified": u.get("is_verified"),
        "is_business": u.get("is_business"),
        "category": u.get("category") or None,
        "whatsapp_linked": u.get("is_whatsapp_linked"),
        "memorialized": u.get("is_memorialized"),
        "new_user": u.get("is_new_to_instagram"),
        "public_email": u.get("public_email") or None,
        "public_phone": str(u.get("public_phone_number") or "") or None,
        "phone_country_code": str(u.get("public_phone_country_code") or "") or None,
        "city": u.get("city_name") or None,
        "address": u.get("address_street") or None,
        "profile_pic": pic or None,
    }


def lookup(username):
    try:
        res = core.advanced_lookup(username)
    except Exception as exc:
        return {"type": "note", "code": _code(exc), "message": str(exc)[:200], "part": "lookup"}
    if res.get("error"):
        return {"type": "note", "code": "rate_limited", "message": "Instagram is limiting the lookup requests", "part": "lookup"}
    data = res.get("user")
    if not isinstance(data, dict):
        return {"type": "note", "code": "no_lookup", "message": f"unexpected answer ({type(data).__name__})", "part": "lookup"}
    # The masked contacts are at the top of the answer; some answers carry them inside "user" too.
    inner = data.get("user") if isinstance(data.get("user"), dict) else {}
    email = data.get("obfuscated_email") or inner.get("obfuscated_email")
    phone = data.get("obfuscated_phone") or inner.get("obfuscated_phone")
    if not (email or phone):
        # Nothing to show: say what Instagram answered (status, message and field names, no values),
        # so an answer that changed format can be recognised from the log.
        msg = str(data.get("message") or "").strip()
        fields = ", ".join(sorted(str(k) for k in data)[:25]) or "none"
        return {
            "type": "note",
            "code": "no_lookup",
            "message": msg[:200] or "no masked email or phone in the answer",
            "status": str(data.get("status") or "")[:20] or None,
            "fields": fields,
            "part": "lookup",
        }
    return {
        "type": "lookup",
        "obfuscated_email": email or None,
        "obfuscated_phone": str(phone or "") or None,
        "has_valid_phone": data.get("has_valid_phone"),
        "whatsapp": data.get("can_wa_reset"),
    }


def main():
    if len(sys.argv) != 2 or not USERNAME.match(sys.argv[1]):
        print("usage: toutatis_check.py <username>", file=sys.stderr)
        return 2
    username = sys.argv[1].lower()
    session = (os.environ.get("INSTAGRAM_SESSIONID") or "").strip()
    if session:
        row = profile(username, session)
    else:
        row = {"type": "note", "code": "no_session", "message": "INSTAGRAM_SESSIONID is not set"}
    emit(row)
    if row.get("type") != "error":
        emit(lookup(username))
    emit({"type": "done"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
