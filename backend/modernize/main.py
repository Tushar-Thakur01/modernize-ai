import asyncio
import io
import json
import os
import sqlite3
import threading
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from . import agent
from .analysis import analyze, impact, finding
from .execution import docker_available, prepare_verification_lock, verify, compare
from .workspace import DATA, DEMOS, SECRET, WorkspaceError, files, git, ingest, read_text, redact, remove_snapshot, safe_file

executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="modernize")
mutation = threading.RLock()
projects_dir = DATA / "projects"
SHOWCASE = os.getenv("MODERNIZE_SHOWCASE") == "1"


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def database():
    DATA.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATA / "modernize.sqlite3", timeout=10)
    try:
        connection.execute("CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, type TEXT NOT NULL, data TEXT NOT NULL)")
        connection.execute("CREATE INDEX IF NOT EXISTS records_type ON records(type)")
        yield connection
        connection.commit()
    finally:
        connection.close()


def put_many(*entries):
    with database() as conn:
        conn.executemany("INSERT INTO records VALUES (?, ?, ?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                         [(item["id"], kind, json.dumps(item, ensure_ascii=False)) for kind, item in entries])


def put(kind, item):
    put_many((kind, item))


def get(kind, identifier):
    with database() as conn:
        row = conn.execute("SELECT data FROM records WHERE type=? AND id=?", (kind, identifier)).fetchone()
    if row is None:
        raise HTTPException(404, f"{kind.capitalize()} was not found.")
    return json.loads(row[0])


def rows(kind):
    with database() as conn:
        result = conn.execute("SELECT data FROM records WHERE type=? ORDER BY rowid DESC", (kind,)).fetchall()
    return [json.loads(row[0]) for row in result]


def job_for(project_id):
    return next((job for job in rows("job") if job["project_id"] == project_id), None)


def plans_for(project_id):
    return [plan for plan in rows("plan") if plan["project_id"] == project_id]


def path_for(project):
    path = projects_dir / project["id"] / "repo"
    if not path.is_dir() or path.resolve() != path:
        raise WorkspaceError("The isolated project directory is missing or moved.")
    return path


def project_view(project):
    return {k: v for k, v in project.items() if k not in {"analysis", "inventory"}}


def project_idle(project_id):
    project = get("project", project_id)
    job = job_for(project_id)
    if job and job["state"] in {"queued", "running"}:
        raise HTTPException(409, "An operation is already running for this repository.")
    return project


def can_plan(project):
    active = project["active_plan"]
    return not active or get("plan", active)["status"] == "verified"


def recover_jobs():
    for job in rows("job"):
        if job["state"] not in {"queued", "running"}:
            continue
        with mutation:
            try:
                project = get("project", job["project_id"])
                plan = get("plan", job["plan_id"]) if job.get("plan_id") else None
                if plan and plan["status"] == "applying":
                    agent.reset(path_for(project), plan["base"])
                    plan["status"] = "ready"
                    put("plan", plan)
            except (WorkspaceError, HTTPException, OSError):
                pass
            job["state"] = "failed"
            job["error"] = "The application stopped during the operation."
            put("job", job)


@asynccontextmanager
async def lifespan(_app):
    if SHOWCASE:
        seed_showcase()
    else:
        recover_jobs()
    yield


app = FastAPI(title="ModernizeAI", version="1.0", lifespan=lifespan)


@app.middleware("http")
async def local_only(request, call_next):
    host = request.headers.get("host", "").lower().split(":")[0]
    origin = request.headers.get("origin")
    allowed = {"http://127.0.0.1:3000", "http://localhost:3000", "http://127.0.0.1:8000", "http://localhost:8000", "http://testserver"}
    extra = os.getenv("MODERNIZE_UI_ORIGIN")
    if extra:
        allowed.add(extra)
    if host not in {"127.0.0.1", "localhost", "testserver"} or (origin and origin not in allowed):
        return JSONResponse({"detail": "Use the application from its local browser address."}, status_code=403)
    if SHOWCASE and request.method not in {"GET", "HEAD"}:
        return JSONResponse({"detail": "The public showcase is read-only."}, status_code=405,
                            headers={"Allow": "GET, HEAD"})
    if request.method in {"POST", "DELETE", "PUT", "PATCH"} and request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "Cross-site requests are disabled."}, status_code=403)
    result = await call_next(request)
    result.headers["X-Content-Type-Options"] = "nosniff"
    return result


