from flowroom import Conflict, Flow, Store, effect, end, wait

from .effects import Order
from .search import exact, explore


def rejected(fn, *args, **kw):
    try:
        fn(*args, **kw)
    except Conflict:
        return
    raise AssertionError(("expected rejection", args, kw))


def projection(s):
    d = s.data
    path = next(iter(d["active"]), s.status)
    row = d["active"].get(path, {})
    return (
        s.status,
        row.get("name", path),
        d["clock"],
        row.get("due"),
        "lease" in row,
        row.get("attempt", 0),
    )


def execute(path, key):
    f = Flow(
        "purchase",
        1,
        "book",
        book=effect("book", "hold", undo="release", attempts=2),
        hold=wait("confirmed", "done"),
        done=end(),
    )
    with Store() as db:
        s = db.start("p", f, key=key)
        ref = Order()
        job = None
        tokens = {}
        calls = []
        for i, op in enumerate(path, 1):
            ref = dict(ref.edges())[op]
            now = ref.now
            if op in ("claim", "lose_ack"):
                if op == "lose_ack":
                    calls.append(job["token"])
                    rejected(db.settle, job, now=now, success=True)
                previous = job
                job = db.claim(now, seconds=1)
                exact(job["name"], ref.stage)
                exact(tokens.setdefault(ref.stage, job["token"]), job["token"])
                if previous and op == "lose_ack":
                    rejected(db.settle, previous, now=now, success=True)
                exact(db.claim(now), None)
                rejected(
                    db.send, "p", "cancel", now=now, key="bad", expected=i + 1, reason="leased"
                )
            elif op in ("ack", "fail"):
                if op == "ack":
                    calls.append(job["token"])
                result = db.settle(job, now=now, success=op == "ack")
                exact(db.settle(job, now=now, success=op == "ack"), result)
                rejected(db.settle, job, now=now, success=op != "ack")
            else:
                args = {"reason": "stop"}
                if op == "complete":
                    args = {
                        "path": "hold",
                        "event": "confirmed",
                        "token": s.data["active"]["hold"]["token"],
                        "value": True,
                    }
                if op == "retry":
                    args.update(path="book", token=job["token"])
                db.send(
                    "p",
                    "signal" if op == "complete" else op,
                    key=f"app/{i}",
                    now=now,
                    expected=i,
                    **args,
                )
                if ref.terminal():
                    rejected(
                        db.send,
                        "p",
                        "cancel",
                        key="late",
                        now=now,
                        expected=i + 1,
                        reason="late",
                    )
                elif op == "cancel":
                    rejected(
                        db.send,
                        "p",
                        "signal",
                        key="late",
                        now=now,
                        expected=i + 1,
                        path="hold",
                        event="confirmed",
                        token=s.data["active"]["hold"]["token"],
                    )
            s = db.get("p")
            exact(projection(s), ref.projection())
            exact(s.revision, i + 1)
            exact(db.replay("p"), s)
        exact(len(tokens), len(set(tokens.values())))
        return len(calls), len(set(calls))


def run():
    graph = explore(Order(), Order.edges, Order.terminal, states=100, depth=10)
    for state, path in graph.paths.items():
        for action in graph.arcs[state]:
            try:
                execute((*path, action), "start")
            except Exception as exc:
                raise AssertionError((*path, action)) from exc
    duplicate = ("claim", "lose_ack", "ack", "cancel", "claim", "ack")
    for key in ("start", "settle/2", "renew/2/2"):
        exact(execute(duplicate, key), (3, 2))
    report = graph.report()
    report.update(
        undo=graph.witness(lambda s: s.stage == "release"),
        blocked=graph.witness(lambda s: s.failed == 2),
        redelivery=duplicate,
    )
    return report
