"""Independent generators, input grammar and transition rules."""

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import product


@dataclass(frozen=True)
class Panel:
    node: str = "a"
    votes: tuple[tuple[str, str], ...] = ()
    spent: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Rule:
    again: str
    back: str
    flags: tuple[bool, bool]
    pool: tuple[str, str, str]
    need: int
    separate: bool
    requester: str = "R"

    def choices(self, s: Panel, distinct: bool = True) -> Iterator[tuple[str, Panel]]:
        busy = {v for _, v in s.votes} if distinct else set()
        for seat, candidates in zip("xyz", self.pool, strict=True):
            if (s.node == "b") != (seat == "z") or seat in dict(s.votes):
                continue
            for actor in candidates:
                if actor == self.requester or actor in busy or actor in s.spent:
                    continue
                votes = tuple(sorted((*s.votes, (seat, actor))))
                name = seat + actor
                if s.node == "a" and len(votes) < self.need:
                    yield name, Panel("a", votes, s.spent)
                else:
                    target = (
                        (self.again if self.flags[0] else "b")
                        if s.node == "a"
                        else (self.back if self.flags[1] else "done")
                    )
                    spent = s.spent.union(v for _, v in votes) if self.separate else frozenset()
                    yield name, Panel(target, (), spent)


def rules() -> Iterator[Rule]:
    for again, back, flags, mode in product(
        ("a", "done"), ("a", "b"), product((False, True), repeat=2), range(4)
    ):
        pool, need, separate = [
            (("AR", "B", "C"), 1, False),
            (("A", "A", "B"), 2, True),
            (("AB", "A", "B"), 2, True),
            (("A", "B", ""), 2, False),
        ][mode]
        yield Rule(again, back, flags, pool, need, separate)


def dependencies(available: str):
    # A branch consumes its own signal and supplies its peer's prerequisite.
    def edges(pending: str):
        for branch in pending:
            if branch in available or len(pending) == 1:
                yield branch, pending.replace(branch, "")

    return edges


def replies(values: tuple[bool, ...]):
    def edges(pending: bool):
        for value in values:
            yield str(value), not value

    return edges