@app.exception_handler(WorkspaceError)
async def workspace_error(_request, exc):
    return JSONResponse({"detail": redact(str(exc))}, status_code=400)


class ImportRequest(BaseModel):
    kind: Literal["github", "local", "demo"]
    source: str = Field(min_length=1, max_length=800)


class PlanRequest(BaseModel):
    path: str | None = Field(default=None, max_length=240)
    finding_id: str | None = Field(default=None, max_length=32)
    request: str = Field(default="Modernize the selected JavaScript code while preserving behavior.", min_length=1, max_length=1200)
    demo: bool = False


@app.get("/", include_in_schema=False)
def open_workspace():
    return RedirectResponse("http://127.0.0.1:3000/", status_code=307)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/settings")
def settings():
    if SHOWCASE:
        offline = {"available": False, "model": "", "installed": [], "detail": "Recorded showcase"}
        return {"showcase": True, "ai": {"provider": "unknown", **offline}, "ollama": offline,
                "docker": False, "local_imports": False, "execution_image": "node:22-bookworm-slim",
                "project_limit": 4000, "correction_limit": 2}
    ai = agent.provider_status()
    ollama = ai if ai["provider"] == "ollama" else agent.ollama_status()
    return {"ai": ai, "ollama": {key: value for key, value in ollama.items() if key != "provider"},
            "docker": docker_available(),
            "local_imports": bool(os.getenv("MODERNIZE_IMPORT_ROOT")), "execution_image": "node:22-bookworm-slim",
            "project_limit": 4000, "correction_limit": 2}


@app.get("/api/demos")
def demos():
    return [{"id": slug, "name": name} for slug, name in DEMOS.items()]


@app.get("/api/projects")
def projects():
    return [project_view(project) for project in rows("project")]


@app.post("/api/projects", status_code=201)
def import_project(request: ImportRequest):
    identifier = uuid4().hex
    directory = projects_dir / identifier
    projects_dir.mkdir(parents=True, exist_ok=True)
    try:
        project = ingest(directory, request.kind, request.source.strip())
        project.update(id=identifier, created=now(), active_plan=None, inventory=None)
        project["analysis"] = analyze(path_for(project))
        put("project", project)
        return project_view(project)
    except (OSError, WorkspaceError):
        if directory.is_dir() and directory.resolve().parent == projects_dir:
            remove_snapshot(directory, projects_dir)
        raise


def seed_showcase():
    if rows("project"):
        raise RuntimeError("The showcase requires a fresh application data directory.")
    snapshot = json.loads(Path(__file__).with_name("commerce-showcase.json").read_text(encoding="utf-8"))
    project = import_project(ImportRequest(kind="demo", source="legacy-commerce"))
    project = get("project", project["id"])
    root = path_for(project)
    recorded = snapshot["change"]
    patch = agent.Patch(explanation=snapshot["explanation"], edits=[
        agent.Edit(path=recorded["path"], content=recorded["modified"]),
    ])
    changes = agent.validate_patch(root, patch, [recorded["path"]])
    if len(changes) != 1 or changes[0]["original"] != recorded["original"]:
        raise RuntimeError("The recorded patch no longer matches the bundled Commerce source.")
    report = snapshot["report"]
    plan = {key: snapshot[key] for key in ("created", "engine", "explanation", "plan", "finding")}
    plan.update(id=uuid4().hex, project_id=project["id"], status="verified", base=project["base"],
                commit=agent.commit_patch(root, changes, project["base"]), changes=changes,
                report=report, previous_plan=None)
    project.update(active_plan=plan["id"], analysis=with_inventory(analyze(root), report["after"]),
                   inventory=report["after"])
    job = {**job_record(project["id"], "apply", plan["id"]), "state": "complete", "events": snapshot["events"]}
    put_many(("project", project), ("plan", plan), ("job", job))


