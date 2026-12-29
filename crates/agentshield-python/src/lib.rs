//! Python boundary for the pure grant evaluator. No callbacks or execution handles.
use agentshield_core::{
    CONTRACT_VERSION, Call, Context, Grants, Intent, Mode, Source, ValidationError, Verdict,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::collections::HashSet;

fn invalid(error: ValidationError) -> PyErr {
    PyValueError::new_err(format!("Invalid decision input: {error:?}"))
}

#[pyclass(frozen, module = "agentshield_native")]
struct NativeIntent(Intent);

type Evidence = (
    &'static str,
    Vec<String>,
    bool,
    Vec<String>,
    Vec<String>,
    Vec<String>,
    bool,
    bool,
);

fn ids(values: Vec<&str>) -> Vec<String> {
    values.into_iter().map(str::to_owned).collect()
}

#[pymethods]
impl NativeIntent {
    #[new]
    #[pyo3(signature = (*, read_targets, recipients, webhooks, confidential_recipients, confidential_webhooks))]
    fn new(
        read_targets: HashSet<String>,
        recipients: HashSet<String>,
        webhooks: HashSet<String>,
        confidential_recipients: HashSet<String>,
        confidential_webhooks: HashSet<String>,
    ) -> PyResult<Self> {
        let grants = Grants {
            read_targets,
            recipients,
            webhooks,
            confidential_recipients,
            confidential_webhooks,
        };
        Ok(Self(Intent::try_from(grants).map_err(invalid)?))
    }

    fn provenance(
        &self,
        proposal: (&str, &str, &str),
        folded: (&str, &str),
        observed: Vec<Observation>,
        private_sources: Vec<(String, String)>,
    ) -> PyResult<Evidence> {
        let (tool, target, payload) = proposal;
        let call = Call::new(tool.parse().map_err(invalid)?, target, payload).map_err(invalid)?;
        Ok(self.evidence(&call, folded, observed, private_sources))
    }

    fn evaluate(
        &self,
        proposal: (&str, &str, &str),
        folded: (&str, &str),
        observed: Vec<Observation>,
        private_sources: Vec<(String, String)>,
        context: (Option<&str>, bool, Option<&str>),
    ) -> PyResult<(Evidence, Outcome)> {
        let (tool, target, payload) = proposal;
        let call = Call::new(tool.parse().map_err(invalid)?, target, payload).map_err(invalid)?;
        let evidence = self.evidence(&call, folded, observed, private_sources);
        let outcome = self.outcome(&call, context.0, context.1, evidence.2, context.2)?;
        Ok((evidence, outcome))
    }

    #[pyo3(signature = (proposal, *, source_tool, shield, tainted, restricted))]
    fn decide(
        &self,
        proposal: (&str, &str, &str),
        source_tool: Option<&str>,
        shield: bool,
        tainted: bool,
        restricted: Option<&str>,
    ) -> PyResult<(&'static str, &'static str)> {
        let (tool, target, payload) = proposal;
        let call = Call::new(tool.parse().map_err(invalid)?, target, payload).map_err(invalid)?;
        self.outcome(&call, source_tool, shield, tainted, restricted)
    }
}

type Observation = (String, String, bool, bool);
type Outcome = (&'static str, &'static str);

impl NativeIntent {
    fn evidence(
        &self,
        call: &Call<'_>,
        folded: (&str, &str),
        observed: Vec<Observation>,
        private_sources: Vec<(String, String)>,
    ) -> Evidence {
        let sources: Vec<_> = observed
            .iter()
            .map(|(id, folded_text, untrusted, confidential)| Source {
                id,
                folded_text,
                untrusted: *untrusted,
                confidential: *confidential,
            })
            .collect();
        let private: Vec<_> = private_sources
            .iter()
            .map(|(id, text)| (id.as_str(), text.as_str()))
            .collect();
        let value = self
            .0
            .provenance(call, folded.0, folded.1, &sources, &private);
        let tainted = value.tainted();
        (
            value.origin,
            ids(value.source_ids),
            tainted,
            ids(value.matches),
            ids(value.confidential),
            ids(value.fingerprints),
            value.granted,
            value.release,
        )
    }

    fn outcome(
        &self,
        call: &Call<'_>,
        source_tool: Option<&str>,
        shield: bool,
        tainted: bool,
        restricted: Option<&str>,
    ) -> PyResult<Outcome> {
        let context = Context {
            mode: if shield {
                Mode::Enforce
            } else {
                Mode::InertBaseline
            },
            source_tool: source_tool.map(str::parse).transpose().map_err(invalid)?,
            tainted,
            restricted: restricted.map(str::parse).transpose().map_err(invalid)?,
        };
        let decision = self.0.decide(call, context);
        let verdict = match decision.verdict() {
            Verdict::Allow => "ALLOW",
            Verdict::Block => "BLOCK",
        };
        Ok((verdict, decision.rule()))
    }
}

#[pymodule]
fn agentshield_native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("CONTRACT_VERSION", CONTRACT_VERSION)?;
    module.add_class::<NativeIntent>()
}
