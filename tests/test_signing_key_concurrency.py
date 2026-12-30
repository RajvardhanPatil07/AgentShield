import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event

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
    if os.name == "posix":
        path.chmod(0o600)
    with pytest.raises(ValueError, match="restore the original key"):
        judge_audit.keypair(path)
    assert path.read_bytes() == b"corrupt original"


def test_reader_waits_for_winning_publication_to_be_single_linked(monkeypatch, tmp_path):
    barrier = Barrier(2, timeout=5)
    observed_link = Event()

    class ConcurrentKey:
        @staticmethod
        def generate():
            barrier.wait()
            return Ed25519PrivateKey.generate()

        from_private_bytes = staticmethod(Ed25519PrivateKey.from_private_bytes)

    path = tmp_path / "key"
    original_link = os.link
    original_lstat = Path.lstat

    def slow_publish(src, dst):
        original_link(src, dst)
        # Hold the winning temporary link until the losing reader sees both
        # names. It must wait rather than use a multiply-linked key.
        assert observed_link.wait(2)

    def observe(self):
        info = original_lstat(self)
        if self == path and info.st_nlink == 2:
            observed_link.set()
        return info

    monkeypatch.setattr(judge_audit, "Ed25519PrivateKey", ConcurrentKey)
    monkeypatch.setattr(os, "link", slow_publish)
    monkeypatch.setattr(Path, "lstat", observe)
    with ThreadPoolExecutor(max_workers=2) as pool:
        keys = list(pool.map(judge_audit.keypair, [path, path]))
    assert observed_link.is_set()
    assert path.stat().st_nlink == 1
    assert keys[0].private_bytes_raw() == keys[1].private_bytes_raw() == path.read_bytes()


@pytest.mark.skipif(os.name != "posix", reason="POSIX ownership and permissions")
@pytest.mark.parametrize("mode", [0o644, 0o660, 0o666, 0o700, 0o000])
def test_insecure_permissions_are_not_read_or_regenerated(mode, tmp_path, monkeypatch):
    path = tmp_path / "key"
    original = judge_audit.keypair(path).private_bytes_raw()
    path.chmod(mode)

    def forbidden_generation():
        pytest.fail("Invalid key must not be regenerated")

    monkeypatch.setattr(judge_audit.Ed25519PrivateKey, "generate", forbidden_generation)
    with pytest.raises(ValueError, match="restore the original key"):
        judge_audit.keypair(path)
    path.chmod(0o600)
    assert path.read_bytes() == original


@pytest.mark.skipif(os.name != "posix", reason="POSIX ownership")
def test_foreign_owner_is_rejected(tmp_path, monkeypatch):
    path = tmp_path / "key"
    original = judge_audit.keypair(path).private_bytes_raw()
    uid = os.geteuid()
    monkeypatch.setattr(os, "geteuid", lambda: uid + 1)
    with pytest.raises(ValueError, match="restore the original key"):
        judge_audit.keypair(path)
    assert path.read_bytes() == original


def test_hardlink_is_rejected_without_changing_either_name(tmp_path, monkeypatch):
    path = tmp_path / "key"
    original = judge_audit.keypair(path).private_bytes_raw()
    other = tmp_path / "other-key"
    os.link(path, other)
    # A genuine hardlink must fail even after the bounded publication grace.
    monkeypatch.setattr(judge_audit, "_PUBLICATION_WAIT", 0)
    with pytest.raises(ValueError, match="restore the original key"):
        judge_audit.keypair(path)
    assert path.stat().st_nlink == 2
    assert path.read_bytes() == other.read_bytes() == original


@pytest.mark.parametrize("dangling", [True, False])
def test_symlink_never_followed_or_replaced(tmp_path, dangling):
    target = tmp_path / "other-key"
    key = None if dangling else judge_audit.keypair(target).private_bytes_raw()
    path = tmp_path / "key"
    try:
        path.symlink_to(target)
    except OSError:
        pytest.skip("Symbolic links unavailable")
    with pytest.raises(ValueError, match="restore the original key"):
        judge_audit.keypair(path)
    assert path.is_symlink() and path.readlink() == target
    assert not target.exists() if dangling else target.read_bytes() == key


def test_directory_and_large_file_are_not_opened(tmp_path, monkeypatch):
    directory = tmp_path / "not-a-file"
    directory.mkdir()
    large = tmp_path / "large-key"
    large.write_bytes(b"x" * 100_000)
    if os.name == "posix":
        large.chmod(0o600)
    original_open = os.open

    def no_unsafe_open(path, *args, **kwargs):
        if path in {directory, large}:
            pytest.fail("Unsafe object should be rejected before open")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", no_unsafe_open)
    for path in (directory, large):
        with pytest.raises(ValueError, match="restore the original key"):
            judge_audit.keypair(path)
    assert directory.is_dir() and large.stat().st_size == 100_000


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFOs unavailable")
def test_fifo_is_rejected_without_blocking(tmp_path):
    path = tmp_path / "key"
    os.mkfifo(path, mode=0o600)
    with pytest.raises(ValueError, match="restore the original key"):
        judge_audit.keypair(path)
    assert path.exists()


def test_secure_read_uses_a_bounded_descriptor_read(tmp_path, monkeypatch):
    path = tmp_path / "key"
    original = judge_audit.keypair(path).private_bytes_raw()
    reads = []
    original_read = os.read

    def record_read(fd, count):
        reads.append(count)
        return original_read(fd, count)

    monkeypatch.setattr(os, "read", record_read)
    assert judge_audit.load_key(path).private_bytes_raw() == original
    assert reads == [33]


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="No-follow descriptor open unavailable")
def test_symlink_substitution_between_lstat_and_open_is_rejected(tmp_path, monkeypatch):
    path = tmp_path / "key"
    target = tmp_path / "other"
    original = judge_audit.keypair(path).private_bytes_raw()
    other_key = judge_audit.keypair(target).private_bytes_raw()
    original_open = os.open

    def substitute(name, flags, *args, **kwargs):
        if name == path:
            assert flags & os.O_NOFOLLOW
            path.rename(tmp_path / "original")
            path.symlink_to(target)
        return original_open(name, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", substitute)
    with pytest.raises(ValueError, match="restore the original key"):
        judge_audit.keypair(path)
    assert path.is_symlink()
    assert (tmp_path / "original").read_bytes() == original
    assert target.read_bytes() == other_key