@app.get("/api/projects/{project_id}")
def project_details(project_id: str):
    project = get("project", project_id)
    return {**project_view(project), "analysis": project["analysis"], "plans": plans_for(project_id),
            "job": job_for(project_id), "inventory": project["inventory"]}


@app.delete("/api/projects/{project_id}", status_code=204)
def delete_project(project_id: str):
    with mutation:
        project = project_idle(project_id)
        target = projects_dir / project["id"]
        if target.resolve() != target or target.parent != projects_dir:
            raise WorkspaceError("The workspace cannot be removed safely.")
        if target.is_dir():
            remove_snapshot(target, projects_dir)
        with database() as connection:
            connection.executemany("DELETE FROM records WHERE id=?", [
                (project_id,), *((plan["id"],) for plan in plans_for(project_id)),
                *((job["id"],) for job in rows("job") if job["project_id"] == project_id),
            ])
    return Response(status_code=204)


@app.get("/api/projects/{project_id}/source")
def source(project_id: str, path: str = Query(max_length=240)):
    root = path_for(get("project", project_id))
    file = safe_file(root, path)
    if not file.is_file():
        raise HTTPException(404, "Source file was not found.")
    return {"path": path, "content": redact(read_text(file))}


@app.get("/api/projects/{project_id}/impact")
def file_impact(project_id: str, path: str = Query(max_length=240)):
    return impact(get("project", project_id)["analysis"], path)


@app.post("/api/projects/{project_id}/plans", status_code=201)
def create_plan(project_id: str, request: PlanRequest):
    with mutation:
        project = project_idle(project_id)
        if not can_plan(project):
            raise HTTPException(409, "Roll back the unverified change before starting another plan.")
        root = path_for(project)
        base = git(root, "rev-parse", "HEAD").stdout.strip()
    plan, engine, selected = agent.prepare(root, project["analysis"], request.path, request.finding_id,
                                           redact(request.request), request.demo and project["kind"] == "demo")
    with mutation:
        current = project_idle(project_id)
        if not can_plan(current) or base != git(root, "rev-parse", "HEAD").stdout.strip():
            raise HTTPException(409, "The repository changed while the plan was being generated.")
        record = {"id": uuid4().hex, "project_id": project_id, "created": now(), "status": "draft",
                  "engine": engine, "plan": plan.model_dump(), "finding": selected, "base": base,
                  "previous_plan": current["active_plan"],
                  "changes": [], "report": None, "explanation": None}
        put("plan", record)
    return record


@app.post("/api/plans/{plan_id}/approve")
def approve(plan_id: str):
    with mutation:
        plan = get("plan", plan_id)
        project = project_idle(plan["project_id"])
        root = path_for(project)
        if plan["status"] != "draft" or not can_plan(project) or git(root, "rev-parse", "HEAD").stdout.strip() != plan["base"]:
            raise HTTPException(409, "Only a current draft can be approved.")
    patch = agent.propose(root, plan)
    with mutation:
        current = get("plan", plan_id)
        project = project_idle(plan["project_id"])
        if current["status"] != "draft" or not can_plan(project) or git(root, "rev-parse", "HEAD").stdout.strip() != plan["base"]:
            raise HTTPException(409, "The draft or repository changed during proposal generation.")
        changes = agent.validate_patch(root, patch, plan["plan"]["affected_files"])
        current.update(status="ready", changes=changes, explanation=redact(patch.explanation), approved=now())
        put("plan", current)
        return current


