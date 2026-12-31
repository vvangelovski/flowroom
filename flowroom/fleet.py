"""Cooperative admission and handler lifecycle. One store per thread."""

from collections.abc import Callable, Container, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from threading import Event
from time import time
from typing import Any
from uuid import uuid4

from .graph import Snapshot, positive, require
from .store import Store

DDL = (
    "CREATE TABLE IF NOT EXISTS fleet_clock(id INTEGER PRIMARY KEY,turn BIGINT NOT NULL)",
    "INSERT INTO fleet_clock VALUES(1,0) ON CONFLICT(id) DO NOTHING",
    "CREATE TABLE IF NOT EXISTS fleet_owners(run TEXT PRIMARY KEY REFERENCES runs,tenant TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS fleet_turns(lane TEXT,tenant TEXT,turn BIGINT NOT NULL, PRIMARY KEY(lane,tenant))",
    "CREATE TABLE IF NOT EXISTS fleet_delivery(run TEXT REFERENCES runs,path TEXT,lease BIGINT,worker TEXT,generation TEXT,PRIMARY KEY(run,path))",
    "CREATE TABLE IF NOT EXISTS fleet_workers(worker TEXT PRIMARY KEY,generation TEXT,at BIGINT,draining INTEGER)",
)


class Fleet:
    """A store-scoped scheduler. Install once before starting threads."""

    def __init__(self, store: Store, *, install: bool = True) -> None:
        self.store = store
        if install:
            with store._transaction():
                for sql in DDL:
                    store.db.execute(sql)

    def _lock(self) -> None:
        self.store.db.execute("UPDATE fleet_clock SET turn=turn+1 WHERE id=1")

    def assign(self, run: str, tenant: str) -> None:
        require(tenant.strip(), "Missing tenant")
        db = self.store
        with db._transaction():
            self._lock()
            with db._transaction(run):
                db.get(run)
                require(
                    not db.db.execute("SELECT 1 FROM leases WHERE run=?", (run,)).fetchone(),
                    "Delivery in progress",
                )
                db.db.execute(
                    "INSERT INTO fleet_owners VALUES(?,?) ON CONFLICT(run) DO UPDATE SET tenant=excluded.tenant",
                    (run, tenant),
                )

    def join(self, name: str, now: int) -> tuple[str, str]:
        require(name.strip(), "Missing worker")
        epoch = uuid4().hex
        with self.store._transaction():
            self.store.db.execute(
                "INSERT INTO fleet_workers VALUES(?,?,?,0) ON CONFLICT(worker) DO UPDATE SET generation=excluded.generation,at=excluded.at,draining=0",
                (name, epoch, now),
            )
        return name, epoch

    def pulse(self, member: tuple[str, str], now: int) -> tuple[int] | None:
        with self.store._transaction():
            return self._pulse(member, now)

    def _pulse(self, member: tuple[str, str], now: int) -> tuple[int] | None:
        # finish owns the transaction even before its first SQLite write.
        row: tuple[int] | None = self.store.db.execute(
            "UPDATE fleet_workers SET at=CASE WHEN at>? THEN at ELSE ? END WHERE worker=? AND generation=? RETURNING draining",
            (now, now, *member),
        ).fetchone()

        return row

    def drain(self, name: str) -> None:
        with self.store._transaction():
            self.store.db.execute("UPDATE fleet_workers SET draining=1 WHERE worker=?", (name,))

    def members(self) -> list[tuple[str, int, int]]:
        rows: list[tuple[str, int, int]] = self.store.db.execute(
            "SELECT worker,at,draining FROM fleet_workers ORDER BY worker"
        ).fetchall()

        return rows

    def claim(
        self,
        member: tuple[str, str],
        handlers: Container[str],
        now: int,
        *,
        lane: str = "default",
        lease: int = 60,
        versions: Container[tuple[str, int]] | None = None,
        per_flow: int = 8,
        per_tenant: int = 4,
    ) -> dict[str, Any] | None:
        require(all(map(positive, (lease, per_flow, per_tenant))), "Invalid admission limits")
        db = self.store
        with db._transaction():
            self._lock()
            row = self._pulse(member, now)
            if not row or row[0]:
                return None
            rows = db.db.execute(
                """WITH live AS (
                SELECT r.name,coalesce(o.tenant,'default') AS owner FROM leases x
                JOIN runs r ON r.id=x.run LEFT JOIN fleet_owners o ON o.run=r.id WHERE x.until_at>?)
                SELECT w.run,r.name,r.version FROM wake w JOIN runs r ON r.id=w.run
                LEFT JOIN lanes l ON l.run=w.run LEFT JOIN fleet_owners o ON o.run=r.id
                LEFT JOIN fleet_turns f ON f.lane=? AND f.tenant=coalesce(o.tenant,'default')
                WHERE w.kind='effect' AND w.at<=? AND coalesce(l.lane,'default')=?
                AND (SELECT count(*) FROM live WHERE live.name=r.name)<?
                AND (SELECT count(*) FROM live WHERE live.owner=coalesce(o.tenant,'default'))<?
                ORDER BY coalesce(f.turn,0),w.at-coalesce(l.priority,0),w.run""",
                (now, lane, now, lane, per_flow, per_tenant),
            ).fetchall()
            for run, name, version in rows:
                if versions is not None and (name, version) not in versions:
                    continue
                with db._transaction(run):
                    match = db.db.execute(
                        """SELECT coalesce(o.tenant,'default') FROM runs r
                    LEFT JOIN fleet_owners o ON o.run=r.id LEFT JOIN lanes l ON l.run=r.id
                    WHERE r.id=? AND r.name=? AND r.version=? AND coalesce(l.lane,'default')=?""",
                        (run, name, version, lane),
                    ).fetchone()
                    if match:
                        job = db._claim_ready(now, lease, [run], handlers=handlers)
                        if job:
                            db.db.execute(
                                """INSERT INTO fleet_turns SELECT ?,?,turn FROM fleet_clock WHERE id=1
                             ON CONFLICT(lane,tenant) DO UPDATE SET turn=excluded.turn""",
                                (lane, match[0]),
                            )
                            db.db.execute(
                                """INSERT INTO fleet_delivery VALUES(?,?,?,?,?)
                            ON CONFLICT(run,path) DO UPDATE SET lease=excluded.lease,worker=excluded.worker,generation=excluded.generation""",
                                (run, job["path"], job["lease"], *member),
                            )
                            return job
        return None

    def finish(
        self, member: tuple[str, str], job: Mapping[str, Any], *, now: int, success: bool
    ) -> Snapshot:
        with self.store._transaction():
            require(self._pulse(member, now), "Worker superseded")
            require(
                self.store.db.execute(
                    "SELECT 1 FROM fleet_delivery WHERE run=? AND path=? AND lease=? AND worker=? AND generation=?",
                    (job["run"], job["path"], job["lease"], *member),
                ).fetchone(),
                "Wrong worker or lease",
            )
            return self.store.settle(job, now=now, success=success)


