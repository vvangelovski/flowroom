"""Compiled paths, declarative checks and side-effect-free release comparisons."""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache

from .graph import Flow, dump, freeze, positive, require
from .verification import (
    Property,
    always_requires,
    compensation_is_complete,
    deadlines_are_reachable,
    eventually_completes,
    never_self_approves,
    verify,
)


@dataclass(frozen=True, slots=True)
class Checks:
    flow: Flow
    rules: tuple[Property, ...] = ()

    def _add(self, rule):
        return replace(self, rules=tuple(dict.fromkeys((*self.rules, rule))))

    def requires(self, path: str) -> Checks:
        return self._add(always_requires(path))

    def forbids_self_approval(self) -> Checks:
        return self._add(never_self_approves())

    def requires_compensation(self) -> Checks:
        return self._add(compensation_is_complete())

    def requires_deadlines(self) -> Checks:
        return self._add(deadlines_are_reachable())

    def completes(self) -> Checks:
        return self._add(eventually_completes())

    def limits_duration(self, *, days: int = 0, seconds: int = 0) -> Checks:
        require(
            all(type(n) is int and n >= 0 for n in (days, seconds))
            and positive(86400 * days + seconds),
            "Expected positive time budget",
        )
        return self._add(Property("duration", str(86400 * days + seconds)))

    def explore(self, **options):
        return verify(self.flow, self.rules, **options)


class Compiled:
    """A pinned graph with precomputed seat sets and bounded, opt-in start caching."""

    def __init__(self, flow: Flow, *, cache_size: int = 0):
        import json

        require(type(cache_size) is int and 0 <= cache_size <= 4096, "Expected 0–4096 entries")
        self.flow = Flow.load(flow.document)
        self.gates = freeze(
            {
                p: (frozenset(n["seats"]), n["need"], base + n["then"])
                for p, (base, n) in self.flow._nodes.items()
                if n["kind"] == "task"
            }
        )

        @lru_cache(maxsize=cache_size)
        def initial(now, encoded):
            return self.flow.start(now=now, **json.loads(encoded))

        self._initial = initial
        self._cached = bool(cache_size)

    def start(self, *, now: int = 0, **facts):
        if not self._cached:
            return self.flow.start(now=now, **facts)
        require(type(now) is int and now >= 0, "Invalid clock")
        return self._initial(now, dump(facts))

    def clear(self):
        self._initial.cache_clear()

    def after_votes(self, path: str, completed: set[str]) -> str:
        seats, need, target = self.gates[path]
        require(completed <= seats, "Invalid completed seats")
        return target if len(completed) >= need else path

    def apply(self, snapshot, action, **kwargs):
        return self.flow.apply(snapshot, action, **kwargs)


@dataclass(frozen=True, slots=True)
class Delta:
    run: str
    revision: int
    reason: str
    before: tuple
    after: tuple


@dataclass(frozen=True, slots=True)
class Replay:
    checked: int
    changes: tuple[Delta, ...]

    def assert_no_approval_regressions(self):
        require(self.checked > 0, "Supply histories")
        if self.changes:
            raise AssertionError(self.changes)


def signature(state):
    return (
        state.status,
        tuple(
            sorted(
                (
                    p,
                    t["kind"],
                    tuple(t.get("seats", ())),
                    t.get("need"),
                    t.get("due"),
                    t.get("name"),
                    tuple(sorted(t.get("votes", {}).items())),
                )
                for p, t in state.data["active"].items()
            )
        ),
    )


@dataclass(frozen=True, slots=True)
class Comparison:
    source: Flow
    target: Flow

    def changed(self):
        a, b = self.source._nodes, self.target._nodes
        return tuple(sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k)))

    def replay(self, store, runs) -> Replay:
        changes = []
        count = 0
        for run in runs:
            original = store.replay(run)
            candidate = None
            seen = 0
            count += 1
            for _, cmd, record in store.stream(run):
                seen += 1
                require(
                    record.data["definition"] == self.source._identity,
                    "Segment history by definition",
                )
                try:
                    candidate = (
                        self.target.start(**cmd["args"])
                        if candidate is None
                        else self.target.apply(candidate, cmd["action"], **cmd["args"])
                    )
                except (ValueError, KeyError) as exc:
                    changes.append(Delta(run, record.revision, str(exc), signature(record), ()))
                    break
                if signature(record) != signature(candidate):
                    changes.append(
                        Delta(
                            run,
                            record.revision,
                            "Work changed",
                            signature(record),
                            signature(candidate),
                        )
                    )
                    break
            require(
                store.get(run) == original
                and (seen == original.revision or (changes and changes[-1].run == run)),
                "History changed",
            )
        return Replay(count, tuple(changes))


def minimize(flow, verdict, **options):
    """Greedily remove irrelevant input fields while preserving the same observed violation."""
    require(
        verdict.status == "violated"
        and verdict.scenario
        and verdict.scenario["flow"] == flow.document,
        "Supply a witness for this definition",
    )
    result = verdict
    for field in sorted(verdict.scenario["facts"]):
        facts = result.scenario["facts"].copy()
        facts.pop(field, None)
        try:
            reduced = verify(
                flow, [verdict.rule], cases=[facts], now=result.scenario["now"], **options
            ).results[0]
        except (ValueError, KeyError):
            continue
        if reduced.status == "violated" and reduced.reason == verdict.reason:
            result = reduced
    return result
