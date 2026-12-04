"""Analyses: named groups of results taken from past searches, correlated automatically.

An analysis keeps a *copy* of the results it was given (the findings of the chosen tools),
not a reference to the search: deleting a search, or the history pruning old ones, does not
empty an analysis. One JSON file per analysis, next to the searches.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
from pathlib import Path
from typing import Any

from .models import Scan, now_iso

log = logging.getLogger("osint.analyses")
_ID = re.compile(r"^[a-f0-9]{10}$")
MAX_NAME = 80
MAX_NOTES = 20000
MAX_SOURCES = 50


def clean_name(raw: Any) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Give the analysis a name.")
    name = " ".join(raw.split())
    if len(name) > MAX_NAME:
        raise ValueError(f"The name can be at most {MAX_NAME} characters long.")
    return name


def source_from_scan(scan: Scan, tools: list[str] | None) -> dict[str, Any]:
    """Copy of a finished search, limited to the chosen tools (all of them when `tools` is None)."""
    jobs = [j for j in scan.jobs if tools is None or j.tool in tools]
    if tools is not None:
        missing = set(tools) - {j.tool for j in scan.jobs}
        if missing:
            raise ValueError(f"The search {scan.target} has no results from: {', '.join(sorted(missing))}.")
    if not jobs:
        raise ValueError(f"Choose at least one tool of the search {scan.target}.")
    return {
        "id": scan.id,  # one search appears at most once in an analysis
        "scan_id": scan.id,
        "target": scan.target,
        "type": scan.type,
        "scan_created_at": scan.created_at,
        "added_at": now_iso(),
        "jobs": [
            {
                "tool": j.tool,
                "tool_name": j.tool_name,
                "status": j.status,
                "summary": j.summary,
                "findings": [f.to_dict() for f in j.findings],
            }
            for j in jobs
        ],
    }


def summary(a: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": a["id"],
        "name": a["name"],
        "created_at": a["created_at"],
        "updated_at": a["updated_at"],
        "sources": [
            {"id": s["id"], "target": s["target"], "type": s["type"], "findings_count": sum(len(j["findings"]) for j in s["jobs"])}
            for s in a["sources"]
        ],
    }


class AnalysisStore:
    def __init__(self, data_dir: Path):
        self.dir = data_dir / "analyses"
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.items: dict[str, dict[str, Any]] = {}
        for path in sorted(self.dir.glob("*.json")):
            try:
                a = json.loads(path.read_text(encoding="utf-8"))
                if _ID.match(a.get("id", "")):
                    self.items[a["id"]] = a
            except Exception as exc:  # a corrupt file does not block startup
                log.warning("Analysis %s is not readable: %s", path.name, exc)

    def _path(self, aid: str) -> Path:
        if not _ID.match(aid):
            raise ValueError("Invalid analysis ID")
        return self.dir / f"{aid}.json"

    def _save(self, a: dict[str, Any]) -> None:
        path = self._path(a["id"])
        tmp = path.with_name(f".{a['id']}.{secrets.token_hex(3)}.tmp")
        with self._lock:
            tmp.write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)

    def list(self) -> list[dict[str, Any]]:
        return sorted(self.items.values(), key=lambda a: a["updated_at"], reverse=True)

    def get(self, aid: str) -> dict[str, Any] | None:
        return self.items.get(aid) if _ID.match(aid or "") else None

    def create(self, name: str, sources: list[dict[str, Any]]) -> dict[str, Any]:
        now = now_iso()
        a = {"id": secrets.token_hex(5), "name": name, "notes": "", "created_at": now, "updated_at": now, "sources": []}
        self._merge(a, sources)
        self.items[a["id"]] = a
        self._save(a)
        return a

    def update(self, a: dict[str, Any], *, name: str | None = None, notes: str | None = None) -> None:
        if name is not None:
            a["name"] = name
        if notes is not None:
            a["notes"] = notes
        a["updated_at"] = now_iso()
        self._save(a)

    def add_sources(self, a: dict[str, Any], sources: list[dict[str, Any]]) -> None:
        self._merge(a, sources)
        a["updated_at"] = now_iso()
        self._save(a)

    def remove_source(self, a: dict[str, Any], source_id: str) -> bool:
        before = len(a["sources"])
        a["sources"] = [s for s in a["sources"] if s["id"] != source_id]
        if len(a["sources"]) == before:
            return False
        a["updated_at"] = now_iso()
        self._save(a)
        return True

    def delete(self, aid: str) -> None:
        self.items.pop(aid, None)
        try:
            self._path(aid).unlink()
        except FileNotFoundError:
            pass

    @staticmethod
    def _merge(a: dict[str, Any], sources: list[dict[str, Any]]) -> None:
        """Adds the sources; a search already in the analysis is replaced with the new copy."""
        by_id = {s["id"]: s for s in a["sources"]}
        for s in sources:
            by_id[s["id"]] = s
        if len(by_id) > MAX_SOURCES:
            raise ValueError(f"An analysis can hold at most {MAX_SOURCES} searches.")
        a["sources"] = sorted(by_id.values(), key=lambda s: s["scan_created_at"])


def render_text(a: dict[str, Any], corr: dict[str, Any], app_name: str) -> str:
    """Plain-text report of an analysis: sources, links found, shared platforms, all entities."""
    from .correlate import TYPE_LABELS

    line, double = "-" * 64, "=" * 64
    names = {s["id"]: f"{s['target']} ({s['type']})" for s in a["sources"]}
    out = [double, f"{app_name}: analysis \"{a['name']}\"", f"Created {a['created_at']}, updated {a['updated_at']}", double, ""]
    out.append(f"SOURCES ({len(a['sources'])})")
    out.append(line)
    for s in a["sources"]:
        n = sum(len(j["findings"]) for j in s["jobs"])
        tools = ", ".join(j["tool_name"] for j in s["jobs"])
        out.append(f"- {names[s['id']]}: {n} results from {tools}")
    out += ["", f"LINKS FOUND ({len(corr['links'])})", line]
    if not corr["links"]:
        out.append("No links between the sources yet.")
    for link in corr["links"]:
        out.append(f"[{link['strength']}] {link['reason']}")
        out.append("    between: " + "; ".join(names.get(sid, sid) for sid in link["sources"]))
    platforms = [p for p in corr["platforms"] if len(p["hits"]) >= 2]
    if platforms:
        out += ["", f"PLATFORMS IN COMMON ({len(platforms)})", line]
        for p in platforms:
            out.append(f"- {p['label']}: " + "; ".join(names.get(h["source"], h["source"]) for h in p["hits"]))
    out += ["", f"ENTITIES ({len(corr['entities'])})", line]
    for e in corr["entities"]:
        where = "; ".join(names.get(sid, sid) for sid in e["sources"])
        out.append(f"{TYPE_LABELS[e['type']]:<9} {e['display']}  [{where}]")
    if a.get("notes"):
        out += ["", "NOTES", line, a["notes"]]
    out.append("")
    return "\n".join(out)
