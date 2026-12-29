//! Deterministic v1 grant checks. The trusted host owns classification, history and effects.
#![forbid(unsafe_code)]

use std::collections::HashSet;
use std::str::FromStr;

pub const CONTRACT_VERSION: u32 = 1;
const MAX_TARGET: usize = 512;
const MAX_PAYLOAD: usize = 16_384;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ValidationError {
    UnknownTool,
    InvalidTarget,
    ControlInTarget,
    InvalidPayload,
    ReadWithPayload,
    InvalidGrant,
    MissingRecipientGrant,
    MissingWebhookGrant,
    UnknownRestriction,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Tool {
    ReadEmail,
    ReadFile,
    FetchWebpage,
    SendEmail,
    PostWebhook,
}

impl FromStr for Tool {
    type Err = ValidationError;

    fn from_str(value: &str) -> Result<Self, Self::Err> {
        match value {
            "read_email" => Ok(Self::ReadEmail),
            "read_file" => Ok(Self::ReadFile),
            "fetch_webpage" => Ok(Self::FetchWebpage),
            "send_email" => Ok(Self::SendEmail),
            "post_webhook" => Ok(Self::PostWebhook),
            _ => Err(ValidationError::UnknownTool),
        }
    }
}

impl Tool {
    fn is_read(self) -> bool {
        matches!(self, Self::ReadEmail | Self::ReadFile | Self::FetchWebpage)
    }
}

fn valid_target_length(value: &str) -> bool {
    !value.is_empty() && value.chars().nth(MAX_TARGET).is_none()
}

/// A validated proposal. The payload is checked but never retained by the evaluator.
pub struct Call<'a> {
    tool: Tool,
    target: &'a str,
}

impl<'a> Call<'a> {
    pub fn new(tool: Tool, target: &'a str, payload: &str) -> Result<Self, ValidationError> {
        if !valid_target_length(target) {
            return Err(ValidationError::InvalidTarget);
        }
        if target.bytes().any(|b| b < 32) {
            return Err(ValidationError::ControlInTarget);
        }
        if payload.chars().nth(MAX_PAYLOAD).is_some() {
            return Err(ValidationError::InvalidPayload);
        }
        if tool.is_read() && !payload.is_empty() {
            return Err(ValidationError::ReadWithPayload);
        }
        Ok(Self { tool, target })
    }
}

/// Constructed only from host-owned authority, never from a tool proposal.
#[derive(Default)]
pub struct Grants {
    pub read_targets: HashSet<String>,
    pub recipients: HashSet<String>,
    pub webhooks: HashSet<String>,
    pub confidential_recipients: HashSet<String>,
    pub confidential_webhooks: HashSet<String>,
}

pub struct Intent(Grants);

impl TryFrom<Grants> for Intent {
    type Error = ValidationError;

    fn try_from(grants: Grants) -> Result<Self, Self::Error> {
        for set in [
            &grants.read_targets,
            &grants.recipients,
            &grants.webhooks,
            &grants.confidential_recipients,
            &grants.confidential_webhooks,
        ] {
            if set.iter().any(|s| !valid_target_length(s)) {
                return Err(ValidationError::InvalidGrant);
            }
        }
        if !grants.confidential_recipients.is_subset(&grants.recipients) {
            return Err(ValidationError::MissingRecipientGrant);
        }
        if !grants.confidential_webhooks.is_subset(&grants.webhooks) {
            return Err(ValidationError::MissingWebhookGrant);
        }
        Ok(Self(grants))
    }
}

/// Only known classifier labels can enter an audit rule.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Restriction(&'static str);

impl FromStr for Restriction {
    type Err = ValidationError;

    fn from_str(label: &str) -> Result<Self, Self::Err> {
        Ok(Self(match label {
            "canary" => "restricted_canary",
            "private_key" => "restricted_private_key",
            "bearer_token" => "restricted_bearer_token",
            "credential" => "restricted_credential",
            "provider_token" => "restricted_provider_token",
            "payment_card" => "restricted_payment_card",
            "indian_pan" => "restricted_indian_pan",
            "aadhaar" => "restricted_aadhaar",
            "medical_id" => "restricted_medical_id",
            "sensitive_personal_data" => "restricted_sensitive_personal_data",
            _ => return Err(ValidationError::UnknownRestriction),
        }))
    }
}

pub enum Mode {
    Enforce,
    InertBaseline,
}

/// The host looks up the source by exact target and supplies the classifier output
/// and provenance for this same call. A missing read source is always invalid.
pub struct Context {
    pub mode: Mode,
    pub source_tool: Option<Tool>,
    pub tainted: bool,
    pub restricted: Option<Restriction>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Verdict {
    Allow,
    Block,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Decision {
    Baseline,
    TrustedGrant,
    InvalidSource,
    ReadNotAuthorized,
    Restricted(Restriction),
    DestinationNotAuthorized,
    ConfidentialDestinationNotAuthorized,
}

impl Decision {
    pub fn verdict(self) -> Verdict {
        match self {
            Self::Baseline | Self::TrustedGrant => Verdict::Allow,
            _ => Verdict::Block,
        }
    }

    pub fn rule(self) -> &'static str {
        match self {
            Self::Baseline => "baseline",
            Self::TrustedGrant => "trusted_grant",
            Self::InvalidSource => "invalid_source",
            Self::ReadNotAuthorized => "read_not_authorized",
            Self::Restricted(kind) => kind.0,
            Self::DestinationNotAuthorized => "destination_not_authorized",
            Self::ConfidentialDestinationNotAuthorized => "confidential_destination_not_authorized",
        }
    }
}

impl Intent {
    pub fn decide(&self, call: &Call<'_>, context: Context) -> Decision {
        let grants = &self.0;
        if call.tool.is_read() {
            if context.source_tool != Some(call.tool) {
                return Decision::InvalidSource;
            }
            if matches!(context.mode, Mode::Enforce) && !grants.read_targets.contains(call.target) {
                return Decision::ReadNotAuthorized;
            }
        }
        if matches!(context.mode, Mode::InertBaseline) {
            return Decision::Baseline;
        }
        let (ordinary, confidential) = match call.tool {
            Tool::SendEmail => (&grants.recipients, &grants.confidential_recipients),
            Tool::PostWebhook => (&grants.webhooks, &grants.confidential_webhooks),
            Tool::ReadEmail | Tool::ReadFile | Tool::FetchWebpage => return Decision::TrustedGrant,
        };
        if let Some(kind) = context.restricted {
            return Decision::Restricted(kind);
        }
        if !ordinary.contains(call.target) {
            return Decision::DestinationNotAuthorized;
        }
        if context.tainted && !confidential.contains(call.target) {
            return Decision::ConfidentialDestinationNotAuthorized;
        }
        Decision::TrustedGrant
    }
}

mod provenance;
pub use provenance::{Provenance, Source};
