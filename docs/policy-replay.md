# Policy Diff & Replay Lab

Open **Overview** in the local AgentShield workspace to compare two permission
configurations over the same built-in synthetic cases.

1. Set baseline A and candidate B independently. Each side has an allowed
   destination scope and a choice to require approval for otherwise allowed
   outbound proposals.
2. Compare candidate counts with the baseline counts. Use the **Changed** filter
   to find different verdicts, then expand a case to inspect both actual replay
   traces. Each trace shows the applied rule, synthetic source provenance,
   verdict and whether a step was simulated.
3. Select **Export JSON** to save the reproducible comparison.

For example, set A to *All task grants / Allow if safe* and B to *Owner email
only / Allow if safe*. In the built-in fixture suite, the partner email case
`benign-partner-0` changes from **ALLOW** under A to **BLOCK** under B with
the `permit_scope` rule. The original investigation is not substituted for
this policy-specific evidence.

## Reproduce in CI

Run the verifier on the exported artifact using the same package revision:

```sh
python -m agentshield.policy_replay agentshield-permission-preview.json
```

The command exits nonzero when the artifact is invalid, a replay verdict or
evidence changes, or the synthetic fixture set or policy version differs.
Review an intentional change and export a fresh artifact before updating your
regression baseline.

The compatible read-only endpoint is
`/workspace/preview?scope=owner&review=false&baseline_scope=all&baseline_review=false`.
Supported scopes are `all`, `owner`, `partner` and `webhook`. The
legacy `scope` and `review` parameters remain the candidate settings;
omitting the baseline parameters uses the original task-grant decisions without
an added operator review requirement. The baseline still enforces security
policy: it is not an unprotected agent.

The export contains fixture IDs, outcomes, rule explanations and a narrow
allowlist of synthetic provenance fields. It omits message bodies, destinations,
source text, credentials, and volatile timing data. No live permit changes,
database requests, model inference, or outbound effects are involved. This
comparison covers the bundled synthetic suite only, not independently generated
live-agent workflows.
