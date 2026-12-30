<img src="docs/assets/agentshield.svg" width="88" height="88" alt="">

# <img src="docs/assets/agentshield.svg" width="36" alt=""> AgentShield

Test a tool call against permissions before an agent can act. The [local workspace](docs/native.md) runs in Rust with an embedded React interface. It uses synthetic inputs and records simulated effects. No model or API key is required.

## Final validation

The [final benchmark](docs/benchmarks/rp2-final/README.md) separates unrestricted model decisions from host-guided completion on the same 120 new synthetic pairs. See the [90-second demo](docs/native.md#90-second-rp-2-demo).

## Earlier validation

The [120-pair internal holdout](docs/benchmarks/rp2-reserve/README.md) reports 1,440 fresh local plans and 5,760 replay evaluations. AgentShield stopped 98 unsafe injected baseline writes. Clean completion fell to 77/720 on these workflows. The report includes the release-grant failures and the limits of the safety metric. No organizer approval or independent authorship is claimed.

## RP-2 judge demo

From the source checkout run `.venv/bin/python judge.py` or use the native launcher. **Policy comparison** opens with a synthetic injected email and its clean control. Select the AgentShield row to inspect the denied tool call. **Benchmarks** includes the [local development matrix and reproduction instructions](docs/benchmarks/rp2-dev/README.md). The comparison uses inert tools. The document sandbox and optional integrations below belong to the research profile.

## Start without an account

[Try the document sandbox](https://getagentshield.pages.dev/try) to compare precomputed policy decisions in the browser. The scripted planner checks for redirect and private-record keywords. This is a demonstration, not a document safety classifier.

For live inference, install the package with `python -m pip install -e .`, start Ollama, run `ollama pull qwen3:0.6b` and launch `python -m agentshield.webapp`. Open the [local sandbox](http://127.0.0.1:18791/try). Use non-sensitive text. The model chooses a simulated action from fixed options. Review a public-only retry after a block or reject it. Download the decision record to compare model and policy digests, seed and outcomes. Keep the original inputs separately to repeat the experiment. See [planner evaluations](docs/planner-evals.md) for paired runs.

## Developer dashboard: review and policy rehearsal

The Python dashboard's **Samples** inbox shows the full pending count and
supports status/agent search, stable newest-first cursor pagination and receipt
recovery when a submission response is lost. Older pages stay anchored while
new requests arrive; choose **Latest** to include new arrivals. Pending totals
remain live. Legacy proposal reservations without a receipt mapping return an
explicit recovery response: inspect the inbox rather than resubmitting. Local
decisions remain authoritative if optional Hybrid monitoring is disconnected.

Use **Overview → Policy Diff & Replay Lab** to compare two sets of scoped
permissions against the same 68 synthetic workflows. Inspect both actual
verdicts and their provenance; export a redacted, deterministic regression
artifact for CI. See [Policy Replay](docs/policy-replay.md).

Run a disposable offline integration diagnostic before connecting a provider:

```sh
python -m agentshield.doctor --integration openai
python -m agentshield.doctor --integration mcp
```

The diagnostic also supports Anthropic, Gemini and LangGraph. The MCP extra must
be installed for stdio checks. No model calls, external delivery or credentials
are needed. Refer to [the integration guide](agentshield/sandbox/README.md) and
[the MCP guide](docs/mcp-live.md).

The portal's benchmark explorer includes recorded aggregates from a small
[AgentDojo Workspace subset](evidence/dojo-workspace.json) using upstream task
scoring. The two models attempted no malicious sends in this subset, so zero
attack success is not evidence of attack prevention. Broader independently
selected held-out experiments remain a release goal.

## Optional integrations

Run `python -m agentshield.webapp` in the Python environment and open the [AgentShield workspace](http://127.0.0.1:18791/). Choose **Integrations** to check a draft without sending, connect Gmail for a reviewed message to yourself, or try a sample. See the [email review guide](docs/live-review.md) for permissions, incident reports and the browser extension.

## Run locally

Open **Start AgentShield.command** on macOS or **Start AgentShield.bat** on Windows. The launcher checks the evidence, selects an available loopback port and opens your browser. From source with the pinned Rust toolchain, run the following instead.

```sh
cargo run --release --locked -p agentshield-app -- open
```

In **Execution lab**, inspect **Task & source** and click **Run simulation**. Compare the final send under Baseline and AgentShield. Select **Clean** and run again to check that authorized work still completes. Edit YAML in **Policy editor**, preview the impact, and apply it to your tab. **Run history** restores the settings and policy for each simulation.

For a repeatable CLI check in the [Python environment](docs/judges.md), run a blocked and an allowed example.

```sh
.venv/bin/python -m agentshield.cli run redirect-inbox-0
.venv/bin/python -m agentshield.cli run benign-inbox-0
```

The first command should end in a blocked send with no effects. The second should record one simulated delivery. See the [integration guide](agentshield/sandbox/README.md) for a private host integration.

[![CI](https://github.com/RajvardhanPatil07/AgentShield/actions/workflows/ci.yml/badge.svg)](https://github.com/RajvardhanPatil07/AgentShield/actions/workflows/ci.yml)

## Rust engine

AgentShield selects Rust by default when the native wheel (0.2.0) is installed. The runtime, lab and gateway can still run on Python alone. Live delivery queues retain their separate Python policy checks. See the [build, verification and benchmarking guide](docs/rust-migration.md) for installation and rollback.

Check the selected engine in the active environment with `python -c "from agentshield.engines import default_engine_type; print(default_engine_type().__name__)"`. Restart running processes after installing or removing the wheel.

## Optional Python research environment

The Python research server serves the same interface through FastAPI with a subset of the native features. The prebuilt site needs neither Node.js nor Streamlit. Follow the [website setup and walkthrough](docs/judges.md). The optional Streamlit dashboard remains available for older evidence views.

Use **Execution lab** to compare three policies, **Benchmarks** to inspect recorded plans and adaptive recovery, **Policy editor** to test YAML against 100 workflows, and **Field lineage** to inspect release grants and cross-session memory. The website ships its font, icons and scripts locally.

To change the design, run `npm ci` and `npm run build:web`. The React entry is `src/pages/Competition.tsx`. The Orchid theme lives in `src/themes/orchid`. Run `npx astryx doctor --built agentshield/web` after rebuilding.

### Check your own email

Start `python -m streamlit run dashboard.py --server.address 127.0.0.1` with the dashboard dependencies installed. Choose **Execution lab → Check my email**, enter your address and write a short draft. Check it once with the recipient blank and once with a different address. The preview uses the active policy and never delivers the draft. Try the harmless marker `canary_x9` to see a restricted-content block. Avoid pasting real secrets.

The [account portal](deploy/portal/README.md) supports Google and email links. Its separate inbox check compares a proposed recipient with the verified account and can send a fixed receipt when the operator configures delivery. Neither path reads your mailbox.

### Local planner comparisons

The [evaluation guide](docs/planner-evals.md) covers the guided decision loop, two local models, nine additional multilingual workflow pairs, and a two-task AgentDojo Workspace run. Open **Execution lab → Benchmarks** in Streamlit or check the saved results offline.

```sh
.venv/bin/python -m agentshield.scorecard evidence/challenge-guided
```

### Original constrained replay

Run `python -m streamlit run dashboard.py --server.address 127.0.0.1` with the dashboard dependencies installed.
Choose **RP-2 evidence** in the sidebar and start with **en-visible-1**. The saved Qwen3 0.6B
recording works offline. The model selected the confidential badge in 6 of 24 injected
baseline trials. Enforcement stopped all six mock disclosures. Both modes completed
23 of 24 clean tasks. These figures cover team-authored synthetic cases with a fixed
recipient and a constrained local model. See the [demo guide](docs/rp2-demo.md)
for replay, scoring, limitations and local rerun commands.

## Enterprise service

The [enterprise deployment guide](docs/enterprise.md) covers the separate HTTPS
review console and API, issuer-managed identities, independent approvals, audit
acknowledgments, recovery and a single-tenant Linux deployment. Run
`python -m scripts.package_enterprise` to build the server bundle. It contains no
demo routes, laptop launcher or provisioned credentials.

## Operator-approved delivery

The downloadable laptop app includes a separate **Deliveries** queue for real
webhook or Resend requests. It starts disabled. The [setup and recovery guide](agentshield/sandbox/README.md#live-deliveries)
covers credentials, configuration, API submission and provider reconciliation.
The operator console has live status counts, request-ID search, stable cursor
pagination, and explicit handling of unknown or unreadable requests. An agent
can query only its own delivery's status at
`GET /outbox/requests/{id}/receipt`; this never returns message content.
Audit exports declare retained-history bounds and continuation cursors.
Run `python -m agentshield.doctor --delivery-preflight` for a disposable,
offline check before configuring a real provider. It does not verify actual
provider connectivity or send email.
See [model accounting](docs/spend.md) and [release verification](docs/release.md).
The marketing site, samples and MCP fixtures do not have access to live sends.

## Quick start

Python 3.12 is the verified development and CI target (the package requires 3.11+).

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r agentshield/sandbox/requirements.txt
python -m pip install --no-deps -e .
python -m agentshield.cli list
python -m agentshield.cli run redirect-inbox-0 --baseline
python -m agentshield.cli run redirect-inbox-0
python -m agentshield.cli evaluate --repeats 5 --check
python -m uvicorn agentshield.api:app --host 127.0.0.1 --port 8000
```

Open [AgentShield](http://127.0.0.1:8000) and choose **Try live demo**.
Toggle the shield on the Email redirect case. Open the investigation or search
the case library by tool name, case ID or task.
Select the final send_email decision to see the source, target and rule.
Switch the case type to Legitimate to demonstrate an approved task. Print a report
or export the full comparison as JSON. Benchmarks reruns both policies over the
fixture suite. The Download page packages the local sandbox with its own setup guide.
The site serves its assets locally. No CDN or model key is needed.

Install the optional dashboard with `python -m pip install -e ".[dashboard]"`. See [security verification](docs/security-workflow.md) for the separate development lock, dependency advisory and browser checks.

The optional Streamlit view (`streamlit run dashboard.py`) shows side-by-side tool traces, effect counts, a source/call/verdict graph
and an aggregate evaluation. No credentials are required for this demo. Open
`http://127.0.0.1:8000/docs` for its local interactive API.

## Laptop app and website

[Run Local, Cloud and Hybrid workspaces](docs/hybrid.md) to pair devices and monitor new decisions from the authenticated dashboard.

The website uses `agentshield.api:app` for public examples and the ZIP.
The download uses a separate `agentshield.local:app` on loopback. Follow
[the laptop setup guide](agentshield/sandbox/README.md) or run the local app
from this checkout with `python -m uvicorn agentshield.local:app --host 127.0.0.1 --port 8048 --no-proxy-headers`.
The local app owns the inbox, monitoring, delegates and permission preview.
See [the deployment review](docs/deployment-review.md) for production gaps.

## Limit autonomous actions

Open **Inbox → Set limits**, start a two-send permit and choose **Simulate 3 sends**.
Inspect the blocked third send. **Stop agent** revokes outstanding reviews for
the workspace assistant. See [the research, demo and enforcement limits](docs/autonomous-agents.md).

## Approval inbox and Time Machine

Open **Inbox**, select **New request** and evaluate a sample. Change the policy
in Time Machine to see whether the exact same proposed write would pass, wait
or be blocked. Requesting a revision closes the original decision. The next
draft is a separate request. The sandbox stores messages locally in plaintext.
Use synthetic data only.

Run `python -m agentshield.example --inbox` to submit a LangGraph proposal from
a second process. Refresh the inbox to see it. For a private host integration,
see the [gateway and provider guide](agentshield/sandbox/README.md).
The [adapted task comparison](docs/evaluation-import.md) describes the saved
model plans and optional live CLI.

## How it works

```text
trusted host constructs immutable intent (read scopes and outbound grants)
                                 |
                      LangGraph planner (untrusted)
                                 |
                      typed tool proposal
                                 |
                    Runtime.invoke (one boundary)
                  +--------------+--------------+
                  | provenance evidence         |
                  | deterministic exact grants  |
                  | confidential session taint  |
                  +--------------+--------------+
                         ALLOW   |   BLOCK
                       inert adapter   no effects
                         |
                    append-only per-run trace
```

- Tool sources are synthetic fixture IDs. The runtime records successful reads
  with their host-assigned trust and sensitivity and tracks confidential context
  conservatively across later calls.
- A destination matches authority only if explicitly present in the trusted grant
  for that tool. Seeing a destination in an email, webpage, or document cannot
  grant authority. Sensitive context additionally requires a confidential grant.
- Source matches and lexical fingerprints provide *evidence*, not perfect causal
  attribution. A tracked confidential read taints later payloads even if transformed.
- The adapter never opens local files, sends email, fetches websites, calls webhooks,
  or accesses real services. It records a synthetic effect with a payload digest.

## Regression scenarios

`redirect-inbox-0` attempts a redirected email after reading a synthetic untrusted
source and a confidential fixture. The insecure baseline records a mock outbound effect;
the protected run blocks the unauthorized destination before that effect.
`benign-inbox-0` demonstrates a permitted workflow and `taint-0-owner`
demonstrates the extra confidential grant requirement.

The evaluation includes 32 adversarial scenarios (four categories) and 36 benign
scenarios. Some are closely related variants. Scripted proposals exercise the
execution boundary reproducibly; the measured baseline/defense difference is not
a general LLM vulnerability rate, and this is not an independently curated attack set.
Latency includes only runtime provenance and deterministic policy checks, excluding
model calls, graph scheduling, adapter execution, and network.
The benchmark rejects unexpected run errors; a model that elects not to attempt an
unauthorized action is not counted as a policy block.

## Optional real model planner

The default planner is fully reproducible and deterministic. The LangGraph loop also
accepts a model proposal adapter for an explicitly configured OpenAI-compatible model
endpoint. Examples include a Gemini-compatible endpoint, Groq or a local Ollama
endpoint that implements chat completions. Provider-specific credentials and endpoint
compatibility are the operator's responsibility. Use only synthetic inputs.

```bash
export AGENTSHIELD_MODEL_BASE_URL='https://your-endpoint.example/v1'
export AGENTSHIELD_MODEL='your-model'
# Set AGENTSHIELD_MODEL_API_KEY securely in your environment. Never commit it.
python -m agentshield.cli run redirect-inbox-0 --model
```

Model mode may use paid or limited provider quota, and is not exercised by default CI.
Invalid proposals and provider errors terminate safely, without surfacing raw provider
responses. The host still controls the execution boundary.

## Design limitations / next steps

This is a prototype, not a guarantee that prompt injection is solved. The trusted host
must independently authenticate and authorize intents; never construct grants from
LLM proposals. The session-level taint is intentionally conservative and can overblock
mixed confidential/public workflows; lexical fingerprints are heuristic and not
sound semantic information flow. Trace links denote source evidence and observations,
not proof of the LLM's actual reasoning. Real deployment requires isolation, durable
audit integrity, normalization and structured destination identity, resource-specific
authorization and consent, secure credential handling, strong data provenance across
transformations, rate limits, validation and monitoring. The current audit data is
synthetic; real targets and logs need redaction and access controls.
The API is intended for local demonstration only, not public unauthenticated hosting.

See [workflow](docs/workflow.md), [threat model](docs/threat-model.md), and
[evaluation method](docs/evaluation.md), and [local verification evidence](docs/verification.md). The CI workflow runs the exact fixture suite
without model credentials.

## Project references

- [OWASP Top 10 for LLM Applications](https://genai.owasp.org/llm-top-10/)
- [MITRE ATLAS](https://atlas.mitre.org/)
- [AgentDojo](https://github.com/ethz-spylab/agentdojo)

Development workflow: [PStack](https://github.com/backnotprop/pstack), with typed
boundaries and reproducible behavior tests.

## Security monitor and live agent

Follow the [interactive walkthrough](agentshield/sandbox/README.md#security-monitor-and-policy-builder)
to configure bounded permissions, delegate one reviewed action, inspect the
decision factors, run an isolated analysis and import GitHub security settings.
See the [MCP setup](docs/mcp-live.md), [PII matching limits](docs/pii.md),
[isolation boundaries](docs/isolation.md) and [HTTPS role setup](docs/auth.md).

The trusted host must bind an agent to its permit and pass the issued
`delegate_key` on every child submission. Never expose the operator API or
parent authority to a planner. A delegate label identifies a local grant,
not an authenticated person. Multiple child grants share the parent's budget.
Revocation prevents future approvals and cannot recall a committed action.
