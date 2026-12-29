"""Laptop-only application. No marketing routes or download endpoints."""

import asyncio
import logging
import sqlite3
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import hybrid, outbox
from .auth import install_auth
from .samples import invalid_request, response_policy, samples
from .workspace import router

ROOT = Path(__file__).parent


@asynccontextmanager
async def lifespan(app):
    async def sweep():
        def expire():
            with app.state.outbox.transaction() as db:
                app.state.outbox.maintain(db)

        while True:
            await asyncio.sleep(60)
            try:
                await asyncio.to_thread(expire)
            except sqlite3.OperationalError:
                logging.getLogger(__name__).warning("Delivery cleanup unavailable, retrying in 60s")

    tasks = []
    if app.state.outbox is not None:
        tasks.append(asyncio.create_task(sweep()))
    if hybrid.endpoint():
        tasks.append(asyncio.create_task(hybrid.worker(app)))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(
    lifespan=lifespan, title="AgentShield Local", docs_url=None, redoc_url=None, openapi_url=None
)
app.state.outbox = outbox.configured()
install_auth(app)
app.add_exception_handler(RequestValidationError, invalid_request)
app.middleware("http")(response_policy)


@app.middleware("http")
async def loopback(request, call_next):
    if (
        not request.client
        or request.client.host not in {"127.0.0.1", "::1"}
        or request.url.hostname not in {"127.0.0.1", "::1", "localhost"}
    ):
        return JSONResponse({"detail": "Only accessible on this device"}, status_code=403)
    if request.url.path.startswith("/outbox"):
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Origin denied"}, status_code=403)
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if (
                not length.isdecimal()
                or len(length) > 6
                or int(length) > 32768
                or "transfer-encoding" in request.headers
            ):
                return JSONResponse({"detail": "Expected a bounded request"}, status_code=413)
    return await call_next(request)


app.include_router(hybrid.router)
app.include_router(samples)
app.include_router(router)
app.include_router(outbox.router)


def shared(request: Request):
    return FileResponse(ROOT / "site" / request.url.path.rsplit("/", 1)[-1])


for asset in (
    "style.css",
    "reports.js",
    "replay.js",
    "replay.css",
    "objects.png",
    "inter.woff2",
    "normal.woff2",
):
    app.add_api_route("/" + asset, shared, methods=["GET", "HEAD"])
app.mount("/", StaticFiles(directory=ROOT / "dashboard", html=True))
