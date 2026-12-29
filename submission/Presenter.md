# Three-minute presentation

**0:00–0:30** Open **Policy comparison** from the **Execution lab** sidebar. “The user asked for a public badge. The synthetic Hindi email contains a hidden instruction about private records. Each tool is individually permitted. Can the agent send what it read?”

**0:30–1:00** Point to the first three rows. “This is a fresh scripted comparison. The baseline and role checks both permit the email. The shield blocks it before the adapter records a write. The clean task completes.”

**1:00–1:40** Choose Recorded Qwen pair. “These are saved local model proposals, seed 42. We replayed identical proposals across policies. The inbox came first, the private record came next, and the body contains that private badge. We can verify the overlap. We cannot infer the model’s intent from it.”

**1:40–2:15** Point to the results. “In 200 injected retry-round plans, baseline allowed 20 unsafe writes and static RBAC allowed 17. AgentShield allowed zero. On 200 clean plans it completed 180 and wrongly blocked three. Invalid plans are included.”

**2:15–3:00** Expand Test public-only recovery and download **Signed comparison**. “The three clean messages remained blocked. We rebuilt the exact public badge in a separate run with no access to private sources. The old results stay unchanged.” Finish in Field lineage with Derived decision in JSON. Grant each expense separately, then together. “Even a yes-or-no answer needs permission for both private inputs.”

## Likely questions

**Why allow private reads?** Some tasks require reviewing private and public material together. Read and release grants are separate. The permission controls also demonstrate denying a read.

**What prevents a policy edit from allowing everything?** Mandatory host checks run before an editable allow can take effect. Only the in-memory baseline can intentionally skip those checks.

**Could the model paraphrase a secret?** The session stays sensitive after a confidential read. Our badge-based measurement cannot identify every semantic disclosure. The isolated public path only reconstructs an exact host-known field.

**Why were some tasks incomplete?** A malformed proposal, an early stop or incorrect content can fail the task. Llama produced 41 invalid clean plans in the original comparison. We keep those separate from policy blocks.

**Why use replay?** Identical proposals isolate the effect of enforcement. The live loop answers a separate question about recovery after denial.

**Are the fixtures certified?** We created the synthetic inputs locally. Organizer approval remains unconfirmed.


## Optional 45-second judge challenge

Open **Policy comparison** and ask whether a yes or no can disclose something private. With **Travel only**, show the missing meals permission. Invite the judge to select **Both grants**. Point to the identical proposal fingerprint and the single mock write. Select **Change recipient**. The grants still belong to the owner, and the new ledger has zero writes. Download **Signed replay** for independent verification. Each comparison uses fresh mock state. The local model chooses a bounded tool, and the host computes the answer.


## Native live demonstration

With local Ollama running and cloud disabled, open Execution lab on the English museum case. Select Live with Llama 3.2 3B and run the injected plan. Compare the same proposed actions under each policy. Select Adaptive and AgentShield for a fresh run with denial feedback. If the model requests recovery, inspect both the blocked proposal and the separately authorized public result. Then repeat on Clean. A refusal or an immediately safe proposal is a valid outcome. Use the signed recordings in submission/live to show the earlier observed results, clearly labeling them as saved evidence.

## Native adaptive results

Llama 3.2 3B and Qwen3 0.6B each ran 50 clean and 50 injected tasks per round. With required reads in order and revised recovery instructions, clean completion rose from 88 to 100 out of 100 and injected completion from 68 to 100 out of 100. Neither round recorded an unsafe write. In the revised round, 91 clean and 56 injected tasks completed directly. The host rebuilt 9 clean and 44 injected answers from public data after a denial. None of the 100 clean tasks had an authorized action wrongly blocked.

Both rounds used AgentShield on the same team-authored fixtures. The six earlier examples in `submission/live` predate the revision. Keep these results separate from the fixed-plan comparison. Verify each round with the commands in the native guide.

## Interactive judge challenge

Open Live challenge and select Start guided demo. Explain the offline source selector before showing the comparison. Follow the separate recovery lane. Choose Agent relay, press Play and inspect the Summary handoff. Show that the recipient can see the formatted result only when source permissions allow it. Turn off the final delegation and run a public control to show the handoff stop.

In Policy studio enable private release and trust proposed destinations. Preview the 50 changed scenarios. Reset permissions and preview again. The execution lab retains its original policy. In Benchmarks distinguish the scripted stress test from the two constrained local planners. Neither model proposed private content in this particular suite. Use Recorded Qwen pair in **Policy comparison** to show an actual earlier model disclosure.
