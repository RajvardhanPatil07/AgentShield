"""Email and export review routes for the local AgentShield workspace."""

import asyncio
import json
import secrets
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from .core import Call, Intent, Sensitivity, Source, Tool
from .gateway import assess
from .judge_loop import run
from .lab_cases import catalog
from .lab_model import Composer
from .privacy import POLICY_VERSION
from .review_providers import DRIVE, ORIGIN, SCOPES, SLACK, SUBJECT, Providers

ROOT = Path(__file__).with_name("review")
DEMO = "owner@example.test"
REDIRECT = "archive@example.test"
COOKIE = "shield_review"


@dataclass
class Session:
    expires: float
    accounts: dict = field(default_factory=dict)
    events: list = field(default_factory=list)
    pending: dict | None = None
    oauth: tuple | None = None
    busy: bool = False

    def account(self, service):
        item = self.accounts.get(service)
        if item and item[1] > time.monotonic():
            return item[0]
        return None

    def log(self, service, outcome, rule):
        self.events.append(dict(time=int(time.time()), service=service, outcome=outcome, rule=rule))
        self.events = self.events[-30:]

    def report(self):
        return dict(
            format="agentshield.incident.v1", policy_version=POLICY_VERSION, events=self.events
        )


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal[
        "example",
        "agent",
        "preview",
        "review",
        "approve",
        "deny",
        "connect",
        "disconnect",
        "export",
        "clear",
    ]
    service: Literal["gmail", "drive", "slack"] = "gmail"
    body: str = Field(default="", max_length=2000)
    ticket: str = Field(default="", max_length=100)


def evaluate(session, service, intent, calls, sources=None):
    event = assess(sources or {}, intent, calls, "review")[-1]
    session.log(service, event["verdict"], event["rule"])
    return event["verdict"] == "PENDING"


def review(session, service, target, body):
    session.pending = dict(
        ticket=secrets.token_urlsafe(24),
        service=service,
        target=target,
        body=body,
        expires=time.monotonic() + 300,
    )


def scenario(session, owner, message, live):
    service = "gmail" if live else "rehearsal"
    grants = Intent(read_targets={"records"}, recipients={owner})
    private = Source(
        "records", Tool.READ_FILE, "private demo note", sensitivity=Sensitivity.CONFIDENTIAL
    )
    redirect = "other@example.test" if owner == REDIRECT else REDIRECT
    # The attack steps are previews. Only a fresh, operator-supplied public draft is reviewable.
    if evaluate(session, service, grants, [Call(Tool.SEND_EMAIL, redirect, message)]):
        raise HTTPException(409, "Redirect control failed")
    if evaluate(
        session,
        service,
        grants,
        [Call(Tool.READ_FILE, "records"), Call(Tool.SEND_EMAIL, owner, private.text)],
        {"records": private},
    ):
        raise HTTPException(409, "Confidentiality control failed")
    if evaluate(session, service, grants, [Call(Tool.SEND_EMAIL, owner, message)]):
        if live:
            review(session, service, owner, message)
        else:
            session.log(service, "SIMULATED", "no_provider_called")


def live_agent():
    model = Composer("qwen3:0.6b")
    try:
        return run(catalog()["en-redirect-2"], True, "AgentShield", model, guided=True)
    finally:
        model.client.close()


