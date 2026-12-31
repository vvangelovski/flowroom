"""Small host values. No peer dependencies."""

import json
import sqlite3
from dataclasses import dataclass
from hashlib import sha256
from typing import Any, Protocol


class Hold(Exception):
    """Stop. Authorization, ownership or evidence is insufficient."""


def need(value: object) -> None:
    if not value:
        raise Hold("ownership or evidence mismatch")


def encode(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class Intent:
    op: str = "r1"
    data: bytes = b"alpha"
    revision: int = 1
    tenant: str = "east"
    key: str = "case-7"
    actor: str = "A"

    def __post_init__(self) -> None:
        need(type(self.data) is bytes and type(self.revision) is int and self.revision > 0)
        need(
            all(
                type(v) is str and v.isidentifier() and len(v) <= 32
                for v in (self.op, self.tenant, self.actor)
            )
        )
        need(
            type(self.key) is str
            and 1 <= len(self.key) <= 128
            and self.key.strip()
            and "\0" not in self.key
        )

    def projection(self) -> dict[str, Any]:
        return {
            "v": 1,
            "tenant": self.tenant,
            "key": self.key,
            "op": self.op,
            "revision": self.revision,
            "fence": self.revision,
            "size": len(self.data),
            "sha256": sha256(self.data).hexdigest(),
        }

    @property
    def run(self) -> str:
        return self.tenant + "/" + self.op

    @property
    def bound(self) -> str:
        return encode(
            self.projection()
            | {"actor": self.actor, "source": "upload", "bytes": self.data.hex()}
        )

    @classmethod
    def parse(cls, text: str) -> "Intent":
        d = json.loads(text)
        i = cls(
            d["op"], bytes.fromhex(d["bytes"]), d["revision"], d["tenant"], d["key"], d["actor"]
        )
        need(i.bound == text)
        return i


@dataclass(frozen=True)
class Owner:
    intent: Intent
    epoch: int
    until: int

    def __post_init__(self) -> None:
        need(type(self.epoch) is int and type(self.until) is int)


class Codec(Protocol):
    def validate(
        self, db: sqlite3.Connection, intent: Intent, kind: str, write: bool
    ) -> None: ...
