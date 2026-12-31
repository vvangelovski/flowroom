"""Inject a single inconsistent receipt into a disposable memory store."""

import json

from flowroom import Conflict, Flow, Store, end, first, task

from .check import compare, mutant, record
from .spec import replay_expected


def probe(db, checkpoint):
    try:
        return db.replay("x", checkpoint=checkpoint).status
    except Conflict as exc:
        compare(str(exc), "History revision mismatch")
        return "Conflict"


def main():
    rows = []
    for changed in (0, 1, 3):
        with Store() as db:
            f = Flow(
                "two", 1, "a", a=task(first("a"), "b"), b=task(first("b"), "done"), done=end()
            )
            db.start("x", f)
            steps = [
                db.send(
                    "x", "vote", key=role, actor=role, path=role, seat=role, expected=i, now=i
                )
                for i, role in enumerate(("a", "b"), 1)
            ]
            if changed:
                cmd = db.history("x")[changed - 1][1]
                cmd["expected"] = 99
                db.db.execute(
                    "UPDATE events SET cmd=? WHERE run='x' AND revision=?",
                    (json.dumps(cmd), changed),
                )
            result = (probe(db, None), probe(db, steps[0]))
            compare(result, replay_expected(changed))
            if changed == 1:
                mutant(result, ("completed", "completed"))
            rows.append((changed, result))
    record("prefix", rows)


if __name__ == "__main__":
    main()
