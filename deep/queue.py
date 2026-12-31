"""Small setup examples and a post-handler SQLite transaction failure."""

import sqlite3

from flowroom import Dispatch, Flow, Store, effect, end
from flowroom.worker import work_once

from .audit import scan
from .business import settlement_state, setup_expectation
from .check import compare, mutant, record


def fixtures():
    importer = {}
    worker = {}
    for chapter, count, scope in [("22", 1, importer), ("42", 2, worker)]:
        code = [
            body
            for p, _, kind, body in scan()
            if p.startswith("docs/" + chapter + "-") and kind == "python"
        ][:count]
        compare(len(code), count)
        exec("\n".join(code), scope)
    key, facts = next(importer["orders"](1))
    with importer["db"] as db:
        original = db.start(key, importer["model"], **facts)
        compare(original, db.start(key, importer["model"], **facts))
        size = len(db.history(key))
    try:
        with worker["connect"]() as db:
            job = Dispatch(db, "stock").claim(0)
            for _ in range(2):
                worker["book"](job["run"], job["token"])
            actual = (
                key,
                facts["high"],
                facts["source"],
                size,
                job["run"],
                len(worker["seen"]),
            )
            compare(actual, setup_expectation())
            mutant(actual, (*actual[:-1], 2))
            return actual
    finally:
        worker["root"].cleanup()


def trial(timing):
    with Store() as db:
        db.start("r", Flow("purchase", 1, "a", a=effect("reserve", "done"), done=end()))
        seen = []

        def accept(run, token):
            seen.append((run, token))

        def step(now):
            return work_once(db, {"reserve": accept}, clock=lambda: now, lease=2)

        if timing:
            db.db.execute(
                f"CREATE TEMP TRIGGER stop_ack {timing} INSERT ON events WHEN NEW.revision=3 BEGIN SELECT RAISE(ABORT,'ack interrupted'); END"
            )
        try:
            compare(step(0), True)
        except sqlite3.IntegrityError as exc:
            compare(str(exc), "ack interrupted")
        s = db.replay("r")
        t = s.data["active"].get("a", {})
        actual = (s.status, s.revision, t.get("lease"), t.get("due"))
        compare(actual, settlement_state(bool(timing)))
        compare(len(seen), 1)
        if timing:
            db.db.execute("DROP TRIGGER stop_ack")
            mutant(actual, ("running", 2, None, 0))
            compare(step(1), False)
            compare(step(2), True)
            compare(len(seen), 2)
            compare(seen[0], seen[1])
            compare(db.replay("r").status, "completed")
        return timing, actual, len(seen), len(set(seen))


if __name__ == "__main__":
    record("queue", [fixtures()])
    record("interrupted", [trial(t) for t in ("", "BEFORE", "AFTER")])
