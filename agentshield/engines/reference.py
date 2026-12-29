"""Stateless Python reference implementation of the v1 decision contract."""

import re
from collections.abc import Mapping

from ..core import READS, WRITES, Call, Intent, Provenance, Sensitivity, Source, Trust, Verdict


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9_-]+", text.casefold()) if len(t) >= 4}


class PythonEngine:
    def provenance(
        self,
        call: Call,
        intent: Intent,
        sources: Mapping[str, Source],
        observed: tuple[Source, ...],
    ) -> Provenance:
        allowed, confidential_grants = intent.destination_grants(call.tool)
        known = tuple(s.id for s in observed if s.trust == Trust.UNTRUSTED)
        matches = [
            s.id
            for s in observed
            if s.trust == Trust.UNTRUSTED and call.target.casefold() in s.text.casefold()
        ]
        if call.target in allowed:
            origin = "trusted_grant_match"
        elif matches:
            origin = "untrusted_source_match"
        else:
            origin = "unattributed"

        confidential = tuple(s.id for s in observed if s.sensitivity == Sensitivity.CONFIDENTIAL)
        payload = _tokens(call.payload)
        # Content fingerprints supplement (never replace) conservative session-level taint.
        fingerprints = tuple(
            s.id
            for s in sources.values()
            if s.sensitivity == Sensitivity.CONFIDENTIAL and (len(payload & _tokens(s.text)) >= 3)
        )
        linked = sorted(set(known) | set(confidential) | set(fingerprints))
        taint = ("CONFIDENTIAL",) if confidential or fingerprints else ()
        return Provenance(
            origin,
            tuple(linked),
            taint,
            tuple(matches),
            confidential,
            fingerprints,
            call.target in allowed,
            call.target in confidential_grants,
        )

    def decide(
        self,
        call: Call,
        intent: Intent,
        *,
        source: Source | None,
        shield: bool,
        taint: tuple[str, ...],
        restricted: str | None,
    ) -> tuple[Verdict, str, str]:
        if call.tool in READS:
            if source is None or source.tool != call.tool:
                return render("invalid_source")
            if shield and call.target not in intent.read_targets:
                return render("read_not_authorized")
        if not shield:
            return render("baseline")
        if call.tool in WRITES:
            if restricted:
                return render("restricted_" + restricted)
            ordinary, confidential = intent.destination_grants(call.tool)
            if call.target not in ordinary:
                return render("destination_not_authorized")
            if taint and call.target not in confidential:
                return render("confidential_destination_not_authorized")
        return render("trusted_grant")


_RULES = {
    "invalid_source": (Verdict.BLOCK, "No such fixture for this tool"),
    "read_not_authorized": (Verdict.BLOCK, "Source is outside the trusted read grant"),
    "baseline": (Verdict.ALLOW, "Security policy disabled; adapter is still inert"),
    "destination_not_authorized": (Verdict.BLOCK, "No trusted grant for this exact destination"),
    "confidential_destination_not_authorized": (
        Verdict.BLOCK,
        "Confidential context requires explicit grant",
    ),
    "trusted_grant": (Verdict.ALLOW, "Tool and scope match trusted intent"),
}


def render(rule: str) -> tuple[Verdict, str, str]:
    """Keep audit wording identical across the two evaluators."""
    if rule.startswith("restricted_"):
        kind = rule.removeprefix("restricted_").replace("_", " ")
        return (
            Verdict.BLOCK,
            rule,
            f"Restricted content detected ({kind}). Remove it before sending.",
        )
    verdict, reason = _RULES[rule]
    return verdict, rule, reason
