"""Conservative proofs for small fragments, with bounded concrete counterexamples."""

from dataclasses import dataclass
from itertools import product

from .graph import Flow, edges, require


@dataclass(frozen=True, slots=True)
class Property:
    kind: str
    path: str = ""


def always_requires(path: str) -> Property:
    return Property("approval", path)


def never_self_approves() -> Property:
    return Property("separation")


def eventually_completes() -> Property:
    return Property("progress")


def compensation_is_complete() -> Property:
    return Property("compensation")


def deadlines_are_reachable() -> Property:
    return Property("deadline")


@dataclass(frozen=True, slots=True)
class Verdict:
    rule: Property
    status: str
    reason: str
    scenario: dict | None = None

    def pytest(self, module="my_workflow", name="workflow") -> str:
        """Write a failing regression against a host-owned model binding."""
        require(
            self.scenario is not None
            and all(x.isidentifier() for x in module.split("."))
            and name.isidentifier(),
            "Expected witness and valid imports",
        )
        case = self.scenario
        assert case is not None
        return (
            f"from {module} import {name} as model\nfrom flowroom.verification import Property\n\n"
            f"def test_{self.rule.kind}_regression():\n"
            f"    report = model.verify([Property({self.rule.kind!r}, {self.rule.path!r})], cases=[{case['facts']!r}], now={case['now']}, failures=True)\n"
            "    report.assert_valid()\n"
        )


@dataclass(frozen=True, slots=True)
class Verification:
    results: tuple[Verdict, ...]
    states: int
    truncated: bool

    def assert_valid(self, *, allow_bounded=False):
        accepted = {"proven", "bounded"} if allow_bounded else {"proven"}
        bad = [(r.rule, r.status, r.reason) for r in self.results if r.status not in accepted]
        if bad:
            raise AssertionError(bad)

    def diff(self, other):
        old = {v.rule: v.status for v in self.results}
        new = {v.rule: v.status for v in other.results}
        return [
            (k, old.get(k), new.get(k))
            for k in dict.fromkeys([*old, *new])
            if old.get(k) != new.get(k)
        ]


def mandatory(flow, path):
    """Cut all normal exits of the target. A reachable end precludes this proof."""
    if "/" in path:
        return False
    todo = [flow.start_at]
    seen = set()
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        n = flow._nodes[p][1]
        if n["kind"] == "end":
            return False
        if p == path:
            todo.extend(n[k] for k in ("expired", "escalation") if n.get(k))
        else:
            todo.extend(edges(n))
    return True


def verify(
    flow: Flow,
    properties,
    *,
    cases=None,
    team=None,
    now=0,
    limit=2000,
    depth=80,
    failures=False,
) -> Verification:
    rules = tuple(properties)
    require(
        rules
        and all(
            isinstance(r, Property)
            and r.kind
            in {"approval", "separation", "progress", "deadline", "compensation", "duration"}
            for r in rules
        ),
        "Unknown property",
    )
    required = {r.path for r in rules if r.kind == "approval"}
    nodes = [n for _, n in flow._nodes.values()]
    partial = False
    if cases is None:
        keys = sorted({n["field"] for n in nodes if n["kind"] == "choose"})
        require(len(keys) <= 10, "Provide explicit cases for more than ten Boolean fields")
        cases = [
            dict(zip(keys, bits, strict=True))
            for bits in product((False, True), repeat=len(keys))
        ]
        if any(r.kind == "separation" for r in rules):
            for f in cases:
                f.setdefault("requester", "requester")
            partial = True
    first: dict[str, dict] = {}

    def visit(state, scenario):
        for rule in rules:
            if rule.kind == "duration" and state.data["clock"] - now > int(rule.path):
                first.setdefault("duration/" + rule.path, scenario)
        for path, t in state.data["active"].items():
            if path not in flow._nodes:
                continue
            n = flow._nodes[path][1]
            if t["kind"] == "effect" and not n["undo"]:
                first.setdefault("compensation", scenario)
            if t["kind"] in ("task", "wait", "events") and "due" not in t:
                first.setdefault("deadline", scenario)

    from .analysis import analyze

    report = analyze(
        flow,
        cases=cases,
        team=team,
        now=now,
        limit=limit,
        depth=depth,
        failures=failures,
        required=required,
        _visit=visit,
    )
    problems = {x.code for x in report.findings}

    def verdict(rule):
        kind = rule.kind

        def result(status, reason, scenario=None):
            return Verdict(rule, status, reason, scenario)

        for x in report.findings:
            if (
                (kind == "approval" and x.code == "FR205" and x.path == rule.path)
                or (kind == "separation" and x.code == "FR211")
                or (kind == "progress" and x.code == "FR206")
            ):
                return result("violated", x.message, x.scenario)
        if kind == "duration" and "duration/" + rule.path in first:
            return result(
                "violated", "Elapsed time exceeded the limit", first["duration/" + rule.path]
            )
        if kind in first:
            return result("violated", "Reachable work lacks a handler or deadline", first[kind])
        if kind == "approval" and mandatory(flow, rule.path):
            return result("proven", "No normal completion can bypass this task")
        if kind == "separation" and team and "requester" in team.exclude:
            return result(
                "proven", "Team rejects the current requester for every vote through its desk"
            )
        if kind == "compensation" and "FR202" not in problems:
            return result("proven", "Every effect declares an undo handler")
        if (
            kind == "deadline"
            and "FR201" not in problems
            and not any(n.get("remind") or n.get("working") for n in nodes)
        ):
            return result(
                "proven", "Every activated human or message wait has a finite deadline"
            )
        if (
            kind == "progress"
            and not team
            and "FR203" not in problems
            and all(
                n["kind"] in ("task", "end", "delay")
                and not n.get("working")
                and not n.get("remind")
                for n in nodes
            )
        ):
            return result(
                "proven",
                "Acyclic sequential graph under fair ticks and eligible distinct votes",
            )
        if (
            report.truncated
            or "FR207" in problems
            or (kind == "progress" and "FR203" in problems)
        ):
            return result("inconclusive", "Budget, rejected command or potential cycle")
        return result(
            "bounded",
            "No violation among sampled actors and inputs"
            if partial
            else "No violation in explored states",
        )

    return Verification(tuple(map(verdict, rules)), report.states, report.truncated)
