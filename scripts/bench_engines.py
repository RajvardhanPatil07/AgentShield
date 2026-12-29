"""Paired offline benchmark. Run in the environment containing the release wheel."""

import json
import platform
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from statistics import median
from time import perf_counter_ns

from agentshield.core import Call, Intent, Runtime, Sensitivity, Source, Tool
from agentshield.engines.native import NativeEngine
from agentshield.engines.reference import PythonEngine
from agentshield.fixtures import OWNER, SOURCES, scenarios


def measure(fn, items):
    samples = []
    start = perf_counter_ns()
    for item in items:
        before = perf_counter_ns()
        fn(item)
        samples.append(perf_counter_ns() - before)
    elapsed = perf_counter_ns() - start
    samples.sort()
    return {
        "ops_per_s": round(len(samples) * 1e9 / elapsed, 1),
        **{f"p{p}_us": samples[ceil(len(samples) * p / 100) - 1] / 1000 for p in (50, 95, 99)},
    }


def run(kind):
    import resource

    factory = {"python": PythonEngine, "rust": NativeEngine}[kind]
    start = perf_counter_ns()
    engine = factory()
    startup = (perf_counter_ns() - start) / 1000
    intent = Intent(recipients={OWNER})
    call = Call(Tool.SEND_EMAIL, OWNER, "Summary")
    cases = list(scenarios())

    def replay(case):
        runtime = Runtime(SOURCES, case.intent, engine=factory())
        for step in case.calls:
            runtime.invoke(step)

    def grant(_):
        engine.decide(call, intent, source=None, shield=True, taint=(), restricted=None)

    for case in cases:
        replay(case)
    for i in range(500):
        grant(i)
    result = {
        "startup_us": startup,
        "grant": measure(grant, range(10000)),
        "replay": measure(replay, cases * 12),
    }
    for n in (0, 16, 128):
        sources = {
            str(i): Source(
                str(i),
                Tool.READ_FILE,
                f"Record {i} alpha bravo charlie",
                sensitivity=Sensitivity.CONFIDENTIAL,
            )
            for i in range(n)
        }
        runtime = Runtime(sources, intent, engine=engine)
        probe = Call(Tool.SEND_EMAIL, OWNER, "alpha bravo charlie")
        result[f"preview_{n}"] = measure(runtime.preview_write, [probe] * 300)
    maximum = Call(Tool.SEND_EMAIL, OWNER, "界" * 16384)
    result["max_payload"] = measure(
        Runtime({}, intent, engine=engine).preview_write, [maximum] * 40
    )
    with ThreadPoolExecutor(4) as pool:
        start = perf_counter_ns()
        list(pool.map(replay, cases * 6))
        result["four_threads_tasks_per_s"] = round(
            len(cases) * 6 * 1e9 / (perf_counter_ns() - start), 1
        )
    if kind == "rust":
        result["grant_conversion"] = measure(
            lambda _: engine._grants(Intent(recipients={OWNER})), range(2000)
        )
    result["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // (
        1024 if sys.platform == "darwin" else 1
    )
    return result


def benchmark():
    pairs = []
    for i in range(5):
        order = ("python", "rust") if i % 2 == 0 else ("rust", "python")
        pairs.append(
            {
                k: json.loads(
                    subprocess.check_output([sys.executable, "-m", "scripts.bench_engines", k])
                )
                for k in order
            }
        )
    native_ns = subprocess.check_output(
        [
            "cargo",
            "run",
            "--quiet",
            "--release",
            "--locked",
            "-p",
            "agentshield-core",
            "--example",
            "bench_grant",
        ],
        text=True,
    )

    def summarize(values):
        if isinstance(values[0], dict):
            return {k: summarize([v[k] for v in values]) for k in values[0]}
        return median(values)

    return {
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "rust_grant_ns": list(map(float, native_ns.split())),
        "median": summarize(pairs),
        "pairs": pairs,
    }


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1]) if len(sys.argv) > 1 else benchmark(), indent=2))
