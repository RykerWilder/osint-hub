"""Entity graph and scores of an analysis, built on top of the correlation.

The graph is the same everywhere: the analysis page draws it, the reports (PDF, HTML) print it and
the data exports (GraphML, CSV, STIX) carry it. Nodes:

- **target**: the value of a search (merged with the entity of the same value);
- **platform**: a service where an account was found;
- **entity**: an email, phone, username, name, domain or IP seen in the results.

Edges have a *relation* (account, found_in, email_domain, email_username) and a *strength*
(strong, medium, weak, ref): ``ref`` is a plain "this came from that search", the others are the
correlation's links. Every entity and account gets a *score* from 0 to 100 that says how much it
ties the searches together, and a confidence (high, medium, low) read from the score.
"""
from __future__ import annotations

import math
import random
from typing import Any

RANK = {"strong": 0, "medium": 1, "weak": 2, "ref": 3}
CONFIDENCE = (("high", 70), ("medium", 40), ("low", 0))
SEARCHABLE = {"email", "phone", "username", "domain"}


def confidence(score: int) -> str:
    return next(label for label, floor in CONFIDENCE if score >= floor)


def _tools(seen: list[dict[str, Any]], source: str | None = None) -> list[str]:
    out: list[str] = []
    for h in seen:
        if (source is None or h["source"] == source) and h.get("tool_name") and h["tool_name"] not in out:
            out.append(h["tool_name"])
    return out


def score_entities(corr: dict[str, Any]) -> None:
    """Adds ``score``, ``confidence`` and ``mentions`` to every entity and account (in place)."""
    derived: dict[tuple[str, str], list[str]] = {}
    for link in corr["links"]:
        if link.get("related"):
            for ref in (link["entity"], link["related"]):
                derived.setdefault((ref["type"], ref["value"]), []).append(link["strength"])
    for e in corr["entities"]:
        n = len(e["sources"])
        s = 18 + 26 * (n - 1)
        if e["targets"] and n > 1:
            s += 30  # a searched value that turns up in another search: the strongest kind of link
        for strength in derived.get((e["type"], e["value"]), []):
            s += {"strong": 18, "medium": 12, "weak": 6}[strength]
        s += min(8, len(e["seen"]))  # seen by many tools or in many results
        if e["targets"] and n == 1:
            s = max(s, 30)
        e["score"] = max(0, min(100, s))
        e["confidence"] = confidence(e["score"])
        e["mentions"] = len(e["seen"])
    for p in corr["platforms"]:
        n = len(p["hits"])
        p["score"] = min(100, 30 + 28 * (n - 1))
        p["confidence"] = confidence(p["score"])


