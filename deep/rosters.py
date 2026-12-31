from itertools import product

from flowroom import Conflict, Store, Team
from flowroom.analysis import capacity
from flowroom.samples import example

from .check import compare, mutant, record
from .spec import assignments


def check(groups, requester):
    eligible = {role: group - {requester} for role, group in groups.items()}
    plan = assignments(eligible)
    compare(capacity(eligible), len(plan))
    with Store() as db:
        db.start("p", example("procurement"), high=True, requester=requester)
        team = Team(groups)
        desk = team.desk(db, now=1)
        for actor in "ABC":
            offered = {row[2] for row in team.queue(db, actor, now=1)}
            compare(offered, {seat for seat in eligible if actor in eligible[seat]})
        for i, (role, actor) in enumerate(plan[:2], 1):
            desk.act(
                "p", "vote", actor=actor, seat=role, path="panel", key=role, expected=i, now=1
            )
        if len(plan) < 2:
            for role, group in groups.items():
                for actor in sorted(group):
                    try:
                        desk.act(
                            "p",
                            "vote",
                            actor=actor,
                            seat=role,
                            path="panel",
                            key="extra",
                            expected=len(plan) + 1,
                            now=1,
                        )
                    except (Conflict, PermissionError):
                        continue
                    raise AssertionError((groups, role, actor))
        compare(db.replay("p").pending, ("sign",) if len(plan) >= 2 else ("panel",))
    return plan


def main():
    rows = []
    roles = ("finance", "director", "compliance")
    for sets in product(("", "A", "AB", "BC"), repeat=3):
        groups = dict(zip(roles, map(frozenset, sets), strict=True))
        plan = check(groups, "outside")
        rows.append((sets, plan))
        if sets == ("A", "A", ""):
            mutant(len(plan), 2)
    for requester in "ABC":
        groups = dict(zip(roles, map(frozenset, ("AB", "A", "C")), strict=True))
        rows.append((requester, check(groups, requester)))
    record("rosters", rows)


if __name__ == "__main__":
    main()
