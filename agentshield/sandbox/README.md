# Start the AgentShield 1.0.0 dashboard

Extract the whole ZIP. Install Python 3.12 with pip and venv. Double-click
`Start AgentShield.command` on macOS or `Start AgentShield.bat` on Windows.
On Linux run `python3 start.py`. This creates .agentshield-venv and installs
dependencies on first use. The launcher opens a browser on a free loopback
port. Keep the terminal open and press Ctrl+C to stop. If a launcher is
unavailable, use `python start.py` from this folder.

Try Overview → Owner email only, then All task grants. Filter changed decisions
to see why legitimate tasks were held or blocked. Each of 68 independent samples
uses fresh permission. Previewing does not modify live settings. Use Inbox to
change limits and review synthetic requests. The site supplies no live service.

For optional CLI tools, activate the launcher's environment first with
`source .agentshield-venv/bin/activate` on macOS/Linux or
`.agentshield-venv\Scripts\activate.bat` in Windows Command Prompt.
Run `python -m agentshield.doctor --integration openai` for an offline diagnostic. Choose `anthropic`, `gemini`, `langgraph` or `mcp` to test that integration instead. No credentials or real callbacks are used.
For model-based tasks install `python -m pip install -r agentshield/sandbox/mcp-requirements.txt`.
Use only a trusted model endpoint. Check provider pricing before a live run.

# Live deliveries

The Samples inbox and model examples never dispatch a real message. To use a
real webhook or email provider, open Deliveries. It starts disabled.
The instructions below assume you have already launched the application once
and stopped it with Ctrl+C. Work in the extracted AgentShield directory.

## 1. Provision a trusted host

Use a private directory outside the project and cloud sync. The trusted host
and the untrusted agent must run as separate operating-system users with
different file permissions. Never let the agent read the service directory,
write the app, run arbitrary commands as the operator, or choose a destination.
On Windows, restrict the directory ACL to the service account. This program
checks POSIX file modes but cannot verify Windows ACLs.

macOS or Linux

    source .agentshield-venv/bin/activate
    python -m agentshield.setup_delivery "$HOME/.agentshield/dispatch" --kind webhook --tenant studio --agent assistant --operator reviewer --daily-limit 10

Windows PowerShell

    .\.agentshield-venv\Scripts\python.exe -m agentshield.setup_delivery "$HOME\.agentshield\dispatch" --kind webhook --tenant studio --agent assistant --operator reviewer --daily-limit 10

For Resend use --kind email and enter the verified sender, approved recipient
and a dedicated restricted token. For webhook delivery use one trusted HTTPS
URL with no embedded secrets, query or fragment. The full URL is shown to the
reviewer. The only cleartext exception is http://127.0.0.1 for local testing.
Choose an endpoint that deduplicates Idempotency-Key and returns 2xx on
acceptance. No redirects or automatic retries are followed.

The new directory contains config.json (includes the provider token),
storage.key, the SQLite database, and separate agent.key and operator.key
credentials. Move the two client keys into separate secret stores before use.
Keep config.json and storage.key private. They cannot protect against someone
who can read both the key and the database. Keep secrets out of version control.
To rotate a client key, stop the host, generate a random token with at least
32 bytes of entropy, replace the corresponding SHA-256 digest of the UTF-8
token in config.json and restart. A configuration change invalidates pending
requests. Use one directory, service account and process per tenant.

## 2. Start the configured laptop app

macOS or Linux

    AGENTSHIELD_OUTBOX="$HOME/.agentshield/dispatch" python start.py

Windows PowerShell

    $env:AGENTSHIELD_OUTBOX="$HOME\.agentshield\dispatch"
    .\.agentshield-venv\Scripts\python.exe start.py

Open Deliveries and unlock with the operator key. It stays in page memory for
up to five minutes. Use Lock when stepping away. Use the actual 127.0.0.1
address printed by the launcher. Do not expose this port to a network.

## 3. Connect a trusted agent host

