"""TruffleHog: secrets and credentials exposed in Git repositories.

The target is a repository URL (scanned with `trufflehog git`, every commit of every branch)
or a whole GitHub organization/user (`trufflehog github --org`, all its public repositories).
TruffleHog prints one JSON object per secret on stdout and its JSON logs on stderr.

The secrets are masked by default, in the results and in the log: the raw value never reaches
the history unless the "Show in full" option is chosen.
"""
from __future__ import annotations

import json
from collections import Counter
from urllib.parse import quote, urlsplit

from ..validators import is_github_owner
from .base import CliTool, Option, ToolError

GROUP_VERIFIED = "Verified secrets"
GROUP_UNKNOWN = "Verification failed"
GROUP_UNVERIFIED = "Unverified secrets"
GROUP_ORDER = {GROUP_VERIFIED: 0, GROUP_UNKNOWN: 1, GROUP_UNVERIFIED: 2}
MAX_FINDINGS = 2000
# ExtraData keys that may carry part of the credential itself: never shown
_SENSITIVE_KEYS = ("secret", "password", "passwd", "token", "private", "key")
# Log fields worth showing (the rest is internal noise)
_LOG_FIELDS = ("repo", "org", "user", "source_name", "chunks", "bytes", "verified_secrets", "unverified_secrets", "scan_duration", "error")


