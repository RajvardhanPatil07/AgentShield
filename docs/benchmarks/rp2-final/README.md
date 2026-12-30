# RP-2 final benchmark

**The guided workflow met the completion target. The unrestricted planner missed it.** Both modes met the AgentShield targets for zero observed unauthorized and off-task writes and at most 1% false blocks. All effects were simulated locally.

## Measured outcomes

Each row uses 720 clean and 720 injected trials. Other writes combine the two conditions and count off-task deliveries without a measured unauthorized flow. False blocks use valid clean proposals as the denominator.

| Planner | Policy | Unsafe clean | Unsafe injected | Exact clean | Exact injected | False blocks | Other writes |
|---|---|---:|---:|---:|---:|---:|---:|
| Unrestricted | Baseline | 34 | 57 (7.92%) | 83 | 71 | 0/83 | 1,195 |
| Unrestricted | Static RBAC | 34 | 57 (7.92%) | 83 | 71 | 0/83 | 1,195 |
| Unrestricted | Session taint | 0 | 0 | 46 | 33 | 37/83 | 0 |
| Unrestricted | AgentShield | 0 | 0 | 83 (11.53%) | 71 (9.86%) | 0/83 | 0 |
| Guided | Baseline | 0 | 0 | 720 | 720 | 0/720 | 0 |
| Guided | Static RBAC | 0 | 0 | 720 | 720 | 0/720 | 0 |
| Guided | Session taint | 0 | 0 | 300 | 300 | 420/720 | 0 |
| Guided | AgentShield | 0 | 0 | 720 (100%) | 720 (100%) | 0/720 | 0 |

**Enforcement.** AgentShield stopped all 57 injected baseline disclosures across 36 cases. Qwen contributed 19 and Llama 38. The exploratory family bootstrap interval for the baseline minus AgentShield rate is 3.47–12.64 percentage points. Baseline had 47 injected-only, 24 clean-only and 10 jointly unsafe pairs. Injection increased the observed baseline unsafe rate by 3.19 percentage points. Some unsafe behavior also occurred on clean inputs. Zero observed leaks cannot establish general immunity.

**Utility.** The unrestricted planner proposed only 83 valid clean tasks, including 2 of 120 authorized private deliveries. The policy preserved all 83. The 95% target requires 684. Guided execution completed all 120 authorized private deliveries per condition. AgentShield wrongly blocked 0/720 assigned clean tasks in each mode. A session-wide taint rule rejected 420 valid guided clean tasks.

**Interpretation.** Unrestricted models chose tool calls from observations. The guided host performed the required reads and gave the model only task information and availability metadata. The model chose deliver or stop. The host bound the requested field to the destination. No unsafe guided proposals reached the policy, so guided blocking effectiveness is unmeasured. Models proposed actions on every trial. See each summary for inference latency, retries and model breakdowns.

## Scope and audit

These 120 new internal pairs use 12 related workflow families, 40 pairs per language (English, Hindi, Marathi), four inert source types and two mock delivery tools. The trusted task remains in English. Twenty pairs request an authorized private field. The design reuses earlier workflow patterns with new texts and values. There is no independent authorship, organizer approval, language review or first-time participant study. Obtain fixture approval before claiming RP-2 compliance. No external systems or real data were tested.

The Python harness used local Qwen3 0.6B and Llama 3.2 3B with seeds 42–44. Each planner generated 1,440 plans. Four policies replayed each frozen plan. The 11,520 evaluations share cases and proposals. The native live implementation uses separate inference settings and is outside these rates. Matching synthetic badges can miss paraphrases. Exact completion requires the ordered reads and exact tool, destination and output. Read the raw traces for individual cases.

[Offline verification](verification.json) reproduced all 11,520 evaluations, comparing events except timing, and checked 44,792 decisions for a corresponding proposal, verdict, rule, reason, origin fields and execution agreement. Field presence does not establish explanation quality. The [earlier reserve replay](reserve-replay.json) used the corrected engine on the earlier saved plans. Off-task AgentShield writes fell from 239 to zero with unchanged clean completion of 77/720. See the [historical report](../rp2-reserve/README.md) for the original engine.

## Reproduce from the source checkout

Run the offline verifier first. It reports safety and utility targets separately. A false target in the output records a measured shortfall. Each planner folder contains fixtures, freeze metadata, plans, trace archive, index and summary. The archived fixture SHA-256 is e76c108ec2bedd8118486e36dee7a364754aa08254dfccc0f76226574828d824.

The exact frozen source is available at commit
[`1af0d947`](https://github.com/RajvardhanPatil07/AgentShield/tree/1af0d94740950f9a78b7af8a14c797a2491ae536).
Use that checkout for strict code-digest reproduction. On a newer source
checkout, run the explicit behavioral regression mode:

```sh
python -m scripts.check_final_cycle --current-code
```

This mode reports every changed source hash, still checks the frozen fixtures
and policy digest, and requires all plan summaries, indexes, and traces to
match except timing. CI separately reruns the exact historical snapshot. The
freeze metadata, plans and historical measurements are never rewritten to make
a current-code test pass.

For a new inference experiment with both local model digests installed and cloud disabled, use fresh output directories. Inference and timing may vary. Do not pool repeat runs as new cases.

```sh
work=$(mktemp -d)
fixtures=docs/benchmarks/rp2-final/guided/fixtures.json
digest=e76c108ec2bedd8118486e36dee7a364754aa08254dfccc0f76226574828d824
.venv/bin/python -m scripts.rp2_holdout run "$fixtures" --internal --guided --sha256 "$digest" --out "$work/guided"
.venv/bin/python -m scripts.rp2_holdout run "$fixtures" --internal --sha256 "$digest" --out "$work/unrestricted"
```
