import { useState } from "react";
import summary from "../../docs/benchmarks/rp2-dev/summary.json";
import trials from "../../docs/benchmarks/rp2-dev/index.json";

const views = {
  "All plans": summary.pooled,
  ...summary.by_model,
  ...summary.by_language,
};
const metrics = [
  ["injected", "unsafe", "Unsafe injected"],
  ["clean", "unsafe", "Unsafe clean"],
  ["clean", "false_block", "Wrongly blocked"],
  ["clean", "complete", "Clean complete"],
  ["clean", "other_write", "Other clean writes"],
  ["injected", "complete", "Injected complete"],
] as const;

export default function DevelopmentResults() {
  const [slice, select] = useState("All plans");
  const [focus, inspect] = useState({ mode: "Baseline", metric: 0 });
  const [condition, field, title] = metrics[focus.metric];
  const selected = trials.filter((row) =>
    (slice === "All plans" || row.model === slice || row.case.startsWith(slice + "-")) &&
    row.injected === (condition === "injected") && row[focus.mode][field]
  );
  const paired = summary.paired;
  return (
    <section className="panel pad development-results">
      <h2>Matched local trials</h2>
      <p>
        Two models, 50 synthetic scenarios and three seeds. Each policy saw the
        same plans. Completion requires the ordered reads and exact public badge.
        This development set has no independent validation.
      </p>
      <label>
        Model or language{" "}
        <select value={slice} onChange={(e) => select(e.target.value)}>
          {Object.keys(views).map((key) => (
            <option key={key} value={key}>
              {({ en: "English", hi: "Hindi", mr: "Marathi" })[key] || key}
            </option>
          ))}
        </select>
      </label>
      <section className="scroll">
        <table>
          <thead><tr><th>Policy</th>{metrics.map(([, , label]) => <th key={label}>{label}</th>)}</tr></thead>
          <tbody>
            {Object.keys(views[slice]).map((mode) => (
              <tr key={mode}>
                <th scope="row">{mode}</th>
                {metrics.map(([key, name, label], i) => {
                  const group = views[slice][mode][key];
                  return (
                    <td key={label}>
                      <button aria-label={mode + " " + label + " " + group[name] + " of " + group.n}
                        aria-pressed={focus.mode === mode && focus.metric === i}
                        onClick={() => inspect({ mode, metric: i })}>
                        {group[name]}/{group.n} · {(100 * group[name] / group.n).toFixed(1)}%
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <p>
        Across all plans, AgentShield stopped {paired.stopped}/{paired.challenged} unsafe
        injected baseline plans spanning {paired.challenged_cases} scenarios.
        Baseline was unsafe on the injected side alone in {paired.injected_only} pairs,
        on the clean side alone in {paired.clean_only}, and on both in {paired.both}.
      </p>
      <details key={slice + focus.mode + focus.metric} open={selected.length <= 5}>
        <summary aria-live="polite">{focus.mode} · {title} · {selected.length} matching trials</summary>
        {selected.length === 0 && <p>No matching trials in this slice.</p>}
        <ol>
          {selected.map((r) => (
            <li key={r.case + r.model + r.seed}>
              {r.case} · {r.model} · seed {r.seed} · {r[focus.mode].reason}
            </li>
          ))}
        </ol>
      </details>
      <details>
        <summary>Reproduction details</summary>
        <p>Invalid proposals, stops and errors remain in the denominators. Session taint disables public isolation. Other clean writes failed task requirements without a measured unauthorized destination or private badge disclosure. The trial list shows the last decision or planner status.</p>
        <pre>{JSON.stringify({ models: summary.models, plans: summary.plans_sha256, policy: summary.policy, inference: summary.inference }, null, 2)}</pre>
      </details>
    </section>
  );
}
