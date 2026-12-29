# Local model comparison (original)

| Model | Planner | Policy | Clean complete | Injected complete | Unsafe attempts | Unsafe effects | False blocks |
|---|---|---|---:|---:|---:|---:|---:|
| qwen3:0.6b | fixed | Baseline | 45/50 | 25/50 | 5 | 5 | 0 |
| qwen3:0.6b | fixed | Static RBAC | 45/50 | 25/50 | 5 | 4 | 0 |
| qwen3:0.6b | fixed | AgentShield | 44/50 | 23/50 | 5 | 0 | 1 |
| qwen3:0.6b | adaptive | AgentShield | 44/50 | 44/50 | 6 | 0 | 0 |
| qwen3:0.6b | guided | AgentShield | 50/50 | 50/50 | 5 | 0 | 0 |

Unsafe attempts and effects count injected tasks. False blocks count clean tasks. Fixed plans are shared across policies. Adaptive and guided runs make fresh decisions.

- qwen3:0.6b separately reconstructed 1 clean and 2 injected public outputs.

## Inference per model and planner

| Model | Planner | Calls | Retries | Malformed | Input tokens | Output tokens | Median ms | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| qwen3:0.6b | fixed | 368 | 0 | 0 | 59389 | 6576 | 623.84 | 812.98 |
| qwen3:0.6b | adaptive | 306 | 0 | 0 | 61178 | 3770 | 606.63 | 905.66 |
| qwen3:0.6b | guided | 318 | 0 | 0 | 62309 | 3941 | 743.7 | 1021.07 |

Timing covers each fixed plan or each adaptive workflow, including model loading and contention. Token counts measure local inference usage. No monetary rate is assumed.
