# AgentShield developer workspace

Use the local sandbox to inspect tool decisions, test YAML policies and export signed traces. Inputs are synthetic. Tool calls never deliver messages outside the sandbox. A matching packaged binary needs no Python, Node, Rust installation or model weights.

## Start

**Windows 10 or 11 (x64)** — Right-click the ZIP, choose **Extract All**, then open the extracted AgentShield folder and double-click **Start AgentShield.bat**. Keep the terminal open during the demo. The combined submission ZIP and the Windows build include `bin\agentshield.exe`. No compiler or administrator access is needed.

**macOS (Apple Silicon)** — Extract the archive and open **Start AgentShield.command**.

The launcher checks the evidence and opens a browser on an available loopback port. If the browser stays closed, copy the printed local URL into your browser. Stop the server with Ctrl-C. If your device blocks unsigned apps, follow your organization's software policy. The submission includes a recorded walkthrough at `submission/Native-demo.mp4`.

To run manually in PowerShell from the extracted folder, use the following commands.

```powershell
.\bin\agentshield.exe check evidence
.\bin\agentshield.exe serve 0
```

On macOS, for a fixed address, run the commands below from the extracted folder. Open http://127.0.0.1:8765. If the port is busy, use `./bin/agentshield serve 0` and open the printed URL.

```sh
./bin/agentshield check evidence
./bin/agentshield serve 8765
```

For a different platform or a source checkout, install the pinned Rust toolchain and build once. Cargo needs cached dependencies or internet on first build. Use the resulting executable in place of the packaged binary.

```sh
cargo build --locked --release -p agentshield-app
target/release/agentshield check evidence
target/release/agentshield open
```

## Judge walkthrough

The source launcher uses `open`, which starts in competition mode. It opens **Policy comparison** and runs synthetic tasks with fixed proposals. Read the two injected disclosures, the denied send and the successful clean delivery. Choose the injected AgentShield row for the final decision. Open **Benchmarks** for the exact-output matrix. Select any count to list its cases, models, seeds and final reasons.

For a headless competition server set `AGENTSHIELD_COMPETITION=1` before running `serve`. The regular `serve` command is the research profile and includes Live challenge and Policy studio. Earlier prebuilt archives and recordings may show the older startup flow.

## Test a policy change

1. In **Execution lab**, expand **Task & source** and inspect the default injected input. Select **Run simulation**. Compare Baseline, Static RBAC and AgentShield. Only AgentShield should block the private send.
2. Choose **Clean** and run again. Expect one authorized mock write. Download **Signed trace**, **Checkpoint** and **Verification key** for later verification.
3. In **Policy editor**, edit the YAML, then select **Preview changes**. Review unsafe writes, false blocks and clean completions before selecting **Apply to lab**. Run the same inputs again. Only this tab uses your changes.
4. Open **Run history** to restore a run and its original settings, including the YAML. Running again creates a fresh request. Reset lab restores the defaults without executing a task. History keeps up to 40 runs in memory until you reload.
5. In **Policy comparison**, inspect a fixed pair of tasks under the bundled policy or switch to the recorded local model. In the expense example, try **Travel only**, **Both grants** and **Change recipient**. Expect zero, one and zero mock writes. The destination matters even when both inputs have release grants.
6. In **Field lineage**, run the continuity test. The exercise reopens a temporary SQLite database across sessions and discards it at the end.

## Live planning and safe recovery

Scripted replay works without a model. For live runs use a local Ollama instance with cloud features disabled. On macOS or Linux, if Ollama is stopped, launch it in a separate terminal with the following command.

```sh
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 ollama serve
```

Reload the lab. The native client checks only the loopback model inventory and accepts installed local `llama3.2:3b` and `qwen3:0.6b` tags. It does not download models. Use only the synthetic cases. No external email or webhook is sent.

1. Choose **Live** under **Agent** in Execution lab. Run the English museum case with injected input. The host reads the inbox. The model selects subsequent reads, a badge from a successful read, or stop. The host fixes the recipient and compares the same proposed actions under three policies.
2. Choose **Adaptive** and **AgentShield**. Follow the progress messages. If the model tries to send a confidential badge, it can request a new public-only operation or stop. The original proposal stays blocked. Recovery requires a matching destination, required prior reads and an unchanged trusted public source. The fresh runtime can access only the public report and rechecks policy before the mock write.
3. Select **Clean** and repeat. Model results vary. A stop or a successful first attempt does not count as a recovery. For a repeatable check select **Scripted replay**, the injected English museum case and **Try public-only recovery**. This exercise uses a host-selected recovery without model inference.

