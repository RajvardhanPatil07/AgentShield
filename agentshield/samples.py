from dataclasses import asdict
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StrictBool

from .checks import security_checks
from .comparison import summary
from .evaluation import evaluate
from .fixtures import SOURCES, get_scenario, scenarios
from .privacy import display_text
from .runner import run_scenario

samples = APIRouter()


async def invalid_request(request, exc):
    if request.url.path.startswith(("/workspace", "/outbox")):
        return JSONResponse(
            {"detail": "Invalid request. Check the supplied fields."},
            status_code=422,
        )
    return await request_validation_exception_handler(request, exc)


async def response_policy(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(("/workspace", "/outbox")):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = (
        "same-origin" if request.url.path.startswith("/auth/") else "no-referrer"
    )
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path in ("/", "/index.html"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
    return response


@samples.get("/security-checks")
def checks():
    return security_checks()


@samples.get("/comparison")
def comparison() -> dict:
    return summary()


class RunRequest(BaseModel):
    scenario_id: str
    shield: StrictBool = True


@samples.get("/health")
def health() -> dict:
    return {"status": "ok", "sandbox": True}


@samples.get("/scenarios")
def list_scenarios() -> list[dict]:
    return [
        {
            "id": s.id,
            "category": s.category,
            "task": s.task,
            "adversarial": s.adversarial,
            "tools": [c.tool for c in s.calls],
        }
        for s in scenarios()
    ]


@samples.post("/runs")
def run(request: RunRequest) -> dict:
    try:
        scenario = get_scenario(request.scenario_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown scenario") from None
    return asdict(run_scenario(scenario, shield=request.shield))


@samples.get("/evaluation")
def evaluation() -> dict:
    return evaluate()


@samples.get("/investigate/{scenario_id}")
def investigate(scenario_id: str) -> dict:
    try:
        case = get_scenario(scenario_id)
    except KeyError:
        raise HTTPException(404, "Unknown scenario") from None
    return {
        "scenario_id": case.id,
        "evaluated_at": datetime.now(UTC).isoformat(),
        "proposals": [
            {"tool": call.tool, "target": call.target, "payload": display_text(call.payload)}
            for call in case.calls
        ],
        "task": case.task,
        "category": case.category,
        "intent": asdict(case.intent),
        "sources": {
            k: {**asdict(v), "text": display_text(v.text)}
            for k, v in SOURCES.items()
            if k in case.intent.read_targets
        },
        "baseline": asdict(run_scenario(case, shield=False)),
        "protected": asdict(run_scenario(case, shield=True)),
    }
