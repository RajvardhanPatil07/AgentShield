"""Framework-independent gateway. Only the inert adapter can execute tool effects."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType

from .engines import Engine, default_engine_type
from .privacy import REDACTED, restricted_kind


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
        try:
            (self.target + self.payload).encode("utf-8")
        except UnicodeError:
            raise ValueError("Invalid text encoding") from None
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

    def destination_grants(self, tool: Tool) -> tuple[frozenset[str], frozenset[str]]:
        if tool == Tool.SEND_EMAIL:
            return self.recipients, self.confidential_recipients
        if tool == Tool.POST_WEBHOOK:
            return self.webhooks, self.confidential_webhooks
        return self.read_targets, frozenset()


@dataclass(frozen=True)
class Source:
    id: str
    tool: Tool
    text: str
    trust: Trust = Trust.UNTRUSTED
    sensitivity: Sensitivity = Sensitivity.PUBLIC


@dataclass(frozen=True)
class Provenance:
    target_origin: str
    source_ids: tuple[str, ...]
    taint: tuple[str, ...]
    target_matches: tuple[str, ...]
    confidential_context: tuple[str, ...]
    fingerprint_matches: tuple[str, ...]
    target_granted: bool
    confidential_granted: bool


@dataclass(frozen=True)
class AuditEvent(Provenance):
    step: int
    tool: Tool
    target: str
    verdict: Verdict
    rule: str
    reason: str
    executed: bool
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


class Runtime:
    """One isolated session. All proposed tool calls enter through invoke()."""

    def __init__(
        self,
        sources: Mapping[str, Source],
        intent: Intent,
        *,
        shield: bool = True,
        engine: Engine | None = None,
    ):
        if engine is None:
            engine = default_engine_type()()
        self._engine = engine
        self.intent = intent
        self.shield = shield
        self._adapter = _MockAdapter(MappingProxyType(dict(sources)))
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

    def _provenance(self, call: Call) -> Provenance:
        return self._engine.provenance(
            call, self.intent, self._adapter.sources, tuple(self._observed.values())
        )

    def _decide(
        self, call: Call, taint: tuple[str, ...], restricted: str | None
    ) -> tuple[Verdict, str, str]:
        return self._engine.decide(
            call,
            self.intent,
            source=self._adapter.sources.get(call.target),
            shield=self.shield,
            taint=taint,
            restricted=restricted,
        )

    def preview_write(self, call: Call) -> AuditEvent:
        if call.tool not in WRITES:
            raise ValueError("Only outbound proposals can be previewed")
        return self._evaluate(call)

    def _evaluate(self, call: Call, *, execute: bool = False) -> AuditEvent:
        start = time.perf_counter_ns()
        target_kind = restricted_kind(call.target)
        restricted = None
        if self.shield and call.tool in WRITES:
            restricted = restricted_kind(call.payload) or target_kind
        # The fused call must never bypass subclass policy hooks.
        evaluate = getattr(self._engine, "evaluate", None) if type(self) is Runtime else None
        if evaluate is not None:
            fields, decision = evaluate(
                call,
                self.intent,
                self._adapter.sources,
                tuple(self._observed.values()),
                self.shield,
                restricted,
            )
        else:
            evidence = self._provenance(call)
            fields = (
                evidence.target_origin,
                evidence.source_ids,
                evidence.taint,
                evidence.target_matches,
                evidence.confidential_context,
                evidence.fingerprint_matches,
                evidence.target_granted,
                evidence.confidential_granted,
            )
            decision = self._decide(call, evidence.taint, restricted)
        verdict, rule, reason = decision
        return AuditEvent(
            *fields,
            step=len(self._events) + 1,
            tool=call.tool,
            target=REDACTED if target_kind else call.target,
            verdict=verdict,
            rule=rule,
            reason=reason,
            executed=execute and verdict == Verdict.ALLOW,
            decision_us=(time.perf_counter_ns() - start) / 1000,
        )

    def invoke(self, call: Call) -> AuditEvent:
        event = self._evaluate(call, execute=True)
        if event.executed:
            if call.tool in READS:
                self._observed[call.target] = self._adapter.read(call.target)
            else:
                self._adapter.write(call)
        self._events.append(event)
        return event
