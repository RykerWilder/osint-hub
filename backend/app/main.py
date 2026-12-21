"""HTTP API (Starlette): tools, scans, live events (SSE), TXT reports and analysis exports."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import shutil
import time
from contextlib import asynccontextmanager
from typing import Any

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import Route

from . import analyses as analyses_mod
from . import export as export_mod
from . import report
from .correlate import correlate
from .config import load_settings
from .manager import ScanManager
from .models import now_iso
from .store import Store
from .tools import REGISTRY, TOOLS
from .validators import TYPE_META, TYPES, clean_filename, normalize_target, safe_extension

SCAN_ID = re.compile(r"^[a-f0-9]{10}$")
JOB_ID = re.compile(r"^[a-f0-9]{8}$")
SNAPSHOT_LOG_LINES = 500


@asynccontextmanager
async def lifespan(app: Starlette):
    settings = load_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    manager = ScanManager(settings, Store(settings.data_dir))
    await manager.load()
    app.state.settings = settings
    app.state.manager = manager
    app.state.analyses = analyses_mod.AnalysisStore(settings.data_dir)
    yield
    await manager.shutdown()


# ---------------------------------------------------------------- helpers
def _manager(request: Request) -> ScanManager:
    return request.app.state.manager


def _scan_or_404(request: Request, scan_id: str):
    scan = _manager(request).get(scan_id) if SCAN_ID.match(scan_id) else None
    if scan is None:
        raise HTTPException(404, "Scan not found.")
    return scan


async def _json_body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "The request body is not valid JSON.")
    if not isinstance(body, dict):
        raise HTTPException(400, "The request body must be a JSON object.")
    return body


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _select_tools(type_: str, requested: Any) -> list[str]:
    """Tools to run: the requested ones (validated) or all the available ones for the type."""
    candidates = [t for t in TOOLS if type_ in t.accepts]
    if requested is None:
        selected = [t.id for t in candidates if t.available()]
    else:
        if not isinstance(requested, list) or not all(isinstance(x, str) for x in requested):
            raise HTTPException(422, "Invalid tool list.")
        selected = []
        for tid in dict.fromkeys(requested):
            tool = REGISTRY.get(tid)
            if tool is None or type_ not in tool.accepts:
                raise HTTPException(422, f"The tool \"{tid}\" does not handle this data type.")
            if not tool.available():
                raise HTTPException(422, f"{tool.name} is not installed in this environment.")
            selected.append(tid)
    if not selected:
        raise HTTPException(422, "Select at least one tool.")
    return selected


def _txt_response(text: str, name: str) -> Response:
    return PlainTextResponse(
        text,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )


# ---------------------------------------------------------------- endpoints
async def health(request: Request) -> Response:
    return JSONResponse({"status": "ok"})


async def tools_list(request: Request) -> Response:
    return JSONResponse(
        {
            "app": {"name": request.app.state.settings.app_name},
            "limits": {"max_upload_mb": request.app.state.settings.max_upload_mb},
            "types": TYPE_META,
            "tools": [t.public() for t in TOOLS],
        }
    )


async def scans_list(request: Request) -> Response:
    return JSONResponse([s.summary() for s in _manager(request).list()])


async def scans_clear(request: Request) -> Response:
    """Deletes the whole history in one go. Analyses keep their own copy of the results."""
    deleted = await _manager(request).delete_all()
    return JSONResponse({"deleted": deleted})


async def scans_create(request: Request) -> Response:
    body = await _json_body(request)
    type_ = body.get("type")
    if type_ not in TYPES:
        raise HTTPException(422, "Unsupported data type.")
    if type_ == "file":
        raise HTTPException(422, "To analyse a file use the upload endpoint (POST /api/scans/file).")
    try:
        target = normalize_target(type_, str(body.get("target", "")), region=request.app.state.settings.default_phone_region)
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    selected = _select_tools(type_, body.get("tools"))
    options = body.get("options")
    try:
        scan = await _manager(request).create_scan(target, type_, selected, options if isinstance(options, dict) else {})
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return JSONResponse(scan.to_dict(logs=0), status_code=201)


async def scans_upload(request: Request) -> Response:
    """Analyse a file: the request body is the file itself (no multipart).

    Query: filename (original name), modified (original modification time, ms), tools (comma-separated ids).
    """
    settings = request.app.state.settings
    limit = settings.max_upload_mb * 1024 * 1024
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, f"File too large: the limit is {settings.max_upload_mb} MB.")

    name = clean_filename(request.query_params.get("filename"))
    tools_param = request.query_params.get("tools")
    requested = [t for t in tools_param.split(",") if t] if tools_param else None
    selected = _select_tools("file", requested)

    folder = settings.upload_dir / secrets.token_hex(8)
    folder.mkdir(parents=True, exist_ok=True)
    ext = safe_extension(name)
    path = folder / (f"upload.{ext}" if ext else "upload")
    try:
        size = 0
        with open(path, "wb") as fh:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"File too large: the limit is {settings.max_upload_mb} MB.")
                await asyncio.to_thread(fh.write, chunk)
        if size == 0:
            raise HTTPException(422, "The file is empty.")
        modified = request.query_params.get("modified", "")
        if modified.isdigit():  # the original modification time stays visible in the file metadata
            secs = int(modified) / 1000
            if 0 < secs < time.time() + 86400:
                os.utime(path, (secs, secs))
        scan = await _manager(request).create_scan(name, "file", selected, {}, input_path=path)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return JSONResponse(scan.to_dict(logs=0), status_code=201)


async def scan_detail(request: Request) -> Response:
    scan = _scan_or_404(request, request.path_params["scan_id"])
    if request.method == "DELETE":
        await _manager(request).delete_scan(scan)
        return Response(status_code=204)
    return JSONResponse(scan.to_dict(logs=SNAPSHOT_LOG_LINES))


async def scan_cancel(request: Request) -> Response:
    scan = _scan_or_404(request, request.path_params["scan_id"])
    await _manager(request).cancel_scan(scan)
    return JSONResponse({"ok": True})


async def scan_events(request: Request) -> Response:
    scan = _scan_or_404(request, request.path_params["scan_id"])
    manager = _manager(request)
    queue = manager.subscribe(scan.id)  # before the snapshot: no event is lost

    async def stream():
        try:
            snapshot = scan.to_dict(logs=SNAPSHOT_LOG_LINES)
            snapshot["server_time"] = now_iso()  # lets the browser correct the clock offset
            yield "retry: 3000\n\n"
            yield _sse("snapshot", snapshot)
            if scan.status != "running":
                yield _sse("end", {})
                return
            while True:
                try:
                    event, data = await asyncio.wait_for(queue.get(), timeout=15)
                except TimeoutError:
                    yield ": ping\n\n"
                    continue
                yield _sse(event, data)
                if event == "end":
                    return
        finally:
            manager.unsubscribe(scan.id, queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def scan_report(request: Request) -> Response:
    scan = _scan_or_404(request, request.path_params["scan_id"])
    name = request.app.state.settings.app_name
    logs = request.query_params.get("logs") == "1"
    return _txt_response(report.render_scan(scan, name, include_logs=logs), report.filename(name, scan))


async def job_report(request: Request) -> Response:
    scan = _scan_or_404(request, request.path_params["scan_id"])
    job_id = request.path_params["job_id"]
    job = scan.job(job_id) if JOB_ID.match(job_id) else None
    if job is None:
        raise HTTPException(404, "Tool not found in this scan.")
    name = request.app.state.settings.app_name
    logs = request.query_params.get("logs") == "1"
    return _txt_response(report.render_job(scan, job, name, include_logs=logs), report.filename(name, scan, job))


# ---------------------------------------------------------------- analyses
def _analysis_or_404(request: Request) -> dict[str, Any]:
    a = request.app.state.analyses.get(request.path_params["analysis_id"])
    if a is None:
        raise HTTPException(404, "Analysis not found.")
    return a


def _sources_from_body(request: Request, raw: Any) -> list[dict[str, Any]]:
    """[{scan_id, tools?}] -> copies of the finished searches, validated."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise HTTPException(422, "Invalid list of searches.")
    out = []
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("scan_id"), str):
            raise HTTPException(422, "Invalid list of searches.")
        scan = _manager(request).get(item["scan_id"]) if SCAN_ID.match(item["scan_id"]) else None
        if scan is None:
            raise HTTPException(422, "One of the chosen searches no longer exists.")
        if scan.status == "running":
            raise HTTPException(422, f"The search {scan.target} is still running: add it when it is over.")
        tools = item.get("tools")
        if tools is not None and (not isinstance(tools, list) or not all(isinstance(t, str) for t in tools)):
            raise HTTPException(422, "Invalid tool list.")
        records = item.get("records")
        if records is not None:
            if not isinstance(records, list) or not records or len(records) > 5000 or not all(
                isinstance(r, dict) and isinstance(r.get("tool"), str) and isinstance(r.get("label"), str) for r in records
            ):
                raise HTTPException(422, "Invalid list of results.")
            records = [{k: r.get(k) for k in ("tool", "group", "label", "value", "url")} for r in records]
        try:
            out.append(analyses_mod.source_from_scan(scan, tools, records))
        except ValueError as exc:
            raise HTTPException(422, str(exc))
    return out


