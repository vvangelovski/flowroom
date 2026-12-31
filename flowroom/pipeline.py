"""Buffered commands. Atomic per flush. The bulk iterator bounds memory per chunk."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import batched
from time import monotonic

from .graph import Flow, Snapshot, positive, require
from .store import Store, command


@dataclass(frozen=True, slots=True)
class Request:
    run: str
    key: str
    body: str
    initial: Flow | None = None


class Pipeline:
    def __init__(self, store: Store, *, atomic: bool = True, limit: int = 1000):
        require(positive(limit) and limit <= 10000, "Use a limit of 1–10000")
        self.store = store
        self.atomic = atomic
        self.limit = limit
        self.pending: list[Request] = []
        self.results: list[Snapshot | Exception] = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, kind, *_):
        try:
            if kind is None:
                self.flush()
        finally:
            self.closed = True
            self.pending.clear()

    def _add(self, req: Request):
        require(not self.closed and len(self.pending) < self.limit, "Closed or full pipeline")
        require(all(type(k) is str and k.strip() for k in (req.run, req.key)), "Invalid IDs")
        self.store._application_key(req.run, req.key)
        self.pending.append(req)

    def start(self, run: str, flow: Flow, *, now: int = 0, key: str = "start", **facts):
        self._add(Request(run, key, command("start", 0, {"now": now, **facts}), flow))

    def send(self, run: str, action: str, *, expected: int, now: int, key: str, **args):
        require(action != "start", "Use start")
        self._add(Request(run, key, command(action, expected, {"now": now, **args})))

    def flush(self) -> list[Snapshot | Exception]:
        require(not self.closed, "Closed pipeline")
        db = self.store
        requests = self.pending
        if not requests:
            return []

        def write(r):
            return db._write(r.run, r.key, r.body, r.initial)

        result: list[Snapshot | Exception] = []
        if self.atomic:
            models = {(r.initial._json): r.initial for r in requests if r.initial}
            for name in sorted(models):
                db.register(models[name])
            many = getattr(db, "_start_many", None)
            if (
                many
                and len(models) == 1
                and all(r.initial for r in requests)
                and len({r.run for r in requests}) == len(requests)
            ):
                result = many(requests)
            if not result:
                from contextlib import ExitStack

                with ExitStack() as stack:
                    runs = sorted({r.run for r in requests})
                    if hasattr(db, "connection"):
                        stack.enter_context(db._transaction())
                        db.connection.execute(
                            "SELECT pg_advisory_xact_lock(hashtextextended(k,0)) FROM (SELECT unnest(%s::text[]) k ORDER BY 1) s",
                            (runs,),
                        )
                        db.connection.execute(
                            "SELECT id FROM runs WHERE id=ANY(%s) ORDER BY id FOR UPDATE",
                            (runs,),
                        )
                    else:
                        stack.enter_context(db._flush_transaction(runs[0]))
                    result = [write(r) for r in requests]
        else:
            for r in requests:
                try:
                    if r.initial:
                        db.register(r.initial)
                    result.append(write(r))
                except (ValueError, KeyError, TypeError) as exc:
                    result.append(exc)
        self.results.extend(result)
        self.pending = []
        return result


def bulk(
    store: Store,
    flow: Flow,
    records: Iterable[tuple[str, dict]],
    *,
    size: int = 250,
    adaptive: bool = False,
    atomic: bool = True,
) -> Iterator[Snapshot | Exception]:
    require(positive(size) and size <= 10000, "Invalid chunk size")
    from itertools import islice

    it = iter(records)
    while rows := list(islice(it, size)):
        t = monotonic()
        with Pipeline(store, limit=size, atomic=atomic) as p:
            for run, facts in rows:
                p.start(run, flow, **facts)
        cost = monotonic() - t
        if adaptive:
            size = (
                max(1, size // 2)
                if cost > 0.2
                else min(10000, size * 2)
                if cost < 0.05
                else size
            )
        yield from p.results


def parallel_bulk(factory, flow, records, *, workers=4, size=250):
    """Bound connections to workers and prefetched chunks to twice that number."""
    from collections import deque

    require(
        positive(workers) and workers <= 64 and positive(size) and size <= 10000, "Invalid pool"
    )

    def load(rows):
        with factory() as db:
            return list(bulk(db, flow, rows, size=size))

    with ThreadPoolExecutor(workers) as executor:
        pending: deque = deque()
        for rows in batched(records, size):
            pending.append(executor.submit(load, rows))
            if len(pending) == workers * 2:
                yield from pending.popleft().result()
        for job in pending:
            yield from job.result()