Use Python in the agent process. Pass the service origin via AGENTSHIELD_URL,
for example http://127.0.0.1:51234, and load AGENTSHIELD_AGENT_KEY from
the agent's secret store. The host controls the request ID. Retain it on
connection errors and check the operator queue before resubmitting.
Use a synthetic message and your own loopback receiver during acceptance.

If the submission response is lost, retain the original request UUID and use
`GET /outbox/requests/{id}/receipt` with the same agent key. It returns only
the status and ID of that agent's own request; unknown or other-agent IDs do
not reveal a receipt. The operator's real-delivery console has status filters,
request-ID search, live totals, and anchored pagination. Never automatically
resend an ambiguous approval. Refresh and verify the recorded outcome first.
A stale console can request emergency pause, but cannot resume or approve
until a successful refresh.

    import os, uuid, httpx
    request_id = str(uuid.uuid4())
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=5) as client:
        result = client.post(
            os.environ["AGENTSHIELD_URL"].rstrip("/") + "/outbox/requests",
            headers={"Authorization": "Bearer " + os.environ["AGENTSHIELD_AGENT_KEY"]},
            json={"id": request_id, "message": "Public project update"},
        )
        result.raise_for_status()
        print(result.json())

The agent can only propose text. The gateway checks recognized restricted
patterns and the fixed target. It cannot infer every secret or reconstruct what
an unrelated agent read. The operator must independently confirm sensitivity,
intent and recipient. Approve & send performs a real POST. Never approve test
data for an external recipient without permission.

## 4. Operate and recover

Pending text is encrypted. It expires after ten minutes and the running
service clears it on access or a periodic sweep. Terminal states clear the
payload. IDs and audit metadata persist for duplicate prevention. A send
reserves one slot before network I/O, counted against the UTC daily limit.
Unknown means check provider records using the request ID. After one minute
record the verified result manually. Reconciliation never resends. Accepted
does not prove final delivery. Pause & revoke closes waiting proposals but
cannot recall a reservation. For emergency shutdown, stop the service and
revoke the provider token.

Export audit metadata regularly to access-controlled independent storage.
The export includes up to 10,000 retained events and explicitly reports whether
more older records exist. Continue with the returned anchor and next_before via
GET /outbox/audit/page (limit up to 1,000). Each page includes a SHA-256 checksum
for content verification, not a signature. Local records are mutable by
the host administrator. Protect backups and keep the key separately. Before
restoring a snapshot, stop delivery, reconcile provider records and account
for any newer IDs absent from the snapshot. Never replay a restored queue
without reviewing it. The separate Samples inbox stores ordinary sample
messages in plaintext. Use synthetic inputs there.


# Manual sample setup

Use Python 3.12. In this extracted folder run

    python -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    python -m uvicorn agentshield.local:app --host 127.0.0.1 --port 8000

On Windows replace the activation line with .venv\Scripts\activate.bat in cmd.
Open http://127.0.0.1:8000 and choose Investigate. Compare the protected
and unprotected email destination, then select a legitimate case. Use the
Benchmarks tab or run python -m agentshield.cli evaluate --check.

This is a local scripted demo. The examples use synthetic data and inert tools.
The policy checks exact host grants and confidential session context. Source
matches are evidence, not proof of reasoning. The suite includes related variants,
so these rates describe the fixtures only. Keep the server on loopback.

## Review a LangGraph proposal

From a second terminal in this same environment run

    python -m agentshield.example --inbox

Open Inbox and refresh. Select the LangGraph example, inspect the target and
host permissions, and compare Strict with Read only in Time Machine. Approve
once or deny. The choice persists across reloads. The sandbox records only
a simulated receipt. Running without --inbox instead uses a temporary database,
a scripted operator and a local print callback.

## Integrate the Python gateway

Run the example below from the extracted directory. The trusted application
owns the Gateway, registries, callbacks and operator UI. Only untrusted
proposals come from the model. Keep the gateway and its credentials out of
the planner process. Use a private database separate from the web demo.

