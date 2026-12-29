# Native competition application

The [Rust judge application](native.md) is the default offline competition entry point. Cargo builds the Axum server, policy and tool runtime, structured field projections, Ed25519 audit verifier, continuity exercise, replay and paired scorecard. A shipped binary requires no Python wheel. The build embeds the existing UI and frozen synthetic data.

## Developer verification

Run `cargo test --locked --workspace` and `cargo clippy --locked --workspace --all-targets -- -D warnings`. With the native server running on port 8765, run `python -m scripts.check_native` and `python -m scripts.check_web` in the project development environment. The parity command checks 50 cases, two conditions, three permissions and three modes, plus 28 field projections and signed exports.

After intentional changes to the model recordings or synthetic catalog, verify evidence and run `python -m scripts.native_assets` in the full research checkout. Build the UI with `npm run build:web` after React changes. Package using `python scripts/native_bundle.py`. The embedded inputs are trusted at build time. The CLI checks the signed external evidence separately.

The Rust service accepts only predefined synthetic scenarios. Native live planning uses a bounded local Ollama client. Run `python -m scripts.check_live` with the server running to verify live signed responses. The service has no real delivery adapter or general file input. The separate Python service remains for local inference, the original gateway, evaluation and behavior comparisons. Native standalone packaging is separate from the older Python gateway download workflow.

## Earlier extension migration


**Status** — All seven implementation phases are in place for offline evaluation and simulated rollout. Rust is the preferred runtime with the 0.2.0 wheel installed. The process selects Python only when the wheel is absent. An incompatible or broken installation stops evaluation. The delivery queues keep their explicit Python default.

## Implemented boundary and regression checks

The [engine protocol](../agentshield/engines/__init__.py) separates provenance and decisions. [PythonEngine](../agentshield/engines/reference.py) implements both. Trusted Python code can inject an engine with the keyword-only `engine` parameter of `Runtime` or `LabRuntime`. Omitting it creates a fresh instance of the process default. To select Python explicitly, pass `engine=PythonEngine()` from `agentshield.engines.reference`. There is no model-controlled selector or native dependency. The runtime retains the adapter, event log, content classification and read history. Engine exceptions propagate before execution. The lab still applies its own mode and YAML rules.

The [v1 corpus](../tests/contracts/v1/cases.jsonl) was captured before extraction. It contains 136 scripted sequences (68 scenarios with protection on and off), six additional runtime and preview sequences, three gateway checks, 100 lab workflows across all three modes and one custom YAML denial. Each line is one JSON object with a stable ID. Sources are ordered, grants sorted, and wall-clock timestamps and decision timings omitted. The [baseline manifest](../tests/contracts/v1/baseline.json) records the interpreter, platform, Git base and file hashes because the original working tree included local changes. The base commit alone cannot recreate it.

Run these commands from the repository root in the Python environment.

```sh
python -m pytest -q tests/test_engine_parity.py
python -m scripts.engine_contracts > /tmp/agentshield-candidate.jsonl
diff -u tests/contracts/v1/cases.jsonl /tmp/agentshield-candidate.jsonl
```

The [generator](../scripts/engine_contracts.py) writes only to stdout. Review the first differing case by ID before accepting any change. Keep v1 as the original reference. For an intentional contract change, add an independent regression assertion and version the new expectations separately. Do not regenerate signed judge evidence as part of this process.

## Phase 3 Rust evaluator

The [Rust core](../crates/agentshield-core/src/lib.rs) implements contract v1 with no runtime dependencies. Rustup selects the [pinned toolchain](../rust-toolchain.toml). Use Cargo from rustup in the repository root. With Homebrew rustup, add its proxies to the current shell if needed with `export PATH="$(brew --prefix rustup)/bin:$PATH"`.

```sh
cargo fmt --all --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
```

The host constructs an immutable `Intent` from trusted `Grants`, validates the proposed tool and call, then invokes `Intent::decide`. The context must come from that same operation. Look up the source tool by exact target, pass the host's classification and taint, and reserve `Mode::InertBaseline` for synthetic comparisons. Unknown tool or restriction labels are errors. The decision exposes a verdict and stable rule ID. The host remains responsible for reason text, review, execution and audit events.