def _analysis_full(a: dict[str, Any]) -> dict[str, Any]:
    corr = correlate(a["sources"])
    corr["summary"] = export_mod.narrative(corr)
    return {**a, "correlation": corr}


async def analyses_list(request: Request) -> Response:
    return JSONResponse([analyses_mod.summary(a) for a in request.app.state.analyses.list()])


async def analyses_create(request: Request) -> Response:
    body = await _json_body(request)
    try:
        name = analyses_mod.clean_name(body.get("name"))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    sources = _sources_from_body(request, body.get("sources"))
    try:
        a = await asyncio.to_thread(request.app.state.analyses.create, name, sources)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return JSONResponse(_analysis_full(a), status_code=201)


async def analysis_detail(request: Request) -> Response:
    store = request.app.state.analyses
    a = _analysis_or_404(request)
    if request.method == "DELETE":
        await asyncio.to_thread(store.delete, a["id"])
        return Response(status_code=204)
    if request.method == "PATCH":
        body = await _json_body(request)
        name = notes = None
        try:
            if "name" in body:
                name = analyses_mod.clean_name(body["name"])
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        if "notes" in body:
            if not isinstance(body["notes"], str) or len(body["notes"]) > analyses_mod.MAX_NOTES:
                raise HTTPException(422, f"Notes must be text of at most {analyses_mod.MAX_NOTES} characters.")
            notes = body["notes"]
        await asyncio.to_thread(store.update, a, name=name, notes=notes)
    return JSONResponse(_analysis_full(a))


