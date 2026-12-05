
"""Persistent waste workflow runs and an authenticated execution event stream."""
import asyncio
import json
import logging
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import PureWindowsPath
from typing import Literal
from uuid import uuid4

from fastapi import BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from .dataset import connect
from .industrial360 import ROOT, benchmark, read_json
from .industrial_pipeline import STEPS_360, run_industrial
from .industrial_plan import financial_report
from .simulation import RuleError
from .upload_scenarios import evaluate as evaluate_upload
from .waste_data import FORMATS, MAX_BYTES, canonical_json, read_dataset, validate
from .waste_demo import builtin_dataset
from .waste_forecast import apply_forecasts
from .waste_investigation import allocate, classify, financial, prevention, root_causes

LOG = logging.getLogger(__name__)
STEPS = ("dataset", "prediction", "classification", "surplus", "spoilage", "quality", "prevention", "recovery", "approval", "report")
UPLOAD_STEPS = tuple(step for step in STEPS_360 if step != "thermal")
TERMINAL = {"completed", "insufficient", "skipped", "failed"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS waste_run (
    id TEXT PRIMARY KEY, company TEXT NOT NULL REFERENCES company, title TEXT NOT NULL,
    source TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL, actor TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS waste_run_company ON waste_run(company, created DESC);
CREATE TABLE IF NOT EXISTS waste_event (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES waste_run(id),
    node TEXT NOT NULL, status TEXT NOT NULL, occurred TEXT NOT NULL,
    duration_ms REAL, summary TEXT NOT NULL, data TEXT
);
CREATE INDEX IF NOT EXISTS waste_event_run ON waste_event(run_id,seq);
"""

def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

def event(conn, key, node, status, summary, duration=None, data=None):
    conn.execute("INSERT INTO waste_event(run_id,node,status,occurred,duration_ms,summary,data) VALUES(?,?,?,?,?,?,?)",
                 (key, node, status, now(), duration, summary, canonical_json(data) if data is not None else None))

def events_after(conn, key, last=0):
    rows = conn.execute("""SELECT seq,node,status,occurred,duration_ms,summary,data FROM waste_event
                           WHERE run_id=? AND seq>? ORDER BY seq""", (key, last))
    return [{**dict(row), "data": json.loads(row["data"]) if row["data"] else None} for row in rows]

def require_run(conn, company, key):
    run = conn.execute("SELECT * FROM waste_run WHERE id=? AND company=?", (key, company)).fetchone()
    if not run:
        raise HTTPException(404, "Waste workflow run not found.")
    return dict(run)

def workflow_steps(source):
    if source == "industrial360":
        return STEPS_360
    return UPLOAD_STEPS if source == "uploaded" else STEPS

def initialize_workflow(path):
    with connect(path) as conn:
        conn.executescript(SCHEMA)
        conn.execute("BEGIN IMMEDIATE")
        for row in conn.execute("SELECT id,source FROM waste_run WHERE status='running'").fetchall():
            key = row["id"]
            steps = workflow_steps(row["source"])
            states = {item["node"]: item["status"] for item in events_after(conn, key)}
            node = next((step for step in steps if states.get(step) == "running"), None)
            node = node or next((step for step in steps if step not in states or states[step] == "waiting"), "report")
            event(conn, key, node, "failed", "The server stopped during this run. Start a new run to analyze the dataset.")
            for following in steps[steps.index(node) + 1:]:
                event(conn, key, following, "skipped", "Execution ended before this step.")
            conn.execute("UPDATE waste_run SET status='failed' WHERE id=?", (key,))

def create_run(path, session, source, title):
    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM waste_run WHERE company=? AND status='running'", (session["company"],)).fetchone():
            raise HTTPException(409, "This company already has a running analysis. Open its latest run to follow progress.")
        key = uuid4().hex
        conn.execute("INSERT INTO waste_run VALUES(?,?,?,?,?,?,?)", (key, session["company"], title, source, "running", now(), session["user"]))
        event(conn, key, "dataset", "waiting", "Dataset queued for validation.")
        return require_run(conn, session["company"], key)

def run_pipeline(path, run, raw):
    key = run["id"]
    industrial = run["source"] == "industrial360"
    uploaded = run["source"] == "uploaded"
    steps = workflow_steps(run["source"])
    node = "dataset"
    began = time.perf_counter()

    def phase(step, summary, calculate, finish):
        nonlocal node, began
        node, began = step, time.perf_counter()
        with connect(path) as conn:
            event(conn, key, step, "running", summary)
        value = calculate()
        status, message, payload = finish(value)
        if status not in TERMINAL | {"decision"}:
            raise ValueError("Unexpected workflow phase status")
        elapsed = round((time.perf_counter() - began) * 1000, 2)
        with connect(path) as conn:
            event(conn, key, step, status, message, elapsed, payload)
        return value

    def load_input():
        document = builtin_dataset(path, run["company"]) if run["source"] == "synthetic" else read_dataset(raw, run["title"])
        return validate(document, run["source"])

    def store_dataset(dataset):
        summary = dataset.summary()
        return "completed", f"{sum(summary['counts'].values()):,} records accepted across {sum(bool(count) for count in summary['counts'].values())} tables.", summary

    try:
        if industrial:
            checkpoint = run_industrial(phase)
            with connect(path) as conn:
                event(conn, key, "approval", "decision", "Supervisor review of conditional recovery and the prevention plan is required.", data=checkpoint)
                conn.execute("UPDATE waste_run SET status='review' WHERE id=?", (key,))
            return
        dataset = phase("dataset", "Validating schema, dates, identifiers and coverage.", load_input, store_dataset)

        def loss_view(value):
            targets = {key: item for key, item in value["targets"].items() if key != "demand_l"}
            return ("completed" if targets else "insufficient",
                    f"{len(targets)} forecast targets evaluated." if targets else "No loss target has enough consecutive daily records.",
                    {**value, "targets": targets})

        prediction = phase("prediction", "Fitting and evaluating chronological forecasts.", lambda: apply_forecasts(dataset),
                           loss_view)
        branches, causes = phase("classification", "Joining batch, quality, telemetry and incident records.",
                                 lambda: (classify(dataset, prediction), root_causes(dataset)),
                                 lambda result: ("completed" if dataset.tables["batches"] else "insufficient",
                                                 "Batch material screened using recorded evidence." if dataset.tables["batches"] else "Batch-level triage is unavailable without batch records.",
                                                 {"counts": {branch: len(result[0][branch]) for branch in ("surplus", "spoilage", "quality")},
                                                  "out_of_snapshot": result[0]["out_of_snapshot"], "forecast_linked": result[0]["forecast_linked"]}))
        for branch in ("surplus", "spoilage", "quality"):
            def branch_data():
                batches = branches[branch]
                return {"batches": sorted(batches, key=lambda row: (row.get("candidate_date") or "9999", row["batch_id"]))[:180],
                        "count": len(batches), "quantity_l": round(sum(batch["at_risk_l"] for batch in batches), 2),
                        "causes": causes.get(branch, [])}

            def branch_status(value):
                findings = value["count"] or any(row["supported"] for row in value["causes"])
                status = "decision" if branch == "quality" and value["count"] else "completed" if findings else "skipped" if dataset.tables["batches"] else "insufficient"
                message = f"{value['count']} current batches · {value['quantity_l']:,.1f} L-eq screened."
                if not findings:
                    message = "No material in this branch at the cutoff." if dataset.tables["batches"] else "No linked batch data."
                return status, message, value

            phase(branch, "Evaluating evidence for this material branch.", branch_data, branch_status)
        if uploaded:
            demand = {target: value for target, value in prediction["targets"].items() if target == "demand_l"}
            phase("demand", "Checking readiness for 30-day demand and production planning.",
                  lambda: {**prediction, "targets": demand},
                  lambda value: ("completed", "30-day demand forecast available.", value) if demand else
                  ("insufficient", "A 30-day demand forecast requires 150 consecutive daily observations per product.", value))

        def prevent():
            result = prevention(dataset, prediction, causes, branches)
            if uploaded:
                result["portfolio"] = evaluate_upload(dataset, prediction)
            return result

        prevention_result = phase("prevention", "Evaluating supported scenarios and prevention actions." if uploaded else
                                  "Selecting prevention and quality actions supported by the dataset.", prevent,
                                  lambda value: ("completed" if value["actions"] or value.get("portfolio", {}).get("reference") else "insufficient",
                                                 f"{len(value['actions'])} evidence-backed actions.", value))
        portfolio = prevention_result.get("portfolio")
        reference = portfolio["reference"] if portfolio else None
        snapshot = None
        if uploaded:
            phase("benchmark", "Reconciling conventional and assisted operations across the same inputs.", lambda: portfolio,
                  lambda value: ("completed" if reference else "insufficient", "Paired comparisons and scenario coverage ready.", value))
            selected = next((case for case in portfolio["cases"] if case["id"] == reference), None)
            if dataset.as_of and any(row.get("observed_on") == dataset.as_of.isoformat() for row in dataset.tables["batches"]):
                snapshot = {branch: round(sum(row["at_risk_l"] for row in branches[branch]), 3)
                            for branch in ("surplus", "spoilage", "quality")}
            phase("remaining", "Separating projected material from the current batch snapshot.",
                  lambda: {"case": selected, "unit": "L-eq", "snapshot": snapshot},
                  lambda value: ("completed" if selected or snapshot is not None else "insufficient",
                                 "Projected cohorts and current QA-screened stock use separate balances.", value))
        def recover():
            result = allocate(dataset, branches)
            if snapshot is not None:
                proposed = Counter()
                for line in result["lines"]:
                    branch = "spoilage" if line["material_class"] == "spoiled" else "surplus"
                    proposed[branch] += line["quantity_l"]
                result["current_stock_l"] = snapshot
                result["after_proposed_routes_l"] = {branch: round(max(0., qty - proposed.get(branch, 0)), 3)
                                                     for branch, qty in result["current_stock_l"].items()}
            return result

        recovery = phase("recovery", "Optimizing documented route economics within eligibility and capacity limits.",
                         recover, lambda value: (value["status"], value["reason"], value))
        with connect(path) as conn:
            if reference or prevention_result["actions"] or recovery["lines"] or branches["quality"]:
                event(conn, key, "approval", "decision", "Supervisor review of the proposed plan is required.", data={
                    "quality_holds": len(branches["quality"]), "prevention_actions": len(prevention_result["actions"]),
                    "route_lines": len(recovery["lines"]),
                    "reference": reference,
                })
                conn.execute("UPDATE waste_run SET status='review' WHERE id=?", (key,))
                return
            event(conn, key, "approval", "skipped", "There are no supported actions to authorize.")
        phase("report", "Calculating forecast exposure and route scenarios.",
              lambda: financial(dataset.summary(), prediction, prevention_result, recovery, {"answer": "not_required"}),
              finish_report)
        with connect(path) as conn:
            conn.execute("UPDATE waste_run SET status='completed' WHERE id=?", (key,))
    except Exception as error:
        known = isinstance(error, RuleError)
        if not known:
            LOG.exception("Waste workflow phase %s failed", node)
        with connect(path) as conn:
            event(conn, key, node, "failed", str(error) if known else "The analysis failed in this phase. Review the run inputs and restart.",
                  round((time.perf_counter() - began) * 1000, 2))
            for step in steps[steps.index(node) + 1:]:
                event(conn, key, step, "skipped", "A prerequisite failed.")
            conn.execute("UPDATE waste_run SET status='failed' WHERE id=?", (key,))

def finish_report(report):
    return ("completed" if report["forecast_exposure"] is not None or report["offered_route_scenario"] is not None
            or (report.get("portfolio") or {}).get("reference") else "insufficient",
            "Financial report prepared with available estimates and coverage.", report)

def build_report(source, recorded, decision):
    data = {node: entry["data"] for node, entry in recorded.items()}
    if source == "industrial360":
        report = financial_report(data, decision)
        return "completed", "Paired financial impact and holdout scorecard prepared.", report
    return finish_report(financial(data["dataset"], data["prediction"], data["prevention"], data["recovery"], decision))

class ReviewPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: Literal["approve", "decline"]
    notes: str = Field(default="", max_length=600)

def review(path, session, key, body):
    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        run = require_run(conn, session["company"], key)
        if run["status"] != "review":
            raise HTTPException(409, "This run is not awaiting a decision.")
        recorded = {entry["node"]: entry for entry in events_after(conn, key)}
        waiting = recorded["approval"]
        decision = {"answer": body.answer, "notes": body.notes.strip(), "actor": session["user"], "at": now(),
                    "quality_holds": waiting["data"]["quality_holds"]}
        if waiting["data"].get("reference"):
            decision["reference"] = waiting["data"]["reference"]
        elapsed = (datetime.fromisoformat(decision["at"]) - datetime.fromisoformat(waiting["occurred"])).total_seconds() * 1000
        event(conn, key, "approval", "completed", "Supervisor approved the planning scenario." if body.answer == "approve" else "Supervisor declined the planning scenario.", max(0, round(elapsed, 2)), decision)
        began = time.perf_counter()
        event(conn, key, "report", "running", "Valuing the forecast and reviewed plan.")
        status, message, payload = build_report(run["source"], recorded, decision)
        event(conn, key, "report", status, message, round((time.perf_counter() - began) * 1000, 2), payload)
        conn.execute("UPDATE waste_run SET status='completed' WHERE id=?", (key,))
        return {"run": require_run(conn, session["company"], key), "events": events_after(conn, key)}

def mount_waste_workflow(app, path, identity, allow, active, cookie):
    base = "/api/waste-workflow"

    @app.get(base + "/dataset")
    def dataset_example(session=Depends(identity)):
        return JSONResponse(builtin_dataset(path, session["company"]),
                            headers={"Content-Disposition": 'attachment; filename="dairymind-synthetic-waste.json"'})

    @app.get(base + "/industrial360/scenarios")
    def scenarios_360(session=Depends(identity)):
        return [{"id": "routine"}, *read_json(ROOT / "scenarios.json")]

    @app.get(base + "/industrial360/temperatures")
    def temperatures_360(day: str = Query(min_length=10, max_length=10), session=Depends(identity)):
        return benchmark().thermal(day)

    @app.get(base + "/industrial360/notes")
    def notes_360(session=Depends(identity)):
        return PlainTextResponse((ROOT / "README.md").read_text(encoding="utf-8-sig"))

    @app.get(base + "/runs/latest")
    def latest(session=Depends(identity)):
        with connect(path) as conn:
            row = conn.execute("SELECT * FROM waste_run WHERE company=? ORDER BY created DESC,rowid DESC LIMIT 1", (session["company"],)).fetchone()
            return {"run": dict(row), "events": events_after(conn, row["id"])} if row else {"run": None, "events": []}

    @app.post(base + "/runs", status_code=202)
    async def start(request: Request, background: BackgroundTasks, source: Literal["industrial360", "builtin", "upload"] = "industrial360",
                    scenario: str | None = Query(default=None, max_length=60),
                    filename: str | None = Query(default=None, max_length=140), session=Depends(allow("operator"))):
        chunks = bytearray()
        if source == "upload":
            title = PureWindowsPath(filename or "").name
            if PureWindowsPath(title).suffix.lower() not in FORMATS or any(ord(char) < 32 for char in title):
                raise HTTPException(422, "Choose a CSV, JSON, JSONL or Excel .xlsx dataset.")
            async for chunk in request.stream():
                chunks.extend(chunk)
                if len(chunks) > MAX_BYTES:
                    raise HTTPException(413, "The dataset exceeds the 8 MB upload limit.")
            if not chunks:
                raise HTTPException(422, "The uploaded file is empty.")
        elif source == "industrial360":
            if scenario is not None and scenario not in {"routine", *(item["id"] for item in read_json(ROOT / "scenarios.json"))}:
                raise HTTPException(422, "Dataset 360 runs all supported scenarios automatically.")
            title = "DairyMind Industrial Dataset 360"
        else:
            title = "Qatar Dairy Operations"
        provenance = {"builtin": "synthetic", "upload": "uploaded", "industrial360": "industrial360"}[source]
        run = await asyncio.to_thread(create_run, path, session, provenance, title)
        background.add_task(run_pipeline, path, run, bytes(chunks))
        return run

    @app.get(base + "/runs/{key}")
    def state(key: str, session=Depends(identity)):
        with connect(path) as conn:
            return {"run": require_run(conn, session["company"], key), "events": events_after(conn, key)}

    @app.get(base + "/runs/{key}/report")
    def report_view(key: str, session=Depends(identity)):
        with connect(path) as conn:
            conn.execute("BEGIN")
            run = require_run(conn, session["company"], key)
            if run["status"] not in {"review", "completed"}:
                raise HTTPException(409, "A financial report is available after the analysis finishes.")
            recorded = {entry["node"]: entry for entry in events_after(conn, key)}
        if run["status"] == "completed":
            return {"final": True, "data": recorded["report"]["data"]}
        approval = recorded["approval"]["data"]
        decision = {"answer": "pending", "quality_holds": approval["quality_holds"]}
        if approval.get("reference"):
            decision["reference"] = approval["reference"]
        _, _, payload = build_report(run["source"], recorded, decision)
        return {"final": False, "data": payload}

    @app.post(base + "/runs/{key}/review")
    def review_run(key: str, body: ReviewPlan, session=Depends(allow("supervisor"))):
        return review(path, session, key, body)

    @app.get(base + "/runs/{key}/events")
    async def stream(key: str, request: Request, after: int = Query(default=0, ge=0), session=Depends(identity)):
        company = session["company"]
        token = request.cookies.get(cookie)
        with connect(path) as conn:
            require_run(conn, company, key)
        previous = request.headers.get("last-event-id", "")
        if previous.isdecimal() and len(previous) <= 20:
            after = max(after, int(previous))

        async def generate():
            cursor = after
            while active(token) and not await request.is_disconnected():
                with connect(path) as conn:
                    run = require_run(conn, company, key)
                    lines = events_after(conn, key, cursor)
                for entry in lines:
                    cursor = entry["seq"]
                    yield f"id: {cursor}\ndata: {canonical_json(entry)}\n\n"
                if run["status"] != "running":
                    yield f"event: state\ndata: {canonical_json({'status': run['status']})}\n\n"
                    return
                await asyncio.sleep(.16)

        return StreamingResponse(generate(), media_type="text/event-stream",
                                 headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache, no-transform"})
