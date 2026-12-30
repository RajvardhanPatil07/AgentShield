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
DELIVERY_TIMEOUT_SECONDS = 15
MAX_SESSIONS = 64
SESSION_LIFETIME = 1800
ANONYMOUS_IDLE = 60
EVENT_LIMIT = 30


@dataclass
class Session:
    expires: float
    accounts: dict = field(default_factory=dict)
    events: list = field(default_factory=list)
    pending: dict | None = None
    delivery: dict | None = None
    oauth: tuple | None = None
    busy: bool = False
    oauth_busy: bool = False
    last_seen: float = field(default_factory=lambda: time.monotonic())
    total_events: int = 0

    def account(self, service):
        item = self.accounts.get(service)
        if item and item[1] > time.monotonic():
            return item[0]
        return None

    def log(self, service, outcome, rule):
        self.total_events += 1
        self.events.append(
            dict(
                sequence=self.total_events,
                time=int(time.time()),
                service=service,
                outcome=outcome,
                rule=rule,
            )
        )
        self.events = self.events[-EVENT_LIMIT:]

    def clear_report(self):
        self.events.clear()
        self.total_events = 0

    def report(self):
        return dict(
            format="agentshield.incident.v1",
            policy_version=POLICY_VERSION,
            total_events=self.total_events,
            retained_events=len(self.events),
            omitted_events=self.total_events - len(self.events),
            events=list(self.events),
        )

    def evictable(self, now):
        # Never displace a connected account, a pending approval, or an active operation.
        # Preserve unresolved delivery receipts until ordinary session expiry.
        receipt = self.delivery
        return (
            now - self.last_seen >= ANONYMOUS_IDLE
            and not self.busy
            and not self.oauth_busy
            and not self.pending
            and not (self.oauth and self.oauth[3] > now)
            and not any(expires > now for _, expires in self.accounts.values())
            and not (receipt and receipt.get("status") in ("SENDING", "UNKNOWN"))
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
        "acknowledge",
        "connect",
        "disconnect",
        "export",
        "clear",
    ]
    service: Literal["gmail", "drive", "slack"] = "gmail"
    body: str = Field(default="", max_length=2000)
    ticket: str = Field(default="", max_length=100)
    receipt: str = Field(default="", max_length=100)


def evaluate(session, service, intent, calls, sources=None):
    event = assess(sources or {}, intent, calls, "review")[-1]
    session.log(service, event["verdict"], event["rule"])
    return event["verdict"] == "PENDING"


def review(session, service, target, body):
    receipt_id = secrets.token_urlsafe(24)
    session.pending = dict(
        ticket=secrets.token_urlsafe(24),
        receipt_id=receipt_id,
        service=service,
        target=target,
        body=body,
        expires=time.monotonic() + 300,
    )
    session.delivery = dict(id=receipt_id, service=service, status="PENDING", time=int(time.time()))


