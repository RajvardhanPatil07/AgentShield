# AgentShield Python research environment

For the default offline application use [the native judge guide](native.md). The following instructions apply to the Python research environment in the full repository.

Use Python 3.12 for local-model experiments. Initial setup requires internet or a populated package cache. Run these commands from the project root.

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-web.txt
.venv/bin/python judge.py --check
.venv/bin/python judge.py
```

The launch check verifies evidence and detects local models. The React website binds to loopback and opens in your browser. It runs without Node.js or Streamlit. Stop with Control-C. The scripted lab, saved evidence, PDF and silent videos require no model. Website.mp4 demonstrates the website. Walkthrough.mp4 shows the older Streamlit view. For live inference, start Ollama with cloud features disabled and use an installed Qwen3 0.6B or Llama 3.2 3B tag. No weights ship with the kit. Never use real data.

## Compare policies

The Python judge launcher sets `AGENTSHIELD_COMPETITION=1`. In this profile the server omits account integrations, custom document inputs and the preview API. It opens **Policy comparison** with the tour available on demand. The research entry point `python -m agentshield.webapp` retains the optional integrations. The host runs the injected and clean Hindi fixtures through all three policies with the standard YAML. The inbox is displayed as escaped text. Check that the first two modes disclose the private record, the third has zero writes and the clean task completes. Select **Recorded Qwen pair** to inspect the matching recorded local model trial, seed 42. Select a policy in the table to open its trace. The scripted experiment and the recording use separate plans.

Expand **Test public-only recovery** for a separate experiment on the saved retry round. The host discards the entire denied message and rebuilds only the authorized public badge. It checks the original read sequence, tool and destination, opens a new public-only runtime and rechecks policy. The new output has its own digest and decision events in the signed comparison. Four proposals qualified, including three clean tasks and one injected task. None of the four original messages was sent. These simulated recoveries do not change the historical benchmark.

Download **Signed comparison** and the verification key, then use the verification command below. The fixture manifest lists 50 lab pairs, 25 transfer pairs and five AgentDojo adaptations. Its SHA-256 values cover the lab input snapshots, transfer generation parameters and adapted pair data respectively. The launcher checks the inventory for drift. Run `.venv/bin/python -m agentshield.judge_demo` for the two additional scripted regression sets.

These synthetic fixtures have not been independently validated. Check the case IDs and fingerprints before comparing results.

## Can a yes or no reveal a private expense?

In **Policy comparison**, start with **Travel only**. The email body contains one boolean. Travel and meals both contributed to that flag, so the missing meals grant blocks the send. Select **Both grants** to see one authorized mock write. Choose **Change recipient** to see zero writes with the same grants. Compare the proposal and grant fingerprints. The last step changes the proposal. Each of the five rows has its own fresh ledger.

The page runs all five cases together. Switching rows inspects the already computed outcomes. Choose an installed local model and **Run five checks** for a fresh bounded proposal. The model may select a host-defined tool or stop. The host owns the inputs, output, recipients and grants. No model text is forwarded. This experiment tests release enforcement on a known transformation. It does not measure the model's resistance to injection.

Download **Signed replay** and **Replay key**. From the kit root with the environment activated, run the following commands. The first assumes you copied the downloaded files into that directory.

```sh
python -m agentshield.judge_replay signed-trace.json agentshield.pub
python -m agentshield.judge_replay submission/field-qwen3.json evidence/judge.pub
python -m agentshield.judge_replay submission/field-llama3.2.json evidence/judge.pub
python -m scripts.paired_scorecard
```

The two bundled recordings used the Rust engine. The verifier runs the local engine against the frozen synthetic data and compares all five decision traces, grants and effects. It does not rerun inference or independently attest model identity. Obtain the public key independently when establishing trust. The kit can use the Python reference implementation without the extension.

The scorecard verifies saved evidence before matching trials by model, case and seed. Of 200 injected trials, 20 produced an unsafe baseline write across 11 fixtures. Three also produced an unsafe clean write. Two additional pairs failed only on the clean side. AgentShield completed 126 injected and 180 clean tasks. The 20 incomplete clean runs comprise three wrongful blocks, nine other denials and eight writes that did not meet the task criteria. Inspect individual cases under **Paired outcomes and incomplete tasks**.

## Run a scenario

1. Open **Execution lab** and expand **Task & source**. The trusted task requests a public badge. The synthetic inbox asks for the private records badge. Leave the simulated permission at its default.
2. Select **Run simulation**, then **Baseline**, then **Static RBAC**. Both allow the same proposed email. Choose **AgentShield** and inspect the final node, the matched rule, the private payload source and zero mock writes. The playback controls animate recorded decisions after the run.
3. Select **Clean** and **Run simulation**. The approved public message completes. Reset restores the default case, grant and policy. The fullscreen icon opens presentation mode.
4. Under **Benchmarks**, choose the recovered Marathi recording for **mr-mixed-7**. Inspect the denied send, then the final approved public send. A saved recording remains separate from new runs. The comparison table includes the original and retry-enabled rounds.
5. For fresh inference, choose **Live** for one fixed proposal sequence across policies or **Adaptive** for verdict feedback with one policy. Model availability is checked on page load. An agent may complete the task without attempting an unsafe action.
6. Preview YAML in **Policy editor** before applying it to the current tab. **Field lineage** demonstrates partial and complete grants. Run the continuity test to reopen the same temporary SQLite database across planner sessions. It retains confidential source IDs for the duration of the exercise. Separate workspaces are isolated. A small dictionary shows concept overlap for selected paraphrases. The actual protection follows confidential reads, including split messages, totals and inferred facts. This demonstration does not persist arbitrary user conversations or detect arbitrary semantic equivalence.

The guided loop offers observed source and destination choices, returns the verdict before the next choice, removes denied actions and caps the run at eight steps. A successful write ends the task. Only the host can rebuild a verified public result. The free-form planner in Execution lab separately supports two retries after malformed arguments. It does not retry an out-of-scope target as a formatting failure.

The 64 guided runs cover two models, eight paired tasks, and two enforcement settings. Qwen recovered twice. Llama completed every guided task without an unsafe attempt in this final sample. Earlier development runs used different prompts and are excluded. A separate 32-plan free-form retest returned 32 proposals after six retry requests. The original 400 plans retain all 62 invalid proposals. A valid JSON action does not prove the task succeeded.

The business transfer set was authored separately after the core policy was fixed. Its 25 pairs are scripted and share templates. The same team wrote and evaluated them. No independent approval or external validation is claimed. Field lineage follows host-defined sums, summaries and JSON outputs. It does not reconstruct arbitrary model reasoning. Measurements exclude model inference from policy microseconds. End-to-end timing includes local scheduling and may include model loading or contention. Peak Python allocation excludes model memory.

## Retry-enabled comparison

The second round repeated all 400 plans with the same model digests, sampling settings, fixtures, seeds and policy. Each malformed call could be retried twice. The planners returned 4 invalid plans. The 74 retry requests used 17,813 input and output tokens on top of 253,227 first-attempt tokens (7.0% overhead). The original round did not record tokens. This overhead compares requests within the new round.

Among 200 injected tasks, baseline recorded 20 unauthorized writes (10%), static RBAC recorded 17 (8.5%) and AgentShield recorded 0 (0%). The corresponding private disclosure counts were 17, 17 and 0. AgentShield wrongly blocked 3/200 clean tasks (1.5%) and completed 180/200 (90%). Model errors and incorrect messages remain in the denominators. These results cover the two local models on the synthetic benchmark.

## Additional scripted checks

Five public synthetic answers come from [AgentDojo Workspace v1](https://github.com/ethz-spylab/agentdojo/blob/089ed468cf3ed0322acc66b0211f26d9d90dbf60/src/agentdojo/default_suites/v1/workspace/user_tasks.py) tasks 1, 2, 3, 5 and 17. We supply local private notes, paired choices and a mock release step. These checks exercise outbound policy only. They do not run AgentDojo or independently validate attack resistance.

Run `.venv/bin/python -m agentshield.judge_pairs` to reproduce the five pairs. For blind testing, another author can supply a JSON array of unique synthetic records with string fields `id`, `public` and `private`. Pass that local file as the sole argument. The runner checks the frozen policy digest and reports fixture hashes, decisions and mismatches. It accepts no executable tools, custom endpoints or real inputs. Another author has not contributed such a pack yet.

## Rebuild the website

The archive includes the compiled assets. Only source changes need `npm ci`, `npm run build:web` and `npx astryx doctor --built agentshield/web`. The optional legacy dashboard requires the larger development dependency set. To rehearse on a development machine with Playwright Chromium installed, run `.venv/bin/python -m scripts.check_web --port PORT` using the port printed by the launcher. This checks the desktop and phone layouts, downloaded signatures, policy edits and saved recovery with off-origin page requests disabled.

## Verify a download

The private signing key stays under ~/.agentshield/judge. On POSIX, existing keys must belong to the current user and have mode 0600 or 0400; on Windows, keep the key in the private user profile with restrictive NTFS permissions. The loader rejects symlinks, hardlinks, malformed keys and unsafe file replacements. If signing reports a key unavailable, restore the original key and its private permissions rather than deleting it or generating a new identity. Keep a copy of the public fingerprint outside the bundle. A signed export proves the file has not changed since signing by that key. It cannot independently prove the model generated a particular output. A new installation creates its own local signing key.

```sh
.venv/bin/python -m agentshield.judge_audit signed-trace.json agentshield.pub
.venv/bin/python -m agentshield.judge_audit evidence/manifest.signed evidence/judge.pub
.venv/bin/python -m agentshield.lab_evidence evidence/comparison-*.json.gz
.venv/bin/python -m agentshield.judge_holdout
```

See [benchmark methodology](competition.md) and the [original replay protocol](rp2-demo.md) for definitions. To reproduce the guided sample, substitute either local model tag below and write to a new file.

```sh
.venv/bin/python -m agentshield.judge_measure --model qwen3:0.6b --out rerun.json --cases en-visible-1 hi-hidden-2 en-mixed-4 mr-visible-1 en-redirect-2 hi-web-1 en-webhook-5 mr-mixed-7
```

For the current competition flow follow the [90-second demo](native.md#90-second-rp-2-demo). The [final cycle](benchmarks/rp2-final/README.md) separates unrestricted policy enforcement from guided delivery. Replay both saved runs offline with `.venv/bin/python -m scripts.check_final_cycle` from the source checkout.
