"""Public adapters. Rebuild a fresh prefix before sampling each enabled edge."""

from dataclasses import asdict

from flowroom import (
    Conflict,
    Flow,
    Store,
    Team,
    always_requires,
    choose,
    delay,
    end,
    eventually_completes,
    first,
    parallel,
    quorum,
    task,
    wait,
)

from .graphs import Panel, Rule, dependencies, rules
from .search import exact, explore


def build(rule: Rule):
    return Flow(
        "approval",
        1,
        "a",
        a=task(quorum(rule.need, "x", "y"), "route"),
        route=choose("again", rule.again, "b"),
        b=task(first("z"), "exit_gate"),
        exit_gate=choose("back", rule.back, "done"),
        done=end(),
    )


def check(rule: Rule):
    f = build(rule)
    facts = {"again": rule.flags[0], "back": rule.flags[1], "requester": rule.requester}
    team = Team(
        {k: frozenset(v) for k, v in zip("xyz", rule.pool, strict=True)}, separate=rule.separate
    )
    graph = explore(
        Panel(),
        rule.choices,
        lambda s: "completed" if s.node == "done" else None,
        states=48,
        depth=10,
    )
    for state, path in graph.paths.items():
        for label in graph.arcs[state] or [None]:
            with Store() as db:
                s = db.start("x", f, **facts)
                desk = team.desk(db, now=0)
                for i, op in enumerate((*path, label), 1):
                    if i == len(path) + 1:
                        offered = {
                            seat + actor
                            for seat in "xyz"
                            for actor in "ABCR"
                            if desk.inbox(actor, seat)
                        }
                        exact(offered, set(graph.arcs[state]))
                    if op:
                        s = desk.act(
                            "x",
                            "vote",
                            actor=op[1],
                            seat=op[0],
                            path=s.pending[0],
                            key=str(i),
                            now=0,
                            expected=i,
                        )
                target = graph.arcs[state][label] if label else state
                exact(s.status, "completed" if target.node == "done" else "running")
                exact(s.pending, () if target.node == "done" else (target.node,))
                if s.pending:
                    exact(s.data["active"][target.node]["votes"], dict(target.votes))
                exact(db.replay("x"), s)
    report = graph.report()
    opts = {"team": team, "cases": [facts], "limit": 32, "depth": 7}
    v = f.verify([eventually_completes(), always_requires("b")], **opts)
    analysis = f.analyze(**opts)
    report.update(
        rule=asdict(rule),
        progress=v.results[0].status,
        requires_b=v.results[1].status,
        native_cut=v.truncated,
        codes=sorted({x.code for x in analysis.findings}),
    )
    if not v.truncated:
        exact("FR206" in report["codes"], report["deadlock"] is not None)
    if report["shortest"] is not None and rule.again == "done" and rule.flags[0]:
        exact(v.results[1].status, "violated")
    return report


def circular(available):
    branches = {k: Flow("part", 1, "w", w=wait("ready", "end"), end=end()) for k in "ab"}
    f = Flow("ring", 1, "both", both=parallel(**branches, then="end"), end=end())
    graph = explore(
        "ab",
        dependencies(available),
        lambda s: "completed" if not s else None,
        states=8,
        depth=3,
    )
    for s, path in graph.paths.items():
        for step, t in graph.arcs[s].items():
            snap = f.start()
            for choice in (*path, step):
                name = "both/" + choice + "/w"
                snap = f.apply(
                    snap,
                    "signal",
                    path=name,
                    event="ready",
                    token=snap.data["active"][name]["token"],
                    now=0,
                )
            exact(sorted(snap.pending), ["both/" + x + "/w" for x in t])
    report = graph.report()
    exact(report["completion"], "reachable" if available else "unreachable")
    report.update(seed=available, external_completions=f.analyze(limit=8, depth=3).completed)
    return report


def run():
    try:
        Flow("cycle", 1, "a", a=delay(1, "b"), b=delay(1, "a"))
    except Conflict as exc:
        exact(str(exc), "Every node needs a path to end")
    else:
        raise AssertionError("closed structural loop accepted")
    return {
        "approval": [check(r) for r in rules()],
        "dependencies": [circular(k) for k in ("", "a", "b", "ab")],
    }


def signals():
    from .graphs import replies

    f = Flow("reply", 1, "w", w=wait("ok", "gate"), gate=choose("ok", "done", "w"), done=end())
    rows = []
    for values in ((False,), (False, True), (True,)):
        g = explore(
            True,
            replies(values),
            lambda pending: None if pending else "completed",
            states=4,
            depth=4,
        )
        report = g.report()
        exact(bool(g.cycle()), False in values)
        exact(bool(g.cycle(closed_only=True)), True not in values)
        exact(report["completion"], "reachable" if True in values else "unreachable")
        with Store() as db:
            s = db.start("x", f)
            first_token = s.data["active"]["w"]["token"]
            for i, value in enumerate(
                ([False, False] if False in values else [])
                + ([True] if True in values else []),
                1,
            ):
                args = {
                    "now": i,
                    "event": "ok",
                    "value": value,
                    "path": "w",
                    "expected": i,
                    "key": str(i),
                }
                if i > 1:
                    try:
                        db.send("x", "signal", token=first_token, **args)
                    except Conflict:
                        exact(db.get("x"), s)
                    else:
                        raise AssertionError("accepted stale response")
                s = db.send("x", "signal", token=s.data["active"]["w"]["token"], **args)
                exact(s.status, "completed" if value else "running")
                exact(db.replay("x"), s)
        rows.append({"values": values, **report})
    return rows
