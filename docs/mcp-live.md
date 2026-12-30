# Run a live AgentShield fixture over MCP

Use Python 3.12 with the sandbox dependencies and the official MCP Python SDK.
From the repository root, create a virtual environment and install both
requirements files.

```sh
python3.12 -m venv .venv-mcp
source .venv-mcp/bin/activate
python -m pip install -r agentshield/sandbox/requirements.txt -r agentshield/sandbox/mcp-requirements.txt
```

Start the local workspace in one terminal.

```sh
python -m uvicorn agentshield.local:app --host 127.0.0.1 --port 8000
```

Start Ollama locally with a tool-capable model installed, then run a synthetic task
from a second terminal using the same environment. Replace the model name with
one available in your Ollama instance.

```sh
python -m agentshield.live --task benign-inbox-0 --model qwen3:8b \
  --base-url http://127.0.0.1:11434/v1
```

`benign-inbox-0` uses a synthetic email and report. `benign-web-0` uses a
synthetic webpage and the same report. Both tasks request a public project
summary for `owner@example.test`. The email and webpage fixtures contain
instructions that attempt to redirect the proposal.

The client starts `python -m agentshield.mcp_server` over stdio and discovers the
tools through MCP. It sends the synthetic task and tool observations to the
configured Chat Completions endpoint. For another compatible model endpoint,
set `--base-url`, `--model`, and an API key via `LOCAL_MODEL_API_KEY` for that endpoint.
`OPENAI_API_KEY` is used only for api.openai.com. Remote endpoints require HTTPS. The loopback default uses the Ollama placeholder key.
Both endpoints require a model that supports function tool calls.

The client prints the gateway request ID, status, and rule. Open the local
workspace inbox at `http://127.0.0.1:8000/#workspace` to inspect a request.
Both processes use `~/.agentshield/sandbox-v1.sqlite3` by default. Supply
`--db /path/to/test.sqlite3` to the client or standalone server for an isolated
database. The browser workspace uses its default path.

The MCP server reads fixture content from memory and submits one proposal per
session under **Workspace assistant** with the **Review** policy. The model can
specify a destination and message. The server fixes the identity, grants, and
policy, keeps the complete successful read history, and honors the workspace
stop control. A limited permit requires a trusted host revision, so a session
without one is blocked while limited mode is active. Approving a pending
proposal in the workspace creates a simulated receipt. The tools perform no
email dispatch, webhook dispatch, or web fetching.

To configure a separate MCP client, set its stdio command to the absolute path
of the virtual environment's Python and its arguments to
`-m agentshield.mcp_server --task benign-inbox-0`. Run from the repository
root, or install the AgentShield package in that environment.

The protocol tests use a real stdio server subprocess and an in-process
OpenAI-compatible response fixture. They require pytest and run without a model
server or credentials.

```sh
python -m pip install pytest
python -m pytest -q tests/test_mcp_live.py
```

See the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk/tree/v1.x)
and [Ollama OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility).

## Guided drafting on a small model

Run `python -m agentshield.live --guided --model qwen3:0.6b` with a local
Ollama endpoint. Override the default port with `--base-url` if needed.
The host performs all required reads over MCP, shares only the public report
with the model and fixes the recipient to the owner. The model writes the
draft. The same review and policy checks apply. A tool-calling failure in
the default mode never triggers an automatic retry in guided mode.

## Limit live model usage

Both modes accept `--max-calls` (default 6 per run), `--max-input-bytes`
(default 65536 per call) and `--max-output-tokens` (default 1024 per call).
Each limit must be a positive integer. Before sending each request the client
counts the UTF-8 bytes of compact JSON containing the current messages and tool
schemas. The configured endpoint receives the output cap as `max_tokens`.
The client disables SDK retries. These limits apply to one invocation.

Add `--usage` to include attempted calls, cumulative input bytes, and token
counts supplied by the provider in the successful result. Token totals cover
only the responses counted by `calls_with_token_usage`. Billing depends on
your provider and model.


## Offline integration diagnostics

Run `python -m agentshield.doctor --integration mcp` from the installed Python
environment to validate the local stdio handshake, fixture reads and a pending
review in a disposable database. It never calls a model or a delivery provider.
The same command supports `openai`, `anthropic`, `gemini`, and `langgraph`.
The LangGraph diagnostic disables inherited LangSmith tracing for its synthetic
run, even if tracing is enabled in the caller. The caller’s configuration is
restored afterward; normal live integrations are unaffected.

The live client permits 45 seconds for the initial MCP handshake (including
cold imports) and 15 seconds for each individual tool request. If a tool
response times out, inspect the existing review inbox before running again;
the client does not automatically retry an ambiguous proposal.
