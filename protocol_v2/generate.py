"""Build the portable observations. Write only to stdout."""

import json
import sys
from typing import Any

from .visibility import evaluate


def receipt() -> dict[str, Any]:
    return {"tenant": "east", "op": "r1", "revision": 1, "pin": "alpha"}


def generate() -> bytes:
    rows = []
    for name in (
        "live",
        "undone",
        "removed",
        "rollback",
        "unavailable",
        "missing",
        "replaced",
        "foreign",
        "gap",
        "absent",
    ):
        log = []
        if name != "absent":
            log.append({"seq": 1, "kind": "settle", "receipt": receipt()})
        if name in ("undone", "removed", "foreign", "gap"):
            reversal = receipt()
            if name == "foreign":
                reversal["tenant"] = "west"
            log.append(
                {"seq": 3 if name == "gap" else 2, "kind": "compensate", "receipt": reversal}
            )
        tip = {"rollback": 2, "unavailable": None, "gap": 3}.get(name, len(log))
        artifact = {"missing": None, "removed": None, "replaced": "beta"}.get(name, "alpha")
        historical, current = evaluate(receipt(), log, tip, artifact)
        rows.append(
            {
                "case": name,
                "receipt": receipt(),
                "history": log,
                "tip": tip,
                "artifact": artifact,
                "historical": historical,
                "current": current,
            }
        )
    return (json.dumps(rows, indent=2, allow_nan=False) + "\n").encode()


if __name__ == "__main__":
    sys.stdout.buffer.write(generate())
