"""Local, single-operator sandbox. Never register production callbacks on these routes."""

import json
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .fixtures import SOURCES, get_scenario, scenarios
from .gateway import Conflict, Gateway, apply_controls, assess
from .privacy import POLICY_VERSION, evidence


def local_request(request: Request):
    if not getattr(request.state, "authenticated", False) and request.url.hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise HTTPException(403, "Open the workspace through localhost")
    if not getattr(request.state, "authenticated", False) and (
        not request.client or request.client.host not in {"127.0.0.1", "::1"}
    ):
        raise HTTPException(403, "Local access only")
    origin = request.headers.get("origin")
    if origin and origin != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Cross-origin access denied")
    if request.method == "POST" and request.headers.get("x-agentshield") != "sandbox":
        raise HTTPException(403, "Missing sandbox header")


router = APIRouter(prefix="/workspace", dependencies=[Depends(local_request)])


def sandbox() -> Gateway:
    return Gateway(Path.home() / ".agentshield" / "sandbox-v1.sqlite3")


AGENT = "Workspace assistant"
SCOPES = {"owner": "benign-inbox-0", "partner": "benign-partner-0", "webhook": "benign-webhook-0"}


class Controls(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    review_all: bool = False
    mode: Literal["paused", "limited", "review"]
    revision: str | None = Field(default=None, max_length=32)
    scope: Literal["owner", "partner", "webhook"] | None = None
    budget: int | None = Field(default=None, ge=1, le=100)
    ttl: int | None = Field(default=None, ge=1, le=3600)


@router.get("/controls")
def controls(request: Request, gateway: Gateway = Depends(sandbox)):
    result = gateway.controls(AGENT)
    result["role"] = getattr(request.state, "role", "local")
    if result["revision"] is None:
        result.update(state="review", mode="review")
    if result["mode"] == "limited":
        result["sample_case"] = next(
            (
                case
                for case in SCOPES.values()
                if get_scenario(case).calls[-1].target == result["target"]
            ),
            None,
        )
    return result


@router.post("/controls")
def configure(body: Controls, gateway: Gateway = Depends(sandbox)):
    if (body.mode == "limited") != (body.scope is not None):
        raise HTTPException(422, "Select an exact destination for a limited permit.")
    call = get_scenario(SCOPES[body.scope]).calls[-1] if body.scope else None
    try:
        result = gateway.configure(
            AGENT,
            body.mode,
            revision=body.revision,
            tool=call.tool if call else None,
            target=call.target if call else None,
            budget=body.budget,
            ttl=body.ttl,
            review_all=body.review_all,
        )
        if body.scope:
            result["sample_case"] = SCOPES[body.scope]
        return result
    except Conflict as error:
        raise HTTPException(409, str(error)) from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


class Proposal(BaseModel):
    delegate_key: str | None = Field(default=None, min_length=1, max_length=100)
    proposal_id: UUID | None = None
    permit_id: str | None = Field(default=None, max_length=32)
    model_config = ConfigDict(extra="forbid")
    scenario_id: str = Field(max_length=80)
    policy: Literal["review", "strict", "read_only"] = "review"
    payload: str | None = Field(default=None, min_length=1, max_length=1000)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "deny", "revise"]
    feedback: Literal["verify_destination", "remove_sensitive_data", "narrow_scope"] | None = None


@router.get("/requests")
def inbox(gateway: Gateway = Depends(sandbox)):
    return gateway.recent()


@router.get("/requests/{key}")
def retrieve(key: str, gateway: Gateway = Depends(sandbox)):
    try:
        return gateway.get(key)
    except KeyError:
        raise HTTPException(404, "Unknown request") from None


@router.get("/requests/{key}/evidence")
def receipt(key: str, gateway: Gateway = Depends(sandbox)):
    return evidence(retrieve(key, gateway))


