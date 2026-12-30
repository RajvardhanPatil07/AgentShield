"""Ed25519 signatures over canonical evidence, verified against an independent public key."""

import argparse
import base64
import hashlib
import json
import os
import stat
import tempfile
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

_INVALID_KEY = "Invalid signing key; restore the original key from a trusted backup"
_PUBLICATION_WAIT = 2.0


class _PublishingKey(Exception):
    """An atomic hard-link publication may briefly contain two link names."""


def _check_key_metadata(info):
    if (
        not stat.S_ISREG(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        or info.st_size != 32
    ):
        raise ValueError(_INVALID_KEY)
    if os.name == "posix":
        mode = stat.S_IMODE(info.st_mode)
        if info.st_uid != os.geteuid() or mode not in (0o400, 0o600):
            raise ValueError(_INVALID_KEY)
    if info.st_nlink == 2:
        raise _PublishingKey()
    if info.st_nlink != 1:
        raise ValueError(_INVALID_KEY)


def _same_snapshot(first, second):
    return (
        os.path.samestat(first, second)
        and first.st_size == second.st_size
        and first.st_mtime_ns == second.st_mtime_ns
        and first.st_ctime_ns == second.st_ctime_ns
    )


def _read_key_once(path):
    # lstat rejects non-regular objects before opening them. O_NOFOLLOW closes
    # the final-component substitution race on POSIX; O_NONBLOCK also avoids
    # blocking on a FIFO substituted between lstat and open. On platforms where
    # O_NOFOLLOW is absent, validate the opened handle and recheck the path
    # before reading any bytes (including the Windows reparse-point flag).
    observed = path.lstat()
    _check_key_metadata(observed)
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    try:
        fd = os.open(path, flags)
    except OSError:
        # Only an initially missing path may lead to key generation. A path that
        # disappears or changes while being opened is invalid, not a new identity.
        raise ValueError(_INVALID_KEY) from None
    try:
        opened = os.fstat(fd)
        current = path.lstat()
        _check_key_metadata(opened)
        _check_key_metadata(current)
        if not _same_snapshot(observed, opened) or not _same_snapshot(opened, current):
            raise ValueError(_INVALID_KEY)
        raw = os.read(fd, 33)
        after = os.fstat(fd)
        current = path.lstat()
        _check_key_metadata(after)
        _check_key_metadata(current)
        if (
            len(raw) != 32
            or not _same_snapshot(opened, after)
            or not _same_snapshot(after, current)
        ):
            raise ValueError(_INVALID_KEY)
    except OSError:
        raise ValueError(_INVALID_KEY) from None
    finally:
        os.close(fd)
    return Ed25519PrivateKey.from_private_bytes(raw)


def load_key(path):
    """Read a private, single-link key; never create or replace an existing key."""
    deadline = time.monotonic() + _PUBLICATION_WAIT
    publishing = False
    while True:
        try:
            return _read_key_once(path)
        except _PublishingKey:
            # Exclusive hard-link publication is atomic, but its temporary name
            # may still exist. Never read a multiply linked key; wait only for
            # the complete publication to become single-linked.
            publishing = True
            if time.monotonic() >= deadline:
                raise ValueError(_INVALID_KEY) from None
            time.sleep(0.01)
        except FileNotFoundError:
            if publishing:
                raise ValueError(_INVALID_KEY) from None
            raise


def keypair(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        return load_key(path)
    except FileNotFoundError:
        pass
    key = Ed25519PrivateKey.generate()
    # Write the complete private key into a private sibling before publishing its name.
    # A hard link provides exclusive atomic publication; after removing our
    # temporary name, every caller validates and reads the winning identity.
    fd, temporary = tempfile.mkstemp(prefix=".signing-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(key.private_bytes_raw())
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass
    finally:
        os.unlink(temporary)
    return load_key(path)


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()


def seal(data, key):
    body = {"format": "agentshield-signed-v1", "evidence": data}
    return {**body, "signature": base64.b64encode(key.sign(canonical(body))).decode()}


def verify(bundle, public):
    if (
        set(bundle) != {"format", "evidence", "signature"}
        or bundle["format"] != "agentshield-signed-v1"
    ):
        raise ValueError("Invalid envelope")
    body = {k: v for k, v in bundle.items() if k != "signature"}
    Ed25519PublicKey.from_public_bytes(public).verify(
        base64.b64decode(bundle["signature"], validate=True), canonical(body)
    )
    return body["evidence"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("public", type=Path)
    args = parser.parse_args()
    try:
        public = args.public.read_bytes()
        verify(json.loads(args.bundle.read_bytes()), public)
    except (InvalidSignature, TypeError, ValueError, OSError):
        parser.error("Signature or file verification failed")
    print("Verified with key fingerprint", hashlib.sha256(public).hexdigest())


if __name__ == "__main__":
    main()
