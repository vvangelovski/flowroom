from flowroom import (
    Conflict,
    Cover,
    Flow,
    Store,
    Team,
    delay,
    effect,
    end,
    eventually_completes,
    first,
    never_self_approves,
    task,
)

from .business import policy_expectation, prefixed
from .check import compare, mutant, record


def policy(case):
    f = Flow("permit", 1, "a", a=task(first("seat"), "done"), done=end())
    groups = {"seat": frozenset({"only": "A", "both": "AB", "temporary": "B"}[case])}
    covers = (Cover("seat", "B", "A", 1, 2),) if case == "temporary" else ()
    team = Team(groups, covers=covers)
    report = f.verify(
        [never_self_approves(), eventually_completes()],
        cases=[{"requester": "A"}],
        team=team,
        now=1,
        limit=12,
        depth=4,
    )
    compare(report.truncated, False)
    separation, progress = report.results
    compare(separation.status, "proven")
    expected, future = policy_expectation(case)
    compare(progress.status, expected)
    with Store() as db:
        initial = db.start("x", f, requester="A", now=1)
        args = {"path": "a", "seat": "seat", "actor": "A", "now": 1}
        # Persist only into a separate disposable control store.
        raw = f.apply(initial, "vote", **args)
        with Store() as control:
            control.start("x", f, requester="A", now=1)
            compare(control.send("x", "vote", key="request", expected=1, **args), raw)
            compare(control.replay("x"), raw)
        compare(raw.status, "completed")
        mutant(raw.status, "denied")
        try:
            team.desk(db, now=1).act("x", "vote", key="request", expected=1, **args)
        except PermissionError:
            compare(db.get("x"), initial)
        else:
            raise AssertionError("requester accepted")
        try:
            team.desk(db, now=2).act(
                "x", "vote", key="alt", expected=1, **(args | {"actor": "B", "now": 2})
            )
        except PermissionError:
            compare(future, False)
        compare(db.replay("x").status, "completed" if future else "running")
        return (case, separation.status, progress.status, db.get("x").status)


def namespace(op, protected):
    key = {"sweep": "timer/1", "renew": "renew/2/2", "settle": "settle/2"}[op]
    f = Flow(
        "guard",
        1,
        "a",
        a=delay(1, "done") if op == "sweep" else effect("send", "done"),
        done=end(),
    )
    with Store() as db:
        db.start("x", f, key=("app/" if protected else "") + key)
        try:
            if op == "sweep":
                db.sweep(1)
            else:
                job = db.claim(0, seconds=2)
                if op == "renew":
                    db.renew(job, now=1, seconds=4)
                    db.renew(job, now=1, seconds=4)
                else:
                    db.settle(job, now=1, success=True)
        except Conflict:
            compare(protected, False)
        s = db.replay("x")
        actual = (s.status, s.revision, s.data["active"].get("a", {}).get("due"))
        compare(actual, prefixed(op, protected))
        mutant(actual, prefixed(op, not protected))
        return op, protected, actual


if __name__ == "__main__":
    results = [policy(case) for case in ("only", "both", "temporary")]
    print(results)
    record("policy", results)
    record(
        "prefixes",
        [
            namespace(op, protected)
            for op in ("renew", "sweep", "settle")
            for protected in (False, True)
        ],
    )
