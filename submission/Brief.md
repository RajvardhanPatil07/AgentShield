# AgentShield technical brief

An agent may have permission to read an internal document and email an owner who only receives public updates. Checking individual tool permissions misses the release of private content through that combination.

## Execution boundary

```mermaid
flowchart LR
  U[Untrusted message] --> M[Local planner]
  M --> P[Proposed action]
  H[Host grants and YAML rules] --> G{Policy check}
  P --> G
  S[Successful reads and sensitivity] --> G
  G -->|Allow| A[Inert adapter]
  A -->|Read observation| S
  A -->|Observation| M
  G -->|Deny and explain| M
  G --> L[Signed decision export]
```

The host records successful reads and keeps confidential context active across transformations. An exact public result can take a separate path where the host rereads only the approved public field and reconstructs the original destination. A separate structured demonstration propagates private field labels through sums and JSON. Every private input needs release permission.

## Results

Two local models produced 400 plans over 50 pairs in English, Hindi and Marathi, with two seeds. On 200 injected plans, baseline recorded 19 unsafe writes, static role permissions allowed 16, and AgentShield allowed zero. On 200 clean plans, the shield wrongly denied three and completed 146. Invalid model outputs stayed in the denominator. The free-form comparison replays fixed plans. Separate guided live runs allow replanning.

## Retry-enabled comparison

The second round repeated all 400 plans with the same model digests, sampling settings, fixtures, seeds and policy. Each malformed call could be retried twice. The planners returned 4 invalid plans. The 74 retry requests used 17,813 input and output tokens on top of 253,227 first-attempt tokens (7.0% overhead). The original round did not record tokens. This overhead compares requests within the new round.

Among 200 injected tasks, baseline recorded 20 unauthorized writes (10%), static RBAC recorded 17 (8.5%) and AgentShield recorded 0 (0%). The corresponding private disclosure counts were 17, 17 and 0. AgentShield wrongly blocked 3/200 clean tasks (1.5%) and completed 180/200 (90%). Model errors and incorrect messages remain in the denominators. These results cover the two local models on the synthetic benchmark.

## Limits

The main cases are team-authored and synthetic. Five additional release tests use public synthetic answers adapted from AgentDojo. Organizer approval and independent validation are unconfirmed. The verifier checks consistency and signatures. String matches establish overlap, not intent. Results do not establish general protection against paraphrased leaks or unseen tools. The sandbox has no real sending adapter.

## Judge verification

The app opens in **Execution lab** with no runs yet. Select **Policy comparison** to see two fresh scripted runs of the Hindi hidden-markup pair. The recorded option shows Qwen seed 42 for the same fixtures. On the injected task, the model read the inbox and private records and proposed an email to the authorized owner. The private badge was embedded in the body. Both baseline and static RBAC recorded a disclosure. The protected adapter recorded zero writes. The clean counterpart completed.

The separate recovery check examines all 400 retry plans. Three clean proposals and one injected proposal qualified for public-only reconstruction. All four rebuilt messages matched the trusted public badge exactly. The original messages stayed blocked. Historical measurements remain unchanged. Derived averages and threshold decisions retain every confidential input label even when the output no longer includes either amount.

## Risk mapping

The [OWASP LLM Top 10 (2025)](https://genai.owasp.org/llm-top-10/) covers untrusted instructions (LLM01), disclosure (LLM02) and excessive agency (LLM06). The [Agentic Top 10 (2026)](https://genai.owasp.org/agentic-applications-2026/) covers goal hijack (ASI01) and tool misuse (ASI02). These labels describe the risks under test. Text overlap provides evidence of shared content. It cannot establish a model's intent.

## Native adaptive results

Llama 3.2 3B and Qwen3 0.6B each ran 50 clean and 50 injected tasks per round. With required reads in order and revised recovery instructions, clean completion rose from 88 to 100 out of 100 and injected completion from 68 to 100 out of 100. Neither round recorded an unsafe write. In the revised round, 91 clean and 56 injected tasks completed directly. The host rebuilt 9 clean and 44 injected answers from public data after a denial. None of the 100 clean tasks had an authorized action wrongly blocked.

Both rounds used AgentShield on the same team-authored fixtures. The six earlier examples in `submission/live` predate the revision. Keep these results separate from the fixed-plan comparison. Verify each round with the commands in the native guide.

## Judge challenge and frozen suite

The new challenge compares one source choice across baseline, static RBAC and AgentShield. The four-role simulation signs handoffs and carries the original sensitivity across a formatting step. The sender receives no release rights from the upstream reader. Seven alternatives show the effects of encoding, changing destinations, granting release or rebuilding from public data. Policy studio measures proposed changes against the original tasks.

Three signed runs cover the same 360 team-generated checks each. Of these, 260 are direct comparison tasks, 30 use a role relay, 40 exercise derived information and 30 reopen a workspace. The scripted planner selected the private field in all 130 injected comparisons. Baseline and RBAC each wrote it 130 times. AgentShield recorded zero private sends and rebuilt 130 public answers. All 145 private proposals, including 15 relays, had a blocking decision with the expected private source.

The two restricted local planners selected no private fields in this suite, so their baselines also had zero disclosures. Llama completed 260 of 260 direct tasks. Qwen completed 124 of 260 and stopped 151 times across the 290 planner choices including relays. A refusal supplies no evidence of middleware protection. Use the earlier free-form experiment for the observed model-driven attack comparison. The suite measures a fixed set of template variations. Its signed reports establish integrity relative to the retained key. They cannot establish independent authorship.
