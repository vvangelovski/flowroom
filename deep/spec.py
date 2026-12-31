"""Finite contract model. Standard library only, no adapter imports."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import product
from random import Random
from typing import NamedTuple


class Event(NamedTuple):
    key: str
    action: str
    now: int
    role: str = ""
    actor: str = ""
    expected: int = 0  # zero requests current revision in this input language


@dataclass(frozen=True)
class State:
    stage: str = "panel"
    clock: int = 0
    revision: int = 1
    votes: tuple[tuple[str, str], ...] = ()
    status: str = "running"

    def projection(self) -> tuple:
        roles = {"panel": "ab", "sign": "s", "escalate": "e", "": ""}[self.stage]
        available = tuple(r for r in roles if r not in dict(self.votes))
        return (
            self.status,
            self.revision,
            self.clock,
            self.stage,
            self.votes,
            available,
            3 if self.stage == "panel" else None,
        )


def advance(s: State, e: Event, threshold: int = 2) -> State | None:
    if s.status != "running" or e.now < s.clock:
        return None

    def move(
        stage: str, status: str = "running", votes: tuple[tuple[str, str], ...] = ()
    ) -> State:
        return State(stage, e.now, s.revision + 1, votes, status)

    if e.action == "cancel":
        return move("", "cancelled")
    if s.stage == "panel" and e.now >= 3:
        return move("escalate") if e.action == "tick" else None
    if (
        e.action != "vote"
        or e.role not in s.projection()[5]
        or e.actor in dict(s.votes).values()
    ):
        return None
    if s.stage != "panel":
        return move("", "completed")
    votes = tuple(sorted((*s.votes, (e.role, e.actor))))
    return move("sign") if len(votes) >= threshold else move("panel", votes=votes)


def path(e: Event) -> str:
    return {"a": "panel", "b": "panel", "s": "sign", "e": "escalate"}[e.role]


def model(events: Iterable[Event], threshold: int = 2) -> Iterator[tuple]:
    state = State()
    receipts = {"start": ("start", 0, 0, "", "", state.projection())}
    yield state.projection(), state.projection(), tuple(receipts.items())
    for e in events:
        rev = e.expected or state.revision
        request = (e.action, rev, e.now, e.role, e.actor)
        result: tuple | str = "Conflict"
        if e.key in receipts:
            if receipts[e.key][:-1] == request:
                result = receipts[e.key][-1]
        elif rev == state.revision and (new := advance(state, e, threshold)):
            state = new
            result = new.projection()
            receipts[e.key] = (*request, result)
        yield result, state.projection(), tuple(receipts.items())


A = Event("A", "vote", 1, "a", "Ada", 1)
B = Event("B", "vote", 2, "b", "Ben")
T = Event("T", "tick", 3, expected=1)
S = Event("S", "vote", 3, "s", "Sam")
E = Event("E", "vote", 4, "e", "Eva")
C = Event("C", "cancel", 2)
ALPHABET = (
    A,
    B,
    T,
    S,
    E,
    C,
    Event("early", "tick", 2),
    A._replace(actor="Ben"),
    Event("late", "vote", 3, "b", "Ada"),
)


def histories() -> Iterator[tuple[Event, ...]]:
    for length in range(3):
        yield from product(ALPHABET, repeat=length)
    rng = Random(61150)
    for _ in range(12):
        yield tuple(rng.choices(ALPHABET, k=6))
    yield (A, B, S, A, C)
    yield (T, E, T)
    yield (A, T._replace(expected=2), E)
    yield (A, B._replace(actor="Ada"), B, S)
    yield (C, T, A)
    yield (B, A._replace(expected=2, now=2), S)


def deadline_trace(high: bool) -> list[tuple[str, int | None]]:
    if not high:
        return [("routine", None)]
    return [
        ("panel", 86400),
        ("escalate", None),
        ("panel", 172800),
        ("escalate", None),
        ("panel", 259200),
    ]


def allowed(actor: str, now: int, end: int = 3) -> bool:
    # requester B is in the group but excluded; substitute D replaces C.
    return actor == "A" or actor == ("D" if 1 <= now < end else "C")


# Op, logical time, visible result, revision, status. Ranks name tokens
# by first delivery, independently of any internal activation numbering.
RUN = "running"
UNDO = "compensating"
DELIVERIES = {
    "restart": [
        ("claim", 0, "budget/1", 2, RUN),
        ("open", 1, "-", 2, RUN),
        ("claim", 1, "-", 2, RUN),
        ("claim", 2, "budget/1", 3, RUN),
        ("stale", 2, "Conflict", 3, RUN),
        ("ack", 2, "-", 4, RUN),
        ("ack", 3, "-", 4, RUN),
        ("fail", 3, "Conflict", 4, RUN),
        ("claim", 3, "stock/2", 5, RUN),
    ],
    "poison": [
        ("claim", 0, "budget/1", 2, RUN),
        ("fail", 0, "-", 3, RUN),
        ("claim", 0, "-", 3, RUN),
        ("claim", 1, "budget/1", 4, RUN),
        ("fail", 1, "-", 5, "blocked"),
        ("claim", 2, "-", 5, "blocked"),
        ("retry", 2, "-", 6, RUN),
        ("claim", 2, "budget/1", 7, RUN),
        ("ack", 2, "-", 8, RUN),
    ],
    "reverse": [
        ("claim", 0, "budget/1", 2, RUN),
        ("cancel", 0, "Conflict", 2, RUN),
        ("ack", 0, "-", 3, RUN),
        ("claim", 0, "stock/2", 4, RUN),
        ("ack", 0, "-", 5, RUN),
        ("cancel", 1, "-", 6, UNDO),
        ("claim", 1, "return/3", 7, UNDO),
        ("ack", 1, "-", 8, UNDO),
        ("open", 2, "-", 8, UNDO),
        ("claim", 2, "release/4", 9, UNDO),
        ("ack", 2, "-", 10, "cancelled"),
        ("claim", 3, "-", 10, "cancelled"),
    ],
}


def migration(policy: str, restart: bool, now: int) -> str | tuple:
    if policy == "unknown" or now >= 5:
        return "Conflict"
    return (
        2,
        3,
        "panel",
        {"finance": "A"} if policy == "keep" else {},
        now + 7 if restart else 5,
    )


def approvals(
    domain: str, high: bool, actors: tuple[str, ...]
) -> tuple[list[tuple[str, str]], str]:
    roles = {
        "procurement": ("finance", "director", "compliance", "buyer"),
        "maintenance": ("safety", "quality", "audit", "manager"),
    }[domain]
    remaining = 2 if high else 1
    trace = [("desk", "panel" if high else "routine")]
    for actor in actors:
        pool = roles[: 3 if high else 2] if remaining else roles[-1:]
        if actor not in pool or actor in {name for name, _ in trace}:
            return trace, "PermissionError"
        remaining -= 1
        trace.append((actor, {-1: "completed", 0: "sign", 1: "panel"}[remaining]))
    return trace, "ok"


def calls(adapter: str, actors: tuple[str, ...], valid: bool) -> list[str]:
    first = actors[0]
    if valid:
        return ["desk:ok", first + ":ok", first + ":ok", actors[1] + ":ok", "ok"]
    if adapter == "Flowroom":
        return ["desk:ok", first + ":Conflict", "Conflict"]
    return ["desk:ok", first + ":ok", "PermissionError"]


def replay_expected(changed: int) -> tuple[str, str]:
    return ("Conflict" if changed else "completed", "Conflict" if changed == 3 else "completed")


def assignments(groups: dict[str, frozenset[str]]) -> list[tuple[str, str]]:
    # Cartesian search includes an unfilled option at every seat.
    choices = ((None, *sorted(pool)) for pool in groups.values())

    def valid(row: tuple[str | None, ...]) -> bool:
        return len(set(row) - {None}) == sum(x is not None for x in row)

    best = max(
        (row for row in product(*choices) if valid(row)),
        key=lambda row: sum(x is not None for x in row),
    )
    return [
        (role, actor) for role, actor in zip(groups, best, strict=True) if actor is not None
    ]


def bypass(route: str, expiry: str | None) -> bool:
    # Existence of a path to completion with no primary vote.
    return route != "required" or expiry is not None


def timer_expected(due: int, now: int) -> tuple[str, int]:
    return ("completed", 2) if now >= due else ("running", 1)


def key_model(case: str, collision: bool | str) -> tuple:
    if case == "settlement":
        return ("Conflict", "running", 2) if collision else ("ok", "completed", 3)
    # Serial sweep visits due IDs in lexical order and stops at conflict.
    return ("running", "running") if collision == "a" else ("completed", "running")


def duplicate_policy(separate: bool, complete: bool) -> str:
    return "PermissionError" if separate and complete else "original"


def loop_forecast(escalation: bool, rejection: bool) -> tuple[bool, str]:
    return (
        escalation or rejection,
        "panel" if escalation else "response" if rejection else "completed",
    )


def after_upgrade(keep: bool) -> tuple[str, int, dict[str, str]]:
    return ("PermissionError", 3, {"finance": "A"}) if keep else ("ok", 4, {"director": "B"})
