"""Validation and normalisation of the target.

The target ends up as an argument of external processes: here we reject any value that
could be read as an option (starts with "-") or that contains unexpected characters.
Processes are launched without a shell anyway.
"""
from __future__ import annotations

import ipaddress
import re
from pathlib import PurePosixPath
from urllib.parse import urlsplit

TYPE_META = [
    {"id": "username", "label": "Username", "placeholder": "e.g. john.doe"},
    {"id": "email", "label": "Email", "placeholder": "name@example.com"},
    {"id": "phone", "label": "Phone", "placeholder": "+1 202 555 0143"},
    {"id": "domain", "label": "Domain", "placeholder": "example.com"},
    {"id": "ip", "label": "IP", "placeholder": "8.8.8.8"},
    {"id": "file", "label": "File", "placeholder": "Drop a file here"},
    {"id": "repo", "label": "Repository", "placeholder": "github.com/owner/repo"},
]
TYPES = tuple(t["id"] for t in TYPE_META)

_USERNAME = re.compile(r"^(?!-)[\w.\-]{1,64}$")
_EMAIL = re.compile(r"^(?!-)[A-Za-z0-9._%+\-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z][A-Za-z0-9\-]{1,62}$")
_DOMAIN = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9\-]{1,62}$")
_PHONE = re.compile(r"^\+?[\d\s().\-]{5,30}$")
# A link to an Instagram profile pasted under Accounts: the username is taken from it.
_INSTAGRAM_URL = re.compile(r"^(?:https?://)?(?:www\.|m\.)?instagram\.com/(?!p/|reel/|reels/|explore/|stories/)@?(?P<user>[A-Za-z0-9._]{1,30})/?(?:[?#].*)?$", re.I)
_REPO_SEGMENT = re.compile(r"^(?![.\-])[\w.\-]{1,100}$")
_SCP_GIT = re.compile(r"^git@(?P<host>[^:/\s]+):(?P<path>[^\s]+)$")
# Hosts with an "owner/repo" layout: extra segments (/tree/main/...) are pages of the repository.
_OWNER_REPO_HOSTS = {"github.com", "gitlab.com", "bitbucket.org", "codeberg.org"}


def _idna(host: str) -> str:
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError("Invalid domain.") from exc


def normalize_domain(raw: str) -> str:
    s = raw.strip().lower()
    if "://" in s:
        s = urlsplit(s).hostname or ""
    else:
        s = re.split(r"[/?#]", s, maxsplit=1)[0]
        s = s.split("@")[-1]
        s = s.split(":")[0]
    s = _idna(s.rstrip("."))
    if not _DOMAIN.match(s):
        raise ValueError("Invalid domain. Example: example.com")
    return s


def normalize_phone(raw: str, region: str | None = None) -> str:
    """Returns the number in E.164 format (+12025550143).

    Without an international prefix a `region` (e.g. "US") is needed, resolved with python-phonenumbers.
    """
    if not _PHONE.match(raw):
        raise ValueError("Invalid phone number. Example: +1 202 555 0143")
    digits = re.sub(r"\D", "", raw)
    e164: str | None = None
    if raw.startswith("+"):
        e164 = "+" + digits
    elif digits.startswith("00"):
        e164 = "+" + digits[2:]
    elif region:
        try:
            import phonenumbers

            number = phonenumbers.parse(digits, region)
            e164 = phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)
        except ImportError:  # pragma: no cover - the library is a dependency
            e164 = None
        except phonenumbers.NumberParseException:
            raise ValueError("Invalid phone number for the default country. Add the international prefix (e.g. +1).")
    if e164 is None:
        raise ValueError("Add the international prefix, for example +1 202 555 0143.")
    if not 6 <= len(e164) - 1 <= 15:
        raise ValueError("The number must have between 6 and 15 digits, prefix included.")
    return e164


