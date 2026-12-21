"""SpiderFoot: runs a set of its modules on a person's data and follows the leads they find.

SpiderFoot has 200+ modules, most of them about DNS and network infrastructure. Here only the
modules about people run: accounts, emails, usernames, names, phone numbers, places, PGP keys
and leaks. They feed each other (an email -> its Gravatar profile -> the username in it -> the
GitHub and Keybase accounts with that username...), which is what SpiderFoot adds to the other tools.

The modules that need an API key (Have I Been Pwned, Intelligence X, Hunter...) run only when their
key is in SPIDERFOOT_API_KEYS, e.g.:

    SPIDERFOOT_API_KEYS=haveibeenpwned=KEY,intelx=free.intelx.io:KEY,snov=ID:SECRET

(SpiderFoot's DeHashed and FullContact modules are left out: they call APIs those services have retired.)

The wrapper (backend/wrappers/spiderfoot_scan.py) keeps SpiderFoot's database in the job folder,
stores the options and the keys in it (never on the command line) and prints the results as
"SFEVENT {json}" lines while the scan goes on.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from collections import Counter
from dataclasses import dataclass
from urllib.parse import quote

from ..runner import run_cli
from .base import CliTool, Option, ToolError
from .trufflehog import mask_secret, show_secret

THREADS = 4
MAX_FINDINGS = 1500

# Modules without a key, per kind of target. Only people, accounts, emails, usernames and leaks:
# no DNS, ports or network reputation.
MODULES: dict[str, tuple[str, ...]] = {
    "username": ("sfp_github", "sfp_keybase", "sfp_wikipediaedits"),
    "email": ("sfp_gravatar", "sfp_pgp", "sfp_debounce", "sfp_wikileaks", "sfp_github", "sfp_keybase"),
    "phone": ("sfp_phone", "sfp_countryname", "sfp_callername"),
    "domain": ("sfp_emailformat", "sfp_skymem", "sfp_pgp", "sfp_grep_app", "sfp_gravatar", "sfp_github", "sfp_keybase", "sfp_wikileaks"),
}
# The account search on 600+ sites (WhatsMyName, the same list Blackbird uses): an option
ACCOUNTS_MODULE = "sfp_accounts"
ACCOUNTS_KINDS = ("username", "email")

# Module options that differ from SpiderFoot's defaults
CONFIG: dict[str, str] = {
    "_fetchtimeout": "10",
    "sfp_wikileaks:daysback": "0",  # every leak, not only those of the last year
    "sfp_grep_app:dns_resolve": "0",  # no DNS lookups for the hosts found in the code
}


@dataclass(frozen=True)
class KeyedModule:
    module: str
    fields: tuple[str, ...]  # module options filled with the value, split on ":" (the last one is the key)
    kinds: tuple[str, ...]
    required: int = 0  # how many fields must be given (0 = all of them)


# Name in SPIDERFOOT_API_KEYS -> module
KEYED: dict[str, KeyedModule] = {
    "haveibeenpwned": KeyedModule("sfp_haveibeenpwned", ("api_key",), ("email", "phone", "domain")),
    "intelx": KeyedModule("sfp_intelx", ("base_url", "api_key"), ("email", "phone", "domain"), required=1),
    "emailrep": KeyedModule("sfp_emailrep", ("api_key",), ("email", "domain")),
    "hunter": KeyedModule("sfp_hunter", ("api_key",), ("domain",)),
    "snov": KeyedModule("sfp_snov", ("api_key_client_id", "api_key_client_secret"), ("domain",)),
    "numverify": KeyedModule("sfp_numverify", ("api_key",), ("phone",)),
}

# Groups, in the order they are shown, and the SpiderFoot event types in each
G_LEAKS = "Leaks and breaches"
G_ACCOUNTS = "Accounts"
G_PEOPLE = "People"
G_EMAILS = "Emails"
G_USERNAMES = "Usernames"
G_PHONES = "Phone numbers"
G_PLACES = "Places"
G_PGP = "PGP keys"
G_CODE = "Code repositories"
G_WIKI = "Wikipedia edits"
G_CRYPTO = "Crypto addresses"

EVENTS: dict[str, tuple[str, str]] = {
    # type: (group, what it is)
    "EMAILADDR_COMPROMISED": (G_LEAKS, "Email in a breach"),
    "PHONE_NUMBER_COMPROMISED": (G_LEAKS, "Phone number in a breach"),
    "ACCOUNT_EXTERNAL_OWNED_COMPROMISED": (G_LEAKS, "Hacked account"),
    "PASSWORD_COMPROMISED": (G_LEAKS, "Leaked password"),
    "HASH_COMPROMISED": (G_LEAKS, "Leaked password hash"),
    "LEAKSITE_URL": (G_LEAKS, "Leak site"),
    "DARKNET_MENTION_URL": (G_LEAKS, "Dark web mention"),
    "MALICIOUS_EMAILADDR": (G_LEAKS, "Email reported as malicious"),
    "MALICIOUS_PHONE_NUMBER": (G_LEAKS, "Phone number reported (spam, scam)"),
    "ACCOUNT_EXTERNAL_OWNED": (G_ACCOUNTS, "Account"),
    "SOCIAL_MEDIA": (G_ACCOUNTS, "Social profile"),
    "HUMAN_NAME": (G_PEOPLE, "Name"),
    "RAW_RIR_DATA": (G_PEOPLE, "Name"),  # only the "Possible full name: ..." lines (filtered by the wrapper)
    "JOB_TITLE": (G_PEOPLE, "Job title"),
    "COMPANY_NAME": (G_PEOPLE, "Company"),
    "DATE_HUMAN_DOB": (G_PEOPLE, "Date of birth"),
    "EMAILADDR": (G_EMAILS, "Email"),
    "EMAILADDR_GENERIC": (G_EMAILS, "Generic email (info@, sales@...)"),
    "AFFILIATE_EMAILADDR": (G_EMAILS, "Email of another domain"),
    "EMAILADDR_DISPOSABLE": (G_EMAILS, "Disposable email address"),
    "USERNAME": (G_USERNAMES, "Username"),
    "PHONE_NUMBER": (G_PHONES, "Phone number"),
    "PROVIDER_TELCO": (G_PHONES, "Carrier"),
    "PHONE_NUMBER_TYPE": (G_PHONES, "Line type"),
    "GEOINFO": (G_PLACES, "Location"),
    "PHYSICAL_ADDRESS": (G_PLACES, "Address"),
    "COUNTRY_NAME": (G_PLACES, "Country"),
    "PGP_KEY": (G_PGP, "PGP public key"),
    "PUBLIC_CODE_REPO": (G_CODE, "Repository"),
    "WIKIPEDIA_PAGE_EDIT": (G_WIKI, "Edited page"),
    "BITCOIN_ADDRESS": (G_CRYPTO, "Bitcoin address"),
}
# Leaked passwords and hashes: always masked (no module enabled here gives them today, but a module
# that does must not put them in the history in clear)
SECRET_TYPES = {"PASSWORD_COMPROMISED", "HASH_COMPROMISED"}
# Values that are the target itself, written back by SpiderFoot: not a result
_ECHO_TYPES = {"USERNAME", "EMAILADDR", "PHONE_NUMBER"}

_SFURL = re.compile(r"<SFURL>(.*?)</SFURL>", re.S)
_URL = re.compile(r"https?://[^\s<>\"']+")
_LOG_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d+ ")
_FETCH_FAILED = re.compile(r"\[ERROR\] sflib : Failed to connect to ")
_BRACKET = re.compile(r"^(?P<body>.*?)\s*\[(?P<source>[^\[\]]+)\]$", re.S)
_ARMOR = re.compile(r"-----BEGIN PGP PUBLIC KEY BLOCK-----")


def parse_api_keys(raw: str | None, numverify_key: str | None = None) -> dict[str, dict[str, str]]:
    """SPIDERFOOT_API_KEYS -> {module: {option: value}}. Unknown names and incomplete values are skipped.

    Entries are separated by commas, spaces or new lines: name=value, the value split on ":" when the
    module needs more than one field (snov=ID:SECRET, intelx=[HOST:]KEY).
    NUMVERIFY_API_KEY (PhoneInfoga's key) is used for the numverify module when it is not listed.
    """
    out: dict[str, dict[str, str]] = {}
    for entry in re.split(r"[,\s]+", raw or ""):
        name, sep, value = entry.partition("=")
        name, value = name.strip().lower(), value.strip()
        spec = KEYED.get(name)
        if not sep or not spec or not value:
            continue
        parts = [p.strip() for p in value.split(":", len(spec.fields) - 1)]
        need = spec.required or len(spec.fields)
        if len(parts) < need or not all(parts):
            continue
        fields = spec.fields[len(spec.fields) - len(parts):]  # missing optional fields are the first ones
        out[spec.module] = dict(zip(fields, parts))
    if numverify_key and "sfp_numverify" not in out:
        out["sfp_numverify"] = {"api_key": numverify_key}
    return out


def keyed_modules(kind: str, keys: dict[str, dict[str, str]]) -> list[str]:
    return [s.module for s in KEYED.values() if kind in s.kinds and s.module in keys]


def module_list(kind: str, accounts: bool, keys: dict[str, dict[str, str]]) -> list[str]:
    mods = list(MODULES[kind])
    if accounts and kind in ACCOUNTS_KINDS:
        mods.insert(0, ACCOUNTS_MODULE)
    for m in keyed_modules(kind, keys):
        if m not in mods:
            mods.append(m)
    return mods


def spiderfoot_config(keys: dict[str, dict[str, str]]) -> dict[str, str]:
    cfg = dict(CONFIG)
    for module, opts in keys.items():
        for opt, value in opts.items():
            cfg[f"{module}:{opt}"] = value
    return cfg


def _module_name(module: str | None) -> str:
    return (module or "").removeprefix("sfp_") or "spiderfoot"


def _first_url(text: str) -> str | None:
    m = _SFURL.search(text) or _URL.search(text)
    if not m:
        return None
    return (m.group(1) if m.re is _SFURL else m.group(0)).strip()


def _clean(text: str) -> str:
    text = _SFURL.sub(lambda m: m.group(1), text)
    return re.sub(r"\s+", " ", text).strip()


def build_finding(event: dict, target: str, *, full: bool) -> dict | None:
    """A SpiderFoot event -> {group, label, value, url}, or None when it is not worth showing."""
    etype = str(event.get("type") or "")
    data = str(event.get("data") or "").strip()
    if etype not in EVENTS or not data:
        return None
    group, what = EVENTS[etype]
    source = str(event.get("source") or "").strip()
    module = _module_name(event.get("module"))
    via = f"{what} · {module}"

    if etype in _ECHO_TYPES and data.lower() == target.lower():
        return None  # the target itself

    if etype == "RAW_RIR_DATA":
        name = data.split(":", 1)[1].strip() if ":" in data else ""
        return {"group": group, "label": name, "value": f"Full name · {module}", "url": None} if name else None

    if etype in SECRET_TYPES:
        # "email:password [breach]"
        m = _BRACKET.match(data)
        body, breach = (m["body"], m["source"]) if m else (data, None)
        account, sep, secret = body.partition(":")
        if not sep:
            account, secret = "", body
        shown = (show_secret if full else mask_secret)(secret.strip())
        label = f"{account.strip()}: {shown}" if account.strip() else shown
        return {"group": group, "label": label, "value": f"{what}" + (f" · {breach}" if breach else "") + f" · {module}", "url": None}

    if etype in ("EMAILADDR_COMPROMISED", "PHONE_NUMBER_COMPROMISED"):
        # "value [breach]"
        m = _BRACKET.match(data)
        if m:
            return {"group": group, "label": m["source"].strip(), "value": f"{m['body'].strip()} · {via}", "url": None}
        return {"group": group, "label": data, "value": via, "url": None}

    if etype == "PGP_KEY":
        # The whole armored key: shown as "key of <source>", linked to the keyserver search
        owner = source if source and not _ARMOR.search(source) else target
        url = f"https://keyserver.ubuntu.com/pks/lookup?search={quote(owner)}&op=index" if "@" in owner else None
        return {"group": group, "label": f"PGP public key of {owner}", "value": via, "url": url}

    url = _first_url(data)
    lines = [_clean(line) for line in data.splitlines() if _clean(line)]
    if etype == "PUBLIC_CODE_REPO":
        # "Name: x\nURL: https://...\nDescription: ..."
        fields = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in lines)}
        label = fields.get("name") or (url or lines[0])
        desc = fields.get("description")
        return {"group": group, "label": label, "value": " · ".join(x for x in (desc, module) if x), "url": url}

    if etype in ("LEAKSITE_URL", "DARKNET_MENTION_URL", "WIKIPEDIA_PAGE_EDIT"):
        label = re.sub(r"^https?://(www\.)?", "", _clean(data)).rstrip("/")
        return {"group": group, "label": label[:300], "value": via, "url": url}

    if etype in ("ACCOUNT_EXTERNAL_OWNED", "SOCIAL_MEDIA"):
        # "Site (Category: x)\n<SFURL>url</SFURL>", "Twitter: <SFURL>url</SFURL>", "Skype (Instant Messenger)\nname"
        text = _SFURL.sub("", data).strip()
        first = re.sub(r"\s+", " ", text.splitlines()[0] if text else "").strip().rstrip(":")
        rest = " ".join(re.sub(r"\s+", " ", line).strip() for line in text.splitlines()[1:] if line.strip())
        label = first or (url or data)
        value = " · ".join(x for x in (rest, url and re.sub(r"^https?://(www\.)?", "", url).rstrip("/"), module) if x)
        return {"group": group, "label": label[:300], "value": value, "url": url}

    label = " · ".join(lines)
    value = via
    if etype in ("GEOINFO", "COUNTRY_NAME", "PROVIDER_TELCO", "PHONE_NUMBER_TYPE", "PHYSICAL_ADDRESS") and source and source.lower() != label.lower():
        value = f"{what} of {source[:80]} · {module}"
    return {"group": group, "label": label[:300], "value": value, "url": url}


class SpiderFoot(CliTool):
    id = "spiderfoot"
    name = "SpiderFoot"
    binary = "spiderfoot"
    description = (
        "Runs SpiderFoot's modules about people on a username, email, phone number or domain and follows "
        "the leads they find: accounts, names, emails, usernames, places, PGP keys and leaks."
    )
    accepts = ("username", "email", "phone", "domain")
    homepage = "https://github.com/smicallef/spiderfoot"
    options = (
        Option(
            "accounts",
            "Accounts on 600+ sites",
            "select",
            "include",
            (
                ("include", "Include (slower)"),
                ("skip", "Skip"),
            ),
            help="Usernames and emails only. Same site list as Blackbird (WhatsMyName): skip it if Blackbird is on.",
        ),
    )

    def _keys(self) -> dict[str, dict[str, str]]:
        return parse_api_keys(os.getenv("SPIDERFOOT_API_KEYS"), os.getenv("NUMVERIFY_API_KEY"))

    def command(self, ctx, target, options):
        kind = ctx.target_type
        mods = module_list(kind, options["accounts"] == "include", self._keys())
        types = ",".join(EVENTS)
        return ["--target", target, "--kind", kind, "--modules", ",".join(mods), "--types", types, "--threads", str(THREADS)]

    def env(self, ctx):
        # Database, logs and API keys stay in the job folder, deleted when the job ends.
        sf_dir = ctx.workdir / "spiderfoot"
        return {
            "SPIDERFOOT_DATA": str(sf_dir),
            "SPIDERFOOT_LOGS": str(sf_dir / "logs"),
            "SPIDERFOOT_CONFIG": json.dumps(spiderfoot_config(self._keys())),
        }

    def new_state(self):
        return {"counts": Counter(), "hidden": 0, "fetch_failed": 0, "done": None, "tail": [], "target": "", "full": False}

    def log_line(self, line):
        if line.startswith("SFEVENT "):
            try:
                event = json.loads(line[8:])
            except ValueError:
                return None
            if event.get("type") in SECRET_TYPES:
                return f"[+] {event['type']} ({_module_name(event.get('module'))})"
            data = re.sub(r"\s+", " ", _SFURL.sub(lambda m: m.group(1), str(event.get("data") or "")))[:160]
            return f"[+] {event.get('type')} ({_module_name(event.get('module'))}): {data}"
        if line.startswith("SFDONE "):
            return None
        if _FETCH_FAILED.search(line):
            return None  # one line per site that did not answer: counted, not shown
        return _LOG_PREFIX.sub("", line)

    def parse_line(self, ctx, line, state):
        if line.startswith("SFEVENT "):
            try:
                event = json.loads(line[8:])
            except ValueError:
                return
            f = build_finding(event, state["target"], full=state["full"])
            if not f:
                return
            if len(ctx.findings) >= MAX_FINDINGS:
                state["hidden"] += 1
                return
            if ctx.finding(f["label"], value=f["value"], url=f["url"], group=f["group"]):
                state["counts"][f["group"]] += 1
            return
        if line.startswith("SFDONE "):
            try:
                state["done"] = json.loads(line[7:])
            except ValueError:
                state["done"] = {}
            return
        if _FETCH_FAILED.search(line):
            state["fetch_failed"] += 1
            return
        state["tail"] = (state["tail"] + [line])[-20:]

    async def run(self, ctx, target, options):
        binary = shutil.which(self.binary)
        if not binary:
            raise ToolError(f"{self.name} is not installed in this environment.")
        state = self.new_state()
        state["target"] = target
        code = await run_cli(
            ctx,
            [binary, *self.command(ctx, target, options)],
            cwd=ctx.workdir,
            env_extra=self.env(ctx),
            on_line=lambda line: self.parse_line(ctx, line, state),
            log_line=self.log_line,
        )
        await self.after(ctx, code, state, target, options)

    async def after(self, ctx, code, state, target, options):
        done = state["done"]
        if state["hidden"]:
            ctx.log(f"[i] {state['hidden']} more results not shown (limit of {MAX_FINDINGS}).")
        if state["fetch_failed"]:
            ctx.log(f"[i] {state['fetch_failed']} requests got no answer (sites that are down or block automated requests).")
        if done is None or done.get("status") == "ERROR-FAILED":
            tail = "\n".join(state["tail"]).lower()
            if "could not update tld list" in tail:
                raise ToolError("SpiderFoot could not download the list of Internet domains (publicsuffix.org): check the network and try again.")
            if not ctx.findings:
                raise ToolError(f"SpiderFoot stopped with an error (code {code}) before finishing. Open the log for details.")
        errors = [e for e in (done or {}).get("errors", []) if not e.startswith("sflib: Failed to connect")]
        for e in errors[:10]:
            ctx.log(f"[!] {e}")

        counts = state["counts"]
        if not ctx.findings:
            ctx.set_summary("Nothing found")
            return
        parts = []
        for group, word in ((G_LEAKS, "leak"), (G_ACCOUNTS, "account"), (G_PEOPLE, "name"), (G_EMAILS, "email"), (G_USERNAMES, "username"), (G_PHONES, "phone detail")):
            n = counts[group]
            if n:
                parts.append(f"{n} {word}" + ("s" if n > 1 else ""))
        ctx.set_summary(", ".join(parts) if parts else f"{len(ctx.findings)} results")
