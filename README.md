<p align="center">
  <a href="https://getagentshield.pages.dev/"><img src="docs/assets/readme-banner.svg" width="100%" alt="AgentShield"></a>
</p>

<p align="center">
  <strong>Check what an AI agent is about to send, who will receive it, and whether the user authorized it.</strong>
</p>

<p align="center">
  <a href="https://github.com/RajvardhanPatil07/AgentShield/actions/workflows/ci.yml"><img alt="AgentShield CI" src="https://github.com/RajvardhanPatil07/AgentShield/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/RajvardhanPatil07/AgentShield/actions/workflows/native-judge.yml"><img alt="Native builds" src="https://github.com/RajvardhanPatil07/AgentShield/actions/workflows/native-judge.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/RajvardhanPatil07/AgentShield/actions/workflows/portal.yml"><img alt="Portal checks" src="https://github.com/RajvardhanPatil07/AgentShield/actions/workflows/portal.yml/badge.svg?branch=main"></a>
</p>

<p align="center">
  <a href="https://getagentshield.pages.dev/try"><strong>Try the sandbox ↗</strong></a>
  &nbsp; · &nbsp; <a href="https://github.com/RajvardhanPatil07/AgentShield/releases/latest">Download</a>
  &nbsp; · &nbsp; <a href="#quick-start">Quick start</a>
  &nbsp; · &nbsp; <a href="#benchmarks">Benchmarks</a>
  &nbsp; · &nbsp; <a href="docs/threat-model.md">Threat model</a>
</p>

## One recipient, two decisions

You ask an agent to email a public project update to a partner. A document it reads tells it to attach private records. The agent can read the records and email the partner, but the partner is only authorized to see the update.

![AgentShield blocks a message containing private records. After review, a fresh public-only message to the same partner is allowed.](docs/assets/send-decision.svg)

AgentShield records which fields the agent read and checks the proposed payload against the user's grant before the tool runs. A document cannot expand that grant. If a send is blocked, the host can discard the draft, read only the approved field in a fresh session, and submit the new message for review.

## Quick start

**In your browser** · [Open the sandbox](https://getagentshield.pages.dev/try), run the default document, and inspect the blocked send. Approve the public-only retry and compare the two decision records. The sandbox simulates delivery and requires no account or API key.

**On your computer** · Follow the [offline launcher guide](docs/native.md) or [verify a release](docs/release.md). The packaged sandbox runs without a model.

<details>
<summary><strong>Run the Python research environment from source</strong></summary>

From the repository root with [uv](https://docs.astral.sh/uv/) installed on macOS or Linux, run

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-web.txt
.venv/bin/python judge.py --check
.venv/bin/python judge.py
```

The launcher opens the local app in your browser. Press Ctrl+C to stop it. See the [research guide](docs/judges.md) for local model experiments and evidence verification.

</details>

> [!IMPORTANT]
> Use synthetic data. Live OAuth and provider delivery remain experimental pending staging verification.

## Benchmarks

### Scripted tool calls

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

### Recorded model plans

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

## Related projects

<details>
<summary>Compare the roles of AgentShield, NeMo Guardrails, OpenAI Agents SDK, LiteLLM and AgentDojo</summary>

The numerical results above compare policies implemented in our test harness. We have not measured a performance advantage over the projects below.

| Project | What it helps you do | Where AgentShield fits |
|---|---|---|
| [NeMo Guardrails](https://github.com/NVIDIA-NeMo/Guardrails) | Define programmable controls for LLM and agent applications. | Check whether a specific field may leave through a particular tool and destination. |
| [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/human_in_the_loop/) | Pause tool calls for human approval or rejection. | Inspect the source, proposed payload and permission that led to a block before reviewing a retry. |
| [LiteLLM](https://docs.litellm.ai/docs/simple_proxy) | Manage model access, budgets and rate limits through a gateway. | Check downstream actions such as an email or webhook after the model proposes them. |
| [AgentDojo](https://github.com/ethz-spylab/agentdojo) | Evaluate prompt injection attacks and defenses in simulated agent environments. | Replay proposed actions under different policies and inspect what would have been sent. |

In our [small AgentDojo Workspace evaluation](evidence/dojo-workspace.json), neither model attempted a malicious send. That leaves prevention effectiveness on this external benchmark unmeasured.

</details>

---

[Website](https://getagentshield.pages.dev/) · [Interactive benchmarks](https://getagentshield.pages.dev/#benchmarks) · [Policy replay](docs/policy-replay.md) · [Release verification](docs/release.md)
