"""Create a private host configuration and two separate client keys."""

import argparse
import getpass
import json
import os
import secrets
from pathlib import Path

from cryptography.fernet import Fernet

from .outbox import NAME, Outbox, digest


def initialize(root, tenant, agent, operator, destination, daily_limit):
    if agent == operator or not all(NAME.fullmatch(n) for n in [tenant, agent, operator]):
        raise ValueError(
            "Use distinct agent and operator names with letters, digits, underscores or hyphens."
        )
    credentials = {name: secrets.token_urlsafe(36) for name in (agent, operator)}
    accounts = {
        name: {"role": role, "digest": digest(credentials[name])}
        for name, role in [(agent, "agent"), (operator, "operator")]
    }
    config = dict(
        tenant=tenant, accounts=accounts, destination=destination, daily_limit=daily_limit
    )
    key = Fernet.generate_key()
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    (root / ".gitignore").write_text("*\n")
    Outbox(root, config, key)
    for filename, data in {
        "config.json": json.dumps(config, indent=2).encode(),
        "storage.key": key,
        "agent.key": credentials[agent].encode(),
        "operator.key": credentials[operator].encode(),
    }.items():
        with os.fdopen(
            os.open(root / filename, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
        ) as file:
            file.write(data)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--tenant", required=True)
    p.add_argument("--agent", required=True)
    p.add_argument("--operator", required=True)
    p.add_argument("--daily-limit", type=int, default=10)
    p.add_argument("--kind", choices=["email", "webhook"], required=True)
    args = p.parse_args()
    dest = {"kind": args.kind}
    if args.kind == "email":
        dest.update(
            sender=input("Verified sender: ").strip(),
            recipient=input("Approved recipient: ").strip(),
        )
    else:
        dest["url"] = input("Fixed webhook URL (no credentials): ").strip()
    dest["token"] = (
        getpass.getpass("Provider token (blank only for unauthenticated webhook): ") or None
    )
    try:
        initialize(
            args.folder.expanduser(), args.tenant, args.agent, args.operator, dest, args.daily_limit
        )
    except (FileExistsError, ValueError) as error:
        p.error(str(error))
    print(
        "No delivery was made. Store agent.key and operator.key separately, outside this folder. Set AGENTSHIELD_OUTBOX to",
        args.folder.expanduser().resolve(),
    )


if __name__ == "__main__":
    main()
