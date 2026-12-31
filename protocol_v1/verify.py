"""Blind, standalone verifier. Never imports the host or supplied code."""

import json
import sys
from hashlib import sha256
from pathlib import Path
from typing import Any


def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def canonical(x: object) -> str:
    return json.dumps(x, sort_keys=True, allow_nan=False)


def vector(op: str) -> dict[str, Any]:
    raw = {"r1": b"alpha", "r2": b"beta", "r3": b"gamma"}[op]
    n = 1 if op == "r1" else 2
    return {
        "tenant": "east",
        "key": "case-7",
        "v": 1,
        "op": op,
        "revision": n,
        "fence": n,
        "size": len(raw),
        "sha256": sha256(raw).hexdigest(),
    }


def expected() -> dict[str, tuple[object, ...]]:
    a, b, g = map(vector, ("r1", "r2", "r3"))
    return {
        "intent_only": (a, None, None, False),
        "published": (a, a, None, False),
        "appended": (a, a, a, False),
        "complete": (a, a, a, True),
        "split": (b, b, g, True),
        "lost_event": (a, a, None, True),
        "lost_artifact": (a, None, a, True),
        "stale": (b, b | {"fence": 1}, None, False),
        "wrong_tenant": (a, a, a | {"tenant": "west"}, True),
        "corrupt": (a, a | {"size": 6}, a, True),
    }


def evaluate(i: object, a: object, e: object, settled: object) -> str:
    if type(settled) is not bool or not any(
        canonical(i) == canonical(vector(k)) for k in ("r1", "r2", "r3")
    ):
        return "quarantine"
    if any(x is not None and canonical(x) != canonical(i) for x in (a, e)):
        return "quarantine"
    if (e is not None and a is None) or (settled and e is None):
        return "quarantine"
    return "verified" if settled else "pending"


def check(data: bytes) -> None:
    if len(data) >= 65536:
        raise ValueError("size")
    rows = json.loads(data.decode("utf8"), object_pairs_hook=unique)
    remaining = expected()
    if not isinstance(rows, list):
        raise ValueError("array required")
    fields = ("intent", "artifact", "event", "settled")
    for row in rows:
        if (
            not isinstance(row, dict)
            or set(row) != {"case", "verdict", *fields}
            or type(row["case"]) is not str
        ):
            raise ValueError("schema")
        name = row["case"]
        args = tuple(row[k] for k in fields)
        if name not in remaining or canonical(args) != canonical(remaining.pop(name)):
            raise ValueError("fixture " + name)
        if row["verdict"] != evaluate(*args):
            raise ValueError("wrong verdict " + name)
    if remaining:
        raise ValueError("missing cases")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Pass at least one local export")
    for path in sys.argv[1:]:
        with Path(path).open("rb") as f:
            check(f.read(65536))
        print(path, "valid")
