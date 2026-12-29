"""Private engine boundary. Only the host can observe reads or execute a write."""

from __future__ import annotations

from collections.abc import Mapping
from functools import cache
from importlib.util import find_spec
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from ..core import Call, Intent, Provenance, Source, Verdict


class Engine(Protocol):
    def provenance(
        self,
        call: Call,
        intent: Intent,
        sources: Mapping[str, Source],
        observed: tuple[Source, ...],
    ) -> Provenance: ...

    def decide(
        self,
        call: Call,
        intent: Intent,
        *,
        source: Source | None,
        shield: bool,
        taint: tuple[str, ...],
        restricted: str | None,
    ) -> tuple[Verdict, str, str]: ...


@cache
def default_engine_type() -> type[Engine]:
    """Resolve once per process. A broken installed extension must fail closed."""
    if find_spec("agentshield_native") is None:
        from .reference import PythonEngine

        return PythonEngine
    from .native import NativeEngine

    return NativeEngine
