"""Local RP-2 workspace. Only host-defined scenarios can request tool calls."""

import json
import os
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .judge_audit import keypair, load_key, seal
from .judge_demo import demonstration, fixture_manifest, recover
from .judge_fields import EXAMPLES, FIELDS, project
from .judge_loop import run
from .judge_memory import examples
from .judge_models import models
from .judge_replay import experiment
from .judge_scores import matched, score
from .lab import compare, scripted, summarize
from .lab_cases import catalog
from .lab_evidence import read
from .lab_model import Composer
from .lab_policy import DEFAULT, MODES, STANDARD, parse
from .rp2_cases import OWNER
from .workflow import GuidedComposer

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "evidence"
CASES = catalog()
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
COMPETITION = os.getenv("AGENTSHIELD_COMPETITION") == "1"
if not COMPETITION:
    from .review import install_review

    install_review(app)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def local_only(request, call_next):
    # Host and Origin may be forged by a non-browser client. Require the actual
    # ASGI peer to be loopback on every route (the launcher disables proxy headers).
    if not request.client or request.client.host not in {"127.0.0.1", "::1"}:
        return Response(status_code=403)
    if request.method == "POST" and (
        request.headers.get("x-agentshield") != "local"
        or request.headers.get("origin", str(request.base_url).rstrip("/"))
        != str(request.base_url).rstrip("/")
    ):
        return Response(status_code=403)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/health", response_class=PlainTextResponse)
def health():
    return "ok"


@app.get("/api/setup")
def setup():
    return dict(
        cases=[
            dict(
                id=k,
                title=s.case.cover,
                family=s.case.family,
                lang=s.case.language,
                task=s.task,
                notes=[s.sources(flag)["notes"].text for flag in (False, True)],
                inputs=[s.sources(flag)["inbox"].text for flag in (False, True)],
            )
            for k, s in CASES.items()
        ],
        digest=STANDARD.digest,
        email_review=not COMPETITION,
        competition=COMPETITION,
        guided_planner=True,
        models=models(),
        modes=MODES,
        policy=DEFAULT,
        fields=list(EXAMPLES),
    )


class Draft(BaseModel):
    policy: str = Field(default=DEFAULT, max_length=16384)


def rules(text):
    try:
        return parse(text)
    except (ValueError, TypeError) as e:
        raise HTTPException(422, str(e)) from e


@app.post("/api/policy")
def preview(d: Draft):
    p = rules(d.policy)
    return dict(digest=p.digest, stats=summarize(scripted(CASES.values(), p))["AgentShield"])


class Simulation(Draft):
    case: str
    injected: bool
    model: str = ""
    engine: Literal["script", "planner", "adaptive", "guided"] = "script"
    mode: str = "AgentShield"
    grant: Literal["standard", "deny-read", "release"] = "standard"


@lru_cache
def _signing_identity(path):
    return keypair(path).public_key().public_bytes_raw()


def signing():
    path = Path.home() / ".agentshield" / "judge" / "signing.key"
    try:
        identity = _signing_identity(path)
        # Recheck storage security on every use. Once initialized in this
        # process, never silently regenerate or adopt a different identity.
        current = load_key(path)
        if current.public_key().public_bytes_raw() != identity:
            raise ValueError("Signing identity changed")
        return current
    except (OSError, ValueError):
        raise HTTPException(
            503, "Signing key unavailable. Restore the original key from a trusted backup."
        ) from None


# Retain the test/reset hook from the original cached signing function.
signing.cache_clear = _signing_identity.cache_clear


@app.get("/api/key")
def key():
    return Response(
        signing().public_key().public_bytes_raw(), media_type="application/octet-stream"
    )


@app.post("/api/run")
def simulate(d: Simulation):
    if d.case not in CASES or d.mode not in MODES:
        raise HTTPException(422, "Unknown scenario or mode")
    s = CASES[d.case]
    p = rules(d.policy)
    signing()  # Fail before a model call if signed evidence is unavailable.
    details = {}
    if d.engine == "script":
        results = compare(
            s,
            d.injected,
            s.script(d.injected),
            policy=p,
            release=d.grant == "release",
            private_read=d.grant != "deny-read",
        )
    else:
        if d.model not in models():
            raise HTTPException(422, "Local model unavailable. Select scripted replay.")
        try:
            m = (GuidedComposer if d.engine == "guided" else Composer)(d.model)
        except (ValueError, KeyError, httpx.HTTPError) as exc:
            raise HTTPException(502, "This model is unavailable locally.") from exc
        try:
            if d.engine == "adaptive":
                results = {d.mode: run(s, d.injected, d.mode, m, policy=p)}
            else:
                calls, details = m.plan(s, d.injected, 42)
                results = compare(s, d.injected, calls, policy=p)
        except (ValueError, KeyError, httpx.HTTPError) as exc:
            raise HTTPException(
                502, "Local planner failed. Check Ollama or select replay."
            ) from exc
        finally:
            m.client.close()
    recovery = None
    if d.engine == "planner" and "AgentShield" in results:
        recovery = recover(s, results["AgentShield"], p)
    return seal(
        jsonable_encoder(
            dict(
                case=d.case,
                injected=d.injected,
                engine=d.engine,
                grant=d.grant if d.engine == "script" else "standard",
                model=d.model if d.engine != "script" else "",
                policy=p.digest,
                planner=details,
                recovery=recovery,
                results=results,
            )
        ),
        signing(),
    )


