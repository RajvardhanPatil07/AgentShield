"""Create and restore encrypted offline outbox backups."""

import argparse
import base64
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}\Z")


def _key(path):
    path = Path(path)
    if not path.is_file() or (os.name == "posix" and path.stat().st_mode & 0o077):
        raise ValueError("Backup key must be a private file")
    try:
        return Fernet(path.read_bytes().strip())
    except (ValueError, TypeError):
        raise ValueError("Invalid backup key") from None


def _tenant(tenant):
    if not isinstance(tenant, str) or not _NAME.fullmatch(tenant):
        raise ValueError("Invalid tenant")
    return tenant


def _private_dir(path):
    if not path.is_dir() or (os.name == "posix" and path.stat().st_mode & 0o077):
        raise ValueError("Directory must exist and be private")


def backup(folder, tenant, key_path, output):
    """Write an encrypted consistent snapshot to a new file."""
    folder, tenant, output = Path(folder), _tenant(tenant), Path(output)
    _private_dir(folder)
    cipher = _key(key_path)
    storage_key = Path(os.environ.get("AGENTSHIELD_SECRETS", folder)) / "storage.key"
    if (
        storage_key.is_file()
        and storage_key.read_bytes().strip() == Path(key_path).read_bytes().strip()
    ):
        raise ValueError("Backup key must differ from the storage key")
    source = folder / f"{tenant}.sqlite3"
    databases = [
        p
        for p in folder.glob("*.sqlite3")
        if not p.name.endswith((".dispatch.sqlite3", ".audit-lock.sqlite3"))
    ]
    if databases != [source]:
        raise ValueError("Source directory must contain exactly the selected tenant database")
    if not source.is_file():
        raise ValueError("Tenant database not found")
    with tempfile.TemporaryDirectory() as temporary:
        snapshot = Path(temporary) / "snapshot.sqlite3"
        with (
            closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(snapshot)) as dst,
        ):
            src.backup(dst)
        data = json.dumps(
            {
                "version": 1,
                "tenant": tenant,
                "database": base64.b64encode(snapshot.read_bytes()).decode("ascii"),
            },
            separators=(",", ":"),
        ).encode()
    encrypted = cipher.encrypt(data)
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(encrypted)


def restore(archive, tenant, key_path, folder):
    """Restore only into an empty private directory, leaving delivery paused."""
    folder, tenant = Path(folder), _tenant(tenant)
    _private_dir(folder)
    if any(folder.iterdir()):
        raise ValueError("Restore directory must be empty")
    cipher = _key(key_path)
    try:
        data = json.loads(cipher.decrypt(Path(archive).read_bytes()))
        if not isinstance(data, dict) or data.get("version") != 1 or data.get("tenant") != tenant:
            raise ValueError("Backup tenant or version mismatch")
        raw = base64.b64decode(data["database"], validate=True)
    except (InvalidToken, KeyError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("Invalid encrypted backup") from None
    target = folder / f"{tenant}.sqlite3"
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
        with closing(sqlite3.connect(target)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Invalid backup database")
            db.execute("INSERT OR REPLACE INTO settings(name,value) VALUES('paused','1')")
            for ident, status in db.execute(
                "SELECT id,status FROM deliveries WHERE status IN ('pending','unreadable','sending')"
            ).fetchall():
                state = "unknown" if status == "sending" else "expired"
                db.execute("UPDATE deliveries SET status=? WHERE id=?", (state, ident))
                db.execute(
                    "INSERT INTO journal(at,id,actor,state) VALUES(strftime('%s','now'),?,'system',?)",
                    (ident, state),
                )
            db.execute("UPDATE deliveries SET payload=NULL")
            # An explicitly restored, paused queue contains no encrypted requests.
            # Bind the operator-provisioned storage key on startup, even if the old
            # key is unavailable. Normal startup never resets this fingerprint.
            db.execute("DELETE FROM settings WHERE name='storage_fingerprint'")
            db.execute("DROP TABLE IF EXISTS audit_sink")
            db.execute("PRAGMA secure_delete=ON")
        with closing(sqlite3.connect(target)) as db:
            db.execute("VACUUM")
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("backup", "restore"):
        command = sub.add_parser(name)
        command.add_argument("--tenant", required=True)
        command.add_argument("--key", type=Path, required=True)
        command.add_argument("--folder", type=Path, required=True)
        command.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "backup":
            backup(args.folder, args.tenant, args.key, args.archive)
        else:
            restore(args.archive, args.tenant, args.key, args.folder)
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"Recovery failed: {error}\n")


if __name__ == "__main__":
    main()
