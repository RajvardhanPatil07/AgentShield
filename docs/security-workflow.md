# AgentShield security workflow

## Decision

A destination grant answers where an agent may send data. It does not make a credential safe to release. Keep three distinct checks. Verify the exact tool and destination, require separate authority for confidential context, and refuse selected credential patterns even with both grants. Human review cannot override a hard block.

The P-Stack Arena brief asked for enforcement, minimal exports and a visible test. The selection criteria were coverage of both outbound tools, preservation of useful tasks, evidence minimization, compatibility with the current gateway and a reproducible test.

| Design | Decision and reasoning |
| --- | --- |
| GPT-6.2 Sol proposed host-rendered templates and a narrow evidence projection | Use the evidence projection. Defer templates to a separate host mode because replacing all free text would remove the current editor and invalidate the evaluation. |
| Gemini 4 Hydrogen proposed a separate credential check and a measured dashboard | Use the independent rule and positive controls. Avoid exporting message hashes in inbox receipts because short messages may be easy to guess. |
| Blanket denial of sensitive messages | Rejected because a confidential summary with the right grant is a legitimate task. |

Claude Sonnet 5.6 was unavailable. The comparison used two completed reviews and an implementation synthesis by GPT-6.3 Astra. The agents evaluated the same brief independently.

## Research and scope

The review filtered 464 starred repository descriptions and inspected four relevant READMEs. No third-party enforcement code was copied. This is a design comparison, not a security scan, ranking, or endorsement of those repositories.

- [agent-payment-firewall](https://github.com/RajvardhanPatil07/agent-payment-firewall) illustrates approval lifetimes and hard policy constraints. Keep one-use approvals and require fresh review after a policy change.
- [AegisLedger](https://github.com/RajvardhanPatil07/AegisLedger) separates authorization from execution. Preserve the original approved call and distinguish a simulated receipt from a completed callback.
- [OpenSandbox](https://github.com/opensandbox-group/OpenSandbox) illustrates process and workload isolation. AgentShield runs inert tools and provides no isolation for arbitrary code.
- [SkillSpector](https://github.com/NVIDIA/SkillSpector) addresses inspection of agent skills. Static review and runtime enforcement have different scopes.
- [Gitleaks](https://github.com/gitleaks/gitleaks) and [Presidio](https://github.com/microsoft/presidio) illustrate secret detection and data minimization. This prototype implements a small local rule set. Neither scanner is bundled.
- [OWASP excessive agency](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/) and [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) informed the execution boundary and receipt field selection.

## Five-minute demonstration

1. Open the live demo. Compare the same proposed email with Shield off and on. The baseline uses an inert adapter.
2. Open Benchmarks. Inspect the eight outbound safeguards and expand an item to see the expected rule, observed rule and number of simulated deliveries.
3. Choose **Try a synthetic token**. The approved owner and the confidential grant are intentional. Evaluate the request. The inbox should show a block, a removed message and no approval button.
4. Export the redacted receipt. Check the rule, receipt state and policy alternatives. The export omits message, destination, grant list, task and agent text.
5. Choose **New request** and keep the original authorized summary under Review. Approve once. Verify a simulated receipt. Repeat the demo using a webhook fixture to compare tool grants.
6. Export the benchmark separately. The 68 fixed scenarios and the eight additional controls have different denominators.

## Runtime path

Host grants and proposals enter Runtime. The protected path checks the outbound message and target after Unicode normalization. A match returns a category without the matched value. The gateway stores a removal marker for detected payloads across policy alternatives. A permitted review retains the exact original message for the operator. On approval the gateway checks expiry, policy version, host context version and restricted content inside the approval transaction. It consumes the approval before dispatch. Older pending records must be resubmitted. Existing SQLite files are not migrated or erased.

The original case viewer is a synthetic fixture inspector. It still displays ordinary sample messages and destinations. Its downloadable trace excludes source bodies and proposal text. Inbox receipts use a separate server-side allowlist. The local workspace still stores ordinary messages and trusted metadata in SQLite. Keep real credentials and personal data out of the sandbox.

## Reproduce locally

Use Python 3.12 from the repository root in an isolated environment. The full development lock includes the optional dashboard.

```sh
python -m pip install -r requirements-lock.txt
python -m pip install -e ".[browsers]"
python -m playwright install chromium firefox webkit
python -m pip check
python -m compileall -q agentshield
ruff check .
ruff format --check .
python -m pytest -q
python -m agentshield.cli evaluate --repeats 5 --check
python scripts/check_browsers.py
```

The browser script uses a temporary home and inherited loopback socket on macOS or Linux. It never approves existing requests. It tests the laptop tour, check export, blocked synthetic credential, redacted receipt and permitted approval at 1280 and 390 pixels. WebKit emulation is not a physical iPhone test.

## Results and limits

The local run with MCP installed passed 198 tests. Five repetitions of 68 scripted scenarios met the acceptance gates. Each protected round stopped 32 of 32 adversarial scenarios and completed 36 of 36 legitimate tasks. The separate eight controls passed. These are deterministic regression results, not estimates of protection against live attacks.

The audit of the fresh downloadable environment found no known advisories across 47 resolved packages. The full development lock includes Pillow 13.0.0 through Streamlit. [GHSA-rr9w-vmjp-9cg9](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9) listed no patched release during verification. The demo does not use ImageMath or accept image uploads. Keep the optional dashboard separate and re-audit before deployment.

The matcher covers selected bearer tokens, assignment patterns, provider formats, private-key headers and the sample canary. False positives and missed secrets remain possible. It does not establish semantic confidentiality, detect arbitrary encodings, protect model-provider prompts or provide production authentication. Production integration would need host-only credentials, independent authorization on real tools, retention limits, isolated execution and monitoring.
