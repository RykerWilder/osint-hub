"""Gitleaks: secrets and credentials in the history of Git repositories, found with regex rules.

Gitleaks scans local repositories only, so every target is first cloned (bare clone: all the
branches, no files written out) in the job folder, which is deleted when the job ends. A GitHub
organization or user (github.com/name) is expanded into its public repositories through the
GitHub API. The repository's own .gitleaks.toml and "gitleaks:allow" comments are ignored, so the
owner of the repository cannot hide its secrets from the scan.

Unlike TruffleHog, Gitleaks does not check whether a secret still works: it matches ~200 rules for
known services plus a generic rule (high-entropy values next to words like "key" or "token").
Secrets are masked by default, in the results and in the log.
"""
from __future__ import annotations

import json
import os
import shutil
from collections import Counter
from urllib.parse import quote, urlsplit

from ..httpclient import http_get_json
from ..runner import run_cli
from ..validators import is_github_owner
from .base import Option, Tool, ToolError
from .trufflehog import file_link, mask_secret, show_secret

GROUP_SECRETS = "Secrets"
GENERIC_RULE = "generic-api-key"
MAX_FINDINGS = 2000
GITHUB_API = "https://api.github.com"


def repo_name(url: str) -> str:
    """https://github.com/acme/site -> acme/site (the path, for the groups and the log)."""
    return urlsplit(url).path.strip("/") or url


def _date(raw: str) -> str:
    s = (raw or "").strip()
    return s[:10] if len(s) >= 10 and s[4:5] == "-" else s[:25]


def parse_report(items, *, repo_url: str, full: bool, generic: bool = True) -> list[dict]:
    """Gitleaks JSON report -> results, one per secret (same rule, value, file and repository).

    The report lists a secret once per commit that touches it (newest commit first): the first
    occurrence is kept, with the number of commits in which it appears.
    """
    out: dict[tuple, dict] = {}
    for obj in items if isinstance(items, list) else []:
        if not isinstance(obj, dict) or not obj.get("RuleID"):
            continue
        rule = str(obj["RuleID"])
        if not generic and rule == GENERIC_RULE:
            continue
        raw = str(obj.get("Secret") or obj.get("Match") or "")
        path = str(obj.get("File") or "")
        commit = str(obj.get("Commit") or "")
        key = (rule, raw, path, repo_url)
        if key in out:
            out[key]["commits"].add(commit)
            continue
        try:
            line = int(obj.get("StartLine") or 0) or None
        except (TypeError, ValueError):
            line = None
        url = obj.get("Link") or file_link(repo_url, commit, path, line)
        out[key] = {
            "rule": rule,
            "raw": raw,
            "path": path,
            "line": line,
            "commit": commit,
            "commits": {commit},
            "author": str(obj.get("Author") or "").strip(),
            "email": str(obj.get("Email") or "").strip(),
            "date": _date(str(obj.get("Date") or "")),
            "message": str(obj.get("Message") or "").strip().splitlines()[0][:120] if obj.get("Message") else "",
            "entropy": obj.get("Entropy"),
            "url": url if isinstance(url, str) else None,
        }

    results = []
    for r in out.values():
        parts = [f"secret: {show_secret(r['raw']) if full else mask_secret(r['raw'])}"]
        if r["path"]:
            parts.append(f"file: {r['path']}" + (f":{r['line']}" if r["line"] else ""))
        if r["commit"]:
            n = len(r["commits"])
            parts.append(f"commit: {r['commit'][:10]}" + (f" (in {n} commits)" if n > 1 else ""))
        if r["author"] or r["email"]:
            who = r["author"] + (f" <{r['email']}>" if r["email"] else "")
            parts.append(f"author: {who.strip()}")
        if r["date"]:
            parts.append(f"date: {r['date']}")
        if r["message"]:
            parts.append(f"commit message: {r['message']}")
        if isinstance(r["entropy"], (int, float)) and r["entropy"]:
            parts.append(f"entropy: {r['entropy']:.2f}")
        results.append({
            "rule": r["rule"],
            "label": r["rule"] + (f" · {r['path'].rsplit('/', 1)[-1]}" if r["path"] else ""),
            "value": "; ".join(parts)[:900],
            "url": r["url"],
            "file": r["path"],
        })
    return results


