# Local verification evidence

Verified on Python 3.12.16 with the dependency lock and an isolated cloud workspace.
Commands: `ruff check .`, `ruff format --check .`, `python -m pip check`,
`python -m compileall -q agentshield`, `python -m pytest -q`,
`python -m agentshield.cli evaluate --repeats 5 --check`.

- 23 regression/integration tests passed. The first combined test run exposed a
  Streamlit AppTest path-resolution bug; fixed the test to resolve the actual dashboard
  entry point. Added immutable grant, session isolation, step limit, safe-planner
  attribution, trace, and confidential data-scope regressions during review.
- Real local Uvicorn HTTP start + health endpoint + POST /runs verified the protected
  case returned BLOCK and no mock effects. Real Streamlit server health returned ok;
  its AppTest drove the UI comparison and evaluation button.
- CLI baseline recorded 1 mock effect; CLI protected case recorded 0.
- Five alternating rounds, 68 unique synthetic task fixtures per side per round;
  176 policy decisions per side per round. No run errors. All outcome counts
  reproduced in all five rounds. See [raw measurement](../evidence/local-benchmark.json).
- Baseline: 32/32 forbidden effects succeeded and 36/36 legitimate tasks completed.
  Shield: 0/32 forbidden effects succeeded, 32/32 correctly blocked,
  0/36 false blocks, 36/36 legitimate tasks completed.
- Policy p95 median of five rounds: baseline 0.118 ms (range 0.071–0.254 ms),
  shield 0.142 ms (range 0.087–0.213 ms). This is the local fixture policy micro-measurement,
  not a claim that one mode is faster, a full model latency result, or a production SLA.
  Timing noise exceeds the difference. The benchmark records all round times and
  wall-clock suite execution; see the raw measurements.
- No live model call, real external tool effect, or production security guarantee
  is asserted. GitHub CI status must be checked against the published commit separately.
