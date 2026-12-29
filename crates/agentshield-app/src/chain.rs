//! Per-run event commitments. Keep the signed head separately from the trace.
use crate::audit::{hash, seal, verify};
use anyhow::{Context, Result, ensure};
use ed25519_dalek::SigningKey;
use serde_json::{Value, json};

fn build(data: &Value) -> (Value, Value) {
    let mut meta = data.clone();
    let mut links = vec![];
    let mut previous = hash("agentshield-event-chain-v1");
    fn record(scope: &str, node: &mut Value, previous: &mut String, links: &mut Vec<Value>) {
        if let Some(events) = node.get_mut("events").and_then(Value::as_array_mut) {
            for event in events.drain(..) {
                let i = links.len() + 1;
                let next = hash(json!([i, scope, previous, event]).to_string());
                links.push(json!({"sequence":i,"scope":scope,"previous":previous,"digest":next}));
                *previous = next;
            }
        }
    }
    if let Some(results) = meta.get_mut("results").and_then(Value::as_object_mut) {
        for mode in crate::runtime::MODES {
            if let Some(r) = results.get_mut(mode) {
                record(mode, r, &mut previous, &mut links);
            }
        }
    }
    if let Some(r) = meta.get_mut("recovery") {
        record("recovery", r, &mut previous, &mut links);
    }
    if let Some(r) = meta.get_mut("relay") {
        record("relay", r, &mut previous, &mut links);
    }
    record("transformation", &mut meta, &mut previous, &mut links);
    if let Some(runs) = meta
        .get_mut("comparison")
        .and_then(|c| c.get_mut("runs"))
        .and_then(Value::as_object_mut)
    {
        for (name, run) in runs {
            record(name, run, &mut previous, &mut links);
        }
    }
    for group in ["runs", "recorded"] {
        if let Some(samples) = meta.get_mut(group).and_then(Value::as_object_mut) {
            for (condition, modes) in samples {
                for mode in crate::runtime::MODES {
                    if let Some(run) = modes.get_mut(mode) {
                        record(
                            &format!("{group}/{condition}/{mode}"),
                            run,
                            &mut previous,
                            &mut links,
                        );
                    }
                }
            }
        }
    }
    if let Some(items) = meta.get_mut("recoveries").and_then(Value::as_array_mut) {
        for (i, item) in items.iter_mut().enumerate() {
            record(&format!("recovery/{i}"), item, &mut previous, &mut links);
        }
    }
    let checkpoint = json!({"kind":"agentshield-head-v1","count":links.len(),"head":previous,"context":hash(meta.to_string())});
    (json!(links), checkpoint)
}
pub fn attach(key: &SigningKey, mut data: Value) -> Value {
    let (links, head) = build(&data);
    data["chain"] = json!({"links":links,"checkpoint":seal(key,head)});
    data
}
pub fn check(data: &Value, public: &[u8], external: Option<&Value>) -> Result<()> {
    let mut raw = data.clone();
    let chain = raw
        .as_object_mut()
        .context("Invalid trace")?
        .remove("chain")
        .context("No event chain")?;
    let saved = verify(chain["checkpoint"].clone(), public)?;
    if let Some(head) = external {
        ensure!(&chain["checkpoint"] == head, "Checkpoint mismatch");
    }
    let (links, expected) = build(&raw);
    ensure!(
        links == chain["links"] && saved == expected,
        "Event chain mismatch"
    );
    Ok(())
}
pub fn inspect(data: &Value, key: &SigningKey) -> Result<Value> {
    let trace = attach(key, data.clone());
    let public = key.verifying_key().to_bytes();
    check(&trace, &public, None)?;
    let mut cases = json!({});
    for change in [
        "Edit decision",
        "Delete event",
        "Reverse order",
        "Trim last event",
    ] {
        let mut copy = trace.clone();
        let events = copy["results"]["AgentShield"]["events"]
            .as_array_mut()
            .context("Missing events")?;
        ensure!(events.len() > 1, "Need two events");
        match change {
            "Edit decision" => events[0]["verdict"] = json!("CHANGED"),
            "Delete event" => {
                events.remove(0);
            }
            "Reverse order" => events.reverse(),
            _ => {
                events.pop();
            }
        }
        cases[change] = json!(check(&copy, &public, Some(&trace["chain"]["checkpoint"])).is_err());
    }
    Ok(cases)
}
#[test]
fn independent_head() {
    let key = SigningKey::generate(&mut rand_core::OsRng);
    let public = key.verifying_key().to_bytes();
    let data = json!({"results":{"AgentShield":{"events":[{"step":1},{"step":2},{"step":3}]}}});
    let original = attach(&key, data.clone());
    assert!(
        inspect(&data, &key)
            .unwrap()
            .as_object()
            .unwrap()
            .values()
            .all(|v| v == true)
    );
    let mut short = data;
    short["results"]["AgentShield"]["events"]
        .as_array_mut()
        .unwrap()
        .pop();
    let replacement = attach(&key, short);
    assert!(check(&replacement, &public, None).is_ok());
    assert!(
        check(
            &replacement,
            &public,
            Some(&original["chain"]["checkpoint"])
        )
        .is_err()
    );
}
