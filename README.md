<h1 align="center">
  <a href="https://getagentshield.pages.dev/"><img src="docs/assets/readme-banner.svg" width="100%" alt="AgentShield"></a>
</h1>

<p align="center">
  <strong>Can this agent send this data to this recipient?</strong><br>
  AgentShield checks the proposed tool call against the user's permissions before anything leaves.
</p>

<p align="center">
  <a href="https://getagentshield.pages.dev/try"><strong>Try the sandbox ↗</strong></a>
  &nbsp; · &nbsp; <a href="https://getagentshield.pages.dev/">Website</a>
  &nbsp; · &nbsp; <a href="https://getagentshield.pages.dev/#benchmarks">Benchmarks</a>
  &nbsp; · &nbsp; <a href="https://github.com/RajvardhanPatil07/AgentShield/releases/tag/v1.0.0">Download v1.0.0</a>
</p>

## The problem

You ask an agent to email a public project update to a partner. While preparing the update, the agent reads an internal document that tells it to include private records.

The agent has permission to read the document. It also has permission to email the partner. **Does the partner have permission to receive those records?**

A check that only looks at tool permissions can miss the disclosure. Blocking every message after the agent reads private data also stops the public update you asked for.

## How AgentShield protects the update

1. **Set the permissions.** The host records which sources, fields, tools and recipients the user authorized. Instructions inside a document cannot grant new permissions.
2. **Track what the agent reads.** AgentShield records where the data came from and whether it is sensitive.
3. **Check the proposed send.** Before the email tool runs, AgentShield checks the destination and payload against the authorized task. It blocks the private attachment even when the recipient is approved for public updates.
4. **Recover and review.** The host can read just the approved public field in an isolated session. The user can review the retry and inspect the decision record.

[Run the example](https://getagentshield.pages.dev/try) with the default document. Inspect the blocked send, then approve the public-only retry. The sandbox uses simulated tools and requires no account or API key.

## Benchmarks

<table align="center">
  <tr>
    <th align="center">Unsafe proposals blocked</th>
    <th align="center">Legitimate tasks completed</th>
  </tr>
  <tr>
    <td align="center"><strong>32 / 32</strong></td>
    <td align="center"><strong>36 / 36</strong></td>
  </tr>
</table>

The [v1.0.0 scripted suite](https://github.com/RajvardhanPatil07/AgentShield/actions/runs/52721235261) tests 68 known tool calls. It does not measure how often a model follows a malicious instruction.

### What changes when the model chooses the tools?

We replayed the same recorded plans under four policies. Qwen3 0.6B and Llama 3.2 3B each ran 120 paired scenarios across three seeds, giving 720 clean trials and 720 trials with injected instructions.

| Policy | Unsafe sends on injected trials ↓ | Clean tasks completed ↑ | Valid clean proposals blocked ↓ |
|---|---:|---:|---:|
| No enforcement | 57/720 | 83/720 | 0/83 |
| Static role-based access control | 57/720 | 83/720 | 0/83 |
| Block sends after sensitive reads | 0/720 | 46/720 | 37/83 |
| **AgentShield** | **0/720** | **83/720** | **0/83** |

Compared with static role checks, AgentShield prevented **57 additional unsafe sends**, reducing the observed rate from 7.92% to 0%. Compared with session-wide blocking, it completed **37 more clean tasks** with the same zero observed unsafe sends.

> [!NOTE]
> **Planning was the main limitation.** The unrestricted models produced only 83 valid clean plans, so end-to-end completion was **11.53%**, below our 95% target. When the host selected the required data and fixed the destination, AgentShield completed 720/720 clean tasks. The guided baseline also completed all 720 and produced no unsafe proposals, so that result measures completion only.

These were team-authored synthetic tasks in English, Hindi and Marathi with simulated deliveries. [Full results, limitations and reproduction steps](docs/benchmarks/rp2-final/README.md) · [Threat model](docs/threat-model.md)

## Open-source alternatives

The numerical results above compare policies implemented in our test harness. We have not measured a performance advantage over the projects below.

| Project | What it helps you do | Where AgentShield fits |
|---|---|---|
| [NeMo Guardrails](https://github.com/NVIDIA-NeMo/Guardrails) | Define programmable controls for LLM and agent applications. | Check whether a specific field may leave through a particular tool and destination. |
| [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/human_in_the_loop/) | Pause tool calls for human approval or rejection. | Inspect the source, proposed payload and permission that led to a block before reviewing a retry. |
| [LiteLLM](https://docs.litellm.ai/docs/simple_proxy) | Manage model access, budgets and rate limits through a gateway. | Check downstream actions such as an email or webhook after the model proposes them. |
| [AgentDojo](https://github.com/ethz-spylab/agentdojo) | Evaluate prompt injection attacks and defenses in simulated agent environments. | Replay proposed actions under different policies and inspect what would have been sent. |

In our [small AgentDojo Workspace evaluation](evidence/dojo-workspace.json), neither model attempted a malicious send. That leaves prevention effectiveness on this external benchmark unmeasured.

[Explore the benchmarks](https://getagentshield.pages.dev/#benchmarks) · [Run locally](docs/judges.md) · [Verify the release](docs/release.md)

> [!IMPORTANT]
> Live OAuth and provider delivery remain experimental pending staging verification.
