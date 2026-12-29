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

## Local integration run, 27 December 2026

The expanded suite passed 198 tests with the MCP extra installed. Ruff checks,
formatting and dependency checks passed. Five rounds of 68 scripted cases met
the regression thresholds. The browser workflow ran at 1280 and 390 pixels in
Chromium, Firefox and WebKit with temporary data. A separate check against the
running inbox caught a line break in the score 100. After widening the score
column, all three engines rendered it on one line at 1360 and 390 pixels.

A clean ZIP extraction installed the sandbox and MCP requirements. A local
Qwen3 0.6B run in guided mode created a pending request over MCP using a
temporary database. The autonomous run failed the required tool sequence.
The tested dashboard counter uses WebAssembly. The optional macOS Python
worker did not pass its startup probes and was left disabled. HTTPS role
checks used a test client. No public deployment or external delivery was tested.

## Live delivery pilot verification

The local production-readiness pass ran 242 automated tests. The browser
suite exercised the public and desktop apps at desktop and mobile widths
in Chromium, Firefox and WebKit. A separate operator test submitted synthetic
text and received one real HTTP POST in each engine at a temporary loopback
receiver. Tests also exercised duplicate approvals, invalid roles, expired
grants, policy changes, pausing, and crash recovery. No external recipient was
contacted. Resend responses were mocked. The ZIP and SHA-256 were verified
locally. GitHub attestations, external provider credentials, Windows and
Linux installation, independent security assessment and remote audit storage
have not been verified by this pass.
