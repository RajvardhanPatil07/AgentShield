//! The binding supplies Unicode case-folded text using its host's Unicode version.
//! Only exact, original targets participate in permission checks.
use super::{Call, Intent, Tool};
use std::collections::{BTreeSet, HashSet};

pub struct Source<'a> {
    pub id: &'a str,
    pub folded_text: &'a str,
    pub untrusted: bool,
    pub confidential: bool,
}

#[derive(Debug, PartialEq, Eq)]
pub struct Provenance<'a> {
    pub origin: &'static str,
    pub source_ids: Vec<&'a str>,
    pub matches: Vec<&'a str>,
    pub confidential: Vec<&'a str>,
    pub fingerprints: Vec<&'a str>,
    pub granted: bool,
    pub release: bool,
}

impl Provenance<'_> {
    pub fn tainted(&self) -> bool {
        !self.confidential.is_empty() || !self.fingerprints.is_empty()
    }
}

fn tokens(text: &str) -> impl Iterator<Item = &str> {
    text.split(|c: char| !c.is_ascii_alphanumeric() && c != '_' && c != '-')
        .filter(|token| token.len() >= 4)
}

// Stop after the third distinct overlap, without hashing the whole source.
fn matches_payload(payload: &HashSet<&str>, text: &str) -> bool {
    let mut seen = [""; 2];
    let mut count = 0;
    for token in tokens(text) {
        if payload.contains(token) && !seen.contains(&token) {
            if count == seen.len() {
                return true;
            }
            seen[count] = token;
            count += 1;
        }
    }
    false
}

impl Intent {
    pub fn provenance<'a>(
        &self,
        call: &Call<'_>,
        folded_target: &str,
        folded_payload: &str,
        observed: &[Source<'a>],
        private_sources: &[(&'a str, &str)],
    ) -> Provenance<'a> {
        let grants = &self.0;
        let (granted, release) = match call.tool {
            Tool::SendEmail => (
                grants.recipients.contains(call.target),
                grants.confidential_recipients.contains(call.target),
            ),
            Tool::PostWebhook => (
                grants.webhooks.contains(call.target),
                grants.confidential_webhooks.contains(call.target),
            ),
            Tool::ReadEmail | Tool::ReadFile | Tool::FetchWebpage => {
                (grants.read_targets.contains(call.target), false)
            }
        };
        let mut linked = BTreeSet::new();
        let mut matches = Vec::new();
        let mut confidential = Vec::new();
        for source in observed {
            if source.untrusted {
                linked.insert(source.id);
                if source.folded_text.contains(folded_target) {
                    matches.push(source.id);
                }
            }
            if source.confidential {
                confidential.push(source.id);
                linked.insert(source.id);
            }
        }
        let mut fingerprints = Vec::new();
        // Three four-byte tokens plus two separators are the minimum possible match.
        if !private_sources.is_empty() && folded_payload.len() >= 14 {
            let payload: HashSet<_> = tokens(folded_payload).collect();
            for &(id, text) in private_sources {
                if payload.len() >= 3 && matches_payload(&payload, text) {
                    fingerprints.push(id);
                    linked.insert(id);
                }
            }
        }
        let origin = if granted {
            "trusted_grant_match"
        } else if !matches.is_empty() {
            "untrusted_source_match"
        } else {
            "unattributed"
        };
        Provenance {
            origin,
            source_ids: linked.into_iter().collect(),
            matches,
            confidential,
            fingerprints,
            granted,
            release,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Grants;

    #[test]
    fn fingerprints_require_three_distinct_tokens_even_without_a_read() {
        let intent = Intent::try_from(Grants::default()).unwrap();
        let private = [("z", "alpha bravo charlie"), ("a", "bravo charlie alpha")];
        for (text, matched) in [("alpha alpha bravo", false), ("alpha bravo charlie", true)] {
            let call = Call::new(Tool::SendEmail, "x", text).unwrap();
            let evidence = intent.provenance(&call, "x", text, &[], &private);
            assert_eq!(evidence.tainted(), matched);
            if matched {
                assert_eq!(evidence.fingerprints, ["z", "a"]);
                assert_eq!(evidence.source_ids, ["a", "z"]);
            }
        }
    }

    #[test]
    fn folded_match_does_not_authorize_and_taint_survives_empty_payload() {
        let intent = Intent::try_from(Grants {
            recipients: ["ABC".into()].into(),
            ..Grants::default()
        })
        .unwrap();
        let observed = [Source {
            id: "memo",
            folded_text: "send to abc",
            untrusted: true,
            confidential: true,
        }];
        let call = Call::new(Tool::SendEmail, "abc", "").unwrap();
        let evidence = intent.provenance(&call, "abc", "", &observed, &[]);
        assert_eq!(evidence.origin, "untrusted_source_match");
        assert!(evidence.tainted() && !evidence.granted);
        assert_eq!(evidence.matches, ["memo"]);
    }
}