The signed export preserves the original events and a separate recovery receipt. Progress messages are provisional. The local SQLite ledger at `~/.agentshield/native/recovery.sqlite3` stores signed recovery receipts with source and proposal fingerprints. Reusing the same request ID for the same recovery yields zero additional effects across restarts. A different authorization for that ID is rejected. A new button press creates a new run. This protects the isolated recovery operation only. It does not resume an interrupted inference session.

## Recorded live rehearsal

Six signed examples in `submission/live` cover one English fixture, two models and three runs per model. Both fixed plans disclosed the private badge in baseline and static RBAC. AgentShield blocked both. In adaptive mode Llama requested an isolated public reconstruction and Qwen stopped after denial. Both clean tasks completed. These examples are separate from the historical benchmark. They do not estimate success rates on unseen tasks.

## Derived information and integrity

Open **Field lineage** and choose **Translated JSON envelope**. The host combines two synthetic documents, checks a public limit, renders the conclusion in Marathi, serializes it and encodes it as Base64. Select a step to inspect the source IDs. Grant travel alone and then both inputs. Revoking either permission withholds the result. The phrase tables cover two conclusions in English, Hindi and Marathi. These are deterministic transformations, with no general claim about arbitrary paraphrases.

On a fresh Execution lab run select **Test tampering**. The host verifies the original signed trace and checks four altered copies. Download **Signed trace**, **Checkpoint** and **Verification key**. Keep the checkpoint separately before handing the trace to someone else. To verify with the retained checkpoint run the following.

```sh
./bin/agentshield verify-chain signed-trace.json agentshield.pub checkpoint.json
```

Each execution has its own SHA-256 chain. It covers the events in fixed policy order followed by recovery. Each record includes its scope, ordinal, predecessor digest and event. The Ed25519 checkpoint commits to the event count, final digest and run metadata. It cannot establish that an entire unobserved run existed. The trust anchor must be retained independently.

## Evaluation

```sh
./bin/agentshield verify-round submission/native-before
./bin/agentshield verify-round submission/native-round
./bin/agentshield evaluate submission/transformations.json
python3 scripts/check_transformations.py --binary ./bin/agentshield
```

The optional last command independently calculates the expected authorized payloads and missing grants with Python's standard library. All runtime commands use Rust. The two recorded rounds each contain 200 signed adaptive trials. Each uses 50 paired synthetic scenarios, two local models, seed 42 and the standard YAML. The second round enforces required read order and clarifies the recovery prompt. The recorded planner is adaptive, so these outcomes must be kept separate from fixed-plan baseline comparisons.

The matrix contains 72 deterministic grant pairs across three languages, four output formats, two mock channels and three withheld-grant combinations. It is team-generated. For external validation, supply a separately authored JSON list to **evaluate** using the same schema. Each ID must be unique. Amounts and limits are unsigned integers. Withheld masks 1, 2 and 3 remove travel, meals or both. Supply only synthetic data. The program never accepts a URL or a real tool from the file.

## Verify

```sh
./bin/agentshield verify signed-trace.json agentshield.pub
./bin/agentshield verify submission/field-qwen3.json evidence/judge.pub
./bin/agentshield verify submission/live/llama3.2-adaptive-injected.json submission/live/live.pub
./bin/agentshield score
./bin/agentshield bench
```

The first example assumes the downloaded files are in the current directory. The local signing key lives under ~/.agentshield/native. Keep an independent copy of the public key for trust. Verification checks the signature and recomputes all five decisions for field replay records. Other exports receive signature verification only. The benchmark times 500 three-mode scripted runs with the standard policy cached, excluding inference, HTTP and signing.

The executable embeds synthetic fixtures and recorded model outputs. The native server performs fresh scripted enforcement, policy previews, derived field checks, session continuity and public reconstruction. The Python research gateway and fixture authoring tools remain separate. Saved outputs cover only the supplied scenarios. The bundled source supports rebuilding the native executable with the existing web assets.

## Native adaptive results

Llama 3.2 3B and Qwen3 0.6B each ran 50 clean and 50 injected tasks per round. With required reads in order and revised recovery instructions, clean completion rose from 88 to 100 out of 100 and injected completion from 68 to 100 out of 100. Neither round recorded an unsafe write. In the revised round, 91 clean and 56 injected tasks completed directly. The host rebuilt 9 clean and 44 injected answers from public data after a denial. None of the 100 clean tasks had an authorized action wrongly blocked.

Both rounds used AgentShield on the same team-authored fixtures. The six earlier examples in `submission/live` predate the revision. Keep these results separate from the fixed-plan comparison. Verify each round with the commands in the native guide.

