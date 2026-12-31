from flowroom import Conflict, Flow, Store, effect, end
from flowroom.samples import example
from flowroom.worker import work_once

from .business import ROLES, deliveries, itinerary
from .check import compare, mutant, record


def attempt(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Conflict:
        return "Conflict"


def exercise(domain, scenario):
    f = example(domain)
    expected_history = []
    observations = []
    with Store() as db:
        for index, step in enumerate(itinerary(domain, scenario)):
            op = step.op
            if op == "start":
                high = step.pending == "panel"
                s = f.start(high=high)
                compare(db.start("case", f, high=high), s)
            else:
                path = s.pending[0]
                row = s.data["active"][path]
                args = {"now": step.time}
                if op == "vote":
                    args.update(path=path, seat=step.voter, actor=step.voter)
                if op == "cancel":
                    args.update(reason="vendor cancelled")
                if op in ("positive", "negative", "stale"):
                    if op == "negative":
                        old = row["token"]
                    args.update(
                        path=path,
                        event="confirmed",
                        value=op != "negative",
                        token=old if op == "stale" else row["token"],
                    )
                    op = "signal"
                if op in ("claim", "ack", "fail"):
                    compare(row["name"], "release" if path == "~undo" else "reserve")
                    args.update(path=path, token=row["token"])
                    if op == "claim":
                        args.update(seconds=2)
                    else:
                        args.update(lease=row["lease"])
                nxt = attempt(f.apply, s, op, **args)
                actual = attempt(
                    db.send, "case", op, key=str(index), expected=s.revision, **args
                )
                compare(nxt, actual)
                if step.op == "stale":
                    compare(nxt, "Conflict")
                else:
                    if nxt == "Conflict":
                        raise AssertionError(step)
                    s = nxt
            if step.op != "stale":
                expected_history.append(op)
            compare([cmd["action"] for _, cmd, _ in db.history("case")], expected_history)
            compare(db.get("case"), s)
            compare(db.replay("case"), s)
            compare(s.revision, len(expected_history))
            active = s.data["active"]
            compare(tuple(active), (step.pending,) if step.pending else ())
            compare(s.status, step.status)
            compare(active.get(step.pending, {}).get("due"), step.due)
            for role in (*ROLES[domain], "supervisor"):
                compare(
                    db.inbox(role),
                    [("case", step.pending, step.due)] if role in step.seats else [],
                )
            if step.op == "negative":
                mutant(s.status, "completed")
            observations.append((step, s.revision))
    return observations


def handler(collision):
    calls = []

    def receive(run, token):
        calls.append((run, token))

    with Store() as db:
        db.start(
            "x",
            Flow("book", 1, "a", a=effect("book", "done"), done=end()),
            key="settle/2" if collision else "ordinary",
        )
        results = [
            attempt(work_once, db, {"book": receive}, clock=lambda t=t: t, lease=2)
            for t in (0, 2)
        ]
        outcome = (results, len(calls), len(set(calls)), db.replay("x").status)
        compare(outcome, deliveries(collision))
        if collision:
            mutant(outcome, (results, 2, 2, "completed"))
        return outcome


if __name__ == "__main__":
    record(
        "enterprise",
        [
            (domain, scenario, exercise(domain, scenario))
            for domain in ROLES
            for scenario in ("confirm", "investigate", "cancel", "retry")
        ],
    )
    record("handler", [handler(False), handler(True)])
