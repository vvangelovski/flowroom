from itertools import product

from flowroom import Conflict, Flow, Store, always_requires, choose, delay, end, first, task

from .check import compare, mutant, record
from .spec import bypass, timer_expected


def timer():
    rows = []
    for key in ["ordinary", "timer/1"]:
        with Store() as db:
            f = Flow("t", 1, "t", t=delay(1, "done"), done=end())
            db.start("x", f, key=key)
            compare(db.sweep(0), [])
            mutant((db.get("x").status, db.get("x").revision), timer_expected(0, 0))
            try:
                changed = db.sweep(1)
            except Conflict as exc:
                changed = str(exc)
            s = db.replay("x")
            if key == "timer/1":
                compare(changed, "Command key reused")
                compare((s.status, s.revision), ("running", 1))
                print("key collision", key, changed, s.status, s.revision)
                s = db.send("x", "tick", key="separate", now=1, expected=1)
            else:
                compare(changed, ["x"])
                compare(db.sweep(1), [])
            compare((s.status, s.revision), timer_expected(1, 1))
            rows.append((key, changed, s.status))
    record("timer", rows)


def proof():
    rows = []
    for route, expiry in product(("required", "direct", "backup"), (None, "done", "backup")):
        options = {} if expiry is None else {"timeout": 2, "expired": expiry}
        nodes = {"main": task(first("staff"), "done", **options), "done": end()}
        if route == "backup" or expiry == "backup":
            nodes["backup"] = task(first("lead"), "done")
        if route != "required":
            nodes["switch"] = choose(
                "urgent", "done" if route == "direct" else "backup", "main"
            )
        f = Flow("test", 1, "switch" if "switch" in nodes else "main", **nodes)
        r = f.verify(
            [always_requires("main")],
            cases=[{"urgent": b} for b in (True, False)],
            limit=32,
            depth=6,
        )
        verdict = r.results[0]
        expected = bypass(route, expiry)
        compare(verdict.status, "violated" if expected else "proven")
        if expected:
            scenario = verdict.scenario
            s = f.start(**scenario["facts"])
            for step in scenario["steps"]:
                if step["action"] == "vote":
                    compare(step["path"], "backup")
                s = f.apply(s, **step)
            compare(s.status, "completed")
        if route == "required" and expiry == "done":
            mutant(expected, bypass(route, None))
        rows.append((route, expiry, verdict.status, r.truncated))
    record("truth", rows)


if __name__ == "__main__":
    timer()
    proof()
