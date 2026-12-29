"""Single-tenant HTTPS service. No sample routes or local access keys."""

import asyncio
import json
import os
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from . import outbox
from .audit_sink import AuditSink, AuditSinkError
from .identity import Identity

ROOT = Path(__file__).parent


def private(path, directory=False):
    info = path.lstat()
    if (
        path.is_symlink()
        or info.st_uid != os.geteuid()
        or info.st_mode & 0o077
        or not (path.is_dir() if directory else path.is_file() and info.st_nlink == 1)
    ):
        raise ValueError("Expected private service-owned directory or file")
    return path


class EnterpriseOutbox(outbox.Outbox):
    def __init__(self, state, config, key, audit_token, *, engine=None):
        super().__init__(state, config, key, external_identity=True, engine=engine)
        for suffix in (".dispatch.sqlite3", ".audit-lock.sqlite3"):
            self.db_path.with_suffix(suffix).touch(mode=0o600, exist_ok=True)
        self.last_ack = None
        self.sink = AuditSink(self, config["audit_url"], audit_token)
        self.forward = threading.Lock()
        with self.dispatch_lock(), self.transaction() as db:
            db.execute("CREATE INDEX IF NOT EXISTS by_state ON deliveries(status)")
            db.execute("CREATE INDEX IF NOT EXISTS by_creation ON deliveries(created)")
            db.execute("CREATE INDEX IF NOT EXISTS by_event ON journal(state,at)")
            db.execute("CREATE INDEX IF NOT EXISTS by_request ON journal(id,seq)")
            self.maintain(db)
            for row in db.execute("SELECT * FROM deliveries WHERE status='pending'"):
                self.message(row)
            self.audit(db, None, "system", "started")

    def _deliver(self, ident, text):
        # Require acknowledgment through this reservation, even during concurrent submissions.
        with self.forward:
            with self.transaction() as db:
                seq = db.execute("SELECT max(seq) FROM journal WHERE id=?", (ident,)).fetchone()[0]
            try:
                if self.sink.flush():
                    self.last_ack = time.monotonic()
            except AuditSinkError:
                return "audit_held"
            with self.transaction() as db:
                if (
                    self.maintain(db)
                    or db.execute("SELECT cursor FROM audit_sink").fetchone()[0] < seq
                ):
                    return "audit_held"
        return super()._deliver(f"{self.tenant}:{ident}", text)

    def sweep(self):
        with self.transaction() as db:
            self.maintain(db)
            if not db.execute(
                "SELECT 1 FROM journal WHERE at>=? AND state IN ('started','heartbeat') LIMIT 1",
                (int(time.time()) - 30,),
            ).fetchone():
                self.audit(db, None, "system", "heartbeat")
            db.execute(
                """DELETE FROM journal WHERE at<? AND seq< (SELECT max(seq) FROM journal)
                AND seq <= (SELECT cursor FROM audit_sink)""",
                (int(time.time()) - 90 * 86400,),
            )
        with self.forward:
            if self.sink.flush():
                self.last_ack = time.monotonic()

    def metrics(self):
        with self.transaction() as db:
            paused = self.maintain(db)
            counts = dict(db.execute("SELECT status,count(*) FROM deliveries GROUP BY status"))
            used = self.used(db)
        return dict(
            paused=paused,
            counts=counts,
            used=used,
            limit=self.limit,
            audit_pending=self.sink.pending(),
        )


