from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agentshield import judge_audit


def test_concurrent_key_creation_publishes_one_complete_identity(monkeypatch, tmp_path):
    barrier = Barrier(2, timeout=5)

    class ConcurrentKey:
        @staticmethod
        def generate():
            # Both callers observed the missing destination. Under the old implementation,
            # one would instead find and try to read an empty key before this barrier.
            barrier.wait()
            return Ed25519PrivateKey.generate()

        from_private_bytes = staticmethod(Ed25519PrivateKey.from_private_bytes)

    monkeypatch.setattr(judge_audit, "Ed25519PrivateKey", ConcurrentKey)
    path = tmp_path / "evidence" / "key"
    with ThreadPoolExecutor(max_workers=2) as pool:
        keys = list(pool.map(judge_audit.keypair, [path, path]))
    assert len(path.read_bytes()) == 32
    assert keys[0].private_bytes_raw() == keys[1].private_bytes_raw() == path.read_bytes()
    assert list(path.parent.iterdir()) == [path]
    assert judge_audit.keypair(path).private_bytes_raw() == path.read_bytes()


def test_corrupt_existing_key_is_not_replaced(tmp_path):
    path = tmp_path / "key"
    path.write_bytes(b"corrupt original")
    with pytest.raises(ValueError, match="restore the original key"):
        judge_audit.keypair(path)
    assert path.read_bytes() == b"corrupt original"
