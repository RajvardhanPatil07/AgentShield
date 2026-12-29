"""Rust grant and provenance checks with host Unicode folding."""

from functools import lru_cache
from importlib import import_module

from ..core import Provenance, Sensitivity, Trust
from .reference import render


class NativeEngineError(RuntimeError):
    """A required extension or decision failed validation. Never retry with another engine."""


@lru_cache(maxsize=1)
def _validated_intent(version, intent):
    if version != 1 or not all(
        callable(getattr(intent, name, None)) for name in ("provenance", "decide", "evaluate")
    ):
        raise NativeEngineError("Incompatible agentshield-native contract")
    return intent


class NativeEngine:
    def __init__(self):
        try:
            extension = import_module("agentshield_native")
        except (ImportError, OSError):
            raise NativeEngineError(
                "Install the agentshield-native wheel for this platform"
            ) from None
        self._intent = _validated_intent(
            getattr(extension, "CONTRACT_VERSION", None), getattr(extension, "NativeIntent", None)
        )
        self._cached = None

    def _grants(self, intent):
        # Cache one frozen grant snapshot, never an observation, effect or decision.
        cached = self._cached
        if cached is not None and cached[0] is intent:
            return cached[1]
        grants = self._intent(
            read_targets=intent.read_targets,
            recipients=intent.recipients,
            webhooks=intent.webhooks,
            confidential_recipients=intent.confidential_recipients,
            confidential_webhooks=intent.confidential_webhooks,
        )
        self._cached = (intent, grants)
        return grants

    @staticmethod
    def _inputs(call, sources, observed):
        # A fingerprint needs three four-character tokens plus two separators.
        payload = call.payload.casefold()
        private = (
            [
                (s.id, s.text.casefold())
                for s in sources.values()
                if s.sensitivity == Sensitivity.CONFIDENTIAL
            ]
            if len(payload) >= 14
            else []
        )
        return (
            (call.tool, call.target, call.payload),
            (call.target.casefold(), payload),
            [
                (
                    s.id,
                    s.text.casefold(),
                    s.trust == Trust.UNTRUSTED,
                    s.sensitivity == Sensitivity.CONFIDENTIAL,
                )
                for s in observed
            ],
            private,
        )

    @staticmethod
    def _fields(value):
        origin, ids, tainted, matches, context, fingerprints, granted, release = value
        if (
            origin not in ("trusted_grant_match", "untrusted_source_match", "unattributed")
            or type(tainted) is not bool
            or type(granted) is not bool
            or type(release) is not bool
            or tainted != bool(context or fingerprints)
            or (release and not granted)
        ):
            raise NativeEngineError("Malformed native provenance")
        for group in (ids, matches, context, fingerprints):
            if type(group) is not list:
                raise NativeEngineError("Malformed native provenance")
            for item in group:
                if type(item) is not str:
                    raise NativeEngineError("Malformed native provenance")
        return (
            origin,
            tuple(ids),
            ("CONFIDENTIAL",) if tainted else (),
            tuple(matches),
            tuple(context),
            tuple(fingerprints),
            granted,
            release,
        )

    def evaluate(self, call, intent, sources, observed, shield, restricted):
        source = sources.get(call.target)
        try:
            value, result = self._grants(intent).evaluate(
                *self._inputs(call, sources, observed),
                (source.tool if source is not None else None, shield, restricted),
            )
            fields = self._fields(value)
        except NativeEngineError:
            raise
        except Exception:
            raise NativeEngineError("Native evaluation failed") from None
        return fields, self._decision(result, shield, restricted)

    def provenance(self, call, intent, sources, observed):
        try:
            value = self._grants(intent).provenance(*self._inputs(call, sources, observed))
            return Provenance(*self._fields(value))
        except NativeEngineError:
            raise
        except Exception:
            raise NativeEngineError("Native provenance failed") from None

    def decide(self, call, intent, *, source, shield, taint, restricted):
        try:
            grants = self._grants(intent)
            result = grants.decide(
                (call.tool.value, call.target, call.payload),
                source_tool=source.tool.value if source is not None else None,
                shield=shield,
                tainted=bool(taint),
                restricted=restricted,
            )
        except Exception:
            raise NativeEngineError("Native decision failed") from None
        return self._decision(result, shield, restricted)

    @staticmethod
    def _decision(result, shield, restricted):
        if (
            type(result) is not tuple
            or len(result) != 2
            or type(result[0]) is not str
            or type(result[1]) is not str
        ):
            raise NativeEngineError("Malformed native decision")
        verdict, rule = result
        if rule == "baseline" and shield:
            raise NativeEngineError("Unexpected baseline decision")
        if (restricted and rule != f"restricted_{restricted}") or (
            not restricted and rule.startswith("restricted_")
        ):
            raise NativeEngineError("Inconsistent restriction")
        try:
            decision = render(rule)
        except KeyError:
            raise NativeEngineError("Unknown native rule") from None
        if decision[0].value != verdict:
            raise NativeEngineError("Inconsistent native verdict")
        return decision
