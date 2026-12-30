"""Durable scoped upgrade jobs. Case receipts and job progress commit together."""

from __future__ import annotations

from dataclasses import dataclass

from .graph import Conflict, dump, positive, require
from .store import Store, command
from .upgrade import Upgrade

DDL = (
    "CREATE TABLE IF NOT EXISTS rollout_jobs(job TEXT PRIMARY KEY, spec TEXT NOT NULL, phase TEXT NOT NULL, canary INTEGER NOT NULL, total INTEGER NOT NULL, applied INTEGER NOT NULL, problem TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS rollout_items(job TEXT REFERENCES rollout_jobs, run TEXT REFERENCES runs, revision BIGINT NOT NULL, applied INTEGER NOT NULL, PRIMARY KEY(job,run))",
    "CREATE TABLE IF NOT EXISTS rollout_exclusions(job TEXT REFERENCES rollout_jobs,run TEXT REFERENCES runs,revision BIGINT,reason TEXT NOT NULL,PRIMARY KEY(job,run))",
    "CREATE INDEX IF NOT EXISTS rollout_pending ON rollout_items(job,applied,run)",
)


@dataclass(frozen=True, slots=True)
class Progress:
    phase: str
    total: int
    applied: int
    problem: str


@dataclass(frozen=True, slots=True)
class Rollout:
    store: Store
    plan: Upgrade
    job: str
    reason: str
    canary: int

    def _spec(self):
        return dump(
            [
                self.plan.source._identity,
                self.plan.target._identity,
                self.plan.policy(),
                self.reason,
                self.canary,
            ]
        )

    def prepare(self) -> Rollout:
        require(
            self.job.strip() and self.reason.strip() and positive(self.canary),
            "Supply job, reason and canary",
        )
        db = self.store
        db.register(self.plan.source)
        db.register(self.plan.target)
        with db._transaction(""):
            for stmt in DDL:
                db.db.execute(stmt)
            created = db.db.execute(
                "INSERT INTO rollout_jobs VALUES(?,?,'canary',?,0,0,'') ON CONFLICT(job) DO NOTHING RETURNING job",
                (self.job, self._spec(), self.canary),
            ).fetchone()
            if created:
                db.db.execute(
                    """INSERT INTO rollout_items
                SELECT ?,id,revision,0 FROM runs r JOIN gauges g ON g.run=r.id
                WHERE name=? AND version=? AND status='running'""",
                    (self.job, self.plan.source.name, self.plan.source.version),
                )
                total = db.db.execute(
                    "SELECT count(*) FROM rollout_items WHERE job=?", (self.job,)
                ).fetchone()[0]
                db.db.execute(
                    "UPDATE rollout_jobs SET total=?,phase=? WHERE job=?",
                    (total, "canary" if total else "done", self.job),
                )
            self.status()
        return self

    def status(self, *, lock=False) -> Progress:
        sql = "SELECT spec,phase,total,applied,problem FROM rollout_jobs WHERE job=?"
        if lock and hasattr(self.store, "connection"):
            sql += " FOR UPDATE"
        row = self.store.db.execute(sql, (self.job,)).fetchone()
        require(row and row[0] == self._spec(), "Job parameters changed")
        return Progress(*row[1:])

    def _change(self, phase, problem=""):
        self.store.db.execute(
            "UPDATE rollout_jobs SET phase=?,problem=? WHERE job=?", (phase, problem, self.job)
        )
        return self.status()

    def promote(self):
        with self.store._transaction(""):
            require(self.status(lock=True).phase == "review", "Complete the canary first")
            return self._change("running")

    def resume(self, *, run: str, expected: int, now: int):
        with self.store._transaction(""):
            status = self.status(lock=True)
            require(
                status.phase == "paused" and status.problem == run, "Inspect the paused case"
            )
            s = self.store.get(run)
            require(s.revision == expected, "Stale revision")
            self.plan.convert(s, now)
            self.store.db.execute(
                "UPDATE rollout_items SET revision=? WHERE job=? AND run=? AND applied=0",
                (expected, self.job, run),
            )
            return self._change("canary" if status.applied < self.canary else "running")

    def exclude(self, *, run: str, expected: int, reason: str):
        """Remove a reviewed conflict from the scope, retaining its audit row."""
        db = self.store
        with db._transaction():
            status = self.status(lock=True)
            require(
                reason.strip() and status.phase == "paused" and status.problem == run,
                "Inspect the paused case",
            )
            with db._transaction(run):
                require(db.get(run).revision == expected, "Stale revision")
                db.db.execute(
                    "INSERT INTO rollout_exclusions VALUES(?,?,?,?)",
                    (self.job, run, expected, reason),
                )
                db.db.execute(
                    "UPDATE rollout_items SET applied=-1 WHERE job=? AND run=?", (self.job, run)
                )
                db.db.execute("UPDATE rollout_jobs SET total=total-1 WHERE job=?", (self.job,))
                if status.total == status.applied + 1:
                    return self._change("done")
                return self._change("canary" if status.applied < self.canary else "running")

    def exclusions(self):
        return self.store.db.execute(
            "SELECT run,revision,reason FROM rollout_exclusions WHERE job=? ORDER BY run",
            (self.job,),
        ).fetchall()

    def step(self, *, now: int, limit: int = 100, accept=None) -> Progress:
        require(positive(limit) and limit <= 1000, "Page size 1–1000")
        db = self.store
        with db._transaction(""):
            status = self.status(lock=True)
            if status.phase not in ("canary", "running"):
                return status
            if status.phase == "canary":
                limit = min(limit, self.canary - status.applied)
            rows = db.db.execute(
                "SELECT run,revision FROM rollout_items WHERE job=? AND applied=0 ORDER BY run LIMIT ?",
                (self.job, limit),
            ).fetchall()
            for run, rev in rows:
                with db._transaction(run):
                    before = db.get(run)
                    if before.revision != rev:
                        return self._change("paused", run)
                    try:
                        after = self.plan.convert(before, now)
                    except Conflict:
                        return self._change("paused", run)
                    if accept and not accept(run, before, after):
                        return self._change("paused", run)
                    args = {
                        "now": now,
                        "source": self.plan.source.version,
                        "version": self.plan.target.version,
                        "reason": self.reason,
                        "policy": self.plan.policy(),
                    }
                    out = db._write(run, "rollout/" + self.job, command("upgrade", rev, args))
                    require(out == after, "Unexpected transition")
                    db.db.execute(
                        "UPDATE rollout_items SET applied=1 WHERE job=? AND run=?",
                        (self.job, run),
                    )
                    db.db.execute(
                        "UPDATE rollout_jobs SET applied=applied+1 WHERE job=?", (self.job,)
                    )
            status = self.status()
            if status.applied == status.total:
                return self._change("done")
            if status.phase == "canary" and status.applied == self.canary:
                return self._change("review")
            return status


