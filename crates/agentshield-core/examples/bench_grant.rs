//! Measure only the base check against a prevalidated call and immutable grant.
use agentshield_core::{Call, Context, Grants, Intent, Mode, Tool};
use std::{hint::black_box, time::Instant};

fn main() {
    let intent = Intent::try_from(Grants {
        recipients: ["owner@example.test".into()].into(),
        ..Grants::default()
    })
    .unwrap();
    let call = Call::new(Tool::SendEmail, "owner@example.test", "Summary").unwrap();
    for round in 0..6 {
        let started = Instant::now();
        for _ in 0..1_000_000 {
            black_box(black_box(&intent).decide(
                black_box(&call),
                black_box(Context {
                    mode: Mode::Enforce,
                    source_tool: None,
                    tainted: false,
                    restricted: None,
                }),
            ));
        }
        if round > 0 {
            println!("{}", started.elapsed().as_secs_f64() * 1000.0);
        }
    }
}