def delivery_status(session, status):
    """Retain only opaque receipt metadata, never a destination, draft or token."""
    if session.delivery:
        session.delivery = {**session.delivery, "status": status, "time": int(time.time())}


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
        if request.url.path.startswith(("/review", "/account")) and (
            not request.client
            or request.client.host not in {"127.0.0.1", "::1"}
            or request.headers.getlist("host") != ["127.0.0.1:18791"]
        ):
            from fastapi.responses import Response

            return Response(status_code=403)
        now = time.monotonic()
        for key in list(sessions):
            session = sessions[key]
            if session.expires <= now and not session.busy and not session.oauth_busy:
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
        now = time.monotonic()
        session = sessions.get(request.cookies.get(COOKIE))
        if session is None:
            if len(sessions) >= MAX_SESSIONS:
                candidates = [
                    (value.last_seen, key)
                    for key, value in sessions.items()
                    if value.evictable(now)
                ]
                if not candidates:
                    raise HTTPException(
                        429,
                        "All local review sessions are active. Try again after an idle session expires.",
                        headers={"Retry-After": str(ANONYMOUS_IDLE)},
                    )
                del sessions[min(candidates)[1]]
            key = secrets.token_urlsafe(32)
            sessions[key] = Session(now + SESSION_LIFETIME, last_seen=now)
            response.set_cookie(
                COOKIE, key, httponly=True, samesite="lax", max_age=SESSION_LIFETIME
            )
        elif session.expires <= now:
            raise HTTPException(
                409,
                "Session expired while an operation is in progress. Check its outcome before reloading.",
            )
        else:
            session.last_seen = now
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
        session.last_seen = time.monotonic()
        if session.pending and session.pending["expires"] <= time.monotonic():
            session.log(session.pending["service"], "EXPIRED", "review_timeout")
            session.pending = None
            delivery_status(session, "EXPIRED")
        return session

    def state(s):
        return dict(
            google=providers.google_ready,
            slack=providers.channel if providers.slack_ready else None,
            accounts={k: a.email for k in SCOPES if (a := s.account(k))},
            pending=s.pending,
            delivery=s.delivery,
            busy=s.busy or s.oauth_busy,
            subject=SUBJECT,
            report=s.report(),
        )

    @app.get("/review/state")
    async def status(request: Request):
        return state(current(request))

    @app.get("/review/receipt/{receipt_id}")
    async def receipt(request: Request, receipt_id: str):
        s = current(request)
        if not s.delivery or s.delivery["id"] != receipt_id:
            raise HTTPException(404, "Receipt unavailable in this session")
        return s.delivery

    @app.get("/account")
    async def callback(request: Request):
        s = current(request)
        flow = s.oauth
        params = request.query_params
        # Supabase validates its own state upstream. Both modes require the
        # browser session's single-use local PKCE verifier; direct Google also
        # requires exactly one matching state. Reject mismatched state without
        # consuming the legitimate flow.
        if (
            not flow
            or s.oauth_busy
            or (providers.client_id and params.getlist("state") != [flow[0]])
            or len(params.getlist("state")) > 1
        ):
            raise HTTPException(400, "Invalid or expired Google sign-in")
        if flow[3] <= time.monotonic() or s.expires <= time.monotonic():
            s.oauth = None
            raise HTTPException(400, "Invalid or expired Google sign-in")
        s.oauth = None
        _, service, verifier, deadline = flow
        codes = params.getlist("code")
        errors = params.getlist("error")
        if errors and not codes and len(errors) == 1:
            s.log(service, "FAILED", "check_consent_and_account")
            return RedirectResponse("/review", 303)
        if (
            errors
            or len(codes) != 1
            or not 1 <= len(codes[0]) <= 4096
            or any(not 33 <= ord(c) <= 126 for c in codes[0])
        ):
            s.log(service, "FAILED", "check_consent_and_account")
            raise HTTPException(400, "Invalid sign-in callback")
        if s.pending or s.busy:
            s.log(service, "FAILED", "check_consent_and_account")
            return RedirectResponse("/review", 303)
        s.oauth_busy = True
        try:
            account = await asyncio.wait_for(
                providers.connect(service, codes[0], verifier), timeout=25
            )
            if (
                sessions.get(request.cookies.get(COOKIE)) is not s
                or s.pending
                or s.busy
                or s.oauth
                or time.monotonic() >= min(s.expires, deadline)
            ):
                raise ValueError
            if any(a.subject != account.subject for k in SCOPES if (a := s.account(k))):
                raise ValueError
            s.accounts[service] = (account, time.monotonic() + account.lifetime - 30)
            s.log(service, "CONNECTED", "google_consent")
        except (
            KeyError,
            ValueError,
            TypeError,
            AttributeError,
            OverflowError,
            TimeoutError,
            httpx.HTTPError,
        ):
            s.log(service, "FAILED", "check_consent_and_account")
        finally:
            s.oauth_busy = False
        return RedirectResponse("/review", 303)

    @app.post("/review/action")
    async def action(request: Request, data: Action):
        if (
            request.headers.get("origin") != ORIGIN
            or request.headers.get("content-type") != "application/json"
        ):
            raise HTTPException(403, "Local actions only")
        s = current(request)
        if s.busy or s.oauth_busy:
            raise HTTPException(409, "Delivery in progress")
        op, service = data.action, data.service
        if op == "disconnect":
            del sessions[request.cookies[COOKIE]]
            return {"reload": True}
        if s.pending and op not in ("approve", "deny"):
            raise HTTPException(409, "Resolve the current review first")
        if op in ("review", "export") and s.delivery and s.delivery["status"] == "UNKNOWN":
            raise HTTPException(
                409,
                "Check the provider and acknowledge the uncertain receipt before starting another external review",
            )
        if (
            op in ("review", "export")
            and s.expires - time.monotonic() <= DELIVERY_TIMEOUT_SECONDS + 10
        ):
            raise HTTPException(
                409,
                "Session expires soon. End this session and reconnect before starting an external review.",
            )
        if op == "acknowledge":
            if (
                not s.delivery
                or s.delivery["status"] != "UNKNOWN"
                or s.delivery["id"] != data.receipt
            ):
                raise HTTPException(
                    409, "Uncertain receipt unavailable. Refresh the current status."
                )
            delivery_status(s, "ACKNOWLEDGED_UNKNOWN")
            s.log(
                s.delivery["service"], "ACKNOWLEDGED_UNKNOWN", "operator_acknowledged_uncertainty"
            )
            return state(s)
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
            s.clear_report()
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
            if op == "approve" and s.expires - time.monotonic() <= DELIVERY_TIMEOUT_SECONDS + 10:
                delivery_status(s, "EXPIRED")
                s.log(service, "EXPIRED", "session_expiring")
                return state(s)
            if op == "deny":
                delivery_status(s, "DENIED")
                s.log(service, "DENIED", "operator_denied")
            else:
                account = s.account(service)
                target = providers.channel if service == "slack" else account and account.email
                if target != pending["target"]:
                    delivery_status(s, "BLOCKED")
                    s.log(service, "BLOCK", "account_changed")
                    return state(s)
                # Consume the one-time ticket and publish the sending receipt
                # synchronously before awaiting any external provider I/O.
                delivery_status(s, "SENDING")
                s.log(service, "SENDING", "operator_approved")
                s.busy = True
                try:
                    ok = await asyncio.wait_for(
                        providers.deliver(service, account, pending["body"]),
                        timeout=DELIVERY_TIMEOUT_SECONDS,
                    )
                    outcome = "ACCEPTED" if ok is True else "UNKNOWN"
                    delivery_status(s, outcome)
                    s.log(
                        service,
                        outcome,
                        "operator_approved" if ok is True else "check_provider_before_retrying",
                    )
                except asyncio.CancelledError:
                    delivery_status(s, "UNKNOWN")
                    s.log(service, "UNKNOWN", "check_provider_before_retrying")
                    raise
                except Exception:
                    delivery_status(s, "UNKNOWN")
                    s.log(service, "UNKNOWN", "check_provider_before_retrying")
                finally:
                    s.busy = False
        return state(s)

    return app