async def analysis_sources(request: Request) -> Response:
    a = _analysis_or_404(request)
    body = await _json_body(request)
    sources = _sources_from_body(request, body.get("sources"))
    if not sources:
        raise HTTPException(422, "Choose at least one search.")
    try:
        await asyncio.to_thread(request.app.state.analyses.add_sources, a, sources)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return JSONResponse(_analysis_full(a))


async def analysis_source_delete(request: Request) -> Response:
    a = _analysis_or_404(request)
    removed = await asyncio.to_thread(request.app.state.analyses.remove_source, a, request.path_params["source_id"])
    if not removed:
        raise HTTPException(404, "This search is not part of the analysis.")
    return JSONResponse(_analysis_full(a))


async def analysis_record_remove(request: Request) -> Response:
    a = _analysis_or_404(request)
    body = await _json_body(request)
    if not isinstance(body.get("source_id"), str) or not isinstance(body.get("tool"), str) or not isinstance(body.get("record"), dict):
        raise HTTPException(422, "Say which result to remove.")
    removed = await asyncio.to_thread(request.app.state.analyses.remove_record, a, body["source_id"], body["tool"], body["record"])
    if not removed:
        raise HTTPException(404, "This result is not part of the analysis.")
    return JSONResponse(_analysis_full(a))


