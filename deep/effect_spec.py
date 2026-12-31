"""Contract automaton for a leased send followed by an unbounded receipt wait."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from random import Random


@dataclass(frozen=True)
class Notice:
    stage: str = "send"
    status: str = "running"
    revision: int = 1
    clock: int = 0
    due: int | None = 0
    lease: int | None = None
    failures: int = 0
    confirmed: bool = False

    def transition(self, op: str, t: int, late: bool = False) -> Notice | None:
        if self.status != "running" or t < self.clock:
            return None
        new = replace(self, revision=self.revision + 1, clock=t)
        if op == "cancel" and self.lease is None:
            return replace(new, stage="", status="cancelled", due=None, failures=0)
        if self.stage == "receipt":
            if op == "signal":
                return replace(new, stage="", status="completed", confirmed=True)
            return None
        if self.due is None:
            return None
        if op == "claim" and t >= self.due:
            return replace(new, lease=new.revision, due=t + 2)
        if self.lease is None or t >= self.due + int(late):
            return None
        if op == "ack":
            return replace(new, stage="receipt", due=None, lease=None, failures=0)
        if op == "fail":
            if self.failures:
                return replace(new, status="blocked", due=None, lease=None, failures=2)
            return replace(new, due=t + 1, lease=None, failures=1)
        return None


def paths() -> Iterator[list[tuple[str, int]]]:
    rng = Random(61303)
    for _ in range(64):
        t = 0
        events = [("claim", 0)]
        for _ in range(5):
            t += rng.choice([0, 1, 2])
            events.append(
                (rng.choice(["claim", "ack", "fail", "signal", "wrong", "cancel"]), t)
            )
        yield events
    yield [("claim", 0), ("ack", 2), ("claim", 2), ("ack", 2), ("signal", 3), ("signal", 3)]
    yield [("claim", 0), ("fail", 0), ("claim", 1), ("fail", 1), ("claim", 2)]
    yield [("claim", 0), ("ack", 0), ("wrong", 1), ("signal", 1)]
    yield [("claim", 0), ("fail", 0), ("cancel", 1)]
    yield [("claim", 0), ("cancel", 1), ("claim", 2), ("ack", 2), ("cancel", 3)]


def forecast(events: Iterable[tuple[str, int]], late: bool = False) -> Iterator[tuple]:
    state = Notice()
    history = [("start", state)]
    for op, t in events:
        new = state.transition(op, t, late)
        if new:
            state = new
            history.append((op, state))
        yield ("ok" if new else "Conflict", state, tuple(history))
