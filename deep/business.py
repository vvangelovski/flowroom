"""Hand-derived domain fixtures independent of graph exports."""

from __future__ import annotations

from collections.abc import Iterator
from typing import NamedTuple

ROLES = {
    "maintenance": ("safety", "quality", "audit", "manager"),
    "procurement": ("finance", "director", "compliance", "buyer"),
}


class Step(NamedTuple):
    op: str
    time: int
    pending: str
    seats: tuple = ()
    due: int | None = None
    voter: str = ""
    status: str = "running"


def itinerary(domain: str, scenario: str) -> Iterator[Step]:
    a, b, c, last = ROLES[domain]
    high = scenario in {"investigate", "cancel"}
    if high:
        yield Step("start", 0, "panel", (a, b, c), 86400)
        if scenario == "investigate":
            yield Step("vote", 1, "panel", (b, c), 86400, a)
            yield Step("tick", 86400, "escalate", ("supervisor",))
            yield Step("vote", 86401, "panel", (a, b, c), 172801, "supervisor")
        base = 86401 if scenario == "investigate" else 0
        yield Step("vote", base + 1, "panel", (a, c), base + 86400, b)
        yield Step("vote", base + 2, "sign", (last,), voter=c)
        t = base + 3
    else:
        yield Step("start", 0, "routine", (a, b))
        yield Step("vote", 1, "sign", (last,), voter=b)
        t = 2
    yield Step("vote", t, "reserve", due=t, voter=last)
    yield Step("claim", t, "reserve", due=t + 2)
    if scenario == "retry":
        yield Step("fail", t, "reserve", due=t + 1)
        t += 1
        yield Step("claim", t, "reserve", due=t + 2)
    yield Step("ack", t, "response")
    if scenario == "cancel":
        yield Step("cancel", t + 1, "~undo", due=t + 1, status="compensating")
        yield Step("claim", t + 1, "~undo", due=t + 3, status="compensating")
        yield Step("ack", t + 1, "", status="cancelled")
        return
    if scenario == "investigate":
        yield Step("negative", t + 1, "investigate", ("supervisor",))
        yield Step("vote", t + 2, "response", voter="supervisor")
        yield Step("stale", t + 3, "response")
        t += 3
    yield Step("positive", t + 1, "", status="completed")


def deliveries(collision: bool) -> tuple:
    if collision:
        return (["Conflict", True], 2, 1, "completed")
    return ([True, False], 1, 1, "completed")


def purchase_row(committed: bool) -> tuple[int, int, tuple[str, ...], str]:
    if committed:
        return (2, 2, ("buyer",), "sign")
    return (1, 1, ("director", "finance"), "routine")


SCHEDULES = ("T", "ET", "TL", "LR", "RL", "LT", "LC", "CL")


def branches(schedule: str) -> Iterator[tuple[bool, int, str, list[str]]]:
    pending = set("LR")
    revision = 1
    status = "running"
    for action in schedule:
        valid = status == "running" and action != "E"
        if valid:
            revision += 1
            if action == "C":
                pending.clear()
                status = "cancelled"
            elif action == "T":
                pending.clear()
            else:
                pending.remove(action)
            if not pending and status == "running":
                status = "completed"
        yield (valid, revision, status, sorted(pending))


def renewals() -> Iterator[list[tuple[int, int, int, int]]]:
    # Input events, expected horizons, conflict marker and revisions per step.
    yield [(1, 4, 5, 3), (1, 4, 5, 4)]
    yield [(0, 1, 2, 3)]
    yield [(2, 4, 2, 2)]


def policy_expectation(case: str) -> tuple[str, bool]:
    # At t=1 the requester is the only substitute for the eligible reviewer.
    return ("bounded" if case == "both" else "violated", case != "only")


def prefixed(op: str, protected: bool) -> tuple[str, int, int | None]:
    if op == "sweep":
        return ("completed", 2, None) if protected else ("running", 1, 1)
    if op == "settle":
        return ("completed", 3, None) if protected else ("running", 2, 2)
    return ("running", 4, 5) if protected else ("running", 2, 2)


def admitted(same_tenant: bool, same_flow: bool, at: int, compatible: bool = True) -> bool:
    return compatible and (at >= 3 or not (same_tenant or same_flow))


def manual_control(chapter: str) -> tuple:
    return {
        "25": (2, True, 1),
        "32": (True, False, "completed"),
        "33": ("panel", 3, "finance"),
        "41": ("A", "C", "B"),
    }[chapter]


def setup_expectation() -> tuple:
    return ("po-0", True, 0, 1, "order", 1)


def settlement_state(aborted: bool) -> tuple:
    return ("running", 2, 2, 2) if aborted else ("completed", 3, None, None)