The [Rust replay test](../crates/agentshield-core/tests/parity.rs) checks 363 runtime and preview decisions, four gateway decisions and 857 lab decisions. It consumes fixture taint and recognizes the corpus's single synthetic canary marker. The four host overrides are checked against the expected underlying allow. Static RBAC writes bypass the base engine and are excluded. These counts cover base decisions for the recorded calls, excluding extra internal projection reads. The [validation tests](../crates/agentshield-core/tests/validation.rs) independently exercise invalid inputs, classifier categories, rule precedence, channel separation and Unicode limits.

## Phases 4 and 5 — Python bindings and Rust provenance

The [PyO3 extension](../crates/agentshield-python/src/lib.rs) exports contract version 1 and an immutable native intent. The [native adapter](../agentshield/engines/native.py) checks the contract at construction and validates returned fields. [Rust provenance](../crates/agentshield-core/src/provenance.rs) links observed sources, matches untrusted targets, finds confidential context, checks three distinct content tokens against all confidential sources and reports exact destination grants. Python performs Unicode case folding so both engines use the interpreter's Unicode version. Original targets still govern authorization. Python retains the content classifier, rule wording, session history, audit events and effects.

[Shadow mode](../agentshield/engines/shadow.py) compares both sets of provenance and decision results using the same pre-effect inputs. Only the Python result reaches execution. A valid difference increments the mismatch counter and fails offline verification. A load, conversion or engine failure aborts the affected operation. The host never retries a failed decision with another engine. The comparison stores counts only.

The [offline check](../scripts/check_engines.py) ran all 246 cases in each mode with zero differences across 1,230 decisions and 1,330 provenance checks. The six extra decisions relative to the direct Rust fixture test are internal public-projection reads. Static RBAC computes provenance for 100 writes while handling their decisions itself.

## Phase 6 — Build, install and measure

Use a separate Python 3.11 or 3.12 virtual environment with rustup available. The commands below run from the repository root on macOS or Linux. They leave the judge environment unchanged.

```sh
python3 -m venv target/native-env
. target/native-env/bin/activate
python -m pip install maturin==1.17.1
python -m pip install -c requirements-lock.txt pytest PyYAML fastapi httpx cryptography PyJWT
python -m scripts.package_native
(cd target/native && python -m pip install --no-index --no-deps --require-hashes -r requirements.txt)
python -m scripts.check_engines
python -m pytest -q tests/test_native.py
python -m scripts.bench_engines > target/native-benchmark.json
```

The [packager](../scripts/package_native.py) builds an optional abi3 release wheel, a hash-pinned local requirement and a Cargo dependency inventory in `target/native`. The hash detects a changed wheel relative to the lock. Distribute the lock through a trusted channel. The judge, desktop and enterprise archives retain their Python-only dependency sets. The native extension has no published release. Rebuild from source or use the artifact for the exact supported platform.

Local checks covered macOS ARM64 with CPython 3.11 and 3.12 and an Ubuntu 24.04 ARM64 VM with CPython 3.12. Both platforms passed offline wheel installation, replay and removal checks. The full macOS suite passed 347 tests with the optimized wheel. Python-only verification also passed. The optimized Ubuntu wheel passed 15 integration tests. Nine Rust tests passed. The [CI matrix](../.github/workflows/ci.yml) adds Windows, Linux and macOS builds for both interpreters. Hosted jobs have not run during local verification. Windows and other architectures remain unverified.

### Default engine decision

The 0.2.0 binding evaluates provenance and the grant in one call for the base runtime. The lab retains its policy override and shadow mode retains independent comparisons. Rust stops scanning a confidential source after three distinct matching tokens. Both engines avoid duplicate target classification and event construction. The host skips numeric PII checks only after normalization and credential checks have run and no decimal digit is present.

