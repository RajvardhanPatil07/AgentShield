# AgentShield

[![CI](https://github.com/RajvardhanPatil07/AgentShield/actions/workflows/ci.yml/badge.svg)](https://github.com/RajvardhanPatil07/AgentShield/actions/workflows/ci.yml)

**Execution-time security for tool-using AI agents**

AgentShield is a Python runtime gateway that evaluates proposed tool calls against trusted
permissions before an inert tool executes. The demo compares the same multi-step task
with the shield on and off, records decisions, and visualizes the available provenance.
It implements the RP-2 idea submission as a sandboxed prototype, not a production firewall.

## Quick start

Python 3.12 is the verified development and CI target (the package requires 3.11+).

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-lock.txt
python -m pip install --no-deps -e .
python -m agentshield.cli list
python -m agentshield.cli run redirect-inbox-0 --baseline
python -m agentshield.cli run redirect-inbox-0
python -m agentshield.cli evaluate --repeats 5 --check
streamlit run dashboard.py
```

The dashboard shows side-by-side tool traces, effect counts, a source/call/verdict graph
and an aggregate evaluation. No credentials are required for this demo. Run the API
separately with `uvicorn agentshield.api:app --host 127.0.0.1 --port 8000`; open
`http://127.0.0.1:8000/docs` for its local interactive API.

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

## Demo and test suites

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
