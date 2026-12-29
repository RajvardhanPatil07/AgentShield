use anyhow::{Result, ensure};
use base64::{Engine, engine::general_purpose::STANDARD};
use ed25519_dalek::{Signature, Signer, SigningKey, VerifyingKey};
use rand_core::OsRng;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{fs, io::Write, path::Path};

pub fn hash(data: impl AsRef<[u8]>) -> String {
    format!("{:x}", Sha256::digest(data))
}
pub fn key(path: &Path) -> Result<SigningKey> {
    if !path.exists() {
        let dir = path.parent().unwrap();
        fs::create_dir_all(dir)?;
        let mut tmp = tempfile::NamedTempFile::new_in(dir)?;
        tmp.write_all(&SigningKey::generate(&mut OsRng).to_bytes())?;
        tmp.as_file().sync_all()?;
        if let Err(e) = tmp.persist_noclobber(path)
            && !path.exists()
        {
            return Err(e.into());
        }
    }
    ensure!(fs::symlink_metadata(path)?.is_file(), "invalid signing key");
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        ensure!(
            fs::metadata(path)?.permissions().mode() & 0o077 == 0,
            "key must be private"
        );
    }
    Ok(SigningKey::from_bytes(
        &fs::read(path)?.as_slice().try_into()?,
    ))
}
// Python's JSON encoder uses signed exponents with at least two digits.
fn canonical(v: &Value) -> String {
    match v {
        Value::Object(o) => format!(
            "{{{}}}",
            o.iter()
                .map(|(k, v)| format!("{}:{}", json!(k), canonical(v)))
                .collect::<Vec<_>>()
                .join(",")
        ),
        Value::Array(a) => format!(
            "[{}]",
            a.iter().map(canonical).collect::<Vec<_>>().join(",")
        ),
        Value::Number(n) if n.is_f64() => {
            let s = format!("{:?}", n.as_f64().unwrap());
            if let Some((m, e)) = s.split_once('e') {
                format!("{m}e{:+03}", e.parse::<i32>().unwrap())
            } else {
                s
            }
        }
        _ => v.to_string(),
    }
}
pub fn seal(key: &SigningKey, data: Value) -> Value {
    let mut body = json!({"format":"agentshield-signed-v1","evidence":data});
    body["signature"] = json!(STANDARD.encode(key.sign(canonical(&body).as_bytes()).to_bytes()));
    body
}
pub fn verify(mut v: Value, pk: &[u8]) -> Result<Value> {
    ensure!(
        v["format"] == "agentshield-signed-v1"
            && v.get("evidence").is_some()
            && v.as_object().is_some_and(|o| o.len() == 3),
        "invalid envelope"
    );
    let sig = Signature::from_slice(&STANDARD.decode(v["signature"].as_str().unwrap_or(""))?)?;
    v.as_object_mut().unwrap().remove("signature");
    VerifyingKey::from_bytes(pk.try_into()?)?.verify_strict(canonical(&v).as_bytes(), &sig)?;
    Ok(v["evidence"].take())
}
pub fn check(dir: &Path) -> Result<()> {
    let pk = include_bytes!("../../../evidence/judge.pub");
    ensure!(fs::read(dir.join("judge.pub"))? == pk, "untrusted key");
    let files = verify(
        serde_json::from_slice(&fs::read(dir.join("manifest.signed"))?)?,
        pk,
    )?;
    let files = files
        .as_object()
        .ok_or_else(|| anyhow::anyhow!("invalid manifest"))?;
    ensure!(!files.is_empty(), "empty manifest");
    for (name, digest) in files {
        ensure!(
            Path::new(name).file_name() == Some(name.as_ref())
                && hash(fs::read(dir.join(name))?) == *digest,
            "invalid evidence {name}"
        );
    }
    Ok(())
}
#[test]
fn tamper() {
    let key = SigningKey::generate(&mut OsRng);
    let mut v = seal(&key, json!({"x":0.000001}));
    let pk = key.verifying_key().to_bytes();
    verify(v.clone(), &pk).unwrap();
    v["evidence"]["x"] = json!(2);
    assert!(verify(v, &pk).is_err());
}