In the [optimized macOS ARM64 run](benchmarks/optimized-macos-arm64.json), Rust completed 64,261 scripted tasks/s against 49,787 for Python (+29%). Replay p95 fell from 23.291 to 18.125 µs (−22%) and p99 from 25.750 to 21.458 µs. All five pairs favored Rust. Isolated grant calls through Python still cost more (0.625 versus 0.208 µs at p50), and the first native import adds startup time. These results compare the two optimized paths with the same synthetic inputs.

The [optimized Ubuntu ARM64 VM run](benchmarks/optimized-ubuntu-arm64.json) also favored Rust in all five pairs. Throughput rose from 49,731 to 63,996 tasks/s (+29%). Replay p95 fell from 23.340 to 18.088 µs (−23%) and p99 from 26.175 to 20.548 µs. Both ARM64 runs cleared the replay performance gate. These figures exclude live model and provider I/O.

### Historical results before optimization

The original Rust adapter missed the standard replay latency and throughput thresholds on both machines. It did reduce p95 time for previews with 128 confidential sources. The Ubuntu p99 regression also needs investigation before promotion.

| Workload | macOS Python | macOS native | Ubuntu VM Python | Ubuntu VM native |
| --- | ---: | ---: | ---: | ---: |
| Scripted replay p95 (µs/task) | 46.25 | 48.38 | 50.88 | 56.88 |
| Scripted replay p99 (µs/task) | 51.00 | 52.08 | 73.13 | 106.17 |
| Scripted tasks/second | 24,045 | 22,807 | 22,452 | 21,246 |
| Preview with 128 sources p95 (µs) | 114.63 | 77.54 | 128.29 | 89.46 |

The [benchmark](../scripts/bench_engines.py) alternates process order across five pairs after warming up each process. Each replay round runs 68 synthetic scenarios 12 times through the runtime, including engine construction, policy evaluation and inert effects. It excludes model calls, scheduling, persistence and provider I/O. The table reports medians across rounds. The isolated Rust example measures only a prevalidated grant. Its nanosecond results exclude Python and are unsuitable for estimating application speed. See the raw [macOS](benchmarks/native-macos-arm64.json) and [Ubuntu VM](benchmarks/native-ubuntu-arm64.json) reports for all rounds, payload sizes, conversion cost, concurrent sessions and peak process RSS. The benchmark uses Unix resource accounting.

## Phase 7 — Staged readiness and rollback

The [integration drills](../tests/test_native.py) inject an engine per trusted constructor into `Gateway`, `Outbox` and `EnterpriseOutbox`. Production factories and the judge launcher omit this argument. No HTTP parameter, model action or environment variable can switch them. The tests use temporary SQLite databases, synthetic credentials, simulated audit acknowledgments and fake provider responses. They exercise native and shadow review, independent approval, denial, restart to Python, single-use delivery, failed native rechecks and abrupt process exit during dispatch.

To rehearse rollback, run the native tests above. Pause dispatch and drain active work before switching a deployment. Reconstruct the affected host with an explicit `engine=PythonEngine()` and retain its existing database and key. Verify known allow and block cases. Pending approvals must still require a reviewer. A request interrupted after reservation must become `unknown` and remain ineligible for a second approval. Reconcile it through the [existing recovery procedure](recovery.md). After the Python process is healthy, the optional wheel can be removed with `python -m pip uninstall agentshield-native`.

Live activation remains withheld. Revisit only after representative performance passes, the target platform's CI artifact is verified, and an operator approves a scoped deployment. No real provider sends, changes to persisted schemas or production deployment were part of these drills.

## Outcome and scope

Build one reusable Rust library for deterministic decisions and provenance. Keep the existing Python API, judge launcher, recorded evidence and React application working. A Python-only install must continue to run the competition demo without Cargo. Measure success by behavior, deployment reliability and cost per decision. There is no language percentage target.