async def analysis_report(request: Request) -> Response:
    a = _analysis_or_404(request)
    app_name = request.app.state.settings.app_name
    text = analyses_mod.render_text(a, correlate(a["sources"]), app_name)
    slug = re.sub(r"[^A-Za-z0-9]+", "-", a["name"]).strip("-").lower()[:40] or "analysis"
    safe_app = re.sub(r"[^A-Za-z0-9_-]+", "-", app_name).strip("-") or "osint-hub"
    return _txt_response(text, f"{safe_app}-analysis-{slug}.txt")


async def analysis_export(request: Request) -> Response:
    """The analysis in one of the export formats (PDF, HTML, Markdown, TXT, Excel, CSV, JSON, GraphML, STIX).
    With ?inline=1 the HTML and PDF reports open in the browser instead of being downloaded."""
    a = _analysis_or_404(request)
    fmt = request.path_params["fmt"]
    if fmt not in export_mod.FORMATS:
        raise HTTPException(404, f"Unknown format. Available: {', '.join(export_mod.FORMATS)}.")
    app_name = request.app.state.settings.app_name
    corr = correlate(a["sources"])
    try:
        body = await asyncio.to_thread(export_mod.render, fmt, a, corr, app_name, analyses_mod.render_text)
    except ImportError:
        raise HTTPException(503, "The PDF library is not installed: rebuild the backend image (docker compose up -d --build).")
    name = export_mod.filename(app_name, a, fmt)
    inline = request.query_params.get("inline") == "1" and fmt in ("html", "pdf")
    headers = {
        "Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{name}"',
        "Cache-Control": "no-store",
        # The report shows data taken from the web: no script, no external resource, ever
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; frame-ancestors 'none'",
    }
    return Response(body, media_type=export_mod.FORMATS[fmt]["media"], headers=headers)


async def http_error(request: Request, exc: HTTPException) -> Response:
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


routes = [
    Route("/api/health", health),
    Route("/api/tools", tools_list),
    Route("/api/scans", scans_list, methods=["GET"]),
    Route("/api/scans", scans_create, methods=["POST"]),
    Route("/api/scans", scans_clear, methods=["DELETE"]),
    Route("/api/scans/file", scans_upload, methods=["POST"]),
    Route("/api/scans/{scan_id}", scan_detail, methods=["GET", "DELETE"]),
    Route("/api/scans/{scan_id}/cancel", scan_cancel, methods=["POST"]),
    Route("/api/scans/{scan_id}/events", scan_events),
    Route("/api/scans/{scan_id}/report.txt", scan_report),
    Route("/api/scans/{scan_id}/jobs/{job_id}/report.txt", job_report),
    Route("/api/analyses", analyses_list, methods=["GET"]),
    Route("/api/analyses", analyses_create, methods=["POST"]),
    Route("/api/analyses/{analysis_id}", analysis_detail, methods=["GET", "PATCH", "DELETE"]),
    Route("/api/analyses/{analysis_id}/sources", analysis_sources, methods=["POST"]),
    Route("/api/analyses/{analysis_id}/sources/{source_id}", analysis_source_delete, methods=["DELETE"]),
    Route("/api/analyses/{analysis_id}/records/remove", analysis_record_remove, methods=["POST"]),
    Route("/api/analyses/{analysis_id}/report.txt", analysis_report),
    Route("/api/analyses/{analysis_id}/export/{fmt}", analysis_export),
]

app = Starlette(routes=routes, lifespan=lifespan, exception_handlers={HTTPException: http_error})
