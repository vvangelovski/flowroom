"""Preflight a rolling deployment against the flows routed to each lane."""

from collections.abc import Callable
from dataclasses import dataclass

from .graph import Flow, require


@dataclass(frozen=True, slots=True)
class Capability:
    name: str
    lane: str
    versions: frozenset[tuple[str, int]]
    handlers: frozenset[str]
    clock: int
    draining: bool = False


def preflight(
    workers, routes: dict[str, list[Flow]], *, now: int, tolerance: int = 2, replicas: int = 1
) -> dict:
    workers = tuple(workers)
    require(
        len({w.name for w in workers}) == len(workers) and replicas >= 1 and tolerance >= 0,
        "Invalid fleet",
    )
    ready = {}
    gaps = []
    for lane, flows in routes.items():
        for flow in flows:
            needed = {
                n[k]
                for _, n in flow._nodes.values()
                if n["kind"] == "effect"
                for k in ("name", "undo")
                if n[k]
            }
            key = f"{lane}/{flow.name}@{flow.version}"
            require(key not in ready, "Duplicate deployment route")
            ready[key] = sorted(
                w.name
                for w in workers
                if w.lane == lane
                and not w.draining
                and abs(w.clock - now) <= tolerance
                and (flow.name, flow.version) in w.versions
                and needed <= w.handlers
            )
            if len(ready[key]) < replicas:
                gaps.append(key)
    return {"ready": ready, "gaps": gaps, "safe": bool(ready) and not gaps}


def reconnect[T](
    factory: Callable,
    operation: Callable[..., T],
    *,
    transient: tuple[type[Exception], ...] = (ConnectionError,),
    attempts: int = 3,
) -> T:
    """Retry only a caller-supplied idempotent operation using fresh connections."""
    from contextlib import closing

    require(1 <= attempts <= 10, "Use 1–10 attempts")
    for index in range(attempts):
        try:
            with closing(factory()) as store:
                return operation(store)
        except transient:
            if index + 1 == attempts:
                raise
    raise AssertionError
