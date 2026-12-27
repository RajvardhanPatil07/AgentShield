# PStack workflow: AgentShield MVP

Goal: implement the RP-2 proposal in a reproducible, inert sandbox, then publish and verify CI.
PStack reference: backnotprop/pstack at 8b6f0a1f7f2bb11009816b76701f03ed5ebb56c7.
Principles: model the domain, boundary discipline, tests of observable behavior,
sequence verifiable units, prove it works, and explain the number.

## Scope and phases

1. [x] Establish the threat model, trusted structured intent, immutable calls and
   runtime-owned source labels; write failing tests against the public runtime.
2. [x] Implement the mock tool adapter, audit trace and pre-execution policy.
   Prove denied calls never reach the adapter; prove allowed calls do.
3. [x] Build a LangGraph execution loop with a deterministic fixture planner and
   an optional configured model planner. Keep mock tools inert in either mode.
4. [x] Build a reproducible comparison: at least 20 adversarial scenarios across
   four categories and 30 benign workflows. Record task-level metrics and
   policy decision latency. Separate fixture results from live-model results.
5. [x] Expose real scenarios via FastAPI and Streamlit; exercise both interfaces.
6. [x] Review failure modes and improve interfaces/tests; run formatting, lint,
   compile, complete test suite and benchmark.
7. [ ] Publish the locally verified code to the empty repository and verify
   GitHub Actions for the exact revision; resolve failures if possible.

## Throughput checkpoint

Blocking first: intent, call and result shapes and the enforcement boundary.
Independent later: HTTP/dashboard adapters and fixture metrics after the core API stabilizes.
Shared mutable state: a new runtime per run, never shared across sessions; one owner writes the core.
Smallest safe decomposition: one direct implementation in sequence to avoid costly
model fan-out and mismatched security interfaces.

## Acceptance criteria

- No actual email, webhook, arbitrary filesystem, or URL fetch operation.
- Every valid tool call produces an auditable decision with source and rule.
- Untrusted content cannot grant authority. A denied call never reaches the mock adapter.
- Comparison drives the same scripted planner, with shield off and on.
- Both the CLI and UI report the distinction between fixture evaluation and
  optional actual-model evaluation. No live model quota is required by CI.
- Remote CI is reported Green only once verified, not assumed from local tests.
