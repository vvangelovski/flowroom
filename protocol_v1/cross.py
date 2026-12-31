"""Phase two. Input paths supply bounded JSON data only."""

import json
from copy import deepcopy
from hashlib import sha256
from itertools import product
from pathlib import Path
from typing import Any

from . import verify


def pack(x: object) -> bytes:
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def identity(op: str) -> dict[str, Any]:
    payload, position = {"r1": (b"alpha", 1), "r2": (b"beta", 2), "r3": (b"gamma", 2)}[op]
    return {
        "tenant": "east",
        "key": "case-7",
        "op": op,
        "v": 1,
        "revision": position,
        "fence": position,
        "sha256": sha256(payload).hexdigest(),
        "size": len(payload),
    }


def decide(row: dict[str, Any]) -> str:
    winner = pack(row["intent"])
    if winner not in {pack(identity(op)) for op in ("r1", "r2", "r3")}:
        return "quarantine"
    # Derive the longest contiguous prefix of the winner.
    gaps = False
    for part in ("artifact", "event"):
        if row[part] is None:
            gaps = True
        elif gaps or pack(row[part]) != winner:
            return "quarantine"
    if row["settled"] is False:
        return "pending"
    return "verified" if not gaps and row["settled"] is True else "quarantine"


def rejected(raw: bytes) -> None:
    try:
        verify.check(raw)
    except ValueError:
        return
    raise AssertionError("altered corpus accepted")


def challenge(rows: list[dict[str, Any]]) -> None:
    full = next(i for i, r in enumerate(rows) if r["case"] == "complete")
    mutations = {
        "v": True,
        "revision": 1.0,
        "tenant": "west",
        "key": "case-8",
        "op": "r3",
        "fence": 0,
        "size": 6,
        "sha256": "0" * 64,
    }
    for part in ("intent", "artifact", "event"):
        for field, value in mutations.items():
            copy = deepcopy(rows)
            copy[full][part][field] = value
            rejected(pack(copy))
        for missing in (True, False):
            copy = deepcopy(rows)
            if missing:
                del copy[full][part]
            else:
                copy[full][part] = None
            rejected(pack(copy))
        copy = deepcopy(rows)
        split = next(r for r in copy if r["case"] == "split")
        split[part], copy[full][part] = copy[full][part], split[part]
        for r in copy:
            r["verdict"] = decide(r)
        rejected(pack(copy))
    for j in range(len(rows)):
        rejected(pack(rows[:j] + rows[j + 1 :]))
        copy = deepcopy(rows)
        copy[j]["verdict"] = "pending" if copy[j]["verdict"] == "verified" else "verified"
        rejected(pack(copy))
    rejected(pack(rows + [rows[0]]))
    rejected(pack(rows).replace(b'"size":5', b'"size":7,"size":5', 1))
    rejected(pack(rows).replace(b'"size":5', b'"size":NaN', 1))
    rejected(pack(rows).ljust(65536))
    verify.check(pack(rows[::-1]))
    # Equal logical receipts have no provenance in this projection.
    copy = deepcopy(rows)
    complete = copy[full]
    complete["event"], complete["artifact"] = complete["artifact"], complete["event"]
    verify.check(pack(copy))


def review(path: Path) -> bytes:
    with path.open("rb") as f:
        data = f.read(65536)
    rows = json.loads(data.decode(), object_pairs_hook=verify.unique)
    labels = {r["case"]: r.pop("verdict") for r in rows}
    answers = {r["case"]: decide(r) for r in rows}
    if answers != labels:
        raise AssertionError((path, answers, labels))
    normalized = pack(sorted(rows, key=lambda r: r["case"]))
    verify.check(data)
    challenge(json.loads(data))
    print(
        path.name, "raw", sha256(data).hexdigest(), "unlabelled", sha256(normalized).hexdigest()
    )
    return normalized


def main() -> None:
    root = Path(__file__).with_name("peers")
    sets = [
        review(path)
        for path in (
            Path(__file__).with_name("export.json"),
            root / "ledger.json",
            root / "store.json",
        )
    ]
    if len(set(sets)) != 1:
        raise AssertionError("normalized records differ")
    choices = [identity(k) for k in ("r1", "r2", "r3")]
    for i, a, e, s in product(choices, [None, *choices], [None, *choices], [False, True]):
        row = {"intent": i, "artifact": a, "event": e, "settled": s}
        if decide(row) != verify.evaluate(i, a, e, s):
            raise AssertionError(row)
    print(
        "Three normalized record sets agree. Mutation checks passed. All 96 receipt combinations agree."
    )


if __name__ == "__main__":
    main()
