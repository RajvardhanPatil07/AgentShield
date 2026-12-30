"""Ed25519 signatures over canonical evidence, verified against an independent public key."""

import argparse
import base64
import hashlib
import json
import os
import tempfile
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


def _read_key(path):
    raw = path.read_bytes()
    if len(raw) != 32:
        raise ValueError("Invalid signing key; restore the original key from a trusted backup")
    return Ed25519PrivateKey.from_private_bytes(raw)


def keypair(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        return _read_key(path)
    except FileNotFoundError:
        pass
    key = Ed25519PrivateKey.generate()
    # Write the complete private key into a private sibling before publishing its name.
    # A hard link provides an exclusive atomic publication: concurrent first starts
    # always load the winning key and never overwrite an existing signing identity.
    fd, temporary = tempfile.mkstemp(prefix=".signing-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(key.private_bytes_raw())
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            return _read_key(path)
        return key
    finally:
        os.unlink(temporary)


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