async def clone_repo(ctx, url: str, dest) -> str | None:
    """Bare clone of `url` in `dest`. Returns None when it worked, otherwise the reason."""
    lines: list[str] = []
    git = shutil.which("git") or "git"
    code = await run_cli(
        ctx,
        [git, "-c", "credential.helper=", "clone", "--bare", "--quiet", url, str(dest)],
        cwd=ctx.workdir,
        # Never ask for a password: a private or missing repository fails at once.
        env_extra={"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "/bin/true", "SSH_ASKPASS": "/bin/true"},
        on_line=lines.append,
    )
    if code == 0:
        return None
    msg = next((l for l in reversed(lines) if l.lower().startswith(("fatal:", "error:", "remote:"))), "")
    msg = msg.split(":", 1)[-1].strip() if msg else f"git exit code {code}"
    if "could not read username" in msg.lower() or "authentication" in msg.lower():
        msg = "repository not found or private"
    return msg


async def list_owner_repos(owner: str, *, limit: int, forks: bool) -> tuple[list[str], int]:
    """Public repositories of a GitHub organization or user, most recently updated first.

    Returns (clone URLs, repositories skipped because they are forks or empty)."""
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = (os.getenv("GITHUB_TOKEN") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    urls: list[str] = []
    skipped = 0
    for page in range(1, 11):
        status, data = await http_get_json(
            f"{GITHUB_API}/users/{quote(owner)}/repos?type=owner&sort=pushed&per_page=100&page={page}",
            headers=headers,
        )
        if status == 404:
            raise ToolError(f"No GitHub organization or user named \"{owner}\".")
        if status in (403, 429):
            hint = "" if token else " Set GITHUB_TOKEN in the .env file to raise the limit."
            raise ToolError(f"GitHub refused the list of repositories (rate limit).{hint}")
        if status != 200 or not isinstance(data, list):
            raise ToolError(f"GitHub did not return the list of repositories (HTTP {status}).")
        for repo in data:
            if not isinstance(repo, dict) or not repo.get("html_url"):
                continue
            if (repo.get("fork") and not forks) or not repo.get("size"):
                skipped += 1
                continue
            if len(urls) < limit:
                urls.append(str(repo["html_url"]))
        if len(data) < 100 or len(urls) >= limit:
            break
    return urls, skipped


class Gitleaks(Tool):
    id = "gitleaks"
    name = "Gitleaks"
    runtime = "cli"
    binary = "gitleaks"
    description = (
        "Finds credentials and secrets (API keys, tokens, passwords, private keys) in the whole "
        "history of a Git repository, or of the public repositories of a GitHub organization or user, "
        "with ~200 rules for known services."
    )
    accepts = ("repo",)
    homepage = "https://github.com/gitleaks/gitleaks"
    options = (
        Option(
            "generic",
            "Generic matches",
            "select",
            "yes",
            (
                ("yes", "Included"),
                ("no", "Known services only"),
            ),
            help="The generic rule finds values that look like keys next to words such as \"token\" or \"password\": more results, more false positives.",
        ),
        Option(
            "repos",
            "Repositories (organization or user)",
            "select",
            "30",
            (
                ("10", "The 10 most recently updated"),
                ("30", "The 30 most recently updated"),
                ("100", "The 100 most recently updated"),
            ),
            help="Used only with github.com/name: each repository is downloaded and scanned in turn.",
        ),
        Option(
            "forks",
            "Forks",
            "select",
            "no",
            (
                ("no", "Skip forks"),
                ("yes", "Include forks"),
            ),
            help="Used only with github.com/name.",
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

    def available(self) -> bool:
        return shutil.which(self.binary) is not None and shutil.which("git") is not None

    async def scan_repo(self, ctx, binary: str, url: str, index: int, options: dict[str, str]) -> list[dict]:
        """Clones and scans one repository. Raises ToolError if it cannot be cloned or scanned."""
        dest = ctx.workdir / f"repo-{index}.git"
        report = ctx.workdir / f"report-{index}.json"
        try:
            reason = await clone_repo(ctx, url, dest)
            if reason:
                raise ToolError(f"{repo_name(url)} could not be downloaded: {reason}.")
            argv = [
                binary, "git", str(dest),
                "--no-banner", "--no-color", "--exit-code", "0",
                # "gitleaks:allow" comments in the target must not hide its secrets; its own
                # .gitleaks.toml is not read either, because a bare clone has no files on disk.
                "--ignore-gitleaks-allow",
                "--report-format", "json", "--report-path", str(report),
            ]
            # Default rules only: no configuration from the environment.
            env = {"GITLEAKS_CONFIG": "", "GITLEAKS_CONFIG_TOML": ""}
            code = await run_cli(ctx, argv, cwd=ctx.workdir, env_extra=env, on_line=lambda _l: None)
            try:
                items = json.loads(report.read_text(encoding="utf-8", errors="replace"))
            except (OSError, ValueError):
                raise ToolError(f"Gitleaks could not scan {repo_name(url)} (exit code {code}). Open the log for details.")
            return parse_report(items, repo_url=url, full=options["secrets"] == "full", generic=options["generic"] == "yes")
        finally:
            shutil.rmtree(dest, ignore_errors=True)
            report.unlink(missing_ok=True)

    async def run(self, ctx, target: str, options: dict[str, str]) -> None:
        binary = shutil.which(self.binary)
        if not binary or not shutil.which("git"):
            raise ToolError(f"{self.name} is not installed in this environment.")

        org = is_github_owner(target)
        if org:
            owner = repo_name(target)
            repos, skipped = await list_owner_repos(owner, limit=int(options["repos"]), forks=options["forks"] == "yes")
            ctx.log(f"[i] {owner}: {len(repos)} public repositories to scan" + (f" ({skipped} forks or empty skipped)" if skipped else ""))
            if not repos:
                ctx.set_summary(f"No public repositories to scan for {owner}")
                return
        else:
            repos = [target]

        files: set[tuple[str, str]] = set()
        with_secrets: set[str] = set()
        failed: list[str] = []
        rules: Counter = Counter()
        hidden = 0
        for i, url in enumerate(repos, 1):
            if org:
                ctx.log(f"[{i}/{len(repos)}] {repo_name(url)}")
            try:
                results = await self.scan_repo(ctx, binary, url, i, options)
            except ToolError as exc:
                if not org:
                    raise
                failed.append(repo_name(url))
                ctx.log(f"[!] {exc}")
                continue
            for r in results:
                if len(ctx.findings) >= MAX_FINDINGS:
                    hidden += 1
                    continue
                if ctx.finding(r["label"], value=r["value"], url=r["url"], group=repo_name(url) if org else GROUP_SECRETS):
                    files.add((url, r["file"]))
                    with_secrets.add(url)
                    rules[r["rule"]] += 1
            if results:
                ctx.log(f"[+] {len(results)} secrets in {repo_name(url)}")

        if hidden:
            ctx.log(f"[i] {hidden} more secrets not shown (limit of {MAX_FINDINGS}).")
        if failed:
            ctx.log(f"[i] Not scanned: {', '.join(failed[:20])}" + (" …" if len(failed) > 20 else ""))
        if org and len(failed) == len(repos):
            raise ToolError(f"No repository of {repo_name(target)} could be downloaded. Open the log for details.")

        n = len(ctx.findings)
        tail = f" ({len(failed)} not scanned)" if failed else ""
        if n == 0:
            ctx.set_summary((f"No secrets found in {len(repos) - len(failed)} repositories" if org else "No secrets found") + tail)
            return
        top = ", ".join(f"{k} {v}" for k, v in rules.most_common(3))
        where = f"{len(with_secrets)} of {len(repos)} repositories" if org else ("1 file" if len(files) == 1 else f"{len(files)} files")
        ctx.set_summary(("1 secret" if n == 1 else f"{n} secrets") + f" in {where}{tail} · {top}")
