from itertools import product

from flowroom import Conflict, Cover, Flow, Store, Team, end, everyone, task

from .policy import Case
from .search import exact, explore


def version(v, path):
    return Flow(
        "order",
        v,
        path,
        **{
            path: task(
                everyone("finance", "director"),
                "done",
                timeout=5 if v == 1 else 7,
                expired="done",
            ),
            "done": end(),
        },
    )


def run_case(keep, restart):
    old = version(1, "review")
    new = version(2, "panel")
    plan = old.upgrade_to(new).rename("review", "panel")
    plan = plan.preserve_votes("finance") if keep else plan.reset_votes("finance")
    if restart:
        plan = plan.deadlines("restart")
    team = Team(
        {"finance": frozenset("AC"), "director": frozenset({"B"})},
        supervisors=frozenset({"M"}),
        covers=(Cover("finance", "C", "D", 1, 3),),
    )

    def successors(s):
        return s.edges(keep, restart)

    g = explore(
        Case(), successors, lambda s: "completed" if s.complete else None, states=48, depth=8
    )
    denied = []

    def replay(ops):
        with Store() as db:
            db.start("x", old)
            desk = team.desk(db, now=1)
            ref = Case()
            s = desk.act(
                "x",
                "assign",
                path="review",
                seat="finance",
                actor="A",
                expected=1,
                key="start-owner",
                now=1,
                reason="shift",
            )
            for op in ops:
                ref = dict(successors(ref))[op]
                if op == "expiry":
                    continue
                args = {"expected": s.revision, "key": str(s.revision), "now": ref.clock}
                if op == "upgrade":
                    s = plan.apply(db, "x", **args, reason="relabel")
                else:
                    action, actor = {
                        "delegate": ("delegate", "A"),
                        "vote-D": ("vote", "D"),
                        "vote-A": ("vote", "A"),
                        "vote-C": ("vote", "C"),
                        "director": ("vote", "B"),
                        "withdraw": ("withdraw", "M"),
                        "release": ("release", "M"),
                    }[op]
                    if action != "vote":
                        args["reason"] = "coverage"
                    if op == "delegate":
                        args["to"] = "D"
                    s = desk.act(
                        "x",
                        action,
                        path=s.pending[0],
                        seat="director" if op == "director" else "finance",
                        actor=actor,
                        **args,
                    )
                exact(s.status, "completed" if ref.complete else "running")
                exact(s.data["version"], ref.version)
                if not ref.complete:
                    node = "review" if ref.version == 1 else "panel"
                    t = s.data["active"][node]
                    exact(t["votes"].get("finance", ""), ref.finance)
                    exact(t.get("owners", {}).get("finance", ""), ref.owner)
                    exact(t["due"], ref.due)
            if ref.clock == 3 and not ref.complete and ref.owner == "D":
                actor, seat = ("B", "director") if ref.finance else ("D", "finance")
                try:
                    desk.act(
                        "x",
                        "vote",
                        actor=actor,
                        seat=seat,
                        path=s.pending[0],
                        now=3,
                        expected=s.revision,
                        key="bad",
                    )
                except PermissionError:
                    denied.append(ops)
                else:
                    raise AssertionError(("expired vote", ops))
            exact(db.replay("x"), s)

    for s, path in g.paths.items():
        for op in g.arcs[s]:
            replay((*path, op))
    with Store() as db:
        state = db.start("x", old)
        try:
            plan.convert(state, now=5)
        except Conflict as exc:
            exact(str(exc), "Resolve old deadline first")
        else:
            raise AssertionError("expired migration accepted")
    report = g.report()
    report.update(
        keep=keep,
        restart=restart,
        denied=min(denied, key=len),
        recovery=g.witness(
            lambda s: s.complete and s.clock == 3 and s.finance == "C" and s.version == 2
        ),
    )
    return report


def run():
    return [run_case(k, r) for k, r in product((False, True), repeat=2)]
