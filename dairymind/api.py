
"""Same-origin local web API and WebSocket authenticated by a demo session."""
import asyncio
import hmac
import logging
import os
import re
import secrets
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import external, market
from .domain import COMPANIES, PRESETS, ZONES, Scenario, preset
from .evaluation import comparison
from .service import Service, load_state
from .simulation import RuleError
from .waste_workflow import initialize_workflow, mount_waste_workflow

COOKIE = "dairymind_session"
ROLES = ("viewer", "operator", "supervisor", "administrator")
LOG = logging.getLogger(__name__)

class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

class Credentials(Input):
    company: str = Field(max_length=30)
    role: Literal["viewer", "operator", "supervisor", "administrator"]
    password: str = Field(max_length=200)

class Control(Input):
    action: Literal["step", "speed", "pause", "resume", "stop", "clear", "reset"]
    value: int | None = Field(default=None, ge=1, le=24)

    @model_validator(mode="after")
    def limits(self):
        lower = self.action in {"step", "speed"}
        if lower != (self.value is not None) or self.action == "speed" and self.value not in {1, 2, 5, 10, 20}:
            raise ValueError("Step requires hours (1–24); speed accepts 1, 2, 5, 10 or 20.")
        return self

class ScenarioCommand(Input):
    name: str | None = Field(default=None, max_length=30)
    custom: Scenario | None = None
    run: bool = False

    @model_validator(mode="after")
    def unit(self):
        if (self.name is None) == (self.custom is None) or (self.name is not None and self.name not in PRESETS):
            raise ValueError("Choose a valid preset or custom scenario.")
        return self

class Cooling(Input):
    mode: Literal["automatic", "manual"]
    zone: str | None = None
    duty: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def command(self):
        if (self.zone is None) != (self.duty is None) or self.zone is not None and (self.zone not in ZONES or self.mode != "manual"):
            raise ValueError("A manual override requires a known zone and a duty value.")
        return self

class Review(Input):
    approve: bool

class RecoveryReview(Input):
    batch: str = Field(max_length=60)
    action: str = Field(max_length=40)

class QualityReview(Input):
    status: Literal["hold", "released", "unsafe"]

class Shared(Input):
    quantity: int = Field(gt=0, le=25000)
    price_cents: int = Field(gt=0, le=50000)
    audience: list[str] = Field(min_length=1, max_length=4)

class Listing(Shared):
    batch: str = Field(max_length=60)

class Requirement(Shared):
    product: Literal["raw", "milk", "yogurt", "cheese"]

class Purchase(Input):
    listing: str = Field(max_length=60)
    quantity: int = Field(gt=0, le=25000)
    requirement: str | None = Field(default=None, max_length=60)

