from tempfile import TemporaryDirectory

from flowroom import Conflict, Flow, Store, effect, end, wait

from .check import compare, mutant, record
from .spec import DELIVERIES


def execute(schedule):
    flow = Flow(
        "order",
        1,
        "a",
        a=effect("budget", "b", undo="release", attempts=2),
        b=effect("stock", "hold", undo="return"),
        hold=wait("confirmed", "done"),
        done=end(),
    )
    with TemporaryDirectory() as root:
        path = root + "/case"
        db = Store(path)
        jobs = []
        ranks = {}
        observed = []
        try:
            db.start("p", flow)
            for op, now, *_ in schedule:
                result = "-"
                try:
                    if op == "open":
                        db.close()
                        db = Store(path)
                    elif op == "claim":
                        if job := db.claim(now, seconds=2):
                            jobs.append(job)
                            rank = ranks.setdefault(job["token"], len(ranks) + 1)
                            result = f"{job['name']}/{rank}"
                    elif op in {"ack", "fail", "stale"}:
                        db.settle(
                            jobs[0 if op == "stale" else -1], now=now, success=op != "fail"
                        )
                    else:
                        args = (
                            {"token": jobs[-1]["token"], "path": jobs[-1]["path"]}
                            if op == "retry"
                            else {}
                        )
                        db.send(
                            "p",
                            op,
                            key=str(len(observed)),
                            now=now,
                            reason="probe",
                            expected=db.get("p").revision,
                            **args,
                        )
                except Conflict:
                    result = "Conflict"
                s = db.get("p")
                compare(db.replay("p"), s)
                compare(len(db.history("p")), s.revision)
                observed.append((op, now, result, s.revision, s.status))
        finally:
            db.close()
        return observed


def main():
    rows = {}
    for name, schedule in DELIVERIES.items():
        rows[name] = execute(schedule)
        compare(rows[name], schedule)
    wrong = list(DELIVERIES["restart"])
    wrong[3] = ("claim", 2, "budget/2", 3, "running")
    mutant(rows["restart"], wrong)
    record("delivery", rows)


if __name__ == "__main__":
    main()
