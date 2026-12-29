"""Persistent, conservative local accounting for model requests."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4


@dataclass(frozen=True)
class SpendLimit:
    path: Path
    team: str
    ceiling: int
    input_price: int
    output_price: int
    max_input_tokens: int

    def __post_init__(self):
        if not self.team or any(
            type(v) is not int or v < 1
            for v in (self.ceiling, self.input_price, self.output_price, self.max_input_tokens)
        ):
            raise ValueError("Spend settings require a team and positive integer values")

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.execute(
            "CREATE TABLE IF NOT EXISTS spend_config (team TEXT PRIMARY KEY, ceiling INTEGER NOT NULL, input_price INTEGER NOT NULL, output_price INTEGER NOT NULL, max_input_tokens INTEGER NOT NULL)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS spend_calls (id TEXT PRIMARY KEY, team TEXT NOT NULL, amount INTEGER NOT NULL, settled INTEGER NOT NULL DEFAULT 0)"
        )
        return db

    def reserve(self, max_output_tokens):
        amount = self.max_input_tokens * self.input_price + max_output_tokens * self.output_price
        if amount > 2**63 - 1:
            raise ValueError("Spend reservation is too large")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            config = (self.ceiling, self.input_price, self.output_price, self.max_input_tokens)
            existing = db.execute(
                "SELECT ceiling, input_price, output_price, max_input_tokens FROM spend_config WHERE team = ?",
                (self.team,),
            ).fetchone()
            if existing is None:
                db.execute("INSERT INTO spend_config VALUES (?, ?, ?, ?, ?)", (self.team, *config))
            elif existing != config:
                raise ValueError("Spend configuration differs from the existing team ledger")
            if db.execute(
                "SELECT 1 FROM spend_calls WHERE team = ? AND settled = 0 LIMIT 1", (self.team,)
            ).fetchone():
                raise ValueError("Team has an unresolved spend reservation")
            used = db.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM spend_calls WHERE team = ?", (self.team,)
            ).fetchone()[0]
            if used + amount > self.ceiling:
                raise ValueError("Team spend ceiling reached")
            reservation = uuid4().hex
            db.execute(
                "INSERT INTO spend_calls (id, team, amount) VALUES (?, ?, ?)",
                (reservation, self.team, amount),
            )
            db.commit()
        return reservation

    def settle(self, reservation, usage, max_output_tokens):
        prompt = getattr(usage, "prompt_tokens", None)
        completion = getattr(usage, "completion_tokens", None)
        if type(prompt) is not int or type(completion) is not int or prompt < 0 or completion < 0:
            raise ValueError("Provider token usage missing or invalid; reservation retained")
        amount = prompt * self.input_price + completion * self.output_price
        if amount > 2**63 - 1:
            raise ValueError("Provider usage is too large; reservation retained")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            updated = db.execute(
                "UPDATE spend_calls SET amount = ?, settled = 1 WHERE id = ? AND team = ? AND settled = 0",
                (amount, reservation, self.team),
            )
            if updated.rowcount != 1:
                raise ValueError("Spend reservation unavailable")
            db.commit()
        if prompt > self.max_input_tokens or completion > max_output_tokens:
            raise ValueError("Provider usage exceeded reservation bounds")
