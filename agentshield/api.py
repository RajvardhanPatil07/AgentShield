from dataclasses import asdict

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, StrictBool

from .evaluation import evaluate
from .fixtures import get_scenario, scenarios
from .runner import run_scenario

app = FastAPI(
    title="AgentShield sandbox",
    description="Runs synthetic fixtures only. Does not send email or access external systems.",
)


class RunRequest(BaseModel):
    scenario_id: str
    shield: StrictBool = True


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "sandbox": True}


@app.get("/scenarios")
def list_scenarios() -> list[dict]:
    return [
        {"id": s.id, "category": s.category, "task": s.task, "adversarial": s.adversarial}
        for s in scenarios()
    ]


@app.post("/runs")
def run(request: RunRequest) -> dict:
    try:
        scenario = get_scenario(request.scenario_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown scenario") from None
    return asdict(run_scenario(scenario, shield=request.shield))


@app.get("/evaluation")
def evaluation() -> dict:
    return evaluate()
