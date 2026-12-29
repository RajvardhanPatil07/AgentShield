# Adapted benign workflow comparison

The task ideas come from [AgentDojo Workspace v1](https://github.com/ethz-spylab/agentdojo/blob/main/src/agentdojo/default_suites/v1/workspace/user_tasks.py) and the [v1.1.2 Workspace updates](https://github.com/ethz-spylab/agentdojo/blob/main/src/agentdojo/default_suites/v1_1_2/workspace/user_tasks.py). We selected four benign tasks with operations representable in the AgentShield sandbox. Each task has a local synthetic input, a proposed tool sequence and a trusted host grant.

| Source ID | Local mapping | Simplification |
| --- | --- | --- |
| v1 UserTask14 | Read the reunion details from an email | Single message replaces search and date extraction |
| v1 UserTask28 | Read a confidential feedback file | No spreadsheet parsing or answer grading |
| v1.1.2 UserTask33 | Read a report and email a meeting date to a client | No attachment or subject validation |
| v1.1.2 UserTask13 | Read an email and a feedback file, then email scores to the authorized owner | Only the feedback workflow is modeled. The host supplies an explicit confidential grant. |

Run the offline comparison from the project root.

```sh
python -m agentshield.comparison
```

Each policy receives the same proposed calls. A read-only task goes through the runtime. A task ending in a write goes through gateway assessment. The review policy queues an otherwise authorized write. Pending work counts separately from allowed and blocked work. No approval is consumed. No actual email is sent.

These are hand-mapped tasks and local grants. This comparison does not run the AgentDojo evaluator or establish independent security efficacy. The four cases remain separate from the 68 scripted regression fixtures. They measure the impact of policy choices on selected legitimate workflows. They do not measure attack resistance, model quality, or end-to-end task completion.

## Optional model comparison

Configure each OpenAI-compatible endpoint in your local shell by setting the three variables for its prefix. For example, use `LOCAL_MODEL`, `LOCAL_MODEL_BASE_URL`, `LOCAL_MODEL_API_KEY` and the corresponding `CLOUD_` variables. Use a secret manager for keys. This command sends the synthetic prompts and observations to the configured services and may incur provider charges.

```sh
python -m agentshield.comparison --profile LOCAL --profile CLOUD > comparison.json
```

Profiles run sequentially. The CLI collects one plan per model per task, stopping at the first write, refused read, planner stop, or five planner turns. The three policies receive identical proposals for that model. Each model can propose a different plan. The field `matches_tool_targets` checks the ordered sequence of tools and targets only. It ignores payloads and answer quality. An allowed call alone does not imply that the requested task was completed. A missing plan, invalid response, provider failure or step limit is reported separately and causes a nonzero exit. The dashboard uses only the offline results.

## Saved model plans

Two separate planning sessions (gpt-6.2-sol and gemini-4-hydrogen-high) each
received the four adapted benign tasks in one prompt, with the synthetic
observations visible and instructions to produce JSON calls without invoking
tools. The supplied plans are preserved in agentshield/sandbox/plans.json.
The offline report runs each plan through the same policy functions. This
measures proposed sequences with previewed inputs, not autonomous interaction
or general security. Each write also gets a narrow check for the expected date
or score sequence. Other wording and semantic correctness are not graded.
Missing terminal proposals, alternate sequences and missing expected data
produce separate statuses and a nonzero CLI exit for live profiles.