@app.post("/api/plans/{plan_id}/reject")
def reject(plan_id: str):
    with mutation:
        plan = get("plan", plan_id)
        project_idle(plan["project_id"])
        if plan["status"] not in {"draft", "ready"}:
            raise HTTPException(409, "Only a draft or proposed patch can be rejected.")
        plan["status"] = "rejected"
        put("plan", plan)
        return plan


def with_inventory(analysis, data):
    items = []
    for package, severity in (data.get("advisories") or {}).items():
        items.append(finding("package-lock.json", 1, "npm-advisory", {"moderate": "medium", "critical": "high"}.get(severity, severity if severity in {"high", "low"} else "low"),
                             "Vulnerable npm dependency", f"npm audit reported {redact(package)} ({redact(severity)}).",
                             "Review the advisory and choose a compatible patched version.", "npm audit"))
    for package, version in (data.get("outdated") or {}).items():
        items.append(finding("package.json", 1, "npm-outdated", "low", "Outdated npm dependency",
                             f"{redact(package)}: installed {version.get('current', 'unavailable')}; latest {version.get('latest', 'unavailable')}.",
                             "Review release notes and upgrade within a compatible range.", "npm outdated"))
    return {**analysis, "findings": [*analysis["findings"], *items]}


def emit_event(job, message):
    job["events"].append({"time": now(), "message": redact(message)})
    put("job", job)


def job_record(project_id, action, plan_id=None):
    return {"id": uuid4().hex, "project_id": project_id, "plan_id": plan_id, "action": action,
            "state": "queued", "created": now(), "events": [], "error": None}


def run_inventory(job, project):
    job["state"] = "running"
    emit_event(job, "Inspecting dependency metadata")
    try:
        root = path_for(project)
        result = verify(root, lambda message: emit_event(job, message), inventory_only=True)
        project["analysis"] = with_inventory(analyze(root), result)
        project["inventory"] = result
        put("project", project)
        job["state"] = "failed" if result["reason"] else "complete"
        job["error"] = result["reason"]
        emit_event(job, result["reason"] or "Dependency inspection finished")
    except Exception:
        job.update(state="failed", error="Dependency inspection could not complete.")
        emit_event(job, job["error"])


@app.post("/api/projects/{project_id}/inventory", status_code=202)
def inventory(project_id: str):
    with mutation:
        project = project_idle(project_id)
        job = job_record(project_id, "inventory")
        put("job", job)
        executor.submit(run_inventory, job, project)
        return job


def evidence_key(item):
    return item["path"], item["rule"], item["evidence"]