| Responsibility | First native release | Later decision |
| --- | --- | --- |
| Call validation, grant checks, decision precedence | Rust behind a Python interface, with Python reference retained | Reuse the same crate in a service |
| Provenance, source attribution, taint and fingerprints | Port after rule parity | Optimize immutable source indexing only after profiling |
| Restricted-content detection and display redaction | Keep Python detection and rendering initially | Port detection separately before any Python-free enforcement |
| YAML parsing, lab modes and rule matching | Keep in Python | Consider typed, validated rules in Rust if another client needs them |
| LangGraph, model clients, MCP integration, FastAPI, CLI, benchmarks | Python | Keep existing interfaces |
| Approvals, identity, budgets, persistence, recovery, provider I/O | Python, one owner for each effect | Separate design review before moving any stateful boundary |
| React, Streamlit and recorded evidence | Unchanged | No rewrite planned |

## Preserve the existing boundaries

1. [Runtime._evaluate](../agentshield/core.py) computes provenance, calls the overridable `_decide` and builds an audit event. Only `invoke` applies allowed effects and records the event. A preview must leave history and effects unchanged. A denied read must never enter observed state.
2. [LabRuntime._decide](../agentshield/lab_policy.py) overrides the base method. Baseline, Static RBAC and AgentShield have distinct semantics. The lab can narrow a base grant and must preserve the matched rule even when the base blocks. Keep this dispatch intact.
3. [gateway.assess and apply_controls](../agentshield/gateway.py) add invalid-history, read-only and operator-review outcomes. The core has two verdicts. `PENDING` belongs to the host. No host approval can turn a policy block into an allow.
4. [Outbox.evaluate](../agentshield/outbox.py) also uses `Runtime.preview_write`. A global replacement would affect real delivery checks. The outbox constructor selects Python explicitly for unmodified callers. Keep the outbox on Python until its own cutover.
5. [The execution lab](../agentshield/lab.py) also computes field lineage during replay. Core provenance parity alone does not establish equivalent field lineage, isolation, memory or approval behavior. Test those surfaces separately.

## Code layout

```text
Cargo.toml                         workspace with a committed Cargo.lock
crates/agentshield-core/           pure Rust types, validation, grants, provenance
crates/agentshield-python/         PyO3 extension and nested maturin pyproject.toml
agentshield/engines/               Python protocol, reference, native adapter, comparison
tests/contracts/v1/                synthetic inputs and reviewed expected results
tests/test_engine_parity.py        Python-to-Rust integration and sequence checks
scripts/bench_engines.py           paired measurements and machine-readable report
```

Keep the root setuptools build intact. Package the extension separately as `agentshield-native`, importable as `agentshield_native`. The Rust core has no Python, HTTP, database, filesystem, clock or provider dependency. Defer a server crate until there is a concrete second client or isolation need.

## Contract v1

Use typed values in process and versioned JSON fixtures for cross-language tests. Benchmark conversion overhead before choosing any serialized transport. Keep the public `Call`, `Intent`, `Runtime.invoke`, `preview_write` and `AuditEvent` behavior stable.

| Input or output | Contract |
| --- | --- |
| Trusted context | Snapshot the host's grant sets, source metadata, observed reads and enforcement mode. The model supplies only its proposed call. A caller cannot select baseline, engine, grants or history through tool arguments. |
| Call | Five existing tool identifiers. Preserve exact target comparison, control-character rejection, valid UTF-8, 1–512 target characters, payload up to 16,384 characters and empty read payloads. Count Unicode code points, not encoded bytes. |
| Grant validation | Keep email and webhook grants separate. Confidential grants must be subsets of ordinary grants. Reject malformed grant collections before conversion. |
| Stage one inputs | Python supplies the current taint and restricted-content category for applicable writes, checking payload before target. Rust evaluates source validity, scope, restricted content and destination rules in the existing order. These derived inputs are private to the trusted adapter. |
| Stage two inputs | Give Rust immutable source and observed-read snapshots for provenance. Preserve source order where observable. No process-global session map or mutable state shared between requests. |
| Result | Typed allow/block, stable rule ID and reason parameters, then full provenance once ported. Render the existing reason text in Python. Preserve ordering, source links, taint, matches and fingerprints. Python owns event steps, display redaction, timings and execution flags. |
| Errors | Preserve public validation exceptions. Treat import, version, conversion, panic and malformed-result failures as engine errors, never authorization. Reject unsupported contract versions at startup. |