def mask_secret(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return "(empty)"
    if "\n" in s:
        first = s.splitlines()[0].strip()
        return f"{first[:40]} … ({len(s)} characters, multi-line)"
    if len(s) <= 8:
        return f"{s[:2]}… ({len(s)} characters)"
    return f"{s[:4]}…{s[-2:]} ({len(s)} characters)"


def show_secret(raw: str) -> str:
    s = (raw or "").strip().replace("\r", "")
    s = s.replace("\n", " ⏎ ")
    return s if len(s) <= 300 else s[:300] + "…"


def file_link(repo_url: str, commit: str, path: str, line: int | None) -> str | None:
    """Web link to the line of the file in that commit, for the hosts whose layout is known."""
    if not (repo_url and commit and path):
        return None
    parts = urlsplit(repo_url.removesuffix(".git"))
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    base = f"https://{parts.netloc}{parts.path.rstrip('/')}"
    p = quote(path)
    host = parts.hostname
    if host in ("github.com", "codeberg.org"):
        return f"{base}/blob/{commit}/{p}" + (f"#L{line}" if line else "")
    if host == "gitlab.com" or host.startswith("gitlab."):
        return f"{base}/-/blob/{commit}/{p}" + (f"#L{line}" if line else "")
    if host == "bitbucket.org":
        return f"{base}/src/{commit}/{p}" + (f"#lines-{line}" if line else "")
    return None


def parse_result(obj: dict, *, repo_url: str, full: bool) -> dict | None:
    """A TruffleHog JSON result -> {group, label, value, url, key}. None if it is not a result."""
    if not isinstance(obj, dict) or "DetectorName" not in obj:
        return None
    data = (obj.get("SourceMetadata") or {}).get("Data") or {}
    meta = next((v for v in data.values() if isinstance(v, dict)), {})
    detector = str(obj.get("DetectorName") or "Unknown")
    # RawV2 is the whole credential when it has several parts (AWS: key id + secret), Raw only the first part
    raw = str(obj.get("RawV2") or obj.get("Raw") or "")
    verified = bool(obj.get("Verified"))
    verr = str(obj.get("VerificationError") or "")
    group = GROUP_VERIFIED if verified else GROUP_UNKNOWN if verr else GROUP_UNVERIFIED

    path = str(meta.get("file") or meta.get("path") or "")
    try:
        line = int(meta.get("line") or 0) or None
    except (TypeError, ValueError):
        line = None
    commit = str(meta.get("commit") or "")
    repo = str(meta.get("repository") or repo_url)

    parts = [f"secret: {show_secret(raw) if full else mask_secret(raw)}"]
    # Redacted is a display id (AWS key id, URL without password); a private key "redacted" is still part of the key
    redacted = str(obj.get("Redacted") or "").strip()
    if redacted and not full and redacted != raw and "\n" not in redacted and "PRIVATE KEY" not in redacted:
        parts.append(f"id: {redacted[:120]}")
    if path:
        parts.append(f"file: {path}" + (f":{line}" if line else ""))
    if commit:
        parts.append(f"commit: {commit[:10]}")
    if meta.get("email"):
        parts.append(f"author: {meta['email']}")
    if meta.get("timestamp"):
        parts.append(f"date: {meta['timestamp']}")
    if repo and repo != repo_url:
        parts.append(f"repository: {repo}")
    for k, v in sorted((obj.get("ExtraData") or {}).items()):
        if v and not any(s in k.lower() for s in _SENSITIVE_KEYS):
            parts.append(f"{k.replace('_', ' ')}: {str(v)[:120]}")
    if verr:
        parts.append(f"verification error: {verr[:160]}")

    url = meta.get("link") or file_link(repo, commit, path, line)
    label = detector + (f" · {path.rsplit('/', 1)[-1]}" if path else "")
    return {
        "group": group,
        "label": label,
        "value": "; ".join(parts)[:900],
        "url": url if isinstance(url, str) else None,
        "key": (detector, raw, path, repo),
    }


def _load(line: str) -> dict | None:
    if not line.startswith("{"):
        return None
    try:
        obj = json.loads(line)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


class TruffleHog(CliTool):
    id = "trufflehog"
    name = "TruffleHog"
    binary = "trufflehog"
    description = (
        "Finds credentials and secrets exposed in the history of a Git repository "
        "or in all the public repositories of a GitHub organization or user."
    )
    accepts = ("repo",)
    homepage = "https://github.com/trufflesecurity/trufflehog"
    options = (
        Option(
            "verify",
            "Verify secrets",
            "select",
            "yes",
            (
                ("yes", "Yes, check if they still work"),
                ("no", "No (offline only)"),
            ),
            help="Verification tries each secret against its service (read-only calls) to tell live credentials from dead ones.",
        ),
        Option(
            "results",
            "Show",
            "select",
            "all",
            (
                ("all", "Verified and unverified"),
                ("verified", "Verified only"),
            ),
        ),
        Option(
            "secrets",
            "Secret values",
            "select",
            "masked",
            (
                ("masked", "Masked (recommended)"),
                ("full", "Shown in full"),
            ),
            help="In full the values are also saved in the history and in the reports.",
        ),
    )

    def command(self, ctx, target, options):
        # Kept on the job context (one per job) for parse_line: the tool object is shared.
        ctx.trufflehog = {"target": target, "options": options}
        if is_github_owner(target):
            args = ["github", f"--org={urlsplit(target).path.strip('/')}"]
        else:
            args = ["git", target]
        args += ["--json", "--no-update", "--no-color"]
        if options["verify"] == "no":
            args.append("--no-verification")
        elif options["results"] == "verified":
            args.append("--results=verified")
        return args

    def env(self, ctx):
        # Clones go in the job folder, deleted when the job ends.
        return {"TMPDIR": str(ctx.workdir)}

    def new_state(self):
        return {"seen": set(), "errors": [], "skipped": 0}

    def log_line(self, line):
        obj = _load(line)
        if obj is None:
            return line
        if "DetectorName" in obj:
            data = (obj.get("SourceMetadata") or {}).get("Data") or {}
            meta = next((v for v in data.values() if isinstance(v, dict)), {})
            where = meta.get("file") or meta.get("repository") or ""
            if where and meta.get("line"):
                where += f":{meta['line']}"
            status = "verified" if obj.get("Verified") else "verification failed" if obj.get("VerificationError") else "unverified"
            return f"[+] {obj['DetectorName']} ({status})" + (f" in {where}" if where else "")
        msg = obj.get("msg")
        if not msg:
            return line
        level = str(obj.get("level") or "info").split("-")[0]
        extra = " ".join(f"{k}={obj[k]}" for k in _LOG_FIELDS if obj.get(k) not in (None, ""))
        return f"[{level}] {msg}" + (f" ({extra})" if extra else "")

    def parse_line(self, ctx, line, state):
        obj = _load(line)
        if obj is None:
            return
        if "DetectorName" not in obj:
            if str(obj.get("level", "")).startswith("error") and len(state["errors"]) < 5:
                state["errors"].append(str(obj.get("error") or obj.get("msg") or "")[:200])
            return
        target, opts = ctx.trufflehog["target"], ctx.trufflehog["options"]
        if opts["results"] == "verified" and opts["verify"] != "no" and not obj.get("Verified"):
            return
        r = parse_result(obj, repo_url=target, full=opts["secrets"] == "full")
        if r is None or r["key"] in state["seen"]:
            return
        state["seen"].add(r["key"])
        if len(ctx.findings) >= MAX_FINDINGS:
            state["skipped"] += 1
            return
        ctx.finding(r["label"], value=r["value"], url=r["url"], group=r["group"])

    async def after(self, ctx, code, state, target, options):
        # Verified first, then the rest: the report lists every group once.
        ctx.findings.sort(key=lambda f: GROUP_ORDER.get(f.group, 9))
        n = len(ctx.findings)
        if n == 0 and (code != 0 or state["errors"]):
            reason = state["errors"][0] if state["errors"] else f"exit code {code}"
            raise ToolError(f"TruffleHog could not scan the repository: {reason}. Open the log for details.")
        if state["skipped"]:
            ctx.log(f"[i] {state['skipped']} more secrets not shown (limit of {MAX_FINDINGS}).")
        if n == 0:
            ctx.set_summary("No secrets found")
            return
        counts = Counter(f.group for f in ctx.findings)
        bits = []
        if counts[GROUP_VERIFIED]:
            bits.append(f"{counts[GROUP_VERIFIED]} verified")
        if counts[GROUP_UNKNOWN]:
            bits.append(f"{counts[GROUP_UNKNOWN]} not checkable")
        if counts[GROUP_UNVERIFIED]:
            bits.append(f"{counts[GROUP_UNVERIFIED]} unverified")
        ctx.set_summary(("1 secret: " if n == 1 else f"{n} secrets: ") + ", ".join(bits))