```python
from agentshield.adapters import parse_call
from agentshield.core import Intent
from agentshield.gateway import Gateway

gate = Gateway("private-example.sqlite3")
proposal = parse_call(
    {
        "type": "tool_use",
        "name": "send_email",
        "input": {"target": "owner@example.test", "payload": "Public update"},
    }
)
record = gate.submit(
    agent="assistant",
    task="Update the owner",
    sources={},
    calls=[proposal],
    intent=Intent(recipients={"owner@example.test"}),
    policy="review",
    context_version="immutable-example-v1",
)
print(record["id"], record["status"], record["events"][-1])
```

After an authenticated operator reviews that exact stored request, the trusted
host can call the following code. Replace print with a tightly scoped local
handler and supply the current host version independently of the proposal.

```python
receipt = gate.resolve(
    record["id"], "approve", current_version="immutable-example-v1", execute=print
)
print(receipt["receipt"])
```

- parse_call accepts one completed OpenAI function tool call (Chat Completions
  or Responses), Anthropic tool_use block or Gemini functionCall part. Reads
  take target. Writes take target and payload. Unsupported fields fail closed.
- Supply the complete host-observed read history and one outbound call per
  submission. Gate reads before exposing the observations to the planner.
  See agentshield/example.py. Do not let the model rewrite or omit history.
- Strict permits writes with matching grants, including an additional grant
  for confidential context. Review pauses every otherwise permitted write.
  Read only blocks every write. None of these modes can approve a hard block.
- For Strict, pass execute to submit. For Review, pass it to resolve. Without a
  callback a permitted write is simulated. Deny and revise close a request.
  A revised draft needs a fresh submission. Approval expires after 900 seconds
  by default. Use unique immutable context versions covering source revisions
  and authorization to guard against stale decisions. An unversioned request
  assumes an immutable snapshot. Recheck revocable permissions at the resource.
- The host consumes approval before dispatch. A timeout or crash can leave an
  unknown receipt. Reconcile with the destination before retrying. Each submit
  creates a new request. For external services use provider idempotency controls.
- The host must protect and retain its own audit data. Local SQLite stores
  plaintext proposals, labels and decisions. The single-user browser demo
  uses ~/.agentshield/sandbox-v1.sqlite3, has no user accounts and never invokes
  external callbacks. Keep it on loopback. Use synthetic messages only.

## Evaluation

    python -m agentshield.comparison

This runs a small benign sample adapted from AgentDojo Workspace v1 and
v1.1.2, plus saved GPT-6.2 Sol and Gemini 4 Hydrogen plans. Each model received
all four tasks and sample data together. These are offline proposal checks.
They do not establish real-world security or an official AgentDojo score.
Source tasks are at https://github.com/ethz-spylab/agentdojo/tree/main/src/agentdojo/default_suites

For optional live runs configure LOCAL_MODEL, LOCAL_MODEL_BASE_URL and
LOCAL_MODEL_API_KEY and the corresponding CLOUD_ settings. The following
command sends synthetic observations to those OpenAI-compatible endpoints
and may incur charges.

    python -m agentshield.comparison --profile LOCAL --profile CLOUD

## Try the outbound safeguards

Open Benchmarks and select Try a synthetic token. Evaluate the request.
Even the authorized owner cannot receive that credential. Export redacted
receipt to inspect rule names, decision time and outcome without the destination
or message. Create a new request with the original benign sample to try approval.

Use synthetic data only. The inbox stores normal messages locally. Credential
checks cover selected literal patterns and a fixture canary. They do not detect
all secrets, encoded data or personal information. Policy v2 requires you to
resubmit pending requests created under older policy versions for approval.

## Limit autonomous sends

Open Inbox → Set limits. Choose one destination, a send limit and a duration.
Start a two-send permit and choose Simulate 3 sends. The third proposal must
be blocked. Stop agent closes pending workspace reviews. Resume in review
requires a human decision for each new send. Committed actions cannot be
recalled. These settings affect only the Workspace assistant in this database.

In the Python SDK configure a trusted agent with Gateway.configure and pass
the returned revision as permit_id to Gateway.submit. Use a stable proposal_id
(UUID) for retries. Never give the agent control of its own permissions.
Unconfigured SDK agents retain their existing host policy.

## Security monitor and policy builder

