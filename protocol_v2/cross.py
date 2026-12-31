"""Portable differential checks for v2 exports. All edits are in memory."""

import json
import sys
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from typing import Any

from .verify import canonical, check
from .visibility import evaluate

type Row = dict[str, Any]


def decide(row: Row) -> None:
    row["historical"], row["current"] = evaluate(
        row["receipt"], row["history"], row["tip"], row["artifact"]
    )


def reject(data: bytes) -> None:
    try:
        check(data)
    except ValueError:
        return
    raise AssertionError("altered corpus accepted")


def pack(rows: list[Row]) -> bytes:
    return canonical(rows).encode()


def challenge(rows: list[Row]) -> None:
    check(pack(rows[::-1]))
    for index, row in enumerate(rows):
        reject(pack(rows[:index] + rows[index + 1 :]))
        for field in ("historical", "current"):
            forged = deepcopy(rows)
            forged[index][field] = (
                not row[field]
                if field == "historical"
                else ("unknown" if row[field] == "active" else "active")
            )
            reject(pack(forged))
    reject(pack(rows + [rows[0]]))
    reject(pack(rows).replace(b'"seq": 1', b'"seq": 2, "seq": 1', 1))
    reject(pack(rows).ljust(65536))
    # Even coherent new labels cannot authorize a different observation.
    undone = next(i for i, row in enumerate(rows) if row["case"] == "undone")
    for mode in (
        "drop",
        "restore",
        "foreign",
        "reverse",
        "duplicate",
        "gap",
        "settle_again",
        "stale",
        "spoof",
        "alias",
        "swap",
        "missing",
        "replace",
    ):
        altered = deepcopy(rows)
        target = altered[undone]
        history = target["history"]
        if mode in ("drop", "restore"):
            history.pop()
            if mode == "restore":
                target["tip"] = 1
        elif mode == "foreign":
            history[1]["receipt"]["tenant"] = "west"
        elif mode == "reverse":
            history.reverse()
        elif mode == "duplicate":
            history.append(history[1])
            target["tip"] = 3
        elif mode == "gap":
            history[1]["seq"] = 3
            target["tip"] = 3
        elif mode == "settle_again":
            history[1]["kind"] = "settle"
        elif mode == "stale":
            target["tip"] = 3
        elif mode == "spoof":
            history[0]["receipt"]["op"] = "r2"
        elif mode == "alias":
            history[1]["receipt"]["revision"] = True
        elif mode == "swap":
            other = next(r for r in altered if r["case"] == "foreign")
            history[1], other["history"][1] = other["history"][1], history[1]
            decide(other)
        elif mode == "missing":
            del history[1]["receipt"]
        else:
            target["artifact"] = "beta"
        decide(target)
        reject(pack(altered))


def replay(path: Path) -> bytes:
    with path.open("rb") as f:
        data = f.read(65536)
    check(data)
    rows: list[Row] = json.loads(data)
    stripped = []
    for row in rows:
        obs = {k: v for k, v in row.items() if k not in ("historical", "current")}
        stripped.append(obs)
        recomputed = obs.copy()
        decide(recomputed)
        if canonical(recomputed) != canonical(row):
            raise ValueError("decision mismatch for " + row["case"])
    challenge(rows)
    return pack(sorted(stripped, key=lambda item: item["case"]))


def main() -> None:
    own = Path(__file__).with_name("export.json")
    expected = replay(own)
    print("normalized observations", sha256(expected).hexdigest())
    for name in sys.argv[1:]:
        if replay(Path(name)) != expected:
            raise ValueError("different observations")
        print(Path(name).name, "matches; mutations rejected")


if __name__ == "__main__":
    main()
