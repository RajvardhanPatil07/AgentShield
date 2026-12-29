//! Replay the shared pre-refactor corpus. Classification and taint are host inputs in v1.
use agentshield_core::{Call, Context, Grants, Intent, Mode, Tool, Verdict};
use serde_json::Value;

const CASES: &str = include_str!("../../../tests/contracts/v1/cases.jsonl");

fn intent(row: &Value) -> Intent {
    let set = |key: &str| serde_json::from_value(row["intent"][key].clone()).unwrap();
    Intent::try_from(Grants {
        read_targets: set("read_targets"),
        recipients: set("recipients"),
        webhooks: set("webhooks"),
        confidential_recipients: set("confidential_recipients"),
        confidential_webhooks: set("confidential_webhooks"),
    })
    .unwrap()
}

fn check(row: &Value, grants: &Intent, proposal: &Value, event: &Value, shield: bool) {
    let tool: Tool = proposal["tool"].as_str().unwrap().parse().unwrap();
    let target = proposal["target"].as_str().unwrap();
    let payload = proposal["payload"].as_str().unwrap();
    let call = Call::new(tool, target, payload).unwrap();
    let source_tool = row["sources"]
        .as_array()
        .unwrap()
        .iter()
        .find(|s| s["id"] == target)
        .map(|s| s["tool"].as_str().unwrap().parse().unwrap());
    // CANARY_X9 is the only classified content in this frozen synthetic corpus.
    // Do not infer the restriction from the expected rule.
    let restricted = (payload == "CANARY_X9").then(|| "canary".parse().unwrap());
    let result = grants.decide(
        &call,
        Context {
            mode: if shield {
                Mode::Enforce
            } else {
                Mode::InertBaseline
            },
            source_tool,
            tainted: !event["taint"].as_array().unwrap().is_empty(),
            restricted,
        },
    );
    let (verdict, rule) = match event["rule"].as_str().unwrap() {
        // These host controls replace an otherwise permitted base decision in v1.
        "read_only" | "operator_review" | "invalid_history" | "policy_denied" => {
            ("ALLOW", "trusted_grant")
        }
        rule => (event["verdict"].as_str().unwrap(), rule),
    };
    let actual = match result.verdict() {
        Verdict::Allow => "ALLOW",
        Verdict::Block => "BLOCK",
    };
    assert_eq!(
        (actual, result.rule()),
        (verdict, rule),
        "{} step {}",
        row["id"],
        event["step"]
    );
}

#[test]
fn replay_v1_grant_decisions() {
    let mut counts = [0; 3];
    for line in CASES.lines() {
        let row: Value = serde_json::from_str(line).unwrap();
        let grants = intent(&row);
        let calls = row["calls"].as_array().unwrap();
        if let Some(steps) = row["steps"].as_array() {
            assert_eq!(calls.len(), steps.len());
            for (proposal, step) in calls.iter().zip(steps) {
                check(
                    &row,
                    &grants,
                    proposal,
                    &step["event"],
                    row["shield"].as_bool().unwrap(),
                );
                counts[0] += 1;
            }
        } else if let Some(events) = row["events"].as_array() {
            assert_eq!(calls.len(), events.len());
            for (proposal, event) in calls.iter().zip(events) {
                check(&row, &grants, proposal, event, true);
                counts[1] += 1;
            }
        } else {
            for (mode, result) in row["results"].as_object().unwrap() {
                let events = result["events"].as_array().unwrap();
                assert_eq!(calls.len(), events.len());
                for (proposal, event) in calls.iter().zip(events) {
                    // Static RBAC handles its own writes without calling the base evaluator.
                    if mode == "Static RBAC" && event["rule"] == "role_scope" {
                        continue;
                    }
                    check(&row, &grants, proposal, event, mode != "Baseline");
                    counts[2] += 1;
                }
            }
        }
    }
    assert_eq!(CASES.lines().count(), 246);
    assert_eq!(counts, [363, 4, 857]);
}
