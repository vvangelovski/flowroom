"""Bounded model checking with replayable witnesses. Never calls application handlers."""

from collections import Counter, deque
from dataclasses import dataclass

from .graph import Conflict, Flow, dump, edges, positive, require
from .testing import choices


@dataclass(frozen=True, slots=True)
class Finding:
    code: str
    path: str
    message: str
    evidence: str
    scenario: dict | None = None


@dataclass(frozen=True, slots=True)
class Analysis:
    states: int
    completed: int
    truncated: bool
    findings: tuple[Finding, ...]
    visits: dict

    def check(self, *codes: str):
        bad = [x for x in self.findings if not codes or x.code in codes]
        if self.truncated or bad:
            raise AssertionError((self.truncated, bad))


def capacity(options):
    """Maximum number of seats that can have separate people simultaneously."""
    owners: dict[str, str] = {}
    assigned: dict[str, str] = {}
    for root in options:
        seen = set()
        todo = deque([root])
        parent = {}
        found = None
        while todo and found is None:
            seat = todo.popleft()
            for actor in sorted(options[seat]):
                if actor in seen:
                    continue
                seen.add(actor)
                parent[actor] = seat
                if actor not in owners:
                    found = actor
                    break
                todo.append(owners[actor])
        while found is not None:
            seat = parent[found]
            owners[found] = seat
            previous = assigned.get(seat)
            assigned[seat] = found
            found = previous
    return len(owners)


def analyze(
    flow: Flow,
    *,
    cases=({},),
    required=(),
    team=None,
    now=0,
    limit=2000,
    depth=80,
    failures=False,
    upgrade=None,
    _visit=None,
) -> Analysis:
    require(positive(limit) and positive(depth) and depth <= 200, "Invalid analysis budget")
    required = frozenset(required)
    tasks = {p for p, (_, n) in flow._nodes.items() if n["kind"] == "task"}
    require(required <= tasks, "Unknown required task")
    findings: dict = {}
    todo: deque = deque()
    seen: set = set()
    visits: Counter = Counter()
    truncated = False
    completed = 0

    def issue(code, path, message, evidence="structural", scenario=None):
        findings.setdefault((code, path), Finding(code, path, message, evidence, scenario))

    if upgrade is not None:
        require(upgrade.source.document == flow.document, "Wrong upgrade source")
    graph = {p: tuple(prefix + k for k in edges(n)) for p, (prefix, n) in flow._nodes.items()}
    for path, (_base, n) in flow._nodes.items():
        if n["kind"] in ("task", "wait", "events") and not n.get("timeout"):
            issue("FR201", path, "No deadline or escalation")
        if n["kind"] == "effect" and not n["undo"]:
            issue("FR202", path, "No compensation handler")
        reachable = list(graph[path])
        visited = set()
        while reachable:
            candidate = reachable.pop()
            if candidate == path:
                issue("FR203", path, "May repeat indefinitely", "potential")
                break
            if candidate not in visited:
                visited.add(candidate)
                reachable.extend(graph[candidate])

    def add(s, steps, facts, voted, actors):
        nonlocal truncated
        k = (dump(s.data), voted, actors)
        if k in seen:
            return
        if len(seen) >= limit:
            truncated = True
            return
        seen.add(k)
        todo.append((s, steps, facts, voted, actors))

    for case in cases:
        add(flow.start(now=now, **case), [], case, frozenset(), frozenset())
        if truncated:
            break
    require(seen, "Supply cases")
    while todo:
        state, trace, facts, voted, actors = todo.popleft()
        d = state.data

        def witness(steps, facts=facts):
            return {"flow": flow.document, "facts": facts, "now": now, "steps": steps}

        if _visit:
            _visit(state, witness(trace))
        visits.update(state.pending)
        if state.status == "completed":
            completed += 1
            for p in sorted(required - voted):
                issue("FR205", p, "Completed without quorum", "observed", witness(trace))
            continue
        if upgrade is not None:
            try:
                upgrade.convert(state, d["clock"])
            except Conflict as exc:
                issue("FR209", ",".join(state.pending), str(exc), "observed", witness(trace))
        if team:
            for path, t in d["active"].items():
                if t["kind"] != "task":
                    continue
                excluded = set(t["votes"].values())
                excluded.update(
                    d["facts"].get(k)
                    for k in team.exclude
                    if isinstance(d["facts"].get(k), str)
                )
                if team.separate:
                    excluded.update(actors)
                options = {}
                for seat in t["seats"]:
                    if seat not in t["votes"]:
                        people = team.candidates(seat, d["clock"]) - excluded
                        if seat in t.get("owners", {}):
                            people.intersection_update([t["owners"][seat]])
                        options[seat] = people
                if capacity(options) + len(t["votes"]) < t["need"]:
                    issue(
                        "FR210",
                        path,
                        "Too few distinct candidates at this time",
                        "observed",
                        witness(trace),
                    )
        if len(trace) >= depth:
            truncated = True
            continue
        valid = False
        commands = list(choices(d, failures))
        for path, t in d["active"].items():
            if t.get("lease") and t["due"] > d["clock"] and path in flow._nodes:
                for route in ("error", "escalation"):
                    if route in flow._nodes[path][1]:
                        commands.append(
                            {
                                "action": "throw",
                                "route": route,
                                "path": path,
                                "now": d["clock"],
                                "token": t["token"],
                                "lease": t["lease"],
                            }
                        )
        for cmd in commands:
            path = cmd.get("path", "*")
            voting = cmd["action"] == "vote"
            candidates = [cmd.get("actor")]
            if (
                voting
                and _visit
                and not team
                and isinstance(d["facts"].get("requester"), str)
                and d["facts"]["requester"].strip()
                and d["facts"]["requester"] not in d["active"][path]["votes"].values()
            ):
                candidates.append(d["facts"]["requester"])
            if voting and team:
                candidates = sorted(
                    team.candidates(cmd["seat"], d["clock"])
                    - set(d["active"][path]["votes"].values())
                )
            for actor in candidates:
                actual = cmd | {"actor": actor} if voting else cmd
                try:
                    out = flow.apply(state, **actual)
                except Conflict as e:
                    issue("FR207", path, str(e), "rejected", witness(trace + [actual]))
                    continue
                next_trace = trace + [actual]
                if (
                    voting
                    and team
                    and (
                        any(d["facts"].get(f) == actor for f in team.exclude)
                        or (team.separate and actor in actors)
                    )
                ):
                    issue(
                        "FR204",
                        path,
                        "Raw vote bypasses team policy. Enforce the desk.",
                        "observed",
                        witness(next_trace),
                    )
                    continue
                if voting and _visit and actor == d["facts"].get("requester"):
                    issue("FR211", path, "Requester voted", "observed", witness(next_trace))
                valid = True
                approved = (
                    voting
                    and out.data["active"].get(path, {}).get("token")
                    != d["active"][path]["token"]
                )
                add(
                    out,
                    next_trace,
                    facts,
                    voted | {path} if approved else voted,
                    actors | {actor, *d["active"][path]["votes"].values()}
                    if approved
                    else actors,
                )
                if truncated:
                    break
            if truncated:
                break
        if not valid and not truncated:
            issue(
                "FR206",
                ",".join(state.pending),
                "No modeled progress",
                "observed",
                witness(trace),
            )
        if truncated:
            break
    for path in sorted(tasks - visits.keys()):
        issue("FR208", path, "Unvisited for supplied cases", "sample")
    return Analysis(len(seen), completed, truncated, tuple(findings.values()), dict(visits))