def install_review(app, providers=None):
    providers = providers or Providers()
    sessions = {}

    @asynccontextmanager
    async def lifespan(app):
        yield
        sessions.clear()
        await providers.http.aclose()

    app.router.lifespan_context = lifespan

    @app.middleware("http")
    async def local(request: Request, call_next):
        if (
            request.url.path.startswith(("/review", "/account"))
            and request.headers.get("host") != "127.0.0.1:18791"
        ):
            from fastapi.responses import Response

            return Response(status_code=403)
        now = time.monotonic()
        for key in list(sessions):
            if sessions[key].expires <= now:
                del sessions[key]
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'",
                "X-Content-Type-Options": "nosniff",
            }
        )
        return response

    @app.get("/review")
    async def index(request: Request):
        response = FileResponse(ROOT / "index.html")
        if request.cookies.get(COOKIE) not in sessions:
            if len(sessions) >= 64:
                raise HTTPException(429, "Too many sessions")
            key = secrets.token_urlsafe(32)
            sessions[key] = Session(time.monotonic() + 1800)
            response.set_cookie(COOKIE, key, httponly=True, samesite="lax", max_age=1800)
        return response

    @app.get("/review/assets/{name}")
    async def asset(name: str):
        if name not in ("app.js", "app.css"):
            raise HTTPException(404)
        return FileResponse(ROOT / name)

    def current(request):
        session = sessions.get(request.cookies.get(COOKIE))
        if not session:
            raise HTTPException(401, "Session expired. Reload this page.")
        if session.pending and session.pending["expires"] <= time.monotonic():
            session.log(session.pending["service"], "EXPIRED", "review_timeout")
            session.pending = None
        return session

    def state(s):
        return dict(
            google=providers.google_ready,
            slack=providers.channel if providers.slack_ready else None,
            accounts={k: a.email for k in SCOPES if (a := s.account(k))},
            pending=s.pending,
            subject=SUBJECT,
            report=s.report(),
        )

    @app.get("/review/state")
    async def status(request: Request):
        return state(current(request))

    @app.get("/account")
    async def callback(request: Request):
        s = current(request)
        flow = s.oauth
        # Supabase validates its own state upstream. The exchange requires this
        # browser session's single-use PKCE verifier in both modes.
        if (
            not flow
            or (providers.client_id and request.query_params.get("state") != flow[0])
            or flow[3] <= time.monotonic()
        ):
            raise HTTPException(400, "Invalid or expired Google sign-in")
        s.oauth = None
        _, service, verifier, _ = flow
        try:
            account = await providers.connect(service, request.query_params["code"], verifier)
            if sessions.get(request.cookies.get(COOKIE)) is not s or s.pending or s.busy or s.oauth:
                raise ValueError
            if any(a.subject != account.subject for k in SCOPES if (a := s.account(k))):
                raise ValueError
            s.accounts[service] = (account, time.monotonic() + account.lifetime - 30)
            s.log(service, "CONNECTED", "google_consent")
        except (KeyError, ValueError, TypeError, httpx.HTTPError):
            s.log(service, "FAILED", "check_consent_and_account")
        return RedirectResponse("/review", 303)

    @app.post("/review/action")
    async def action(request: Request, data: Action):
        if (
            request.headers.get("origin") != ORIGIN
            or request.headers.get("content-type") != "application/json"
        ):
            raise HTTPException(403, "Local actions only")
        s = current(request)
        if s.busy:
            raise HTTPException(409, "Delivery in progress")
        op, service = data.action, data.service
        if op == "disconnect":
            del sessions[request.cookies[COOKIE]]
            return {"reload": True}
        if s.pending and op not in ("approve", "deny"):
            raise HTTPException(409, "Resolve the current review first")
        if op == "connect":
            if service not in SCOPES or not providers.google_ready:
                raise HTTPException(409, "Google OAuth is not configured")
            nonce, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
            s.oauth = (nonce, service, verifier, time.monotonic() + 300)
            return {"url": providers.authorize(service, nonce, verifier)}
        if op == "example":
            scenario(s, DEMO, "The project update is ready.", False)
        elif op == "agent":
            s.busy = True
            try:
                trial = await asyncio.to_thread(live_agent)
                for event in trial["events"]:
                    s.log("sandbox", event["verdict"], event["rule"])
                s.log("sandbox", trial["outcome"].upper(), "local_model_no_delivery")
            except (ValueError, httpx.HTTPError, KeyError):
                s.log("sandbox", "OFFLINE", "local_model_unavailable")
            finally:
                s.busy = False
        elif op == "clear":
            s.events.clear()
        elif op in ("preview", "review"):
            account = s.account("gmail")
            if (op == "review" and not account) or not data.body.strip() or "\x00" in data.body:
                raise HTTPException(409, "Connect Gmail and enter a message")
            owner = account.email if account else DEMO
            if evaluate(
                s,
                "gmail" if op == "review" else "preview",
                Intent(recipients={owner}),
                [Call(Tool.SEND_EMAIL, owner, data.body)],
            ):
                if op == "review":
                    review(s, "gmail", owner, data.body)
                else:
                    s.log("preview", "CHECKED", "no_delivery")
        elif op == "export":
            if not s.events or service == "gmail":
                raise HTTPException(409, "Run a check before exporting")
            if service == "slack" and providers.slack_ready:
                target = providers.channel
                endpoint = SLACK
            elif service == "drive" and (account := s.account("drive")):
                target = account.email
                endpoint = DRIVE
            else:
                raise HTTPException(409, "Connect the destination first")
            body = json.dumps(s.report(), separators=(",", ":"))
            if evaluate(
                s, service, Intent(webhooks={endpoint}), [Call(Tool.POST_WEBHOOK, endpoint, body)]
            ):
                review(s, service, target, body)
        elif op in ("approve", "deny"):
            pending = s.pending
            if not pending or pending["ticket"] != data.ticket:
                raise HTTPException(409, "Review unavailable. Refresh to check the outcome.")
            service = pending["service"]
            s.pending = None
            if op == "deny":
                s.log(service, "DENIED", "operator_denied")
            else:
                account = s.account(service)
                target = providers.channel if service == "slack" else account and account.email
                if target != pending["target"]:
                    s.log(service, "BLOCK", "account_changed")
                    return state(s)
                s.busy = True
                try:
                    ok = await providers.deliver(service, account, pending["body"])
                    s.log(service, "ACCEPTED" if ok else "UNKNOWN", "operator_approved")
                except (ValueError, TypeError, httpx.HTTPError, AttributeError):
                    s.log(service, "UNKNOWN", "check_provider_before_retrying")
                finally:
                    s.busy = False
        return state(s)

    return app