def run_application(job, project, plan):
    job["state"] = "running"
    emit_event(job, "Establishing the baseline")
    root = None
    try:
        root = path_for(project)
        start = time.monotonic()
        emit = lambda message: emit_event(job, message)
        generated_lock = prepare_verification_lock(root, emit)
        options = {"generated_lock": generated_lock} if generated_lock is not None else {}
        before = verify(root, emit, **options)
        before_analysis = with_inventory(analyze(root), before)
        if before["reason"] and not before["checks"]:
            raise WorkspaceError(before["reason"])
        changes = plan["changes"]
        attempt_history = []
        final_explanation = plan["explanation"]
        for attempt in range(3):
            emit(f"Applying approved change, attempt {attempt + 1}")
            commit = agent.commit_patch(root, changes, plan["base"])
            emit("Analyzing and checking the modified snapshot")
            after = verify(root, emit, **options)
            after_analysis = with_inventory(analyze(root), after)
            comparison = compare(before, after, after_analysis["has_tests"],
                                 any(item["path"] in {"package.json", "package-lock.json"} for item in changes))
            old_findings = Counter(evidence_key(item) for item in before_analysis["findings"])
            new_findings = Counter(evidence_key(item) for item in after_analysis["findings"])
            added_parse_errors = [item["path"] for item in after_analysis["findings"]
                                  if item["rule"] == "parse-error" and new_findings[evidence_key(item)] > old_findings[evidence_key(item)]]
            if added_parse_errors:
                comparison["status"] = "failed"
                comparison["regressions"].append("new JavaScript parse errors")
            attempt_history.append({"number": attempt + 1, "status": comparison["status"], "checks": after["checks"]})
            if comparison["status"] != "failed" or plan["engine"] == "demo" or attempt == 2:
                break
            emit("Requesting a bounded correction in the approved file scope")
            previous = {item["path"]: item["modified"][:2500] for item in changes}
            agent.reset(root, plan["base"])
            try:
                feedback = {**comparison}
                if plan["engine"] == "ollama":
                    feedback["logs"] = [item["log"][-2000:] for item in after["checks"] if item["state"] == "failed"]
                correction = agent.propose(root, plan, feedback, previous)
                corrected = agent.validate_patch(root, correction, plan["plan"]["affected_files"])
                if [item["unified"] for item in corrected] == [item["unified"] for item in changes]:
                    raise WorkspaceError("The model repeated the previous patch.")
                changes = corrected
                final_explanation = redact(correction.explanation)
            except WorkspaceError as exc:
                emit(str(exc))
                commit = agent.commit_patch(root, changes, plan["base"])
                break
        resolved = []
        unchanged = {item["id"] for item in after_analysis["findings"]}
        remaining_counts = old_findings - new_findings
        for item in before_analysis["findings"]:
            key = evidence_key(item)
            if item["id"] not in unchanged and remaining_counts[key]:
                resolved.append(item)
                remaining_counts[key] -= 1
        report = {**comparison, "before": before, "after": after, "attempts": attempt_history,
                  "duration": round(time.monotonic() - start, 2), "analyzed_files": len(after_analysis["nodes"]),
                  "modified_files": [item["path"] for item in changes],
                  "before_findings": before_analysis["findings"], "after_findings": after_analysis["findings"],
                  "resolved": resolved,
                  "remaining": after_analysis["findings"], "limitations": after_analysis["limitations"]}
        plan.update(status=comparison["status"], report=report, changes=changes, commit=commit, error=None,
                    explanation=final_explanation)
        project.update(analysis=after_analysis, active_plan=plan["id"], inventory=after)
        job["state"] = "complete"
        job["events"].append({"time": now(), "message": f"Verification {report['status']}"})
        put_many(("plan", plan), ("project", project), ("job", job))
    except Exception as exc:
        message = redact(str(exc)) if isinstance(exc, WorkspaceError) else "The application could not finish safely. The job stopped."
        if root:
            try:
                agent.reset(root, plan["base"])
            except (WorkspaceError, OSError):
                message += " Workspace recovery requires restarting or removing the isolated snapshot."
        plan.update(status="ready", error=message)
        job.update(state="failed", error=message)
        job["events"].append({"time": now(), "message": message})
        put_many(("plan", plan), ("job", job))


@app.post("/api/plans/{plan_id}/apply", status_code=202)
def apply(plan_id: str):
    with mutation:
        plan = get("plan", plan_id)
        project = project_idle(plan["project_id"])
        if plan["status"] != "ready" or not plan.get("approved") or not can_plan(project):
            raise HTTPException(409, "Approve and review the patch before applying it.")
        if not docker_available():
            raise HTTPException(503, "Start Docker Desktop or a Linux Docker engine to run baseline and verification checks.")
        root = path_for(project)
        if git(root, "rev-parse", "HEAD").stdout.strip() != plan["base"]:
            raise HTTPException(409, "The repository changed after approval. Create a new plan.")
        job = job_record(project["id"], "apply", plan_id)
        plan["status"] = "applying"
        put_many(("plan", plan), ("job", job))
        executor.submit(run_application, job, project, plan)
        return job


