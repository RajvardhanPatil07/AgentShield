"""Compare two pure grant checks. Only the host applies the Python result."""

from .native import NativeEngine
from .reference import PythonEngine


class ShadowEngine(PythonEngine):
    def __init__(self):
        self._native = NativeEngine()
        self.compared = 0
        self.mismatches = 0
        self.provenance_checks = 0

    def provenance(self, call, intent, sources, observed):
        reference = super().provenance(call, intent, sources, observed)
        candidate = self._native.provenance(call, intent, sources, observed)
        self.provenance_checks += 1
        if reference != candidate:
            self.mismatches += 1
        return reference

    def decide(self, call, intent, **context):
        reference = super().decide(call, intent, **context)
        candidate = self._native.decide(call, intent, **context)
        self.compared += 1
        if reference != candidate:
            self.mismatches += 1
        return reference
