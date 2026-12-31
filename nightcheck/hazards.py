"""Observations for review, not assertions that suspicious behavior is desired."""

from flowroom import (
    Conflict,
    Cover,
    Flow,
    Store,
    Team,
    always_requires,
    delay,
    effect,
    end,
    first,
    task,
    wait,
)

from .search import exact


def result(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs).status
    except (Conflict, PermissionError) as exc:
        return type(exc).__name__


def token(value):
    with Store() as db:
        db.start("x", Flow("send", 1, "a", a=effect("send", "done"), done=end()))
        job = db.claim(0)
        exact(job["token"], 1)
        altered = job | {"token": value}
        fresh = result(db.settle, altered, now=1, success=True)
        exact(fresh, "Conflict")
        exact(db.get("x").revision, 2)
        done = db.settle(job, now=1, success=True)
        history = db.history("x")
        duplicate = result(db.settle, altered, now=1, success=True)
        if type(value) is int:
            exact(duplicate, "Conflict")
        exact(db.history("x"), history)
        exact(db.replay("x"), done)
        return {
            "token": repr(value),
            "fresh": fresh,
            "duplicate": duplicate,
            "revision": done.revision,
        }


def requirements():
    rows = []
    for name, node in [
        ("approval", task(first("a"), "done")),
        ("delay", delay(1, "done")),
        ("wait", wait("ok", "done")),
        ("missing", task(first("a"), "done")),
    ]:
        f = Flow("f", 1, "sign", sign=node, done=end())
        for n in (1, 8):
            try:
                report = f.verify(
                    [always_requires("gone" if name == "missing" else "sign")], limit=n
                )
                observed = report.results[0].status
            except Conflict as exc:
                observed = str(exc)
            exact(observed, "proven" if name == "approval" else "Unknown required task")
            rows.append((name, n, observed))
    return rows


def cover():
    team = Team({"a": frozenset("AC")}, covers=(Cover("a", "C", "D", 1, 3),))
    with Store() as db:
        db.start("x", Flow("f", 1, "sign", sign=task(first("a"), "done"), done=end()))
        desk = team.desk(db, now=1)
        cmd = {"actor": "D", "seat": "a", "path": "sign", "key": "vote", "expected": 1}
        denied = result(desk.act, "x", "vote", now=3, **cmd)
        exact(denied, "PermissionError")
        exact(db.replay("x").revision, 1)
        return {
            "write": denied,
            "old_read": bool(desk.inbox("D", "a")),
            "fresh_read": bool(team.desk(db, now=3).inbox("D", "a")),
        }


def keys():
    rows = []
    for key in ("timer/1", "app/1", "@flowroom/timer/1"):
        with Store() as db:
            outcome = result(
                db.start, "x", Flow("f", 1, "t", t=delay(1, "end"), end=end()), key=key
            )
            if key.startswith("@"):
                exact(outcome, "Conflict")
            else:
                exact(db.sweep(1), ["x"])
                exact(db.sweep(1), [])
                exact(db.replay("x").status, "completed")
            rows.append((key, outcome))
    return rows


def run():
    return {
        "tokens": [token(x) for x in (True, 1.0, 2)],
        "cover": cover(),
        "requirements": requirements(),
        "keys": keys(),
    }


if __name__ == "__main__":
    print(run())