def build_graph(sources: list[dict[str, Any]], corr: dict[str, Any]) -> dict[str, Any]:
    """Nodes and edges of the whole analysis (no limit: the viewers choose what to draw)."""
    nodes: dict[str, dict[str, Any]] = {}
    edges: dict[tuple[str, str], dict[str, Any]] = {}
    by_id = {s["id"]: s for s in sources}

    def add_edge(a: str | None, b: str | None, relation: str, strength: str, label: str, source_ids: list[str]) -> None:
        if not a or not b or a == b or a not in nodes or b not in nodes:
            return
        key = (a, b) if a < b else (b, a)
        cur = edges.get(key)
        if cur is None or RANK[strength] < RANK[cur["strength"]]:
            edges[key] = {"id": f"e{len(edges)}" if cur is None else cur["id"], "source": a, "target": b, "relation": relation, "strength": strength, "label": label, "sources": source_ids}
        elif RANK[strength] == RANK[cur["strength"]] and label not in cur["label"]:
            cur["label"] += f". {label}"  # two reasons for the same link: keep both
            cur["sources"] = sorted(set(cur["sources"]) | set(source_ids))

    src_node: dict[str, str] = {}
    ent_by_key = {(e["type"], e["value"]): e for e in corr["entities"]}
    for s in sources:
        ent = next((e for e in corr["entities"] if s["id"] in e["targets"]), None)
        nid = f"{ent['type']}:{ent['value']}" if ent else f"src:{s['id']}"
        src_node[s["id"]] = nid
        if nid in nodes:
            continue  # two searches of the same value: one node
        nodes[nid] = {
            "id": nid, "kind": "target", "type": s["type"], "label": s["target"], "value": ent["value"] if ent else s["target"],
            "searched": True, "sources": list(ent["sources"]) if ent else [s["id"]], "score": ent["score"] if ent else 30,
            "confidence": ent["confidence"] if ent else "low", "shared": bool(ent and len(ent["sources"]) > 1),
            "tools": _tools(ent["seen"]) if ent else [], "url": None,
        }

    for p in corr["platforms"]:
        nid = f"platform:{p['key']}"
        nodes[nid] = {
            "id": nid, "kind": "platform", "type": "platform", "label": p["label"], "value": p["key"], "searched": False,
            "sources": [h["source"] for h in p["hits"]], "score": p["score"], "confidence": p["confidence"],
            "shared": len(p["hits"]) > 1, "tools": list(dict.fromkeys(h["tool_name"] for h in p["hits"] if h.get("tool_name"))),
            "url": next((h["url"] for h in p["hits"] if h.get("url")), None),
        }
        for h in p["hits"]:
            add_edge(src_node.get(h["source"]), nid, "account", "medium" if len(p["hits"]) > 1 else "ref",
                     f"Account found by {h.get('tool_name') or 'a tool'}", [h["source"]])

    for e in corr["entities"]:
        nid = f"{e['type']}:{e['value']}"
        if e["targets"]:
            continue  # already a target node
        nodes[nid] = {
            "id": nid, "kind": "entity", "type": e["type"], "label": e["display"], "value": e["value"], "searched": False,
            "sources": list(e["sources"]), "score": e["score"], "confidence": e["confidence"], "shared": len(e["sources"]) > 1,
            "tools": _tools(e["seen"]), "url": None,
        }

    for e in corr["entities"]:
        nid = f"{e['type']}:{e['value']}"
        shared = len(e["sources"]) > 1
        for sid in e["sources"]:
            if sid in e["targets"]:
                continue
            tools = _tools(e["seen"], sid)
            strength = "strong" if e["targets"] else "medium" if shared else "ref"
            where = by_id.get(sid, {}).get("target", sid)
            add_edge(src_node.get(sid), nid, "found_in", strength, f"In the results of {where}" + (f" ({', '.join(tools)})" if tools else ""), [sid])

    for link in corr["links"]:
        if not link.get("related"):
            continue
        a = f"{link['entity']['type']}:{link['entity']['value']}"
        b = f"{link['related']['type']}:{link['related']['value']}"
        add_edge(a, b, link["kind"], link["strength"], link["reason"], list(link["sources"]))

    degree: dict[str, int] = {n: 0 for n in nodes}
    for ed in edges.values():
        degree[ed["source"]] += 1
        degree[ed["target"]] += 1
    for nid, n in nodes.items():
        n["degree"] = degree[nid]

    comps = _components(list(nodes), list(edges.values()))
    n_nodes, n_edges = len(nodes), len(edges)
    return {
        "nodes": sorted(nodes.values(), key=lambda n: (n["kind"] != "target", -n["score"], n["label"])),
        "edges": sorted(edges.values(), key=lambda e: (RANK[e["strength"]], e["source"], e["target"])),
        "stats": {
            "nodes": n_nodes,
            "edges": n_edges,
            "components": comps,
            "density": round(2 * n_edges / (n_nodes * (n_nodes - 1)), 4) if n_nodes > 1 else 0,
        },
    }