@app.get("/api/jobs/{job_id}/events")
async def events(job_id: str, request: Request):
    get("job", job_id)

    async def stream():
        previous = ""
        while not await request.is_disconnected():
            job = get("job", job_id)
            payload = json.dumps(job)
            if payload != previous:
                yield f"data: {payload}\n\n"
                previous = payload
            else:
                yield ": keepalive\n\n"
            if job["state"] in {"complete", "failed"}:
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/plans/{plan_id}/rollback")
def rollback(plan_id: str):
    with mutation:
        plan = get("plan", plan_id)
        project = project_idle(plan["project_id"])
        if project["active_plan"] != plan_id or plan["status"] not in {"verified", "failed", "incomplete"}:
            raise HTTPException(409, "Only the active applied change can be rolled back.")
        root = path_for(project)
        agent.reset(root, plan["base"])
        previous = plan["report"]["before"]
        project.update(active_plan=plan.get("previous_plan"), analysis=with_inventory(analyze(root), previous), inventory=previous)
        plan["status"] = "rolled_back"
        put_many(("plan", plan), ("project", project))
        return plan


def download(content, media_type, filename):
    return Response(content, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/api/plans/{plan_id}/export/{kind}")
def export(plan_id: str, kind: Literal["json", "markdown", "patch", "archive"]):
    plan = get("plan", plan_id)
    report = plan["report"]
    if report is None:
        raise HTTPException(409, "A completed execution report is required.")
    if kind == "json":
        return download(json.dumps(report, indent=2, ensure_ascii=False), "application/json", "modernization-report.json")
    if kind == "markdown":
        before, after = report["before"], report["after"]
        content = "\n".join(["# Modernization report", "", f"- Verification **{report['status']}**",
                             f"- Files analyzed {report['analyzed_files']}", f"- Files modified {len(report['modified_files'])}",
                             f"- Findings resolved {len(report['resolved'])}", f"- Duration {report['duration']} seconds",
                             f"- Tests before {before['tests'] or 'Unavailable'}", f"- Tests after {after['tests'] or 'Unavailable'}",
                             f"- Vulnerability counts before {before['audit'] if before['audit'] is not None else 'Unavailable'}",
                             f"- Vulnerability counts after {after['audit'] if after['audit'] is not None else 'Unavailable'}",
                             f"- Coverage {after['coverage'] or 'Unavailable'}", "", "## Checks", "",
                             *[f"- {item['phase']} — {item['state']} (exit {item['exit_code']}, {item['seconds']}s)" for item in after["checks"]],
                             "", "## Modified files", "", *[f"- {path}" for path in report["modified_files"]],
                             "", "## Remaining findings", "",
                             *[f"- {item['severity']} · {item['path']} line {item['line']} · {item['title']}" for item in report["remaining"]],
                             "", "## Limitations", "", *[f"- {item}" for item in report["limitations"]]])
        return download(content, "text/markdown", "modernization-report.md")
    with mutation:
        project = project_idle(plan["project_id"])
        if plan["status"] != "verified" or project["active_plan"] != plan_id:
            raise HTTPException(409, "Only the active verified change can be exported.")
        root = path_for(project)
        if git(root, "rev-parse", "HEAD").stdout.strip() != plan["commit"] or git(root, "status", "--porcelain").stdout:
            raise HTTPException(409, "The working tree differs from the verified snapshot.")
        if kind == "patch":
            result = git(root, "diff", "--binary", "--no-ext-diff", "--no-textconv", plan["base"], plan["commit"], "--", raw=True)
            return download(result.stdout, "text/x-diff", "modernization.patch")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for relative, file in files(root):
                try:
                    content = read_text(file)
                    if not SECRET.search(content):
                        archive.writestr(relative, content)
                except WorkspaceError:
                    continue
        return download(buffer.getvalue(), "application/zip", "modernized-source.zip")