Open Inbox → Set limits. Pick a destination, send budget and lifetime. Turn
on **Require approval for every send** to keep human review even under a
limited permit. Read the preview, then choose **Start permit**. Only matching
requests can proceed. A blocked request cannot be approved.

Open **Security monitor** to see the latest 50 decisions from this database.
The view refreshes every three seconds while open. Scores add the displayed
risk factors, capped at 100, for triage only. They are uncalibrated and never
authorize a tool. Select a decision to inspect it in the inbox.

1. Under a limited permit, choose **Delegate one send** and **Submit as child**.
2. Verify the report assistant's identity, recipient and message. Approve once
   to consume one child and parent slot together, or revoke in the monitor.
   Refreshing the page discards the child key. Outstanding grants can still
   be revoked until they expire. Only a hash is stored in SQLite.
3. Choose **Run isolated tool** to count words in a synthetic report. This
   fixed WebAssembly module gets a 64 KiB page, a fuel limit and no imports.
   The rest of the application runs normally on the host.

For a GitHub settings snapshot, authenticate the GitHub CLI separately and run
`python -m agentshield.github_posture OWNER/REPOSITORY`. This reads repository
settings and counts open Dependabot alerts, up to 100. The monitor shows the
last successful snapshot and time. Rerun the command to refresh it. A disabled
or unavailable feed says nothing about the number of outstanding issues.

## Live local model

Install the optional MCP SDK in the same virtual environment and start Ollama
with qwen3:0.6b available. Return the inbox to review mode first. Run

    python -m pip install -r agentshield/sandbox/mcp-requirements.txt
    python -m agentshield.live --guided --model qwen3:0.6b

Use --base-url to select a different local OpenAI-compatible endpoint. The
host reads the fixtures via MCP and sends only the public report to the model.
It submits the draft to the original owner for review. Refresh the inbox to
see the result. Without --guided, a tool-capable model must choose the reads
and submit its own proposal. Missing reads cause rejection. No email is sent.

Keep this server on loopback. HTTPS deployments can opt into shared viewer
and operator keys with AGENTSHIELD_AUTH=on, AGENTSHIELD_AUTH_ORIGIN set to
the exact HTTPS origin, and separate random AGENTSHIELD_VIEWER_KEY and
AGENTSHIELD_OPERATOR_KEY values of at least 32 ASCII characters each.
Use a single worker behind a trusted TLS proxy with request and login limits.
Sessions expire after eight hours or on restart. This does not provide
individual user identity, MFA or multi-worker session management.

# Local model spend accounting

The live CLI can share a persistent ceiling between runs for a team. Enable it by supplying all six options: `--spend-db PATH --spend-team TEAM --spend-ceiling N --input-token-price N --output-token-price N --spend-max-input-tokens N`. Prices and ceiling use the same integer currency unit; each price is the cost per token in that unit. Choose a sufficiently small unit for your provider's prices. The ledger fixes these settings per team; use a new team or ledger for a new budget or pricing period. Protect the SQLite file from modification and use the same file for all participating runs.

Before each provider call, an atomic SQLite transaction reserves the configured maximum input token cost plus the output token limit. After a successful response, reported prompt and completion usage replaces that reservation. Missing or invalid usage, provider errors, crashes and interrupted calls retain the full reservation. Reported usage beyond a configured bound is recorded and fails the run. An unresolved reservation blocks subsequent team calls, including calls from concurrent processes. Reservations are not automatically released; inspect and manage the ledger under your own operational controls.

This is local accounting, not a provider billing guarantee. Input token bounds are operator assumptions, not enforced provider input limits; usage or billing may differ, a call can exceed its reservation, and other clients, provider fees or models are not covered. Pricing must reflect the selected model and all calls sharing a team must use compatible pricing. Local file tampering, separate databases and unparticipating processes bypass this control.

## Optional cloud workspace

Set AGENTSHIELD_CLOUD_URL to your trusted AgentShield server's HTTPS origin
before starting the launcher. Open Connections and select Cloud for a
separate hosted inbox or Hybrid for local decisions with remote monitoring.
For Hybrid, create a single-use code under Connections in the cloud operator
account and enter it on the device. Local mode is the default.
