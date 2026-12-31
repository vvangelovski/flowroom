"""Partitioned, durable effect queues using the store's transactional wake table."""

from dataclasses import dataclass
from random import randint
from time import time
from typing import Any

from .graph import named, positive, require
from .store import Store


@dataclass(frozen=True, slots=True)
class Dispatch:
    store: Store
    lane: str = "default"

    def __post_init__(self):
        require(named(self.lane), "Invalid queue")

    def route(self, run: str, *, priority: int = 0) -> None:
        require(type(priority) is int and 0 <= priority <= 60, "Priority range is 0–60")
        with self.store._transaction(run):
            state = self.store.get(run)
            require(
                not any(t.get("lease") for t in state.data["active"].values()),
                "Delivery in progress",
            )
            self.store.db.execute(
                "INSERT INTO lanes VALUES(?,?,?) ON CONFLICT(run) DO UPDATE SET lane=excluded.lane,priority=excluded.priority",
                (run, self.lane, priority),
            )

    def publish(self, run, flow, *, priority=0, **facts):
        self.store.register(flow)
        from .store import command

        with self.store._transaction(run, True):
            result = self.store._write(
                run, "start", command("start", 0, {"now": 0, **facts}), flow
            )
            row = self.store.db.execute(
                "SELECT lane,priority FROM lanes WHERE run=?", (run,)
            ).fetchone()
            if row:
                require(tuple(row) == (self.lane, priority), "Already routed")
            else:
                self.route(run, priority=priority)
            return result

    def pulse(self, worker: str, now: int) -> None:
        require(worker.strip() and type(now) is int and now >= 0, "Invalid heartbeat")
        with self.store._transaction(worker):
            self.store.db.execute(
                "INSERT INTO pulses VALUES(?,?,?) ON CONFLICT(worker) DO UPDATE SET at=excluded.at,lane=excluded.lane WHERE pulses.at<=excluded.at",
                (worker, now, self.lane),
            )

    def stale(self, before: int):
        return [
            r[0]
            for r in self.store.db.execute(
                "SELECT worker FROM pulses WHERE lane=? AND at<? ORDER BY worker",
                (self.lane, before),
            )
        ]

    def blocked(self):
        return [
            r[0]
            for r in self.store.db.execute(
                "SELECT g.run FROM gauges g LEFT JOIN lanes l ON g.run=l.run WHERE status='blocked' AND coalesce(l.lane,'default')=? ORDER BY g.run",
                (self.lane,),
            )
        ]

    def claim(self, now: int, *, lease: int = 60, limit: int = 64) -> dict[str, Any] | None:
        require(positive(lease) and positive(limit) and limit <= 1000, "Invalid lease or limit")
        query = """SELECT w.run FROM wake w LEFT JOIN lanes l ON l.run=w.run WHERE w.kind='effect' AND w.at<=? AND coalesce(l.lane,'default')=? ORDER BY w.at-coalesce(l.priority,0),w.run LIMIT ?"""
        for (run,) in self.store.db.execute(query, (now, self.lane, limit)).fetchall():
            with self.store._transaction(run):
                row = self.store.db.execute(
                    "SELECT lane FROM lanes WHERE run=?", (run,)
                ).fetchone()
                if (row[0] if row else "default") == self.lane:
                    job = self.store._claim_ready(now, lease, [run])
                    if job:
                        return job
        return None

    def work(self, worker, handlers, *, clock=time, lease=60, jitter=0):
        require(type(jitter) is int and 0 <= jitter <= 3600, "Invalid jitter")
        now = int(clock())
        self.pulse(worker, now)
        job = self.claim(now, lease=lease)
        if not job:
            return False
        try:
            handlers[job["name"]](job["run"], job["token"])
        except Exception:
            self.store.settle(job, now=int(clock()), success=False, jitter=randint(0, jitter))
            raise
        self.store.settle(job, now=int(clock()), success=True)
        return True


def pool(
    factory,
    handlers,
    *,
    lane="default",
    workers=4,
    stop,
    on_error,
    idle=1,
    prefix="worker",
    **options,
):
    """Each thread has a private connection. Finish active handlers on shutdown."""
    from concurrent.futures import ThreadPoolExecutor

    require(positive(workers) and workers <= 128 and idle > 0, "Invalid pool")

    def loop(i):
        try:
            with factory() as db:
                queue = Dispatch(db, lane)
                while not stop.is_set():
                    try:
                        if queue.work(f"{prefix}-{i}", handlers, **options):
                            continue
                    except Exception as e:
                        on_error(e)
                    stop.wait(idle)
        except BaseException:
            stop.set()
            raise

    with ThreadPoolExecutor(workers) as executor:
        list(executor.map(loop, range(workers)))
