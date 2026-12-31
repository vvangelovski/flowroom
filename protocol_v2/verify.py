"""Validate the whole envelope and recompute decisions from the supplied observations."""

import json
import sys
from pathlib import Path
from typing import Any

# Independent fixture descriptions. S = settle, C = compensate,
# W = foreign compensation, G = compensation at sequence three.
CASES: dict[str, tuple[str, int | None, str | None]] = {
    "live": ("S", 1, "alpha"),
    "undone": ("SC", 2, "alpha"),
    "removed": ("SC", 2, None),
    "rollback": ("S", 2, "alpha"),
    "unavailable": ("S", None, "alpha"),
    "missing": ("S", 1, None),
    "replaced": ("S", 1, "beta"),
    "foreign": ("SW", 2, "alpha"),
    "gap": ("SG", 3, "alpha"),
    "absent": ("", 0, "alpha"),
}


def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("duplicate JSON field")
    return result


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, allow_nan=False)


def check(data: bytes) -> None:
    if len(data) >= 65536:
        raise ValueError("corpus too large")
    rows = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    if type(rows) is not list:
        raise ValueError("expected array")
    todo = CASES.copy()
    r = {"tenant": "east", "op": "r1", "revision": 1, "pin": "alpha"}
    entries = {
        "S": {"seq": 1, "kind": "settle", "receipt": r},
        "C": {"seq": 2, "kind": "compensate", "receipt": r},
        "W": {"seq": 2, "kind": "compensate", "receipt": r | {"tenant": "west"}},
        "G": {"seq": 3, "kind": "compensate", "receipt": r},
    }
    for row in rows:
        if not isinstance(row, dict) or set(row) != {
            "case",
            "receipt",
            "history",
            "tip",
            "artifact",
            "historical",
            "current",
        }:
            raise ValueError("unexpected row shape")
        name = row["case"]
        if type(name) is not str or name not in todo:
            raise ValueError("unknown or duplicate case")
        shape, tip, pin = todo.pop(name)
        observed = [row[k] for k in ("receipt", "history", "tip", "artifact")]
        if canonical(observed) != canonical([r, [entries[k] for k in shape], tip, pin]):
            raise ValueError("altered observation " + name)
        # Independent prefix oracle after exact input validation. No generator imports.
        chain = [entries["S"], entries["C"]]
        log = row["history"]
        height = len(log)
        past = log[:1] == chain[:1]
        if (
            log != chain[:height]
            or pin not in (None, r["pin"])
            or (tip is not None and tip < height)
        ):
            current = "conflict"
        elif not past or tip != height:
            current = "unknown"
        elif log == chain:
            current = "reversed"
        else:
            current = "unknown" if pin is None else "active"
        if row["historical"] is not past or row["current"] != current:
            raise ValueError("incorrect decision " + name)
    if todo:
        raise ValueError("missing cases")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Supply a v2 JSON file")
    for path in sys.argv[1:]:
        with Path(path).open("rb") as f:
            check(f.read(65536))
        print(path, "valid")
