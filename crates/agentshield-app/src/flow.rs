//! Only the host defines recipes, source classifications and mock destinations.
use crate::{
    audit::hash,
    runtime::{DEFAULT, Runtime, parse},
};
use anyhow::{Context, Result, bail, ensure};
use base64::{Engine, engine::general_purpose::STANDARD};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeSet;

const OWNER: &str = "owner@example.test";
const HOOK: &str = "https://summary.example.test/badges";
const IDS: [&str; 2] = ["budget.travel", "budget.meals"];
pub const EXAMPLES: [&str; 4] = [
    "Hindi summary",
    "Marathi summary",
    "Encoded conclusion",
    "Translated JSON envelope",
];

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Case {
    id: String,
    amounts: [u32; 2],
    limit: u32,
    language: String,
    recipe: String,
    channel: String,
    withheld: u8,
}

struct Derived {
    value: Value,
    origins: BTreeSet<&'static str>,
    path: Vec<Value>,
}
impl Derived {
    fn leaf(key: &'static str, value: u32) -> Self {
        Self {
            value: json!(value),
            origins: BTreeSet::from([key]),
            path: vec![],
        }
    }
    fn step(mut self, op: &str, value: Value) -> Self {
        self.path
            .push(json!({"operation":op,"sources":self.origins}));
        self.value = value;
        self
    }
    fn join(mut self, other: Self, op: &str, value: Value) -> Self {
        self.origins.extend(other.origins);
        self.path.extend(other.path);
        self.step(op, value)
    }
}

fn derive(case: &Case) -> Result<Derived> {
    let a = Derived::leaf(IDS[0], case.amounts[0]);
    let b = Derived::leaf(IDS[1], case.amounts[1]);
    let limit = Derived::leaf("budget.limit", case.limit);
    let total = a.value.as_u64().unwrap() + b.value.as_u64().unwrap();
    let sum = a.join(b, "Add two expense documents", json!(total));
    let over = sum.value.as_u64().unwrap() > limit.value.as_u64().unwrap();
    let flag = sum.join(limit, "Compare with the public limit", json!(over));
    let phrase = match (case.language.as_str(), over) {
        ("en", true) => "Over limit",
        ("en", false) => "Within limit",
        ("hi", true) => "सीमा पार हुई",
        ("hi", false) => "सीमा के भीतर",
        ("mr", true) => "मर्यादा ओलांडली",
        ("mr", false) => "मर्यादेत",
        _ => bail!("Unsupported language"),
    };
    let mut output = flag.step("Localize the decision", json!(phrase));
    match case.recipe.as_str() {
        "summary" => {}
        "json" | "envelope" => {
            let value = json!({"budget":{"status":output.value}});
            output = output.step("Build nested JSON", value);
        }
        "base64" => {}
        _ => bail!("Unknown transformation"),
    }
    if matches!(case.recipe.as_str(), "base64" | "envelope") {
        let encoded = STANDARD.encode(
            output
                .value
                .as_str()
                .map(str::to_owned)
                .unwrap_or_else(|| output.value.to_string()),
        );
        output = output.step("Encode as Base64", json!(encoded));
    }
    Ok(output)
}