def load():
    state = private(Path(os.environ["AGENTSHIELD_STATE"]), True)
    secrets = private(Path(os.environ["AGENTSHIELD_SECRETS"]), True)
    if state.samefile(secrets):
        raise ValueError("Separate state and credentials")

    def read(name):
        return private(secrets / name).read_text().strip()

    config = json.loads(read("config.json"))
    if set(config) != {
        "origin",
        "tenant",
        "issuer",
        "audience",
        "jwks_url",
        "audit_url",
        "destination",
        "daily_limit",
    }:
        raise ValueError("Invalid configuration fields")
    tenant = config["tenant"]
    if not outbox.NAME.fullmatch(tenant):
        raise ValueError("Invalid tenant")
    for path in state.glob("*.sqlite3"):
        private(path)
        if path.name not in {
            tenant + s for s in (".sqlite3", ".dispatch.sqlite3", ".audit-lock.sqlite3")
        }:
            raise ValueError("Use separate state per tenant")
    origin = config["origin"]
    parsed = urlsplit(origin)
    if (
        not parsed.hostname
        or parsed.username is not None
        or origin != "https://" + parsed.netloc
        or parsed.port == 0
    ):
        raise ValueError("Expected HTTPS origin")
    identity = Identity(config["issuer"], config["audience"], config["jwks_url"], tenant)
    dest = config["destination"]
    if not (
        (
            set(dest) == {"kind", "url"}
            and dest["kind"] == "webhook"
            and dest["url"].startswith("https://")
            and dest["url"] != config["audit_url"]
        )
        or (set(dest) == {"kind", "recipient", "sender"} and dest["kind"] == "email")
    ):
        raise ValueError("Invalid enterprise destination")
    key, provider, audit = (read(n) for n in ("storage.key", "provider.token", "audit.token"))
    if len({key, provider, audit}) != 3 or min(len(provider), len(audit)) < 16:
        raise ValueError("Use separate service credentials")
    dest["token"] = provider
    config["accounts"] = {}
    return EnterpriseOutbox(state, config, key.encode(), audit), identity, origin


def failure(code):
    return JSONResponse(
        {"detail": "Access denied" if code in (401, 403) else "Request unavailable"},
        status_code=code,
    )


def create_app():
    service, identity, origin = load()

    async def worker(app):
        while True:
            try:
                await run_in_threadpool(service.sweep)
                app.state.ok = True
            except (AuditSinkError, sqlite3.Error, outbox.HTTPException):
                app.state.ok = False
            await asyncio.sleep(5)

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(worker(app))
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    app = FastAPI(openapi_url=None, lifespan=lifespan)
    app.state.outbox = service
    app.state.ok = False

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return failure(422)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        h = request.headers
        if (
            request.scope["scheme"] != "https"
            or h.getlist("host") != [origin[8:]]
            or h.getlist("origin") not in ([], [origin])
            or request.url.query
        ):
            return failure(403)
        if request.method == "POST":
            size = h.get("content-length", "")
            if (
                "transfer-encoding" in h
                or not size.isdecimal()
                or len(size) > 5
                or int(size) > 32768
            ):
                return failure(413)
        if request.url.path.startswith("/outbox/") and request.url.path != "/outbox/enabled":
            auth = h.get("authorization", "")
            if (
                len(h.getlist("authorization")) != 1
                or not auth.startswith("Bearer ")
                or len(auth) > 16384
            ):
                return failure(401)
            try:
                request.state.user = await run_in_threadpool(identity.verify, auth[7:])
            except ValueError:
                return failure(401)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Strict-Transport-Security": "max-age=31536000",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'",
            }
        )
        return response

    def user(request: Request):
        return service, *request.state.user

    app.dependency_overrides[outbox.principal] = user
    app.include_router(outbox.router)

    @app.get("/healthz")
    def health():
        return {"alive": True}

    @app.get("/readyz")
    def ready():
        try:
            if (
                app.state.ok
                and service.last_ack is not None
                and time.monotonic() - service.last_ack < 60
                and service.sink.pending() < 100
            ):
                return {"ready": True}
        except AuditSinkError:
            pass
        return failure(503)

    @app.get("/outbox/ops")
    def ops(operator=Depends(outbox.operator)):
        return {**service.metrics(), "last_sweep_ok": app.state.ok}

    @app.get("/")
    def console():
        return FileResponse(ROOT / "enterprise_ui/index.html")

    @app.get("/assets/{name}")
    def asset(name: str):
        if name == "inter.woff2":
            return FileResponse(ROOT / "site" / name)
        if name == "deliveries.js":
            return FileResponse(ROOT / "dashboard" / name)
        if name in {"style.css", "app.js", "harbor-surface.css"}:
            return FileResponse(ROOT / "enterprise_ui" / name)
        return failure(404)

    return app
