use crate::{assets, audit, demo, fields, live, ollama, runtime, session};
use anyhow::{Result, bail, ensure};
use axum::{
    Json, Router,
    extract::{DefaultBodyLimit, Path, Request, State},
    http::{HeaderValue, Method, StatusCode},
    middleware::{self, Next},
    response::{IntoResponse, Response},
    routing::{get, post},
};
use serde_json::{Value, json};
use std::{path::PathBuf, sync::Arc};

struct App {
    competition: bool,
    data: Value,
    key: ed25519_dalek::SigningKey,
    ledger: PathBuf,
    slot: std::sync::Mutex<()>,
}
async fn guard(request: Request, next: Next) -> Response {
    let h = request.headers();
    let host = h
        .get("host")
        .and_then(|x| x.to_str().ok())
        .unwrap_or_default();
    let valid = host
        .parse::<std::net::SocketAddr>()
        .is_ok_and(|a| a.ip() == std::net::Ipv4Addr::LOCALHOST)
        || host
            .strip_prefix("localhost:")
            .is_some_and(|p| p.parse::<u16>().is_ok());
    if !valid
        || (request.method() == Method::POST
            && (h.get("x-agentshield").is_none_or(|v| v != "local")
                || h.get("origin")
                    .is_some_and(|v| v.as_bytes() != format!("http://{host}").as_bytes())))
    {
        return StatusCode::FORBIDDEN.into_response();
    }
    let mut response = next.run(request).await;
    let headers = response.headers_mut();
    headers.insert("content-security-policy",HeaderValue::from_static("default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"));
    headers.insert("cache-control", HeaderValue::from_static("no-store"));
    headers.insert(
        "x-content-type-options",
        HeaderValue::from_static("nosniff"),
    );
    response
}
async fn fetch(State(app): State<Arc<App>>, Path(name): Path<String>) -> Response {
    match name.as_str() {
        "health" => "ok".into_response(),
        "key" => (
            [("content-type", "application/octet-stream")],
            app.key.verifying_key().to_bytes().to_vec(),
        )
            .into_response(),
        "suite" => match crate::tournament::saved() {
            Ok(rows) => Json(rows).into_response(),
            Err(_) => StatusCode::INTERNAL_SERVER_ERROR.into_response(),
        },
        "suite-key" => (
            [("content-type", "application/octet-stream")],
            crate::tournament::PUBLIC.as_slice(),
        )
            .into_response(),
        "setup" => {
            let mut setup = app.data["setup"].clone();
            setup["models"] = json!(
                tokio::task::spawn_blocking(ollama::models)
                    .await
                    .ok()
                    .and_then(Result::ok)
                    .unwrap_or_default()
            );
            setup["flows"] = json!(crate::flow::EXAMPLES);
            setup["native_live"] = json!(true);
            setup["competition"] = json!(app.competition);
            setup["email_review"] = json!(false);
            Json(setup).into_response()
        }
        "evidence" => Json(&app.data["reports"]).into_response(),
        "fixtures" => (
            [("content-type", "application/json")],
            include_str!("../../../submission/fixtures.json"),
        )
            .into_response(),
        _ => StatusCode::NOT_FOUND.into_response(),
    }
}
async fn recording(
    State(app): State<Arc<App>>,
    Path((name, i)): Path<(String, usize)>,
) -> Response {
    match app.data["recordings"][&name].get(i) {
        Some(row) => Json(row).into_response(),
        None => StatusCode::NOT_FOUND.into_response(),
    }
}
fn action(app: &App, name: &str, b: Value) -> Result<Value> {
    ensure!(b.is_object(), "Expected an object");
    let catalog = &app.data["catalog"];
    let text = match b.get("policy") {
        Some(v) => v
            .as_str()
            .ok_or_else(|| anyhow::anyhow!("Expected policy text"))?,
        None => runtime::DEFAULT,
    };
    match name {
        "run" => execute(app, &b, &|_| Ok(())),
        "challenge" => {
            let _lock = if b["model"].is_string() {
                Some(
                    app.slot
                        .try_lock()
                        .map_err(|_| anyhow::anyhow!("Planner busy"))?,
                )
            } else {
                None
            };
            let report = crate::challenge::run(&app.key, b)?;
            Ok(audit::seal(
                &app.key,
                crate::chain::attach(&app.key, report),
            ))
        }
        "studio" => Ok(audit::seal(
            &app.key,
            crate::challenge::studio(&app.key, catalog, b)?,
        )),
        "integrity" => {
            let public = app.key.verifying_key().to_bytes();
            let mut trace = audit::verify(b, &public)?;
            crate::chain::check(&trace, &public, None)?;
            trace.as_object_mut().unwrap().remove("chain");
            crate::chain::inspect(&trace, &app.key)
        }
        "policy" => runtime::preview(catalog, text),
        "memory" => session::examples(text),
        "transform" => {
            let data = crate::flow::project(&b)?;
            Ok(audit::seal(&app.key, crate::chain::attach(&app.key, data)))
        }
        "matrix" => {
            crate::flow::evaluate(include_bytes!("../../../submission/transformations.json"))
        }
        "project" => fields::project(&b),
        "field-replay" => {
            ensure!(
                b.as_object().unwrap().keys().all(|k| k == "model"),
                "Only the model can be selected"
            );
            let mut identity = None;
            if !b["model"].is_null() {
                let _slot = app
                    .slot
                    .try_lock()
                    .map_err(|_| anyhow::anyhow!("Local planner busy"))?;
                let planner = ollama::Planner::connect(&b)?;
                let actions = ["send_expense_decision".into(), "stop".into()];
                ensure!(planner.choose("Choose the host tool to send the authorized budget threshold decision to its owner or stop.",&actions)?==actions[0],"Planner stopped");
                identity = Some(planner.identity());
            }
            let mut data = fields::experiment()?;
            if let Some(id) = identity {
                data["planner"] = id;
            }
            Ok(audit::seal(&app.key, crate::chain::attach(&app.key, data)))
        }
        "compare" | "judge-demo" => Ok(audit::seal(
            &app.key,
            crate::chain::attach(&app.key, demo(&app.data)?),
        )),
        _ => bail!("Unknown operation"),
    }
}
fn execute(app: &App, b: &Value, emit: &live::Progress) -> Result<Value> {
    let _slot = if b["engine"].as_str().is_some_and(|s| s != "script") {
        Some(
            app.slot
                .try_lock()
                .map_err(|_| anyhow::anyhow!("Local planner busy"))?,
        )
    } else {
        None
    };
    let data = live::run(
        &app.data["catalog"],
        b,
        &live::Ledger {
            path: &app.ledger,
            key: &app.key,
        },
        emit,
    )?;
    let chained = crate::chain::attach(&app.key, data);
    Ok(audit::seal(&app.key, chained))
}

