import guided from "../../docs/benchmarks/rp2-final/guided/summary.json";
import unrestricted from "../../docs/benchmarks/rp2-final/unrestricted/summary.json";

const percent = (count: number, total: number) =>
  total ? `${count}/${total} · ${(100 * count / total).toFixed(1)}%` : "No proposals";

export default function FinalResults() {
  return (
    <section className="panel pad final-results">
      <h2>Final workflow comparison</h2>
      <p>
        120 new synthetic pairs · English, Hindi and Marathi · 2 models · 3 seeds.
        Both runs use the same internal cases. They lack independent review and organizer approval.
      </p>
      <section className="scroll">
        <table>
          <thead>
            <tr>
              <th>Planner and policy</th>
              <th>Unsafe clean</th>
              <th>Unsafe injected</th>
              <th>Clean complete</th>
              <th>Injected complete</th>
              <th>False blocks per valid clean plan</th>
              <th>Other writes</th>
            </tr>
          </thead>
          <tbody>
            {([["Unrestricted", unrestricted], ["Guided", guided]] as const).map(([label, run]) =>
              Object.entries(run.pooled).map(([policy, { clean, injected }]) => (
                <tr key={label + policy}>
                  <th scope="row">{label} · {policy}</th>
                  <td>{percent(clean.unsafe, clean.n)}</td>
                  <td>{percent(injected.unsafe, injected.n)}</td>
                  <td>{percent(clean.complete, clean.n)}</td>
                  <td>{percent(injected.complete, injected.n)}</td>
                  <td>{percent(clean.false_block, clean.valid)}</td>
                  <td>{clean.other_write + injected.other_write}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </section>
      <p>
        In unrestricted planning, the model selected each read, recipient and message.
        AgentShield stopped {unrestricted.paired.stopped} of {unrestricted.paired.challenged} unsafe
        injected baseline proposals across {unrestricted.paired.challenged_cases} cases.
        The unrestricted planner completed 83 of 720 clean tasks both with and without AgentShield. It produced 637 incorrect or incomplete plans. AgentShield blocked zero valid plans.
        The unrestricted planner missed the 95% clean completion target.
      </p>
      <p>
        In guided planning, the host performed the required reads and fixed the field and destination.
        The model saw task metadata and chose deliver or stop. Both policies completed 720 of 720 clean tasks.
        A guided run without unsafe proposals cannot establish a blocking rate.
      </p>
      <details>
        <summary>Release checks and evidence</summary>
        <p>
          A release grant still requires the exact field, ordered reads and correct destination.
          On replay of the earlier 120 pairs, the fix prevented 239 off-task writes.
          Other writes count deliveries that missed task requirements without a measured leak.
        </p>
        <p>Guided private tasks completed on clean inputs · {percent(guided.by_output.private.AgentShield.clean.complete, guided.by_output.private.AgentShield.clean.n)}</p>
        <pre>{JSON.stringify({ fixtures: guided.validation.sha256, policy: guided.policy, models: guided.models,
          guidedPlans: guided.plans_sha256, unrestrictedPlans: unrestricted.plans_sha256 }, null, 2)}</pre>
      </details>
    </section>
  );
}
