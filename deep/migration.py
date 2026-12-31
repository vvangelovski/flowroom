from itertools import product

from flowroom import Conflict, Flow, Store, end, everyone, task

from .check import compare, mutant, record
from .spec import migration


def main():
    rows = []
    for policy, restart, now in [
        *product(("keep", "reset"), (True, False), (4,)),
        ("unknown", False, 4),
        ("keep", True, 5),
        ("reset", False, 5),
    ]:
        old = Flow(
            "p",
            1,
            "review",
            review=task(everyone("finance", "director"), "done", timeout=5, expired="done"),
            done=end(),
        )
        new = Flow(
            "p",
            2,
            "panel",
            panel=task(everyone("finance", "director"), "done", timeout=7, expired="done"),
            done=end(),
        )
        plan = old.upgrade_to(new).rename("review", "panel")
        if policy == "keep":
            plan = plan.preserve_votes("finance")
        elif policy == "reset":
            plan = plan.reset_votes("finance")
        if restart:
            plan = plan.deadlines("restart")
        with Store() as db:
            db.start("p", old)
            before = db.send(
                "p",
                "vote",
                actor="A",
                seat="finance",
                path="review",
                key="v",
                now=1,
                expected=1,
            )
            outcomes = []
            for mode in ("convert", "apply"):
                try:
                    s = (
                        plan.convert(before, now)
                        if mode == "convert"
                        else plan.apply(db, "p", now=now, key="m", expected=2, reason="rename")
                    )
                    outcome = (
                        s.data["version"],
                        s.revision,
                        s.pending[0],
                        s.data["active"][s.pending[0]]["votes"],
                        s.due,
                    )
                except Conflict:
                    outcome = "Conflict"
                outcomes.append(outcome)
                compare(outcome, migration(policy, restart, now))
                if mode == "convert" or outcome == "Conflict":
                    compare(db.get("p"), before)
                else:
                    compare(db.replay("p"), s)
            rows.append((policy, restart, now, outcomes))
    mutant(rows[1][-1][0], migration("keep", True, 4))
    record("migration", rows)


if __name__ == "__main__":
    main()
