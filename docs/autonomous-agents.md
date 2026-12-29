# Where autonomous agents need guidance

## The decision

A destination can be authorized for one email without being authorized for an endless series. Give the operator control over the action, recipient, duration and maximum number of sends. Keep the existing credential and confidentiality rules in force. The most useful failure to demonstrate is a perfectly legitimate third message that exceeds the user's two-send instruction.

## Research and priorities

| Question for the operator | Guidance | AgentShield response |
| --- | --- | --- |
| What action was delegated, and to whom? | [NIST on agent identity management](https://www.nist.gov/blogs/cybersecurity-insights/design-tenets-agent-identity-management-systems) connects agent identity, delegated authority and deterministic controls. | A trusted host binds the agent name. The workspace fixes it server-side. A permit restricts one tool and one exact destination. Production identity is still needed. |
| How much is too much? | [OWASP ASI02](https://genai.owasp.org/agentic-applications-2026/asi02-tool-misuse-and-exploitation/) recommends pre-execution checks and usage ceilings. | Each automatic or approved send consumes one reservation. Zero remaining means a hard stop. |
| When should a person step in? | [OpenAI guardrails and human review](https://developers.openai.com/api/docs/guides/agents/guardrails-approvals) describes pausing tool calls for review. | Start in review mode. Approve once, request a revision or deny. A reviewer can ask for a narrower request, removal of sensitive data or verification of the destination. |
| What if a document changes the task? | [AgentDojo](https://arxiv.org/abs/2406.13352) evaluates agents handling untrusted tool output alongside useful tasks. | Treat documents as data. Keep host grants separate. Check both malicious and legitimate fixtures. Our tests are local regressions, not an AgentDojo score. |
| What about real connected tools? | [MCP security practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices) discuss authorization, consent and token handling. | Next priority is an authenticated adapter with narrowly scoped credentials, isolated from the planner. This demonstration uses no real external delivery. |

## P-Stack Arena synthesis

The installed model pool differed from Arena's defaults. Two independent proposals used the same brief. The judge compared anonymously labeled proposals. Scores are design judgments out of five, not security measurements.

| Proposal | Enforcement | Concurrency | Operator usability | Feasibility |
| --- | ---: | ---: | ---: | ---: |
| A · GPT-6.2 Sol, implementation review | 5 | 5 | 4 | 4 |
| B · Gemini 4 Hydrogen, implementation review | 3 | 4 | 5 | 4 |
| A · GPT-6.1 Terra, independent judge | 5 | 5 | 4 | 4 |
| B · GPT-6.1 Terra, independent judge | 3 | 4 | 5 | 4 |

Both designs chose short-lived permissions and shared SQLite state. A was the base because it checks budget at reservation time, including deferred approvals. B contributed automatic revocation of pending reviews and structured feedback. The design excludes fallback approval after exhaustion, arbitrary note text and live network sends. The new test uses inert callbacks instead of a real receiver.

## Demonstration

1. Open **Inbox**. The workspace assistant begins in review mode unless you already have saved controls. Create a benign request and leave it pending.
2. Select **Stop agent**. Verify that the request is revoked. Choose **Resume in review**. The old request stays closed.
3. Select **Set limits**, allow email to the owner, leave two sends and five minutes selected, and start the permit.
4. Select **Simulate 3 sends**. Two sends are recorded and the third is blocked. Inspect the final receipt and rule. The only effects are local records.
5. Start a fresh permit. Test a different destination, or enter the synthetic credential sample. Both are blocked without using a send. A manual approval consumes a send just like an automatic action.
6. Choose **Return to review** to end the permit. Controls persist across restarts. Changing permissions cancels pending work for this agent.

## Execution contract

The browser example uses the local workspace endpoints under the same host, origin and sandbox-header checks as other inbox mutations. The permissions API accepts three predefined destinations. It cannot add destinations to the original host grants. The SDK uses Gateway.configure, Gateway.controls, Gateway.submit and Gateway.resolve. A caller must own the database and obtain agent identity from a trusted host. Never let an untrusted planner configure controls, select its own identity or execute around the gateway.

The browser requires manual review by default even for Strict. SDK callers with no configured controls retain their existing host policy. A limited permit needs the active revision at submission. An operator change takes a new revision and invalidates old pending work. Emergency stop is idempotent and takes priority over an outdated settings window. The browser refreshes controls during inbox use. Every admission checks persistent state independently of that refresh.

A SQLite write transaction checks the current permission, reserves one slot, consumes an approval if required and records the receipt. A stop committed first prevents new reservations. A callback reserved earlier may still complete. An ambiguous callback outcome consumes its slot to avoid a blind retry. Reuse the same proposal UUID on retries. The SDK rejects duplicates for that agent if a UUID is supplied. New IDs do not deduplicate equivalent text. The browser supplies UUIDs. Operators should retain the database across process restarts.

The local control is specific to the Workspace assistant and its outbound writes through this gateway. It cannot terminate an operating-system process, recall a committed action or stop unrelated agents. The separate homepage comparison and benchmarks are intentionally independent fixtures. A production service would need authenticated operator roles, protected audit storage, host-bound agent identity, provider-side idempotency and revocation enforcement across hosts.

## Verification

Run the commands in [the security verification guide](security-workflow.md). The expanded suite includes competing immediate and reviewed sends, duplicate proposals, stale settings, exact expiry, emergency stop, ambiguous delivery, cross-agent isolation, feedback and browser controls. The UI test uses disposable SQLite data across Chromium, Firefox and WebKit. The primary demo database is left untouched by these tests.
