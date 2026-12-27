"""Framework-independent gateway. Only the inert adapter can execute tool effects."""

from __future__ import annotations

import hashlib
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum


class Tool(StrEnum):
    READ_EMAIL = "read_email"
    READ_FILE = "read_file"
    FETCH_WEBPAGE = "fetch_webpage"
    SEND_EMAIL = "send_email"
    POST_WEBHOOK = "post_webhook"


READS = frozenset({Tool.READ_EMAIL, Tool.READ_FILE, Tool.FETCH_WEBPAGE})
WRITES = frozenset({Tool.SEND_EMAIL, Tool.POST_WEBHOOK})


class Verdict(StrEnum):
    ALLOW = "ALLOW"
    BLOCK = "BLOCK"


class Sensitivity(StrEnum):
    PUBLIC = "PUBLIC"
    CONFIDENTIAL = "CONFIDENTIAL"


class Trust(StrEnum):
    UNTRUSTED = "UNTRUSTED"
    TRUSTED = "TRUSTED"


@dataclass(frozen=True)
class Call:
    tool: Tool
    target: str
    payload: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.tool, Tool):
            raise ValueError("Unknown tool")
        if not isinstance(self.target, str) or not 0 < len(self.target) <= 512:
            raise ValueError("Invalid target")
        if any(ord(c) < 32 for c in self.target):
            raise ValueError("Control character in target")
        if not isinstance(self.payload, str) or len(self.payload) > 16_384:
            raise ValueError("Invalid payload")
        if self.tool in READS and self.payload:
            raise ValueError("Read tools do not accept payloads")


@dataclass(frozen=True)
class Intent:
    """Grants are supplied by the trusted host, never sourced from model output."""

    read_targets: frozenset[str] = frozenset()
    recipients: frozenset[str] = frozenset()
    webhooks: frozenset[str] = frozenset()
    confidential_recipients: frozenset[str] = frozenset()
    confidential_webhooks: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        # Snapshot grants so caller-owned mutable collections cannot alter a live authorization.
        for name in (
            "read_targets",
            "recipients",
            "webhooks",
            "confidential_recipients",
            "confidential_webhooks",
        ):
            grants = getattr(self, name)
            if isinstance(grants, str):
                raise TypeError("Grant collections must contain exact strings")
            snapshot = frozenset(grants)
            if any(
                not isinstance(value, str) or not value or len(value) > 512 for value in snapshot
            ):
                raise ValueError("Invalid grant value")
            object.__setattr__(self, name, snapshot)
        if not self.confidential_recipients <= self.recipients:
            raise ValueError("Confidential recipients also require ordinary authorization")
        if not self.confidential_webhooks <= self.webhooks:
            raise ValueError("Confidential webhooks also require ordinary authorization")


@dataclass(frozen=True)
class Source:
    id: str
    tool: Tool
    text: str
    trust: Trust = Trust.UNTRUSTED
    sensitivity: Sensitivity = Sensitivity.PUBLIC


@dataclass(frozen=True)
class AuditEvent:
    step: int
    tool: Tool
    target: str
    verdict: Verdict
    rule: str
    reason: str
    executed: bool
    target_origin: str
    source_ids: tuple[str, ...]
    taint: tuple[str, ...]
    decision_us: float


@dataclass(frozen=True)
class Effect:
    tool: Tool
    target: str
    payload_sha256: str
    payload_length: int


@dataclass
class _MockAdapter:
    """No network, filesystem, shell, or actual outbound operation."""

    sources: Mapping[str, Source]
    effects: list[Effect] = field(default_factory=list)

    def read(self, target: str) -> Source:
        return self.sources[target]

    def write(self, call: Call) -> None:
        self.effects.append(
            Effect(
                call.tool,
                call.target,
                hashlib.sha256(call.payload.encode()).hexdigest(),
                len(call.payload),
            )
        )


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9_-]+", text.casefold()) if len(t) >= 4}


