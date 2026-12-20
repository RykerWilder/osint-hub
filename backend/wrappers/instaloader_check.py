"""Reads the public data of an Instagram profile with Instaloader and prints one JSON object per line.

Usage: instaloader_check.py <username> <max posts>      (e.g. natgeo 12; 0 = profile only)

Nothing is downloaded: only the metadata (profile, posts, hashtags, mentions, tagged accounts,
places) is read through Instaloader's Python interface, so the output does not depend on its
text format. Lines printed:

  {"type": "login", "ok": true|false, "user": "..."}         only when a session is set
  {"type": "profile", ...}                                   the profile
  {"type": "post", ...}                                      one per post, newest first
  {"type": "note", "code": "...", "message": "..."}          posts not readable (private, login...)
  {"type": "error", "code": "...", "message": "..."}         the profile could not be read
  {"type": "done", "posts": N}

Optional login: INSTAGRAM_SESSIONID (the value of the "sessionid" cookie of an Instagram account
logged in on the browser, best a secondary one). Without it only what a logged-out visitor sees is read, and Instagram limits
anonymous requests much sooner. It must be run with the Python in which Instaloader is installed.
"""
import json
import os
import re
import secrets
import sys

import instaloader
from instaloader import exceptions as ex

USERNAME = re.compile(r"^[A-Za-z0-9._]{1,30}$")
MAX_POSTS = 500
CAPTION_MAX = 600


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False, default=str), flush=True)


class NoWaitRateController(instaloader.RateController):
    """Instaloader waits (even for hours) when Instagram answers 429: here the run stops at once instead."""

    def handle_429(self, query_type):
        raise ex.TooManyRequestsException("429 Too Many Requests")


def make_loader():
    return instaloader.Instaloader(
        quiet=True,
        download_pictures=False,
        download_videos=False,
        download_video_thumbnails=False,
        download_geotags=False,
        download_comments=False,
        save_metadata=False,
        compress_json=False,
        max_connection_attempts=2,
        request_timeout=30.0,
        rate_controller=lambda ctx: NoWaitRateController(ctx),
        iphone_support=False,
    )


def login(loader):
    """Uses the session cookie, if one is set. Returns the account name, or None (anonymous)."""
    sid = (os.environ.get("INSTAGRAM_SESSIONID") or "").strip()
    if not sid:
        return None
    # The cookie starts with the account's numeric id ("12345%3A..."): Instaloader wants it as ds_user_id.
    cookies = {"sessionid": sid, "csrftoken": secrets.token_hex(16)}
    uid = re.split(r"%3A|:", sid, maxsplit=1)[0]
    if uid.isdigit():
        cookies["ds_user_id"] = uid
    try:
        loader.load_session("", cookies)
        user = loader.test_login()
    except Exception as exc:  # a bad cookie must not stop an anonymous run
        emit({"type": "login", "ok": False, "message": str(exc)[:200]})
        return None
    if not user:
        emit({"type": "login", "ok": False, "message": "the session is expired or not valid"})
        return None
    loader.context.username = user
    emit({"type": "login", "ok": True, "user": user})
    return user


def _safe(fn, default=None):
    """Instaloader properties can fetch more data: a failure there must not lose the rest."""
    try:
        return fn()
    except (KeyError, TypeError, ValueError, AttributeError, ex.InstaloaderException):
        return default


def profile_data(p):
    return {
        "type": "profile",
        "username": p.username,
        "userid": _safe(lambda: p.userid),
        "full_name": _safe(lambda: p.full_name, ""),
        "biography": _safe(lambda: p.biography, ""),
        "bio_hashtags": _safe(lambda: p.biography_hashtags, []),
        "bio_mentions": _safe(lambda: p.biography_mentions, []),
        "external_url": _safe(lambda: p.external_url),
        "followers": _safe(lambda: p.followers),
        "followees": _safe(lambda: p.followees),
        "posts": _safe(lambda: p.mediacount),
        "is_private": _safe(lambda: p.is_private),
        "is_verified": _safe(lambda: p.is_verified),
        "is_business": _safe(lambda: p.is_business_account),
        "business_category": _safe(lambda: p.business_category_name),
        "profile_pic_url": _safe(lambda: p.profile_pic_url),
    }


def post_data(post, logged_in):
    caption = _safe(lambda: post.caption, "") or ""
    loc = _safe(lambda: post.location) if logged_in else None
    date = _safe(lambda: post.date_utc)
    kind = {"GraphImage": "photo", "GraphVideo": "video", "GraphSidecar": "carousel"}.get(_safe(lambda: post.typename, ""), "post")
    return {
        "type": "post",
        "shortcode": post.shortcode,
        "date": date.strftime("%Y-%m-%d %H:%M UTC") if date else None,
        "kind": kind,
        "caption": caption[:CAPTION_MAX],
        "likes": _safe(lambda: post.likes),
        "comments": _safe(lambda: post.comments),
        "views": _safe(lambda: post.video_view_count) if kind == "video" else None,
        "hashtags": _safe(lambda: post.caption_hashtags, []),
        "mentions": _safe(lambda: post.caption_mentions, []),
        "tagged": _safe(lambda: post.tagged_users, []),
        "pinned": _safe(lambda: post.is_pinned, False),
        "sponsored": _safe(lambda: post.is_sponsored, False),
        "accessibility": (_safe(lambda: post.accessibility_caption, "") or "")[:300],
        "location": None if not loc else {"id": loc.id, "name": loc.name, "slug": loc.slug, "lat": loc.lat, "lng": loc.lng},
    }


ERRORS = (
    (ex.ProfileNotExistsException, "not_found"),
    (ex.TooManyRequestsException, "rate_limited"),
    (ex.LoginRequiredException, "login_required"),
    (ex.PrivateProfileNotFollowedException, "private"),
    (ex.QueryReturnedForbiddenException, "blocked"),
    (ex.ConnectionException, "connection"),
)


def code_of(exc):
    for cls, code in ERRORS:
        if isinstance(exc, cls):
            return code
    text = str(exc).lower()
    if "429" in text or "please wait a few minutes" in text:
        return "rate_limited"
    if "401" in text or "login" in text:
        return "login_required"
    return "error"


def run(username, max_posts):
    loader = make_loader()
    me = login(loader)
    if me is None:
        loader = make_loader()  # a session that did not work is dropped: anonymous run
    try:
        profile = instaloader.Profile.from_username(loader.context, username)
    except Exception as exc:
        emit({"type": "error", "code": code_of(exc), "message": str(exc)[:300]})
        return 0
    info = profile_data(profile)
    emit(info)

    count = 0
    if max_posts <= 0 or not info.get("posts"):
        return count
    try:
        for post in profile.get_posts():
            emit(post_data(post, me is not None))
            count += 1
            if count >= max_posts:
                break
    except Exception as exc:
        code = code_of(exc)
        if info.get("is_private") and code in ("login_required", "private", "error"):
            code = "private"
        emit({"type": "note", "code": code, "message": str(exc)[:300], "read": count})
    return count


def main():
    if len(sys.argv) != 3 or not USERNAME.match(sys.argv[1]) or not sys.argv[2].isdigit():
        print("usage: instaloader_check.py <username> <max posts>", file=sys.stderr)
        return 2
    n = run(sys.argv[1].lower(), min(int(sys.argv[2]), MAX_POSTS))
    emit({"type": "done", "posts": n})
    return 0


if __name__ == "__main__":
    sys.exit(main())
