from flowroom import Conflict, Flow, Store, end, everyone, first, task

from . import spec
from .check import compare, mutant, record, shrink


def view(s):
    d = s.data
    stage = next(iter(d["active"]), "")
    step = d["active"].get(stage, {})
    votes = step.get("votes", {})
    return (
        s.status,
        s.revision,
        d["clock"],
        stage,
        tuple(sorted(votes.items())),
        tuple(sorted(set(step.get("seats", ())) - votes.keys())),
        step.get("due"),
    )


def attempt(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Conflict:
        return None


def observed(events):
    f = Flow(
        "case",
        1,
        "panel",
        panel=task(everyone("a", "b"), "sign", timeout=3, expired="escalate"),
        sign=task(first("s"), "done"),
        escalate=task(first("e"), "done"),
        done=end(),
    )
    with Store() as db:
        state = f.start()
        result = db.start("x", f)

        def row():
            hist = []
            for key, cmd, s in db.history("x"):
                args = cmd["args"]
                hist.append(
                    (
                        key,
                        (
                            cmd["action"],
                            cmd["expected"],
                            args["now"],
                            args.get("seat", ""),
                            args.get("actor", ""),
                            view(s),
                        ),
                    )
                )
            compare(db.get("x"), db.replay("x"))
            compare(state, db.get("x"))
            return view(result) if result else "Conflict", view(state), tuple(hist)

        yield row()
        for e in events:
            args = {"now": e.now}
            if e.role:
                args.update(path=spec.path(e), seat=e.role, actor=e.actor)
            elif e.action == "cancel":
                args["reason"] = "withdrawn"
            rev = e.expected or state.revision
            fresh = rev == state.revision and e.key not in {k for k, _, _ in db.history("x")}
            if fresh:
                nxt = attempt(f.apply, state, e.action, **args)
                if nxt:
                    state = nxt
            result = attempt(db.send, "x", e.action, key=e.key, expected=rev, **args)
            if fresh:
                compare(nxt, result)
            yield row()


def main():
    rows = []
    for events in spec.histories():

        def fails(seq):
            try:
                compare(list(spec.model(seq)), list(observed(seq)))
            except AssertionError:
                return True
            return False

        if fails(events):
            small = shrink(events, fails)
            print("reduced", small)
            compare(list(spec.model(small)), list(observed(small)))
        rows.append((events, list(spec.model(events))))
    test = (spec.A, spec.B, spec.S)
    compare(list(observed(test))[-1][1][0], "completed")
    mutant(list(observed(test)), list(spec.model(test, 1)))
    compare(
        shrink(test, lambda seq: list(spec.model(seq)) != list(spec.model(seq, 1))), (spec.B,)
    )
    record("approval", rows)


if __name__ == "__main__":
    main()
