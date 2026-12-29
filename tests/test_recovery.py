import sqlite3

import pytest
from cryptography.fernet import Fernet

from agentshield.recovery import backup, restore


def setup(tmp_path):
    source = tmp_path / "source"
    source.mkdir(mode=0o700)
    key = tmp_path / "backup.key"
    key.write_bytes(Fernet.generate_key())
    key.chmod(0o600)
    with sqlite3.connect(source / "team.sqlite3") as db:
        db.executescript("""
        CREATE TABLE settings(name TEXT PRIMARY KEY,value TEXT);
        INSERT INTO settings VALUES('paused','0');
        CREATE TABLE deliveries(id TEXT PRIMARY KEY,status TEXT,payload BLOB);
        INSERT INTO deliveries VALUES('a','pending','secret payload');
        INSERT INTO deliveries VALUES('b','sending','secret payload');
        INSERT INTO deliveries VALUES('c','accepted','secret payload');
        CREATE TABLE journal(seq INTEGER PRIMARY KEY,at INTEGER,id TEXT,actor TEXT,state TEXT);
        CREATE TABLE audit_sink(singleton INTEGER PRIMARY KEY,collector TEXT,source TEXT,cursor INTEGER);
        INSERT INTO audit_sink VALUES(1,'collector','old-source',15);
        """)
    return source, key


def test_backup_restore_starts_paused_and_discards_payloads(tmp_path):
    source, key = setup(tmp_path)
    archive = tmp_path / "archive"
    backup(source, "team", key, archive)
    assert b"secret payload" not in archive.read_bytes()
    dest = tmp_path / "restored"
    dest.mkdir(mode=0o700)
    target = restore(archive, "team", key, dest)
    with sqlite3.connect(target) as db:
        assert db.execute("SELECT value FROM settings WHERE name='paused'").fetchone() == ("1",)
        assert db.execute("SELECT id,status,payload FROM deliveries ORDER BY id").fetchall() == [
            ("a", "expired", None),
            ("b", "unknown", None),
            ("c", "accepted", None),
        ]
        assert db.execute("SELECT state FROM journal ORDER BY seq").fetchall() == [
            ("expired",),
            ("unknown",),
        ]
        assert (
            db.execute("SELECT name FROM sqlite_master WHERE name='audit_sink'").fetchone() is None
        )
    assert b"secret payload" not in target.read_bytes()


def test_restore_rejects_wrong_tenant_key_and_nonempty_directory(tmp_path):
    source, key = setup(tmp_path)
    archive = tmp_path / "archive"
    backup(source, "team", key, archive)
    dest = tmp_path / "restored"
    dest.mkdir(mode=0o700)
    with pytest.raises(ValueError):
        restore(archive, "other", key, dest)
    wrong = tmp_path / "wrong.key"
    wrong.write_bytes(Fernet.generate_key())
    wrong.chmod(0o600)
    with pytest.raises(ValueError):
        restore(archive, "team", wrong, dest)
    (dest / "existing").touch()
    with pytest.raises(ValueError, match="empty"):
        restore(archive, "team", key, dest)


def test_rejects_nonprivate_key(tmp_path):
    source, key = setup(tmp_path)
    key.chmod(0o644)
    with pytest.raises(ValueError, match="private"):
        backup(source, "team", key, tmp_path / "archive")