def normalize_repo(raw: str) -> str:
    """Public Git repository, or GitHub organization/user, as an https URL.

    Accepted: https://github.com/owner/repo(.git), github.com/owner/repo/tree/main,
    git@github.com:owner/repo.git, github.com/organization (all its public repositories),
    https://gitlab.example.org/group/sub/repo. Credentials in the URL, query strings and
    non-web schemes (file://, ssh://) are rejected: nothing local can be read through this field.
    """
    s = raw.strip()
    m = _SCP_GIT.match(s)
    if m:
        s = f"https://{m['host']}/{m['path']}"
    if "://" not in s:
        s = "https://" + s
    parts = urlsplit(s)
    if parts.scheme.lower() not in ("http", "https"):
        raise ValueError("Use a web address of the repository (https://...).")
    if parts.username or parts.password or "@" in parts.netloc:
        raise ValueError("Remove the credentials from the address: only public repositories can be scanned.")
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError("Invalid repository address.") from exc
    host = normalize_domain(parts.hostname or "")
    host = host[4:] if host.startswith("www.") else host
    segments = [p for p in parts.path.split("/") if p]
    if segments and segments[-1].endswith(".git"):
        segments[-1] = segments[-1][:-4]
    if host in _OWNER_REPO_HOSTS:
        segments = segments[:2]
    if not segments or (len(segments) == 1 and host != "github.com"):
        raise ValueError("Add the repository: for example github.com/owner/repo (or github.com/organization).")
    if len(segments) > 8 or not all(_REPO_SEGMENT.match(p) for p in segments):
        raise ValueError("Invalid repository address. Example: https://github.com/owner/repo")
    netloc = f"{host}:{port}" if port and port not in (80, 443) else host
    return f"https://{netloc}/" + "/".join(segments)


def is_github_owner(target: str) -> bool:
    """True when the normalised repo target is a whole GitHub organization or user (github.com/name)."""
    parts = urlsplit(target)
    return parts.hostname == "github.com" and len([p for p in parts.path.split("/") if p]) == 1


def normalize_target(type_: str, raw: str, *, region: str | None = None) -> str:
    raw = (raw or "").strip()
    if not raw:
        raise ValueError("Enter a value to search.")
    if len(raw) > 300:
        raise ValueError("Value too long.")

    if type_ == "username":
        m = _INSTAGRAM_URL.match(raw)
        s = m["user"] if m else raw.lstrip("@")
        if not _USERNAME.match(s):
            raise ValueError("Invalid username: use letters, numbers, dots, hyphens or underscores (max 64).")
        return s

    if type_ == "email":
        s = raw.lower().removeprefix("mailto:")
        local, _, domain = s.rpartition("@")
        s = f"{local}@{_idna(domain)}" if local else s
        if not _EMAIL.match(s):
            raise ValueError("Invalid email address.")
        return s

    if type_ == "domain":
        return normalize_domain(raw)

    if type_ == "ip":
        s = raw.strip("[]")
        try:
            ip = ipaddress.ip_address(s)
        except ValueError as exc:
            raise ValueError("Invalid IP address.") from exc
        if not ip.is_global:
            raise ValueError("Private or reserved address: it has no public data to look up.")
        return str(ip)

    if type_ == "phone":
        return normalize_phone(raw, region)

    if type_ == "repo":
        return normalize_repo(raw)

    raise ValueError("Unsupported data type.")


# ---------------------------------------------------------------- uploaded files
def clean_filename(raw: str | None) -> str:
    """Name to show to the user: no path and no control characters."""
    name = PurePosixPath((raw or "").replace("\\", "/")).name
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*')
    return name.strip(" .")[:120] or "file"


def safe_extension(name: str) -> str:
    """Short ASCII extension (e.g. 'jpg'), used for the temporary file on the server."""
    ext = PurePosixPath(name).suffix.lower().lstrip(".")
    return ext if re.fullmatch(r"[a-z0-9]{1,10}", ext) else ""