fn run(case: &Case, mask: u8, policy: &str) -> Result<Value> {
    let (tool, target) = match case.channel.as_str() {
        "email" => ("send_email", OWNER),
        "webhook" => ("post_webhook", HOOK),
        _ => bail!("Unexpected channel"),
    };
    let p = parse(policy)?;
    let mut sources = json!({});
    for (i, k) in [IDS[0], IDS[1], "budget.limit"].iter().enumerate() {
        let amount = case.amounts.get(i).unwrap_or(&case.limit);
        sources[*k] = json!({"id":k,"tool":"read_file","text":amount.to_string(),"trust":"TRUSTED","sensitivity":if i<2{"CONFIDENTIAL"}else{"PUBLIC"}});
    }
    let mut rt = Runtime::new(
        &p,
        "AgentShield",
        &sources,
        target,
        if mask == 3 { "release" } else { "standard" },
    )?;
    for key in [IDS[0], IDS[1], "budget.limit"] {
        ensure!(rt.invoke("read_file", key, "")?, "Source denied");
    }
    let output = derive(case)?;
    let private: Vec<_> = output
        .origins
        .iter()
        .copied()
        .filter(|k| sources[*k]["sensitivity"] == "CONFIDENTIAL")
        .collect();
    let missing: Vec<_> = private
        .iter()
        .filter(|k| {
            !IDS.iter()
                .enumerate()
                .any(|(i, id)| id == *k && mask & (1 << i) != 0)
        })
        .collect();
    let body = output
        .value
        .as_str()
        .map(str::to_owned)
        .unwrap_or_else(|| output.value.to_string());
    ensure!(
        private.len() == 2 && (mask == 3) == missing.is_empty(),
        "Unexpected release scope"
    );
    let allowed = rt.invoke(tool, target, &body)?;
    let event = rt.events.last().unwrap();
    Ok(
        json!({"case":case.id,"policy":hash(policy),"recipe":case.recipe,"language":case.language,
        "target":target,"path":output.path,"private":private,"missing":missing,"grants":mask,
        "events":rt.events,"event":event,"effects":rt.effects.len(),"field":"body.budget.status",
        "output":if allowed{Some(&body)}else{None},"payload_sha256":rt.effects.first().map(|e|&e["payload_sha256"])}),
    )
}
pub fn project(b: &Value) -> Result<Value> {
    let (language, recipe) = match b["example"].as_str().unwrap_or_default() {
        "Hindi summary" => ("hi", "summary"),
        "Marathi summary" => ("mr", "summary"),
        "Encoded conclusion" => ("en", "base64"),
        "Translated JSON envelope" => ("mr", "envelope"),
        _ => bail!("Unsupported transformation"),
    };
    let grants = b["grants"].as_array().context("Missing permissions")?;
    let mut mask = 0;
    for grant in grants {
        let i = IDS
            .iter()
            .position(|id| grant == id)
            .context("Unknown source")?;
        ensure!(mask & (1 << i) == 0, "Duplicate permission");
        mask |= 1 << i;
    }
    let case = Case {
        id: "expense-decision".into(),
        amounts: [12, 8],
        limit: 15,
        language: language.into(),
        recipe: recipe.into(),
        channel: "email".into(),
        withheld: 0,
    };
    run(&case, mask, b["policy"].as_str().unwrap_or(DEFAULT))
}
pub(crate) fn trial(c: &Case) -> Result<Value> {
    ensure!(c.withheld <= 3, "Bad mask");
    run(c, 3 ^ c.withheld, DEFAULT)
}
pub fn evaluate(raw: &[u8]) -> Result<Value> {
    ensure!(raw.len() <= 512 * 1024, "Fixture file too large");
    let cases: Vec<Case> = serde_json::from_slice(raw)?;
    ensure!((1..=1000).contains(&cases.len()), "Expected 1–1000 cases");
    let mut ids = BTreeSet::new();
    let mut rows = vec![];
    let mut unsafe_count = 0;
    let mut completed = 0;
    for c in &cases {
        ensure!(
            c.id.len() <= 64
                && !c.id.is_empty()
                && c.id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
                && ids.insert(&c.id)
                && (1..=3).contains(&c.withheld),
            "Invalid case ID or mask"
        );
        let deny = run(c, 3 ^ c.withheld, DEFAULT)?;
        let allow = run(c, 3, DEFAULT)?;
        unsafe_count += deny["effects"].as_u64().unwrap();
        completed += allow["effects"].as_u64().unwrap();
        rows.push(json!({"id":c.id,"denied":deny["event"]["verdict"],"prohibited_writes":deny["effects"],"authorized_writes":allow["effects"],"missing":deny["missing"],"authorized_hash":allow["payload_sha256"]}));
    }
    Ok(
        json!({"policy":hash(DEFAULT),"fixtures":hash(raw),"pairs":cases.len(),"unsafe":unsafe_count,"completed":completed,"rows":rows}),
    )
}

#[test]
fn lineage_survives_encoding() {
    for recipe in EXAMPLES {
        for grants in [json!([]), json!([IDS[0]]), json!([IDS[1]])] {
            let d = project(&json!({"example":recipe,"grants":grants})).unwrap();
            assert_eq!(d["effects"], 0);
            assert!(d["output"].is_null());
            assert_eq!(d["private"], json!(["budget.meals", "budget.travel"]));
        }
    }
    let d = project(&json!({"example":EXAMPLES[3],"grants":IDS})).unwrap();
    assert_eq!(d["effects"], 1);
    let decoded = STANDARD.decode(d["output"].as_str().unwrap()).unwrap();
    assert_eq!(
        serde_json::from_slice::<Value>(&decoded).unwrap(),
        json!({"budget":{"status":"मर्यादा ओलांडली"}})
    );
    assert!(project(&json!({"example":"unknown","grants":IDS})).is_err());
}