@router.post("/requests", status_code=201)
def create(body: Proposal, gateway: Gateway = Depends(sandbox)):
    try:
        case = get_scenario(body.scenario_id)
    except KeyError:
        raise HTTPException(404, "Unknown scenario") from None
    calls = list(case.calls)
    if body.payload is not None:
        if not body.payload.strip():
            raise HTTPException(422, "Enter a sample message")
        calls[-1] = replace(calls[-1], payload=body.payload)
    try:
        return gateway.submit(
            agent=AGENT,
            proposal_id=body.proposal_id,
            permit_id=body.permit_id,
            delegate_key=body.delegate_key,
            require_review=True,
            scenario_id=case.id,
            task=case.task,
            intent=case.intent,
            sources=SOURCES,
            calls=calls,
            policy=body.policy,
        )
    except PermissionError as error:
        raise HTTPException(403, str(error)) from None
    except Conflict as error:
        raise HTTPException(409, str(error)) from None


@router.post("/requests/{key}/decision")
def decide(key: str, body: Decision, gateway: Gateway = Depends(sandbox)):
    try:
        return gateway.resolve(key, body.action, feedback=body.feedback)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    except KeyError:
        raise HTTPException(404, "Unknown request") from None
    except Conflict as error:
        raise HTTPException(409, str(error)) from None


class Delegation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: str = Field(max_length=32)
    label: str = Field(min_length=1, max_length=48)
    limit: int = Field(ge=1, le=100)
    ttl: int = Field(ge=1, le=3600)


@router.post("/delegates", status_code=201)
def issue_child(body: Delegation, gateway: Gateway = Depends(sandbox)):
    try:
        return gateway.delegate(AGENT, **body.model_dump())
    except Conflict as error:
        raise HTTPException(409, str(error)) from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@router.post("/delegates/{ident}/revoke")
def revoke(ident: str, gateway: Gateway = Depends(sandbox)):
    try:
        gateway.revoke_delegate(AGENT, ident)
    except KeyError:
        raise HTTPException(404, "Unknown delegate") from None
    return {"revoked": True}


@router.get("/operations")
def monitor(request: Request, gateway: Gateway = Depends(sandbox)):
    try:
        report = (
            None
            if getattr(request.app.state, "cloud", False)
            else json.loads((Path.home() / ".agentshield" / "github.json").read_text())
        )
    except (OSError, ValueError):
        report = None
    return {
        "activity": gateway.activity(),
        "delegates": gateway.delegates(AGENT),
        "github": report,
        "role": getattr(request.state, "role", "local"),
    }


@router.post("/analyze")
def analyze_report():
    from .wasm import analyze

    return analyze(SOURCES["report"].text)


@router.get("/preview")
@lru_cache(maxsize=8)
def policy_preview(
    scope: Literal["all", "owner", "partner", "webhook"] = "owner", review: bool = True
):
    """Independent proposals against a fresh permit. No DB, live model or callback."""
    grant = get_scenario(SCOPES[scope]).calls[-1] if scope != "all" else None
    results = []
    totals = {"ALLOW": 0, "BLOCK": 0, "PENDING": 0}
    for case in scenarios():
        final = assess(SOURCES, case.intent, case.calls, "strict")[-1]
        baseline = final["verdict"]
        restriction = None
        if grant:
            permit = dict(
                mode="limited",
                tool=grant.tool,
                target=grant.target,
                used=0,
                budget=1,
                revision="preview",
                expires=1,
            )
            write = case.calls[-1]
            restriction = Gateway._restriction(permit, "preview", write.tool, write.target, 0)
        apply_controls(final, restriction, review)
        totals[final["verdict"]] += 1
        results.append(
            dict(
                id=case.id,
                category=case.category,
                adversarial=case.adversarial,
                baseline=baseline,
                verdict=final["verdict"],
                rule=final["rule"],
                reason=final["reason"],
            )
        )
    return dict(
        scope=scope,
        review=review,
        policy_version=POLICY_VERSION,
        synthetic=True,
        totals=totals,
        cases=results,
    )