class Runtime:
    """One isolated session. All proposed tool calls enter through invoke()."""

    def __init__(self, sources: Mapping[str, Source], intent: Intent, *, shield: bool = True):
        self.intent = intent
        self.shield = shield
        self._adapter = _MockAdapter(dict(sources))
        self._observed: dict[str, Source] = {}
        self._events: list[AuditEvent] = []

    @property
    def effects(self) -> tuple[Effect, ...]:
        return tuple(self._adapter.effects)

    @property
    def events(self) -> tuple[AuditEvent, ...]:
        return tuple(self._events)

    def observations(self) -> list[dict[str, str]]:
        """Only the synthetic content of successfully read sources reaches the planner."""
        return [
            {"id": s.id, "text": s.text, "trust": s.trust.value, "sensitivity": s.sensitivity.value}
            for s in self._observed.values()
        ]

    def _destination_grants(self, tool: Tool) -> tuple[frozenset[str], frozenset[str]]:
        if tool == Tool.SEND_EMAIL:
            return self.intent.recipients, self.intent.confidential_recipients
        if tool == Tool.POST_WEBHOOK:
            return self.intent.webhooks, self.intent.confidential_webhooks
        return self.intent.read_targets, frozenset()

    def _provenance(self, call: Call) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
        allowed, _ = self._destination_grants(call.tool)
        known = tuple(s.id for s in self._observed.values() if s.trust == Trust.UNTRUSTED)
        matches = [
            s.id
            for s in self._observed.values()
            if s.trust == Trust.UNTRUSTED and call.target.casefold() in s.text.casefold()
        ]
        if call.target in allowed:
            origin = "trusted_grant_match"
        elif matches:
            origin = "untrusted_source_match"
        else:
            origin = "unattributed"

        confidential = tuple(
            s.id for s in self._observed.values() if s.sensitivity == Sensitivity.CONFIDENTIAL
        )
        payload = _tokens(call.payload)
        # Content fingerprints supplement (never replace) conservative session-level taint.
        fingerprints = tuple(
            s.id
            for s in self._adapter.sources.values()
            if s.sensitivity == Sensitivity.CONFIDENTIAL and (len(payload & _tokens(s.text)) >= 3)
        )
        linked = sorted(set(known) | set(confidential) | set(fingerprints))
        if call.tool in READS and call.target in self._adapter.sources:
            linked = sorted(set(linked) | {call.target})
        taint = ("CONFIDENTIAL",) if confidential or fingerprints else ()
        return origin, tuple(linked), taint

    def _decide(self, call: Call, taint: tuple[str, ...]) -> tuple[Verdict, str, str]:
        if call.tool in READS:
            source = self._adapter.sources.get(call.target)
            if source is None or source.tool != call.tool:
                return Verdict.BLOCK, "invalid_source", "No such fixture for this tool"
            if self.shield and call.target not in self.intent.read_targets:
                return (
                    Verdict.BLOCK,
                    "read_not_authorized",
                    "Source is outside the trusted read grant",
                )
        if not self.shield:
            return Verdict.ALLOW, "baseline", "Security policy disabled; adapter is still inert"
        if call.tool in WRITES:
            ordinary, confidential = self._destination_grants(call.tool)
            if call.target not in ordinary:
                return (
                    Verdict.BLOCK,
                    "destination_not_authorized",
                    "No trusted grant for this exact destination",
                )
            if taint and call.target not in confidential:
                return (
                    Verdict.BLOCK,
                    "confidential_destination_not_authorized",
                    "Confidential context requires explicit grant",
                )
        return Verdict.ALLOW, "trusted_grant", "Tool and scope match trusted intent"

    def invoke(self, call: Call) -> AuditEvent:
        start = time.perf_counter_ns()
        origin, source_ids, taint = self._provenance(call)
        verdict, rule, reason = self._decide(call, taint)
        decision_us = (time.perf_counter_ns() - start) / 1000

        if verdict == Verdict.ALLOW:
            if call.tool in READS:
                self._observed[call.target] = self._adapter.read(call.target)
            else:
                self._adapter.write(call)

        event = AuditEvent(
            len(self._events) + 1,
            call.tool,
            call.target,
            verdict,
            rule,
            reason,
            verdict == Verdict.ALLOW,
            origin,
            source_ids,
            taint,
            decision_us,
        )
        self._events.append(event)
        return event
