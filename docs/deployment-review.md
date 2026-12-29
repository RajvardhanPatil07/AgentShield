# Deployment review

The website and installed app have separate entry points. The website runs
synthetic traces and offers a ZIP. It does not register inbox routes. The ZIP
contains the operator app and shared sample code. Its launcher binds an
OS-assigned loopback port, ignores proxy headers and opens a local browser.
Other processes on that laptop can still access the default unauthenticated app.
Keep real data and credentials out of the demo.

## What to demonstrate

Preview an owner-only grant in Overview. In the 68 fixed cases, it stops the 32
unsafe proposals and 16 legitimate sends. Allowing all original task grants
under strict checks stops the same 32 unsafe proposals and permits all 36
legitimate ones. Inspect the changed decisions before choosing a permit in
Inbox. The preview starts each case with a fresh grant. It does not model an
expiring or exhausted grant across cases. These numbers describe this sample
suite only.

[OpenAI Agents SDK](https://openai.github.io/openai-agents-python/human_in_the_loop/)
supports tool approvals. [LiteLLM](https://docs.litellm.ai/docs/simple_proxy)
provides model budgets and usage reporting. [Copilot Studio](https://learn.microsoft.com/microsoft-copilot-studio/admin-data-loss-prevention/)
controls connectors and endpoints. [NeMo Guardrails](https://github.com/NVIDIA-NeMo/Guardrails)
provides programmable safety controls. AgentShield combines destination,
sensitive context and payload decisions with local permission previews and
case replay. No vendor was benchmarked against this suite.

## Local delivery pilot

The opt-in outbox separates operator and agent identities, uses a single fixed
destination, protects queued text with Fernet, expires proposals, serializes
approvals and records outcomes. Follow the [operator guide](../agentshield/sandbox/README.md#live-deliveries).
The separate Samples database remains plaintext. The CLI can opt into a
[shared spend ledger](spend.md). The [release workflow](release.md) checks
a common artifact on three operating systems when run in GitHub.

## Before broad deployment

1. Enforce individual identity, tenant boundaries and per-tool credentials in a
   trusted host. Remove direct model access to external tools. Review
   [OWASP's agent controls](https://cheatsheetseries.owasp.org/cheatsheets/AI_Agent_Security_Cheat_Sheet.html).
   The optional shared keys and process-local throttling are for small deployments.
2. Protect stored records, define deletion and recovery policies and export
   operator-attributed audit events to independent storage. The current SQLite
   database stores ordinary proposal text in plaintext.
3. Add provider-side idempotency and delivery reconciliation. Require a bounded
   pilot with synthetic data, independent security review and rollback drills.
4. Enforce per-team provider spending limits. The live CLI caps calls and
   input size and requests a completion limit. It does not control dollar spend
   across processes. Use the local fixed suite for routine policy checks.
5. Sign releases and verify dependency integrity on each target OS before
   broad distribution. The ZIP needs Python and network access on first use.
