"""Fake Toutatis: the two functions the wrapper uses, with canned accounts (no network).

  acme.shop    business account with public email and phone; masked email and phone
  quiet.user   personal account; Instagram shows no masked contacts
  busy.user    the account data hits the rate limit; the lookup works
  open.user    the lookup answers "ok" with no masked contacts
  deep.user    the lookup has the masked email inside "user"
  ghost        does not exist

The session "123%3Agood" works; any other session gets an answer without the account data.
"""
import requests  # the wrapper replaces this with a version that has a timeout

ACCOUNTS = {
    "acme.shop": {
        "username": "acme.shop", "full_name": "Acme Shop", "biography": "Handmade in Milano\ninfo@acme.example",
        "external_url": "https://acme.example/shop", "follower_count": 12345, "following_count": 321, "media_count": 87,
        "total_igtv_videos": 0, "is_private": False, "is_verified": True, "is_business": True, "category": "Shopping & retail",
        "is_whatsapp_linked": True, "is_memorialized": False, "is_new_to_instagram": False,
        "public_email": "info@acme.example", "public_phone_number": "3331234567", "public_phone_country_code": "39",
        "city_name": "Milano", "hd_profile_pic_url_info": {"url": "https://scontent.cdninstagram.com/acme.jpg"},
    },
    "quiet.user": {
        "username": "quiet.user", "full_name": "", "biography": "", "external_url": None, "follower_count": 10,
        "following_count": 20, "media_count": 0, "is_private": True, "is_verified": False, "is_business": False,
        "public_email": "", "public_phone_number": "", "hd_profile_pic_url_info": {"url": "https://scontent.cdninstagram.com/q.jpg"},
    },
}
IDS = {"acme.shop": "4242", "quiet.user": "777", "busy.user": "999", "open.user": "555", "deep.user": "556"}


def getInfo(username, sessionId):
    assert requests.get.keywords["timeout"] == 30
    if username not in IDS:
        return {"id": None, "error": "User not found"}
    if username == "busy.user":
        return {"id": None, "error": "Rate limit"}
    if sessionId != "123%3Agood":
        raise KeyError("user")  # Instagram answers {"message": "login_required"}: Toutatis fails on ["user"]
    user = dict(ACCOUNTS[username])
    user["userID"] = IDS[username]
    return {"user": user, "error": None}


def advanced_lookup(username):
    if username in ("acme.shop", "busy.user"):
        return {"user": {"obfuscated_email": "i**o@a**e.example", "obfuscated_phone": "+39 *** ****67", "status": "ok"}, "error": None}
    if username == "open.user":
        return {"user": {"status": "ok", "lookup_source": "username", "email_sent": False}, "error": None}
    if username == "deep.user":
        return {"user": {"status": "ok", "user": {"obfuscated_email": "d**p@g***l.com"}}, "error": None}
    return {"user": {"message": "No users found", "status": "fail"}, "error": None}
