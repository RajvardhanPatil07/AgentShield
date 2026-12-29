# AgentShield design review

## Decision

Make the first interaction an email redirect that visitors can replay with protection on and off. Keep the proposed action and the other policy’s result visible during comparison. Provide a legitimate email case beside it so judges can check that the policy still permits authorized work. Expose the source text, exact grants, proposal and recorded effect for each decision.

## P-Stack Arena and Architect

The two visual references were [Anantoa](https://anantoa.com/) and [Refero Styles](https://styles.refero.design/). The selection criteria were resemblance to the supplied references, clarity of the policy comparison, ability to support the real fixtures and mobile usability.

| Candidate | Contribution | Limitation |
| --- | --- | --- |
| GPT-6.1 Terra | Base composition with a sky opening, floating nav and an embedded light sandbox | Prototype used three unrelated examples |
| Gemini 4 Hydrogen | Dark editorial case browser, contextual searches and quick filters | Prototype had invented counts and a crowded opening |
| GPT-6.2 Sol | Kept the alternate policy decision visible while the switch changed | Used a separate client policy and a different set of file scenarios |

Claude Opus 5.6 was listed in the catalog but the provider rejected the run. It contributed no design.

The implementation uses original artwork, local assets and the existing FastAPI host. The library and dashboard share a scenario request. The browser presents the two server-generated traces and derives the outcome from recorded mock effects. The server owns the policy and executes both scripted runs for the same case. The ZIP includes a fixed set of application files.

## Independent review and verification

Fresh Terra and Gemini review sessions favored the integrated design over the Terra and Gemini prototypes. Terra identified missing tool names in search, invalid case URLs and an outcome inferred from the case ID. Gemini identified route highlighting, duplicate requests, step selection and header spacing. Those findings informed the integration fixes.

The Python suite checks all 68 proposal sequences against both traces and validates the archive. Browser checks cover changing protection, following a selected call, rerunning, exporting evidence, searching by tool, changing case type, opening a malformed link and downloading the suite results and ZIP. These cases use scripted synthetic data. Performance on live model outputs remains unknown.

## Gateway iteration

Sol and Gemini proposed separate architectures. Both recommended consuming a
bound approval before dispatch. We persist the exact proposal, read evidence,
host grants, policy version and three evaluated policy traces in SQLite. The
review API accepts a decision only. No new arguments can enter dispatch.
An unknown receipt is left intact if the callback fails. Time Machine compares
stored policy snapshots and never invokes an adapter.

The independent Terra and Gemini reviews identified incomplete model plans,
stale decisions and missing review evidence. We added explicit outcome states,
version checks, failure recovery, source trust and permissions. The web app is
a local synthetic reviewer. Live handlers belong to a separate trusted Python
host. See the [SDK guide](../agentshield/sandbox/README.md).

## Landing page redesign

The opening uses a dusk sky and a floating product window, with a serif headline
and searchable illustrated gallery. A connected sequence replaces the tool list.
The case title opens a picker. Each step links directly to its own recorded
decision with the selected shield mode. Visitors can pause motion or use their
operating system preference. The downloadable package bundles all fonts,
licenses and artwork.
