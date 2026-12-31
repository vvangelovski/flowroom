from flowroom import Conflict, Flow, Store, effect, end, first, parallel, task

from .business import SCHEDULES, branches, renewals
from .check import compare, mutant, record


def attempt(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Conflict:
        return None


def fork(order, schedule):
    units = {
        side: Flow(
            side,
            1,
            "review",
            review=task(first("staff"), "done", timeout=2, expired="done"),
            done=end(),
        )
        for side in order
    }
    f = Flow("pair", 1, "checks", checks=parallel(**units, then="done"), done=end())
    rows = []
    with Store() as db:
        state = f.start()
        compare(state, db.start("x", f))
        for index, step in enumerate(schedule):
            if step == "C":
                action, args = "cancel", {"reason": "cancel", "now": 1}
            elif step in "ET":
                action, args = "tick", {"now": 1 if step == "E" else 2}
            else:
                action, args = (
                    "vote",
                    {
                        "actor": step,
                        "seat": "staff",
                        "path": f"checks/{step}/review",
                        "now": 2 if schedule == "TL" else 1,
                    },
                )
            new = attempt(f.apply, state, action, **args)
            compare(
                attempt(db.send, "x", action, key=str(index), expected=state.revision, **args),
                new,
            )
            if new:
                state = new
            compare(db.replay("x"), state)
            rows.append(
                (
                    new is not None,
                    state.revision,
                    state.status,
                    sorted(p.split("/")[1] for p in state.pending),
                )
            )
    compare(rows, list(branches(schedule)))
    if schedule == "T":
        mutant(rows, [(True, 2, "running", ["L"])])
    return rows


def grant():
    with Store() as db:
        db.start("r", Flow("r", 1, "a", a=effect("send", "done"), done=end()))
        old = db.claim(0, seconds=2)
        new = db.claim(2, seconds=2)
        compare(old["token"], new["token"])
        mutant(old["lease"], new["lease"])
        compare(attempt(db.renew, old, now=2, seconds=2), None)
        compare(db.settle(new, now=3, success=True).status, "completed")
    rows = []
    for schedule in renewals():
        with Store() as db:
            db.start("r", Flow("r", 1, "a", a=effect("send", "done"), done=end()))
            job = db.claim(0, seconds=2)
            for now, seconds, due, revision in schedule:
                response = attempt(db.renew, job, now=now, seconds=seconds)
                s = db.replay("r")
                actual = (response is not None, s.data["active"]["a"]["due"], s.revision)
                compare(actual, (revision != 2, due, revision))
                if seconds == 1:
                    mutant(actual, (True, 1, 3))
                rows.append(actual)
    return rows


if __name__ == "__main__":
    record("join", [(o, s, fork(o, s)) for o in ("LR", "RL") for s in SCHEDULES])
    record("renew", grant())
