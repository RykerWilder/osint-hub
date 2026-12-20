"""Fake Instaloader: the few classes the wrapper uses, with canned profiles (no network).

  acme.shop    public profile with 3 posts (places only when logged in)
  secret.user  private profile
  busy.user    Instagram answers 429 after the first post
  ghost        does not exist
  needlogin    Instagram asks to log in
"""
from datetime import datetime

from . import exceptions
from .exceptions import (
    LoginRequiredException,
    ProfileNotExistsException,
    TooManyRequestsException,
)


class RateController:
    def __init__(self, context):
        self._context = context

    def handle_429(self, query_type):
        pass


class InstaloaderContext:
    def __init__(self):
        self.username = None
        self.cookies = {}

    @property
    def is_logged_in(self):
        return bool(self.username)


class Instaloader:
    def __init__(self, **kw):
        self.context = InstaloaderContext()
        self.context.rate_controller = kw["rate_controller"](self.context)
        assert kw["download_pictures"] is False and kw["download_videos"] is False

    def load_session(self, username, session_data):
        self.context.cookies = dict(session_data)
        self.context.username = username

    def test_login(self):
        c = self.context.cookies
        return "spy.account" if c.get("sessionid") == "123%3Agood" and c.get("ds_user_id") == "123" else None


class PostLocation:
    def __init__(self, id, name, slug, lat, lng):
        self.id, self.name, self.slug, self.lat, self.lng = id, name, slug, lat, lng


class Post:
    def __init__(self, context, shortcode, day, typename, caption, likes, tagged, location=None, views=None):
        self._context = context
        self.shortcode = shortcode
        self.date_utc = datetime(2024, 5, day, 10, 30)
        self.typename = typename
        self.caption = caption
        self.likes = likes
        self.comments = likes // 10
        self.tagged_users = tagged
        self.video_view_count = views
        self.is_pinned = day == 3
        self.is_sponsored = False
        self.accessibility_caption = "Photo by Acme on May 01, 2024."
        self._location = location

    @property
    def caption_hashtags(self):
        return [w[1:].lower() for w in (self.caption or "").split() if w.startswith("#")]

    @property
    def caption_mentions(self):
        return [w[1:].lower() for w in (self.caption or "").split() if w.startswith("@")]

    @property
    def location(self):
        if self._location and not self._context.is_logged_in:
            return None  # like the real library: places only for a logged-in session
        return self._location


class Profile:
    def __init__(self, context, username, private=False):
        self._context = context
        self.username = username
        self.userid = 4242
        self.full_name = "Acme Shop"
        self.biography = "Handmade in Milan 🇮🇹 info@acme.example +39 333 123 4567 #handmade @acme.studio"
        self.biography_hashtags = ["handmade"]
        self.biography_mentions = ["acme.studio"]
        self.external_url = "https://acme.example/shop"
        self.followers = 12345
        self.followees = 67
        self.mediacount = 3
        self.is_private = private
        self.is_verified = not private
        self.is_business_account = not private
        self.business_category_name = None if private else "Shopping & retail"
        self.profile_pic_url = "https://cdn.example/pic.jpg"

    @classmethod
    def from_username(cls, context, username):
        if username == "ghost":
            raise ProfileNotExistsException(f"Profile {username} does not exist.")
        if username == "needlogin":
            raise LoginRequiredException("Redirected to login page. Use --login.")
        return cls(context, username, private=username == "secret.user")

    def get_posts(self):
        if self.is_private:
            raise LoginRequiredException(f"Login required to access the posts of private profile {self.username}.")
        ctx = self._context
        milan = PostLocation(213050058, "Milano, Italy", "milano-italy", 45.4642, 9.19)
        yield Post(ctx, "CpostA3", 3, "GraphImage", "New collection #Handmade #milano with @mario.rossi", 500, ["giulia.b", "mario.rossi"], milan)
        if self.username == "busy.user":
            raise TooManyRequestsException("429 Too Many Requests")
        yield Post(ctx, "CpostB2", 2, "GraphVideo", "Behind the scenes #handmade", 120, ["mario.rossi", self.username], views=900)
        yield Post(ctx, "CpostC1", 1, "GraphSidecar", None, 80, [], milan)
