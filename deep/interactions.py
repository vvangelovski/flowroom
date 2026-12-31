from itertools import product

from flowroom import (
    Conflict,
    Flow,
    Store,
    Team,
    choose,
    delay,
    effect,
    end,
    eventually_completes,
    everyone,
    first,
    task,
    wait,
)

from .check import compare, mutant, record
from .spec import duplicate_policy, key_model, loop_forecast


def collision():
    rows = []
    for key in ("ordinary", "settle/2"):
        with Store() as db:
            db.start("x", Flow("book", 1, "a", a=effect("book", "done"), done=end()), key=key)
            job = db.claim(0)
            for now in (0, 1):
                try:
                    db.settle(job, now=now, success=True)
                    outcome = "ok"
                except Conflict:
                    outcome = "Conflict"
                s = db.replay("x")
                actual = (outcome, s.status, s.revision)
                compare(actual, key_model("settlement", key != "ordinary"))
                mutant(actual, (outcome, "blocked", s.revision))
                rows.append((key, now, actual))
    for bad in "ab":
        with Store() as db:
            f = Flow("t", 1, "wait", wait=delay(1, "done"), done=end())
            for key in "ab":
                db.start(key, f, key="timer/1" if key == bad else "start")
            try:
                db.sweep(1)
            except Conflict as exc:
                compare(str(exc), "Command key reused")
            else:
                raise AssertionError("Expected collision")
            actual = tuple(db.replay(key).status for key in "ab")
            compare(actual, key_model("sweep", bad))
            rows.append((bad, actual))
    print(rows)
    record("collisions", rows)


def duplicate():
    rows = []
    for separate, complete in product((False, True), repeat=2):
        with Store() as db:
            rule = first("a", "b") if complete else everyone("a", "b")
            f = Flow(
                "d",
                1,
                "panel",
                panel=task(rule, "sign"),
                sign=task(first("boss"), "done"),
                done=end(),
            )
            db.start("p", f)
            team = Team({"a": frozenset("A"), "b": frozenset("B")}, separate=separate)
            desk = team.desk(db, now=1)
            args = {
                "actor": "A",
                "seat": "a",
                "path": "panel",
                "key": "vote",
                "expected": 1,
                "now": 1,
            }
            original = desk.act("p", "vote", **args)
            compare(db.send("p", "vote", **args), original)
            try:
                compare(desk.act("p", "vote", **args), original)
                status = "original"
            except PermissionError:
                status = "PermissionError"
            compare(status, duplicate_policy(separate, complete))
            if separate and complete:
                mutant(status, "original")
            compare(db.replay("p"), original)
            rows.append((separate, complete, status))
    print(rows)
    record("duplicate", rows)


def loops():
    rows = []
    for esc, reject in product((False, True), repeat=2):
        f = Flow(
            "loops",
            1,
            "panel",
            panel=task(first("a"), "response", timeout=1, expired="lead"),
            lead=task(first("boss"), "panel" if esc else "response"),
            response=wait("confirmed", "result"),
            result=choose("confirmed", "done", "review"),
            review=task(first("boss"), "response" if reject else "done"),
            done=end(),
        )
        report = f.verify([eventually_completes()], limit=64, depth=10)
        state = f.start()
        if esc:
            for now in range(1, 7):
                state = f.apply(state, "tick", now=now)
                state = f.apply(state, "vote", path="lead", seat="boss", actor="B", now=now)
        else:
            state = f.apply(state, "vote", path="panel", seat="a", actor="A", now=0)
            for now in range(1, 6 if reject else 2):
                state = f.apply(
                    state,
                    "signal",
                    event="confirmed",
                    path="response",
                    value=False,
                    token=state.data["active"]["response"]["token"],
                    now=now,
                )
                state = f.apply(state, "vote", path="review", seat="boss", actor="B", now=now)
        actual = (report.truncated, state.pending[0] if state.pending else state.status)
        compare(actual, loop_forecast(esc, reject))
        mutant(actual, loop_forecast(not esc, reject))
        rows.append((esc, reject, actual, report.results[0].status, report.states))
    print(rows)
    record("loops", rows)


if __name__ == "__main__":
    collision()
    duplicate()
    loops()