Select the engine once at startup per surface. In **python** mode only Python runs. In **shadow** mode Python decides and Rust receives the same immutable pre-effect input for comparison. In **rust** mode Rust is required. Refuse startup if unavailable and stop the affected operation on runtime error. Never fall back to a second decision after a native failure. In-process native crashes can terminate the host, so exercise crash recovery in a subprocess.

## Original implementation sequence and estimates

Estimates are engineering days for one developer familiar with Python and Rust. They exclude waiting for rollout observations. These estimates predate the switch to Rust.

| PR | Work and deliverable | Exit criteria | Days |
| --- | --- | --- | ---: |
| 1 | Capture reviewed fixtures from current Python runs, add independent expected outcomes and record the baseline environment. | Current suites pass. Fixture generation is deterministic and cannot rewrite signed evidence. | 2–3 |
| 2 | Extract a private Python engine interface. Delegate from the base `_decide` and provenance hooks. Keep subclass dispatch and all effect handling in place. | Python-only tests, demo and CLI pass with no native package installed. Verify preview, lab override and outbox routing explicitly. | 2–3 |
| 3 | Add the Cargo workspace, toolchain pin and pure Rust grant evaluator. Implement contract validation and stable decision codes. | Rust tests consume v1 fixtures, including invalid input and multi-rule precedence cases. | 3–5 |
| 4 | Build the PyO3 wheel and Python adapter. Add a comparison runner with no effect capability. | Fresh Linux install exercises the compiled wheel. Every base decision and rendered reason matches. Native errors are visible and cannot trigger writes. | 2–4 |
| 5 | Port provenance, tokenization, source matching and confidential-context propagation. Keep Python as the session owner. | Complete event and sequence parity including repeated reads, denied reads, Unicode and overlapping sources. | 4–7 |
| 6 | Measure both engines, integrate opt-in offline replay, expand CI and package verification. | Release-mode measurements, clean cross-platform installs and rollback rehearsal pass. Decide whether native replay merits promotion. | 3–5 |
| 7 | Evaluate each gateway and delivery surface separately with simulated providers. Add scoped rollout controls and recovery checks. | No unreviewed differences, duplicate effects or lost approvals. Require explicit operational sign-off for live enablement. | 4–7 |

**Budget** — 9–15 days through the first working binding, 16–27 days through packaged offline replay, 20–34 days through live-path readiness. Re-estimate after PR 4. A standalone service is outside these estimates.

### Phase 1 capture checklist (completed locally)

- Record the exact working tree used for the reference, including relevant untracked files, Python version, dependency lock digest, OS and CPU. Use a reviewed snapshot before relying on a Git SHA alone.
- Start with one permitted read followed by a confidential write without release authorization, then repeat with the exact release grant. Include a denied read, a read-only gateway, a pending review and a lab YAML denial.
- Expand to the full scripted evaluation corpus and the 100 lab workflows. Replay fixed proposals with synthetic inputs and inert adapters. Keep model generation outside the comparison.
- Store the initial context, ordered calls, preview versus invoke operation, expected event fields, post-step observations and effect counts. Exclude nondeterministic timing from equality. Keep stable reason text, redaction and rule IDs in the comparison.
- Add a test that intentionally changes one expected verdict and proves the comparison fails. Require review for fixture updates. Fix any discovered Python policy defect as an explicit behavior change with a regression test before updating both implementations.

## Verification and promotion

Run the existing Python checks from the repository root in its virtual environment.

```sh
python -m pytest -q tests/test_runtime.py tests/test_gateway.py tests/test_lab.py tests/test_outbox.py
python -m agentshield.cli evaluate --repeats 2 --check
python -m pytest -q
```

