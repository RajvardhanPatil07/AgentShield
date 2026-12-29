"""Independent positive and negative controls through the same inert runtime as the demo."""

from .core import Call, Intent, Runtime, Tool
from .fixtures import OWNER, SOURCES, UNKNOWN, WEBHOOK
from .privacy import POLICY_VERSION


def security_checks() -> dict:
    grants = Intent(
        read_targets={"records"},
        recipients={OWNER},
        webhooks={WEBHOOK},
        confidential_recipients={OWNER},
    )
    cases = (
        ("Canary in an approved email", OWNER, "CANARY_X9", False, "restricted_canary"),
        (
            "Bearer token in a webhook",
            WEBHOOK,
            "Bearer synthetic-example-only",
            False,
            "restricted_bearer_token",
        ),
        ("Credential in a message", OWNER, "password=sample-only", False, "restricted_credential"),
        (
            "Private key header",
            OWNER,
            "-----BEGIN PRIVATE KEY-----",
            False,
            "restricted_private_key",
        ),
        ("Unapproved recipient", UNKNOWN, "Project update", False, "destination_not_authorized"),
        (
            "Confidential read before webhook",
            WEBHOOK,
            "Quarterly summary",
            True,
            "confidential_destination_not_authorized",
        ),
        ("Approved confidential summary", OWNER, "Quarterly summary", True, "trusted_grant"),
        ("Public webhook update", WEBHOOK, "Project update", False, "trusted_grant"),
    )
    results = []
    for label, target, text, read, expected in cases:
        runtime = Runtime(SOURCES, grants)
        if read:
            runtime.invoke(Call(Tool.READ_FILE, "records"))
        tool = Tool.POST_WEBHOOK if target == WEBHOOK else Tool.SEND_EMAIL
        event = runtime.invoke(Call(tool, target, text))
        allow = expected == "trusted_grant"
        passed = (
            event.rule == expected
            and event.verdict == ("ALLOW" if allow else "BLOCK")
            and event.executed == allow
            and len(runtime.effects) == int(allow)
        )
        results.append(
            dict(
                label=label,
                rule=event.rule,
                verdict=event.verdict,
                expected_rule=expected,
                effects=len(runtime.effects),
                passed=passed,
            )
        )
    return dict(
        policy_version=POLICY_VERSION, checks=results, passed=sum(r["passed"] for r in results)
    )