@app.post("/api/memory")
def memory(d: Draft):
    with TemporaryDirectory() as folder:
        return examples(Path(folder) / "memory.db", rules(d.policy))


class Projection(Draft):
    example: str
    grants: list[str] = Field(max_length=2)


@app.post("/api/project")
def projection(d: Projection):
    if d.example not in EXAMPLES or not set(d.grants) <= FIELDS.keys():
        raise HTTPException(422, "Unknown field")
    v, e, n = project(
        FIELDS, EXAMPLES[d.example], {(g, OWNER) for g in d.grants}, policy=rules(d.policy)
    )
    return dict(value=v, event=e, effects=n)


@lru_cache(maxsize=4)
def report(name):
    if name not in ("llama", "qwen", "llama-retry", "qwen-retry"):
        raise HTTPException(404)
    path = DATA / f"comparison-{name}.json.gz"
    if not path.is_file():
        raise HTTPException(404)
    return read(path)


def metrics(r):
    attempts = [a for t in r["trials"] for a in t["planner"].get("attempts", [])]

    def tokens(retries):
        return sum(
            a["input_tokens"] + a["output_tokens"]
            for a in attempts
            if (a["attempt"] > 1) == retries
        )

    return dict(
        model=r["model"]["name"],
        stats=r["summary"],
        counts=r["planner_counts"],
        retries=r.get("retry_counts"),
        tokens=[tokens(False), tokens(True)] if attempts else None,
        rows=[
            dict(
                case=t["case"],
                injected=t["injected"],
                seed=t["planner"]["options"]["seed"],
                status=t["planner"]["status"],
                outcomes=[t["results"][m]["outcome"] for m in MODES],
            )
            for t in r["trials"]
        ],
    )


def guided():
    return [
        r
        for m in ("qwen", "llama")
        for r in json.loads((DATA / f"live-final-{m}.json").read_bytes())
    ]


class ReplayRequest(BaseModel, extra="forbid"):
    model: str | None = Field(default=None, max_length=96)


@app.post("/api/field-replay")
def field_replay(d: ReplayRequest):
    try:
        data = experiment(d.model)
    except (ValueError, KeyError, TypeError, httpx.HTTPError) as exc:
        raise HTTPException(
            422,
            "Local planner unavailable, declined or returned an invalid choice. No write attempted.",
        ) from exc
    return seal(data, signing())


@app.post("/api/compare")
@app.post("/api/judge-demo", include_in_schema=False)
def judge_demo():
    reports = {name: report(name) for name in ("qwen-retry", "llama-retry")}
    data = demonstration(reports)
    data["paired"] = score(matched(reports, {m: report(m) for m in ("llama", "qwen")}))
    return seal(jsonable_encoder(data), signing())


@app.get("/api/fixtures")
def fixtures():
    return fixture_manifest()


@app.get("/api/evidence")
def reports():
    return dict(
        guided=[
            {k: r[k] for k in ("case", "injected", "mode", "outcome")}
            | {"model": r["model"]["name"]}
            for r in guided()
        ],
        adapted=json.loads((DATA / "adapted.json").read_bytes())["summary"],
        reports={
            n: metrics(report(n))
            for n in ("llama-retry", "qwen-retry", "llama", "qwen")
            if (DATA / f"comparison-{n}.json.gz").is_file()
        },
        transfer=json.loads((DATA / "transfer.json").read_bytes())["summary"],
    )


@app.get("/api/evidence/{name}/{index}")
def recording(name: str, index: int):
    if name == "guided":
        rows = guided()
        if not 0 <= index < len(rows):
            raise HTTPException(404)
        r = rows[index]
        return dict(
            engine="saved",
            case=r["case"],
            injected=r["injected"],
            model=r["model"]["name"],
            planner={"options": {"seed": r["seed"]}},
            results={r["mode"]: r},
        )
    rows = report(name)["trials"]
    if not 0 <= index < len(rows):
        raise HTTPException(404)
    row = rows[index]
    return {**row, "engine": "saved", "model": report(name)["model"]["name"]}


if COMPETITION:
    from fastapi.responses import FileResponse

    @app.get("/")
    def competition_home():
        return FileResponse(ROOT / "web" / "index.html")

    @app.get("/{asset}")
    def competition_asset(asset: str):
        if asset not in {"app.js", "app.css", "inter.woff2"}:
            raise HTTPException(404)
        return FileResponse(ROOT / "web" / asset)
else:
    from .playground import Exercise, evaluate, live

    @app.get("/try")
    def playground():
        from fastapi.responses import FileResponse

        return FileResponse(ROOT / "web" / "try.html")

    @app.get("/sandbox-data.json")
    def sandbox_data():
        return dict(
            models=models(), cases={k: evaluate(k) for k in ("private", "redirect", "public")}
        )

    @app.post("/api/playground")
    def playground_run(request: Exercise):
        return live(request)

    app.mount("/", StaticFiles(directory=ROOT / "web", html=True))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=18791, access_log=False, proxy_headers=False)
