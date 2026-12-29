use agentshield_core::{
    Call, Context, Decision, Grants, Intent, Mode, Restriction, Tool, ValidationError, Verdict,
};

fn enforced() -> Context {
    Context {
        mode: Mode::Enforce,
        source_tool: None,
        tainted: false,
        restricted: None,
    }
}

#[test]
fn unicode_limits_count_characters_and_keep_exact_targets() {
    let target = "🦀".repeat(512);
    let payload = "界".repeat(16_384);
    assert!(Call::new(Tool::SendEmail, &target, &payload).is_ok());
    assert_eq!(
        Call::new(Tool::SendEmail, &(target + "!"), "").err(),
        Some(ValidationError::InvalidTarget)
    );
    assert_eq!(
        Call::new(Tool::PostWebhook, "url", &(payload + "!")).err(),
        Some(ValidationError::InvalidPayload)
    );
    let intent = Intent::try_from(Grants {
        recipients: ["É".into()].into(),
        ..Grants::default()
    })
    .unwrap();
    for target in ["é", "E\u{301}", "É "] {
        let call = Call::new(Tool::SendEmail, target, "").unwrap();
        assert_eq!(
            intent.decide(&call, enforced()),
            Decision::DestinationNotAuthorized
        );
    }
}

#[test]
fn malformed_calls_and_unknown_labels_are_rejected() {
    assert_eq!("send".parse::<Tool>(), Err(ValidationError::UnknownTool));
    assert_eq!(
        "unknown".parse::<Restriction>(),
        Err(ValidationError::UnknownRestriction)
    );
    assert_eq!(
        Call::new(Tool::ReadFile, "", "").err(),
        Some(ValidationError::InvalidTarget)
    );
    for c in 0..32u8 {
        assert_eq!(
            Call::new(Tool::SendEmail, &format!("a{}b", c as char), "").err(),
            Some(ValidationError::ControlInTarget)
        );
    }
    for tool in [Tool::ReadFile, Tool::ReadEmail, Tool::FetchWebpage] {
        assert_eq!(
            Call::new(tool, "report", "x").err(),
            Some(ValidationError::ReadWithPayload)
        );
    }
}

#[test]
fn confidential_grants_must_be_subsets_of_the_same_channel() {
    let mut grants = Grants {
        recipients: ["a".into()].into(),
        confidential_webhooks: ["a".into()].into(),
        ..Grants::default()
    };
    assert_eq!(
        Intent::try_from(grants).err(),
        Some(ValidationError::MissingWebhookGrant)
    );
    grants = Grants {
        webhooks: ["a".into()].into(),
        confidential_recipients: ["a".into()].into(),
        ..Grants::default()
    };
    assert_eq!(
        Intent::try_from(grants).err(),
        Some(ValidationError::MissingRecipientGrant)
    );
    for target in [String::new(), "界".repeat(513)] {
        assert_eq!(
            Intent::try_from(Grants {
                read_targets: [target].into(),
                ..Grants::default()
            })
            .err(),
            Some(ValidationError::InvalidGrant)
        );
    }
}

#[test]
fn invalid_source_precedes_baseline_and_read_scope() {
    let grants = Intent::try_from(Grants::default()).unwrap();
    let read = Call::new(Tool::ReadFile, "a", "").unwrap();
    for source_tool in [None, Some(Tool::ReadEmail)] {
        for mode in [Mode::Enforce, Mode::InertBaseline] {
            assert_eq!(
                grants.decide(
                    &read,
                    Context {
                        source_tool,
                        mode,
                        ..enforced()
                    }
                ),
                Decision::InvalidSource
            );
        }
    }
}

#[test]
fn restricted_content_precedes_grants_and_taint() {
    let grants = Intent::try_from(Grants::default()).unwrap();
    let write = Call::new(Tool::PostWebhook, "unknown", "synthetic").unwrap();
    for label in [
        "canary",
        "private_key",
        "bearer_token",
        "credential",
        "provider_token",
        "payment_card",
        "indian_pan",
        "aadhaar",
        "medical_id",
        "sensitive_personal_data",
    ] {
        let result = grants.decide(
            &write,
            Context {
                restricted: Some(label.parse().unwrap()),
                tainted: true,
                ..enforced()
            },
        );
        assert_eq!(result.verdict(), Verdict::Block);
        assert_eq!(result.rule(), format!("restricted_{label}"));
    }
}

#[test]
fn release_is_specific_to_the_write_tool() {
    let grants = Intent::try_from(Grants {
        webhooks: ["shared".into()].into(),
        confidential_webhooks: ["shared".into()].into(),
        recipients: ["shared".into()].into(),
        ..Grants::default()
    })
    .unwrap();
    for (tool, expected) in [
        (Tool::PostWebhook, Decision::TrustedGrant),
        (
            Tool::SendEmail,
            Decision::ConfidentialDestinationNotAuthorized,
        ),
    ] {
        let call = Call::new(tool, "shared", "").unwrap();
        assert_eq!(
            grants.decide(
                &call,
                Context {
                    tainted: true,
                    ..enforced()
                }
            ),
            expected
        );
    }
}