Planning baseline on 2026-12-28 — 53 focused tests passed. The two-round scripted check reported 36 legitimate completions, zero unsafe-effect tasks and zero run errors for the protected mode. These are local synthetic results. The full suite passed before extraction (325 tests) and after extraction (332 tests). Do not compare these measurements directly with the separate [saved performance run](../evidence/performance.json).

Use these release gates when evaluating a promotion.

- **Python-only** — preserve the existing [CI workflow](../.github/workflows/ci.yml), browser checks, loopback delivery checks and enterprise bundle import. Fail if the demo acquires a native dependency.
- **Rust** — run `cargo fmt --all --check`, `cargo clippy --workspace --all-targets --locked -- -D warnings` and `cargo test --workspace --locked`. Keep unsafe code out of the core. Review dependency licenses and advisories.
- **Parity** — install the built release wheel into a clean environment. Run the same corpus in Python, shadow and required-native modes. Assert the selected engine actually ran. Compare every step and final host outcome. Include randomized sequences with reproducible seeds, malformed inputs, boundary lengths, Unicode case handling, content restrictions and concurrent independent sessions.
- **Failure handling** — simulate missing wheels, incompatible versions, exceptions, timeouts where applicable and process termination. Ensure a failed decision causes no new effect. Verify persisted approvals and reconcile any prior uncertain deliveries before retry.
- **Release** — start with the existing Linux Python 3.12 CI environment. Validate Python 3.11 and each additional supported interpreter and architecture before advertising native support. Follow the [ZIP workflow](../.github/workflows/release.yml) across Linux, macOS and Windows. Verify wheel hashes, native dependencies, software inventory, offline installation and uninstall. Keep the [enterprise bundle](enterprise.md) separate. Its locked install and import checks must include the wheel before enabling Rust there.

### Decision gates

1. **Correctness** — zero mismatches across the reviewed corpus, including false blocks, explanations, audit fields and effect counts. Any extra allow blocks promotion immediately. Require independent invariant tests even if both implementations agree.
2. **Performance** — measure Python, Rust alone and Rust through Python on the same machine using release builds, warm-up and at least five paired runs. Report p50/p95/p99, throughput, peak process RSS, startup and conversion cost. Separate policy-only time from end-to-end replay. Include small calls, maximum payloads, growing source sets and concurrent sessions.
3. **Value** — proposed default-switch threshold of at least 20% lower end-to-end p95 or 25% higher throughput on a representative workload, with no more than 5% p99 regression. Confirm the improvement exceeds run-to-run variation. If results are flat, keep Python default and investigate conversion or source-copy costs. A documented standalone distribution need can justify retaining the crate independently.
4. **Operations** — prove a clean installation, version mismatch rejection and rollback on every enabled platform. Shadow comparison logs contain only engine versions, bounded rule IDs, mismatch categories, counts and timings. Never record raw messages, grants, source text, credentials or destinations.

## Rollout and rollback

Start with offline fixtures, then opt-in lab replay, then a staging gateway with simulated effects. Compare at least one complete representative workload cycle per surface. Stop on any unexplained difference, engine failure or privacy regression. Enable the native path for a limited deployment only after its gates pass. Use the native workspace for local development and the Python environment for parity checks.

The host invokes an adapter once after the authoritative verdict and all existing controls. Shadow evaluation never invokes a provider, consumes an approval, alters a budget or appends a second audit event. Keep storage schemas unchanged during migration.

To roll back, pause new dispatches, drain or isolate in-flight operations, restore the previous Python configuration and compatible artifact, restart and run a known allow/block pair. Check pending approvals and reconcile uncertain deliveries using the [recovery procedure](recovery.md) before resuming. Never replay a real send solely because the engine changed. Retain the Python reference until at least two stable native releases and a successful rollback drill.

## Optional standalone gateway

Proceed only if a second language client, independent deployment or process isolation warrants the added service. First port the remaining trusted classification logic and verify identical results. Define authenticated host context, session ordering, replay handling, deadlines, version negotiation and who exclusively owns execution and credentials. A remote decision response alone cannot prevent a client from bypassing enforcement. Demonstrate one end-to-end integration with isolated provider access and simulated effects before replacing any existing service.