def rehearse(plan, store, *, now: int, limit=500):
    cursor = ""
    while True:
        rows = store.preview(plan, now=now, after=cursor, limit=limit)
        if not rows:
            break
        yield from rows
        cursor = rows[-1][0]


def shadow(plan, store, run):
    """Replay historical external commands against the new definition in memory."""
    original = store.replay(run)
    paths = dict(plan.paths)
    changes: list[int] = []
    state = None
    for _, cmd, record in store.stream(run):
        args = cmd["args"].copy()
        action = cmd["action"]
        if "path" in args:
            args["path"] = paths.get(args["path"], args["path"])
        try:
            if state is None:
                require(
                    record.data["definition"] == plan.source._identity,
                    "Wrong historical source",
                )
                state = plan.target.start(**args)
            else:
                require(
                    action not in ("upgrade", "migrate"),
                    "Segment history at version boundaries",
                )
                state = plan.target.apply(state, action, **args)
        except (ValueError, KeyError) as exc:
            return {"revision": record.revision, "conflict": str(exc), "changes": changes}
        if (
            tuple(sorted(paths.get(p, p) for p in record.pending)),
            record.status,
            record.due,
        ) != (state.pending, state.status, state.due):
            changes.append(record.revision)
    require(
        state is not None
        and original.revision == state.revision
        and store.get(run) == original,
        "Case changed during shadow replay",
    )
    assert state is not None
    return {"revision": state.revision, "changes": changes, "status": state.status}
