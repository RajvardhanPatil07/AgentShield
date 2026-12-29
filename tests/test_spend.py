import asyncio
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from agentshield.budget import ModelLimits, ModelRun
from agentshield.spend import SpendLimit


def settings(tmp_path):
    return SpendLimit(tmp_path / "spend.sqlite", "team", 300, 2, 1, 100)


def test_reservations_are_atomic_across_clients(tmp_path):
    spend = settings(tmp_path)

    def reserve():
        try:
            return spend.reserve(100)
        except ValueError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: reserve(), range(2)))
    assert sum(result is not None for result in results) == 1


def test_settlement_and_configuration_persist(tmp_path):
    spend = settings(tmp_path)
    reservation = spend.reserve(100)
    spend.settle(reservation, SimpleNamespace(prompt_tokens=20, completion_tokens=10), 100)
    with pytest.raises(ValueError, match="ceiling"):
        spend.reserve(100)
    changed = SpendLimit(spend.path, "team", 500, 2, 1, 100)
    with pytest.raises(ValueError, match="configuration"):
        changed.reserve(100)


def test_missing_usage_retains_reservation_and_blocks_next_call(tmp_path):
    spend = settings(tmp_path)

    class Client:
        def with_options(self, **kwargs):
            return self

        @property
        def chat(self):
            return self

        @property
        def completions(self):
            return self

        async def create(self, **kwargs):
            return SimpleNamespace(usage=None)

    run = ModelRun(Client(), "fixture", ModelLimits(max_output_tokens=100), spend)
    with pytest.raises(ValueError, match="usage missing"):
        asyncio.run(run.complete(messages=[]))
    with pytest.raises(ValueError, match="unresolved"):
        asyncio.run(run.complete(messages=[]))


def test_provider_overrun_records_actual_usage(tmp_path):
    spend = settings(tmp_path)
    reservation = spend.reserve(100)
    with pytest.raises(ValueError, match="exceeded"):
        spend.settle(reservation, SimpleNamespace(prompt_tokens=200, completion_tokens=100), 100)
    with pytest.raises(ValueError, match="ceiling"):
        spend.reserve(100)
