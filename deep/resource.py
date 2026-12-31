from dataclasses import astuple

from flowroom import Conflict, Flow, Store, effect, end, wait

from .check import compare, mutant, record, shrink
from .effect_spec import Notice, forecast, paths


def project(s):
    data = s.data
    path = next(iter(data["active"]), "")
    row = data["active"].get(path, {})
    return Notice(
        path,
        s.status,
        s.revision,
        data["clock"],
        row.get("due"),
        row.get("lease"),
        row.get("attempt", 0),
        data["facts"].get("confirmed", False),
    )


def apply(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Conflict:
        return None


def adapter(events):
    f = Flow(
        "case",
        1,
        "send",
        send=effect("mail", "receipt", attempts=2),
        receipt=wait("confirmed", "done"),
        done=end(),
    )
    s = f.start()
    with Store() as db:
        compare(s, db.start("x", f))
        for index, (op, t) in enumerate(events):
            action = "signal" if op == "wrong" else op
            path = "receipt" if action == "signal" else "send"
            current = s.data["active"].get(path, {})
            args = {"path": path, "token": current.get("token", 1)}
            if action == "claim":
                args["seconds"] = 2
            elif action in {"ack", "fail"}:
                args["lease"] = current.get("lease", 1)
            elif action == "signal":
                args.update(event="confirmed", value=True)
                if op == "wrong":
                    args["token"] += 1
            else:
                args = {"reason": "stop"}
            new = apply(f.apply, s, action, now=t, **args)
            stored = apply(
                db.send, "x", action, key=str(index), expected=s.revision, now=t, **args
            )
            compare(stored, new)
            if new:
                s = new
            compare(db.get("x"), s)
            compare(db.replay("x"), s)
            history = tuple((cmd["action"], project(item)) for _, cmd, item in db.history("x"))
            yield ("ok" if new else "Conflict", project(s), history)


def mismatch(events):
    try:
        compare(list(adapter(events)), list(forecast(events)))
    except AssertionError:
        return True
    return False


def main():
    rows = []
    for events in paths():
        if mismatch(events):
            small = shrink(events, mismatch)
            print("reduced", small, flush=True)
            compare(list(adapter(small)), list(forecast(small)))
        rows.append((events, [(result, astuple(s)) for result, s, _ in forecast(events)]))
    late = [("claim", 0), ("ack", 2)]
    mutant(list(adapter(late)), list(forecast(late, late=True)))
    compare(list(adapter([("claim", 0), ("ack", 1), ("signal", 1)]))[-1][1].status, "completed")
    record("resource", rows)


if __name__ == "__main__":
    main()