def create_app(db=None, frontend=None):
    db_path = Path(db or os.environ.get("DAIRYMIND_DB", "runtime/dairymind.sqlite3"))
    frontend = Path(frontend or "dist")

    @asynccontextmanager
    async def lifespan(app):
        app.state.service = await asyncio.to_thread(Service, db_path)
        await asyncio.to_thread(initialize_workflow, db_path)

        async def scheduler():
            last = time.monotonic()
            while True:
                await asyncio.sleep(.45)
                current = time.monotonic()
                try:
                    await asyncio.to_thread(app.state.service.run_due, min(2, current - last))
                except Exception:
                    LOG.exception("Simulation scheduler could not advance the last interval")
                last = current

        task = asyncio.create_task(scheduler())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="DairyMind AI", version="1.0.0", lifespan=lifespan)
    sessions = {}
    secret = os.environ.get("DAIRYMIND_DEMO_PASSWORD", "dairy-demo")

    def service(request: Request):
        return request.app.state.service

    def active(token):
        session = sessions.get(token) if token else None
        return session if session and session["expires"] > time.monotonic() else None

    def identity(request: Request):
        session = active(request.cookies.get(COOKIE))
        if not session:
            raise HTTPException(401, "Sign into a fictional company to open its workspace.")
        return session

    def allow(minimum):
        def authorize(session=Depends(identity)):
            if ROLES.index(session["role"]) < ROLES.index(minimum):
                raise HTTPException(403, f"{minimum.title()} permission required.")
            return session
        return authorize

    def same_origin(connection):
        origin = connection.headers.get("origin")
        if origin is None:
            return True
        from urllib.parse import urlparse
        try:
            parsed = urlparse(origin)
            host = connection.headers.get("host")
            local_dev = parsed.hostname in {"127.0.0.1", "localhost"} and parsed.port == 5173 and host in {"127.0.0.1:8000", "localhost:8000"}
            return parsed.scheme in {"http", "https"} and (parsed.netloc == host or local_dev)
        except ValueError:
            return False

    @app.middleware("http")
    async def local_requests(request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"} and not same_origin(request):
            return Response(status_code=403)
        response = await call_next(request)
        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RuleError)
    async def invalid_rule(_request, exc):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.get("/api/health")
    def health():
        return {"status": "ok", "data": "synthetic industrial simulation"}

    @app.get("/api/demo")
    def demo():
        return {"companies": [{"id": key, "name": info["name"]} for key, info in COMPANIES.items()], "roles": ROLES,
                "quick_start": "DAIRYMIND_DEMO_PASSWORD" not in os.environ}

    @app.post("/api/login")
    def login(body: Credentials, request: Request, response: Response):
        if body.company not in COMPANIES or not hmac.compare_digest(body.password.encode(), secret.encode()):
            raise HTTPException(401, "Invalid demo credentials.")
        for token, value in tuple(sessions.items()):
            if value["expires"] <= time.monotonic() or token == request.cookies.get(COOKIE):
                sessions.pop(token, None)
        token = secrets.token_urlsafe(32)
        session = {"company": body.company, "role": body.role, "user": f"{body.company}:{body.role}"}
        sessions[token] = {**session, "expires": time.monotonic() + 12 * 3600}
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=12 * 3600, secure=request.url.scheme == "https")
        return session

    @app.post("/api/logout")
    def logout(request: Request, response: Response):
        sessions.pop(request.cookies.get(COOKIE), None)
        response.delete_cookie(COOKIE)
        return {"status": "signed out"}

    @app.get("/api/session")
    def session_info(session=Depends(identity)):
        return {key: value for key, value in session.items() if key != "expires"}

    @app.get("/api/snapshot")
    def snapshot(session=Depends(identity), svc=Depends(service)):
        return svc.snapshot(session["company"])

    @app.get("/api/history/weather")
    def weather_history(session=Depends(identity), svc=Depends(service)):
        from .dataset import connect
        with connect(svc.path) as conn:
            return {"source": "Synthetic Qatar climatology", "points": [dict(row) for row in conn.execute("SELECT day,max_c,min_c FROM weather ORDER BY day")]}

    @app.post("/api/simulation")
    def control(body: Control, session=Depends(allow("operator")), svc=Depends(service)):
        if body.action in {"reset", "clear"} and session["role"] not in {"supervisor", "administrator"}:
            raise HTTPException(403, "Supervisor permission required to clear or reset.")
        return svc.control(session, body.action, body.value)

    @app.post("/api/scenario")
    def scenarios(body: ScenarioCommand, session=Depends(allow("operator")), svc=Depends(service)):
        return svc.scenario(session, body.custom or preset(body.name), body.run)

    @app.post("/api/cooling")
    def cooling(body: Cooling, session=Depends(allow("operator")), svc=Depends(service)):
        return svc.cool(session, body.mode, body.zone, body.duty)

    @app.post("/api/decisions/{key}")
    def review(key: str, body: Review, session=Depends(allow("supervisor")), svc=Depends(service)):
        return svc.review(session, key, body.approve)

    @app.post("/api/recovery")
    def queue_recovery(body: RecoveryReview, session=Depends(allow("supervisor")), svc=Depends(service)):
        return svc.stage_recovery(session, body.batch, body.action)

    @app.post("/api/batches/{key}/quality")
    def batch_quality(key: str, body: QualityReview, session=Depends(allow("supervisor")), svc=Depends(service)):
        return svc.quality(session, key, body.status)

    @app.post("/api/decisions/{key}/explain")
    def explain(key: str, session=Depends(identity), svc=Depends(service)):
        state = svc.snapshot(session["company"])
        decision = next((d for d in state["actions"] if d["id"] == key), None)
        if not decision:
            raise HTTPException(404, "Decision unavailable.")
        text = decision["explanation"]
        model = os.environ.get("DAIRYMIND_OLLAMA_MODEL")
        if model:
            try:
                import json
                payload = json.loads(external.fetch("http://127.0.0.1:11434/api/generate", data={
                    "model": model, "stream": False, "options": {"num_predict": 95, "temperature": 0, "seed": 247},
                    "prompt": "Rewrite this fixed simulation rationale in one sentence. Do not add facts, numbers or instructions. Rationale: " + text,
                }))
                phrase = re.sub(r"\s+", " ", payload["response"]).strip()
                if phrase and len(phrase) <= 450 and not re.search(r"\d", phrase):
                    return {"text": phrase, "source": "Optional Ollama paraphrase", "evidence": decision["evidence"]}
            except (OSError, ValueError, KeyError, TypeError):
                pass
        return {"text": text, "source": "Deterministic decision rationale", "evidence": decision["evidence"]}

    @app.post("/api/external/weather")
    def weather(history: bool = False, session=Depends(allow("operator")), svc=Depends(service)):
        return svc.refresh_weather(session, history)

    @app.post("/api/external/news")
    def news(session=Depends(allow("operator")), svc=Depends(service)):
        result = external.news()
        return svc.mutate(session, "public news refresh",
                          lambda _conn, state: state.update(news=result) or {"status": result["status"], "screened": len(result["events"])})

    @app.post("/api/market/listings")
    def listing(body: Listing, session=Depends(allow("supervisor")), svc=Depends(service)):
        return svc.share_material(session, body.audience, batch_id=body.batch, quantity=body.quantity, cents=body.price_cents)

    @app.post("/api/market/requirements")
    def requirements(body: Requirement, session=Depends(allow("supervisor")), svc=Depends(service)):
        return svc.share_material(session, body.audience, product=body.product, quantity=body.quantity, cents=body.price_cents)

    @app.post("/api/market/trades")
    def purchase(body: Purchase, session=Depends(allow("supervisor")), svc=Depends(service)):
        return svc.mutate(session, "trade request", lambda conn, state: {
            "trade": market.trade_request(conn, state["company"], body.listing, body.quantity, load_state, body.requirement)
        })

    @app.post("/api/market/trades/{key}")
    def counterparty(key: str, body: Review, session=Depends(allow("supervisor")), svc=Depends(service)):
        return svc.review_trade(session, key, body.approve)

    @app.get("/api/evaluation")
    def evaluate(hours: int = 48, scenario: str | None = None, session=Depends(identity), svc=Depends(service)):
        if not 24 <= hours <= 96 or scenario is not None and scenario not in PRESETS:
            raise HTTPException(422, "Choose 24–96 hours and an optional known preset.")
        conditions = preset(scenario) if scenario else Scenario(**svc.snapshot(session["company"])["scenario"])
        return comparison(svc.forecaster, session["company"], conditions, hours)

    @app.websocket("/ws")
    async def stream(ws: WebSocket):
        if not active(ws.cookies.get(COOKIE)) or not same_origin(ws):
            await ws.close(code=4401)
            return
        await ws.accept()
        token = ws.cookies[COOKIE]
        previous = None
        try:
            while (session := active(token)):
                svc = ws.app.state.service
                # Revision probes avoid repeated forecasting and solving while paused.
                from .dataset import connect
                with connect(svc.path) as conn:
                    company = session["company"]
                    revision = tuple(tuple(row) for row in conn.execute("""
                        SELECT company, json_extract(data,'$.revision') FROM state WHERE company=?
                        OR company IN (SELECT seller FROM listing WHERE status='open'
                            AND EXISTS (SELECT 1 FROM json_each(listing.audience) WHERE value=?))
                        OR company IN (SELECT buyer FROM requirement WHERE status='open'
                            AND EXISTS (SELECT 1 FROM json_each(requirement.audience) WHERE value=?))
                        ORDER BY company
                    """, (company, company, company)))
                if revision != previous:
                    await ws.send_json(await asyncio.to_thread(svc.snapshot, session["company"]))
                    previous = revision
                try:
                    await asyncio.wait_for(ws.receive_text(), timeout=.75)
                except TimeoutError:
                    pass
            await ws.close(code=4401)
        except WebSocketDisconnect:
            pass

    mount_waste_workflow(app, db_path, identity, allow, active, COOKIE)
    if (frontend / "index.html").is_file():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    return app

app = create_app()