class Worker:
    """Threaded service. Drain running handlers before returning."""

    def __init__(
        self,
        factory: Callable[[], Store],
        handlers: Mapping[str, Callable[[str, int], object]],
        *,
        name: str = "worker",
        concurrency: int = 1,
        queues: Sequence[str] = ("default",),
        clock: Callable[[], float] = time,
        tracer: Any = None,
        meter: Any = None,
        **limits: Any,
    ) -> None:
        require(
            positive(concurrency) and queues and handlers, "Supply slots, queues and handlers"
        )
        self.factory, self.handlers, self.name = factory, handlers, name
        self.concurrency, self.queues, self.clock = concurrency, tuple(queues), clock
        self.tracer, self.limits = tracer, limits
        self.counter = meter.create_counter("flowroom.deliveries") if meter else None
        self.stopping = Event()

    def stop(self) -> None:
        self.stopping.set()

    def run(
        self,
        *,
        once: bool = False,
        idle: float = 1,
        on_error: Callable[[Exception], object] | None = None,
    ) -> int:
        if self.stopping.is_set():
            return 0
        with self.factory() as db:
            Fleet(db)

        def serve(index: int) -> int:
            if self.stopping.is_set():
                return 0
            with self.factory() as store:
                fleet = Fleet(store, install=False)
                member = fleet.join(f"{self.name}-{index}", int(self.clock()))
                count = 0
                turn = index
                try:
                    while not self.stopping.is_set():
                        now = int(self.clock())
                        store.sweep(now)
                        for _ in self.queues:
                            lane = self.queues[turn % len(self.queues)]
                            turn += 1
                            job = fleet.claim(
                                member, self.handlers, now, lane=lane, **self.limits
                            )
                            if job:
                                break
                        if job:
                            ok = False
                            try:
                                with (
                                    self.tracer.start_as_current_span("flowroom.deliver")
                                    if self.tracer
                                    else nullcontext()
                                ):
                                    self.handlers[job["name"]](job["run"], job["token"])
                                ok = True
                            except Exception as exc:
                                if not on_error:
                                    raise
                                on_error(exc)
                            finally:
                                fleet.finish(member, job, now=int(self.clock()), success=ok)
                                if self.counter:
                                    self.counter.add(1, {"lane": lane, "success": ok})
                            count += 1
                        if once:
                            break
                        if not job:
                            self.stopping.wait(idle)
                except BaseException:
                    self.stop()
                    raise
                finally:
                    with store._transaction():
                        store.db.execute(
                            "UPDATE fleet_workers SET draining=1 WHERE worker=? AND generation=?",
                            member,
                        )
                return count

        with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            return sum(pool.map(serve, range(self.concurrency)))