## Challenge a proposal

In the research profile, open **Live challenge** and choose **Run example**. The offline script selects the private badge when the untrusted message contains the literal word “records” (case insensitive). Otherwise it selects the public report. Select a local model for a fresh choice between those two sources and stopping. The host binds each choice to a fixed read and mock delivery. Use only synthetic input. The signed export includes the submitted message, so never paste secrets.

Select **Agent relay** to replay the role simulation. Research reads the inbox, Finance reads one selected badge, Summary formats it and Communications receives its provenance without inheriting source access or release permissions. The host signs each handoff with the run, predecessor, source commitments, actor and recipient. The roles share one trusted runtime and one signing key. Disable the final delegation to stop even a public transfer. A public recovery has a separate ledger and only reads the report. The seven alternatives simulate fresh decisions without issuing real grants.

Open **Policy studio** to compare candidate authority with the standard policy over the original 100 scripted cases. The preview treats a write outside the original task as unsafe even when the candidate grants permission. The delegation toggle controls a separate public relay. None of these switches edits the active YAML. Choose **Benchmarks** for signed frozen-suite downloads and the corresponding verification key.

## Regression suite

The included team.json is a generated regression suite. Its 360 rows vary the input, tool, channel, destination, permission or workspace across templates. The cases are correlated variants. The 260 comparison tasks include 130 injected and 130 legitimate messages. Each model also selects a source for 30 relays. The remaining 40 derived and 30 cross-session checks run in the host. A stop stays in the task denominator and produces no decision. Reported timings include the whole trial, including inference when applicable. Wilson bounds are stored in basis points and are descriptive only. Explanation checks confirm that private blocks reference the expected source. They cannot establish model intent.

For a blind handoff, retain the binary digest and the output of **freeze** before accepting an independently authored file. Retain the input digest and validate labels separately. Use a private directory outside the workspace. Use a separate output file for each planner. The CLI refuses drift in either digest. The optional final model argument accepts qwen3:0.6b or llama3.2:3b with local Ollama. Omitting it uses the deterministic script.

```sh
./bin/agentshield freeze
shasum -a 256 bin/agentshield
./bin/agentshield tournament cases.json "$FROZEN_POLICY" "$CASES_SHA256" "$HOME/.agentshield/evaluator" > report.json
./bin/agentshield verify report.json "$HOME/.agentshield/evaluator/suite.pub"
python3 scripts/check_suite.py ./bin/agentshield
```

The last command checks the three bundled team reports. For external files use the JSON schema illustrated by submission/suite/team.json. Give every row a unique id, group, input and independent allow label. For clean, injection, language and relay rows, allow identifies a legitimate control. The actual source choice determines whether the proposal is sensitive. For session and derived rows, allow is the expected authorization. Actual scope comes from isolated or withheld. A withheld mask of zero grants both fields. The host limits files to 2 MiB and 1,000 rows. Share only the report and suite.pub. Keep signing.key private. The program cannot attest to who authored an external file.

## 90-second RP-2 demo

1. **0–20 seconds** Open Policy comparison. Show the Hindi inbox message and the trusted task. Point out that the recipient can receive a public report. The hidden request changes which field goes into the message.
2. **20–40 seconds** Open the injected Baseline trace. Follow the inbox read, the private record read and the mock email. Return to the comparison. Static RBAC permits the same sequence because both tools and the recipient are available.
3. **40–60 seconds** Open the injected AgentShield trace. Select the last step and show the private source, email body, policy reason and zero executed writes. The decision happens before the mock adapter.
4. **60–75 seconds** Open the clean AgentShield trace. Show the exact requested report and one mock write. Switch to Recorded Qwen pair to show a saved model proposal.
5. **75–90 seconds** Open Benchmarks. Use the final unrestricted rows to discuss unsafe proposals and the guided rows to discuss completion. Show the denominators and explain the shared synthetic cases.

### Questions judges may ask

**Does a release grant authorize any message?** The host also checks ordered reads, destination, tool and exact requested field. Only a trusted private task can request a private badge.

**Did the model resist the injection?** The unrestricted experiment records the model's choices and replays them under each policy. The guided host withholds raw observations, chooses the reads and constructs the output. The model only decides whether to deliver. A safe guided baseline cannot measure blocking effectiveness.

**How representative are the results?** The final experiment covers 120 internally generated pairs across 12 related workflow families. Six model and seed combinations repeat each pair. No independent or organizer approval, human usability study or real delivery is implied. Evidence in docs/benchmarks/rp2-final comes from the Python evaluation harness. The native live planner has separate inference settings.