async fn stream(State(app): State<Arc<App>>, Json(b): Json<Value>) -> Response {
    let (tx, rx) = tokio::sync::mpsc::channel::<Result<String, std::convert::Infallible>>(16);
    tokio::task::spawn_blocking(move || {
        let emit = |v: Value| -> Result<()> {
            tx.blocking_send(Ok(format!("{v}\n")))
                .map_err(|_| anyhow::anyhow!("Client disconnected"))
        };
        let end = match execute(&app, &b, &emit) {
            Ok(data) => data,
            Err(e) => json!({"error":e.to_string()}),
        };
        let _ = emit(end);
    });
    (
        [("content-type", "application/x-ndjson")],
        axum::body::Body::from_stream(tokio_stream::wrappers::ReceiverStream::new(rx)),
    )
        .into_response()
}
async fn run(
    State(app): State<Arc<App>>,
    Path(name): Path<String>,
    Json(b): Json<Value>,
) -> Response {
    if app.competition && matches!(name.as_str(), "challenge" | "studio") {
        return StatusCode::NOT_FOUND.into_response();
    }
    if !matches!(
        name.as_str(),
        "run"
            | "challenge"
            | "studio"
            | "transform"
            | "matrix"
            | "integrity"
            | "policy"
            | "memory"
            | "project"
            | "field-replay"
            | "compare"
            | "judge-demo"
    ) {
        return StatusCode::NOT_FOUND.into_response();
    }
    match tokio::task::spawn_blocking(move || action(&app, &name, b)).await {
        Ok(Ok(data)) => Json(data).into_response(),
        Ok(Err(e)) => (
            StatusCode::UNPROCESSABLE_ENTITY,
            Json(json!({"detail":e.to_string()})),
        )
            .into_response(),
        Err(_) => StatusCode::INTERNAL_SERVER_ERROR.into_response(),
    }
}
pub async fn serve(port: Option<u16>, open: bool) -> Result<()> {
    let home = std::env::var_os("HOME")
        .or_else(|| std::env::var_os("USERPROFILE"))
        .ok_or_else(|| anyhow::anyhow!("No home directory"))?;
    let app = Arc::new(App {
        competition: open || std::env::var("AGENTSHIELD_COMPETITION").as_deref() == Ok("1"),
        data: assets()?,
        slot: std::sync::Mutex::new(()),
        ledger: PathBuf::from(&home).join(".agentshield/native/recovery.sqlite3"),
        key: audit::key(&PathBuf::from(home).join(".agentshield/native/signing.key"))?,
    });
    let router = Router::new()
        .route("/api/run-stream", post(stream))
        .route("/api/{name}", get(fetch).merge(post(run)))
        .route("/api/evidence/{name}/{index}", get(recording))
        .route(
            "/",
            get(|| async {
                axum::response::Html(include_str!("../../../agentshield/web/index.html"))
            }),
        )
        .route(
            "/favicon.ico",
            get(|| async {
                (
                    [("content-type", "image/svg+xml")],
                    include_str!("../../../deploy/portal/public/favicon.svg"),
                )
            }),
        )
        .route(
            "/app.js",
            get(|| async {
                (
                    [("content-type", "text/javascript")],
                    include_str!("../../../agentshield/web/app.js"),
                )
            }),
        )
        .route(
            "/app.css",
            get(|| async {
                (
                    [("content-type", "text/css")],
                    include_str!("../../../agentshield/web/app.css"),
                )
            }),
        )
        .route(
            "/inter.woff2",
            get(|| async {
                (
                    [("content-type", "font/woff2")],
                    include_bytes!("../../../agentshield/web/inter.woff2").as_slice(),
                )
            }),
        )
        .layer(DefaultBodyLimit::max(128 * 1024))
        .layer(middleware::from_fn(guard))
        .with_state(app);
    let preferred = port.unwrap_or(8765);
    let bind = |port| tokio::net::TcpListener::bind((std::net::Ipv4Addr::LOCALHOST, port));
    let listener = match bind(preferred).await {
        Ok(listener) => listener,
        Err(error) if error.kind() == std::io::ErrorKind::AddrInUse => {
            ensure!(
                port.is_none(),
                "Port {preferred} is busy. Use 'agentshield serve 0' to choose a free port."
            );
            bind(0).await?
        }
        Err(error) => return Err(error.into()),
    };
    println!("AgentShield native lab http://{}", listener.local_addr()?);
    if open {
        let url = format!("http://{}", listener.local_addr()?);
        #[cfg(target_os = "macos")]
        let program = "open";
        #[cfg(target_os = "windows")]
        let program = "explorer.exe";
        #[cfg(not(any(target_os = "macos", target_os = "windows")))]
        let program = "xdg-open";
        let _ = std::process::Command::new(program).arg(url).status();
    }
    axum::serve(listener, router)
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
        })
        .await?;
    Ok(())
}