def _components(ids: list[str], edges: list[dict[str, Any]]) -> int:
    parent = {i: i for i in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for e in edges:
        ra, rb = find(e["source"]), find(e["target"])
        if ra != rb:
            parent[ra] = rb
    return len({find(i) for i in ids})


def select(graph: dict[str, Any], max_nodes: int = 60) -> dict[str, Any]:
    """The part of the graph worth drawing in a report: every searched value, then the accounts and
    entities with the best score (a search on thousands of sites can find hundreds of accounts)."""
    keep = {n["id"] for n in graph["nodes"] if n["kind"] == "target"}
    rest = [n for n in graph["nodes"] if n["kind"] != "target"]
    rest.sort(key=lambda n: (-n["score"], -n["degree"], n["label"]))
    keep |= {n["id"] for n in rest[:max_nodes]}
    nodes = [n for n in graph["nodes"] if n["id"] in keep]
    edges = [e for e in graph["edges"] if e["source"] in keep and e["target"] in keep]
    return {"nodes": nodes, "edges": edges, "hidden": max(0, len(rest) - max_nodes)}


def layout(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], width: float = 1000, height: float = 620, iterations: int = 260) -> dict[str, tuple[float, float]]:
    """Deterministic force layout (same input, same picture) for the printed reports."""
    n = len(nodes)
    if n == 0:
        return {}
    rnd = random.Random(7)
    pos = {}
    targets = [nd for nd in nodes if nd["kind"] == "target"]
    for i, nd in enumerate(nodes):
        if nd["kind"] == "target":
            ang = 2 * math.pi * targets.index(nd) / max(1, len(targets))
            r = 0.18 if len(targets) > 1 else 0
        else:
            ang = 2 * math.pi * i / n + rnd.random() * 0.3
            r = 0.42
        pos[nd["id"]] = [0.5 + math.cos(ang) * r, 0.5 + math.sin(ang) * r]
    idx = {nd["id"]: i for i, nd in enumerate(nodes)}
    ids = [nd["id"] for nd in nodes]
    k = math.sqrt(1.0 / n) * 1.1
    temp = 0.1
    for _ in range(iterations):
        disp = {i: [0.0, 0.0] for i in ids}
        for i in range(n):
            pa = pos[ids[i]]
            for j in range(i + 1, n):
                pb = pos[ids[j]]
                dx, dy = pa[0] - pb[0], pa[1] - pb[1]
                d = math.hypot(dx, dy) or 1e-4
                f = k * k / d
                if nodes[i]["kind"] == "target" and nodes[j]["kind"] == "target":
                    f *= 3
                disp[ids[i]][0] += dx / d * f
                disp[ids[i]][1] += dy / d * f
                disp[ids[j]][0] -= dx / d * f
                disp[ids[j]][1] -= dy / d * f
        for e in edges:
            if e["source"] not in idx or e["target"] not in idx:
                continue
            pa, pb = pos[e["source"]], pos[e["target"]]
            dx, dy = pa[0] - pb[0], pa[1] - pb[1]
            d = math.hypot(dx, dy) or 1e-4
            f = d * d / k
            disp[e["source"]][0] -= dx / d * f
            disp[e["source"]][1] -= dy / d * f
            disp[e["target"]][0] += dx / d * f
            disp[e["target"]][1] += dy / d * f
        for i in ids:
            p = pos[i]
            disp[i][0] += (0.5 - p[0]) * 0.6 * k
            disp[i][1] += (0.5 - p[1]) * 0.6 * k
            d = math.hypot(*disp[i]) or 1e-4
            step = min(d, temp)
            p[0] += disp[i][0] / d * step
            p[1] += disp[i][1] / d * step
        temp = max(0.004, temp * 0.985)
    xs = [p[0] for p in pos.values()]
    ys = [p[1] for p in pos.values()]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    mx, my = 90, 40
    out = {}
    for i, p in pos.items():
        x = mx + (p[0] - x0) / (x1 - x0) * (width - 2 * mx) if x1 > x0 else width / 2
        y = my + (p[1] - y0) / (y1 - y0) * (height - 2 * my - 14) if y1 > y0 else height / 2
        out[i] = (round(x, 1), round(y, 1))
    return out
