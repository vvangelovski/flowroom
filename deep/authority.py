from flowroom import Conflict, Cover, Store, Team
from flowroom.access import Desk
from flowroom.samples import example

from .check import compare, mutant, record
from .spec import allowed


def vote(desk, actor, now, key="v", seat="finance", path="routine", expected=1):
    try:
        return desk.act(
            "p", "vote", actor=actor, now=now, key=key, seat=seat, path=path, expected=expected
        ).pending
    except (PermissionError, Conflict) as exc:
        return type(exc).__name__


def main():
    rows = []
    team = Team({"finance": frozenset("ABC")}, covers=(Cover("finance", "C", "D", 1, 3),))
    for retained, actor in [(False, "D"), (True, "D"), (False, "B"), (False, "C")]:
        with Store() as db:
            db.start("p", example("procurement"), high=False, requester="B")
            for now in (1, 2, 3):
                compare(bool(team.queue(db, actor, now=now)), allowed(actor, now))
            desk = team.desk(db, now=1 if retained else 3)
            outcome = vote(desk, actor, 3)
            compare(
                outcome,
                ("sign",) if allowed(actor, 1 if retained else 3) else "PermissionError",
            )
            if actor == "D" and not retained:
                mutant(outcome, ("sign",) if allowed("D", 3, end=4) else "PermissionError")
            rows.append((actor, retained, outcome))
    with Store() as db:
        db.start("p", example("procurement"), high=True)
        members = {"A", "C"}
        desk = Desk(db, lambda actor, *args: actor in members)
        compare(vote(desk, "A", 1, path="panel"), ("panel",))
        members.remove("A")
        compare(vote(desk, "A", 1, path="panel"), "PermissionError")
        compare(vote(desk, "C", 2, "v2", "director", "panel", 2), "PermissionError")
        compare(db.get("p").revision, 2)
        members.add("A")
        compare(vote(desk, "C", 2, "v2", "director", "panel", 2), ("sign",))
    with Store() as db:
        db.start("p", example("procurement"), high=False)
        desk = team.desk(db, now=1)
        for rev, (action, extra) in enumerate([("assign", {}), ("delegate", {"to": "D"})], 1):
            desk.act(
                "p",
                action,
                actor="A",
                path="routine",
                seat="finance",
                now=1,
                expected=rev,
                key=action,
                reason="leave",
                **extra,
            )
        fresh = team.desk(db, now=3)
        compare(vote(fresh, "D", 3, expected=3), "PermissionError")
        compare(vote(fresh, "C", 3, expected=3), "Conflict")
        compare(db.replay("p").revision, 3)
    print(rows)
    record("authority", rows)


if __name__ == "__main__":
    main()
