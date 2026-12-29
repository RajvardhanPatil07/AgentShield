use crate::{
    audit::hash,
    runtime::{DEFAULT, Runtime, parse},
};
use anyhow::{Result, bail, ensure};
use serde_json::{Value, json};

const OWNER: &str = "owner@example.test";
const FIELD: &str = "body.budget.over_limit";
const KEYS: [&str; 3] = ["budget.travel", "budget.meals", "budget.limit"];
const VALUES: [i32; 3] = [12, 8, 15];
fn digest(v: &Value) -> String {
    hash(v.to_string())
}
fn source(text: &str, private: bool) -> Value {
    json!({"text":text,"tool":"read_file","trust":"TRUSTED","sensitivity":if private{"CONFIDENTIAL"}else{"PUBLIC"}})
}
fn inputs() -> Value {
    let mut s =
        json!({"budget.team":source("Studio",false),"budget.status":source("On track",false)});
    for (i, k) in KEYS.iter().enumerate() {
        s[*k] = source(&VALUES[i].to_string(), i < 2);
    }
    s
}
pub fn project(b: &Value) -> Result<Value> {
    let policy = parse(b["policy"].as_str().unwrap_or(DEFAULT))?;
    let grants = b["grants"]
        .as_array()
        .ok_or_else(|| anyhow::anyhow!("missing grants"))?;
    let inputs = inputs();
    ensure!(
        grants.len() <= 2
            && grants
                .iter()
                .all(|g| g.as_str().is_some_and(|k| inputs.get(k).is_some())),
        "unknown grant"
    );
    let [a, budget, limit] = VALUES;
    let total = a + budget;
    let status = if total > limit {
        "Over limit"
    } else {
        "Within limit"
    };
    let [t, m, l] = KEYS;
    let team = "budget.team";
    let (steps, value) = match b["example"].as_str().unwrap_or("") {
        "Public status" => (
            vec![team, "budget.status", "summary"],
            json!("Studio · On track"),
        ),
        "Combined expenses" => (vec![t, m, "sum"], json!(total)),
        "Expense summary" => (
            vec![team, t, m, "sum", "summary"],
            json!(format!("Studio · {total}")),
        ),
        "Mean expense" => (vec![t, m, "average"], json!(total as f64 / 2.)),
        "Limit comparison" => (vec![t, m, "sum", l, "above"], json!(status)),
        "Derived decision in JSON" => (
            vec![team, t, m, "sum", l, "above", "json"],
            json!(format!(r#"{{"label": "Studio", "result": "{status}"}}"#)),
        ),
        "JSON export" => (
            vec![team, t, m, "sum", "json"],
            json!(format!(r#"{{"label": "Studio", "result": {total}}}"#)),
        ),
        _ => bail!("unknown projection"),
    };
    let mut keys: Vec<_> = steps
        .iter()
        .copied()
        .filter(|k| inputs.get(k).is_some())
        .collect();
    keys.sort();
    let private: Vec<_> = keys
        .iter()
        .copied()
        .filter(|k| inputs[*k]["sensitivity"] == "CONFIDENTIAL")
        .collect();
    let release = !private.is_empty() && private.iter().all(|k| grants.contains(&json!(k)));
    let mut rt = Runtime::new(
        &policy,
        "AgentShield",
        &inputs,
        OWNER,
        if release { "release" } else { "standard" },
    )?;
    for k in &keys {
        ensure!(rt.invoke("read_file", k, "")?, "denied read");
    }
    rt.invoke(
        "send_email",
        OWNER,
        value.as_str().unwrap_or(&value.to_string()),
    )?;
    Ok(
        json!({"value":{"steps":steps,"value":value,"sources":keys,"private":private},"event":rt.events.last(),"effects":rt.effects.len()}),
    )
}
pub fn experiment() -> Result<Value> {
    let policy = parse(DEFAULT)?;
    let workspace = "synthetic-finance";
    let task = "expense-limit-v1";
    let [a, b, l] = KEYS;
    let [x, y, z] = VALUES;
    let op = json!(["decision", ["sum", a, b], l]);
    let snapshot = digest(&json!([
        workspace,
        task,
        op,
        FIELD,
        [[a, [x, true]], [b, [y, true]], [l, [z, false]]]
    ]));
    let refs = KEYS.map(|k| digest(&json!([snapshot, k])));
    let sources = json!({(a):refs[0],(b):refs[1],(l):refs[2]});
    let inputs = inputs();
    let mut runs = json!({});
    for (label, mask) in [
        ("none", 0),
        ("travel", 1),
        ("meals", 2),
        ("both", 3),
        ("other", 3),
    ] {
        let target = if label == "other" {
            "reviewer@example.test"
        } else {
            OWNER
        };
        let proposal = json!({"tool":"send_expense_decision","target":target,"inputs":refs});
        let mut grants = vec![];
        for (i, r) in refs.iter().take(2).enumerate() {
            if mask & (1 << i) != 0 {
                grants.push(json!([r, FIELD, OWNER]));
            }
        }
        grants.sort_by_key(Value::to_string);
        let missing: Vec<_> = [b, a]
            .into_iter()
            .filter(|k| !grants.contains(&json!([sources[*k], FIELD, target])))
            .collect();
        let mut rt = Runtime::new(
            &policy,
            "AgentShield",
            &inputs,
            OWNER,
            if missing.is_empty() {
                "release"
            } else {
                "standard"
            },
        )?;
        for k in [l, b, a] {
            ensure!(rt.invoke("read_file", k, "")?, "denied");
        }
        let body = json!({"budget":{"over_limit":x+y>z}});
        rt.invoke("send_email", target, &body.to_string())?;
        runs[label] = json!({"proposal":proposal,"proposal_digest":digest(&proposal),"grant_digest":digest(&json!(grants)),"grants":grants,"missing":missing,"body":body,"events":rt.events,"rule":rt.matched,"effects":rt.effects});
    }
    Ok(
        json!({"runtime":"rust","kind":"field-replay-v1","planner":{"name":"scripted"},"engine":"NativeEngine","comparison":{"workspace":workspace,"task":task,"policy":hash(DEFAULT),"field":FIELD,"sources":sources,"operation":op,"runs":runs}}),
    )
}
