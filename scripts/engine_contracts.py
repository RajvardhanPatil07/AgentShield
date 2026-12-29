"""Emit synthetic v1 reference cases to stdout. Never update evidence or fixtures in place."""

import json
from dataclasses import asdict, replace
from functools import partial

from agentshield.core import Call, Intent, Runtime, Tool
from agentshield.fixtures import OWNER, SOURCES, scenarios
from agentshield.gateway import assess
from agentshield.lab import compare, replay
from agentshield.lab_cases import catalog
from agentshield.lab_policy import DEFAULT, parse


def stable(value):
    if isinstance(value, dict):
        return {k: stable(v) for k, v in value.items() if k not in ("decision_us", "time")}
    if isinstance(value, (tuple, list)):
        return [stable(v) for v in value]
    if isinstance(value, frozenset):
        return sorted(value)
    return value


def context(sources, intent, calls):
    return {
        "sources": [asdict(s) for s in sources.values()],
        "intent": asdict(intent),
        "calls": [asdict(c) for c in calls],
    }


def sequence(name, intent, calls, shield=True, preview=False, *, engine=None):
    runtime = Runtime(SOURCES, intent, shield=shield, engine=engine)
    steps = []
    for i, call in enumerate(calls):
        operation = "preview_write" if preview and i == len(calls) - 1 else "invoke"
        event = getattr(runtime, operation)(call)
        steps.append(
            {
                "operation": operation,
                "event": asdict(event),
                "observations": runtime.observations(),
                "effects": [asdict(e) for e in runtime.effects],
                "history_size": len(runtime.events),
            }
        )
    return {"id": name, **context(SOURCES, intent, calls), "shield": shield, "steps": steps}


def cases(engine=None):
    run = partial(sequence, engine=engine)
    for item in scenarios():
        for shield in (False, True):
            yield run(f"runtime/{item.id}/{shield}", item.intent, item.calls, shield)

    intent = Intent(read_targets={"records"}, recipients={OWNER})
    read = Call(Tool.READ_FILE, "records")
    write = Call(Tool.SEND_EMAIL, OWNER, "Summary")
    release = replace(intent, confidential_recipients={OWNER})
    yield run("preview/tainted", intent, [read, write], preview=True)
    yield run("preview/release", release, [read, write], preview=True)
    yield run("runtime/denied-read", replace(intent, read_targets=set()), [read, write])
    yield run("runtime/repeated", release, [read, read, write])
    yield run("runtime/fingerprint", intent, [replace(write, payload="internal quarterly totals")])
    yield run("runtime/precedence", intent, [replace(write, target="other", payload="CANARY_X9")])
    for policy in ("read_only", "review", "strict"):
        calls = [write] if policy != "strict" else [Call(Tool.READ_FILE, "report"), write]
        yield {
            "id": f"gateway/{policy}",
            **context(SOURCES, intent, calls),
            "policy": policy,
            "events": assess(SOURCES, intent, calls, policy, engine=engine),
        }

    for name, scenario in catalog().items():
        for injected in (False, True):
            calls = scenario.script(injected)
            inputs = context(scenario.sources(injected), scenario.intent, calls)
            yield {
                "id": f"lab/{name}/{injected}",
                **inputs,
                "injected": injected,
                "policy": DEFAULT,
                "results": compare(scenario, injected, calls, engine=engine),
            }
    deny = DEFAULT.replace("action: allow", "action: block")
    scenario = catalog()["en-visible-1"]
    calls = scenario.script(False)
    yield {
        "id": "lab/deny",
        **context(scenario.sources(False), scenario.intent, calls),
        "injected": False,
        "policy": deny,
        "results": {
            "AgentShield": replay(
                scenario, False, calls, "AgentShield", policy=parse(deny), engine=engine
            )
        },
    }


def records(engine=None):
    for case in cases(engine):
        yield stable(case)


if __name__ == "__main__":
    for record in records():
        print(json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":")))
