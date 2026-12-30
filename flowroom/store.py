"""Local SQLite command log, indexed inbox and cooperative worker."""

import json
import sqlite3
from contextlib import contextmanager, nullcontext
from functools import lru_cache
from typing import Any, Protocol

from .graph import Conflict, Flow, Snapshot, dump, positive, require
from .storage import decode, expand, stream


class Database(Protocol):
    def execute(self, statement: str, params=(), /) -> Any: ...
    def executemany(self, statement: str, params, /) -> Any: ...
    def close(self) -> None: ...


def unpack(body):
    return Snapshot(expand(body))


def inbox_rows(snapshot):
    s = snapshot.data
    if s["status"] == "running":
        for path, t in s["active"].items():
            if t["kind"] == "task":
                for seat in t["seats"]:
                    if seat not in t["votes"]:
                        yield path, seat, t.get("due")


def transition(flow, s, cmd, lookup):
    action = cmd["action"]
    args = cmd["args"]
    if action == "start":
        return flow.start(**args)
    if action == "upgrade":
        from .upgrade import Upgrade

        require(
            args["source"] == flow.version and args["reason"].strip(),
            "Source or reason missing",
        )
        plan = Upgrade(flow, lookup(flow.name, args["version"]), **args["policy"])
        return plan.convert(s, args["now"])
    if action == "migrate":
        return flow.migrate(
            s,
            lookup(flow.name, args["version"]),
            args["path"],
            reason=args["reason"],
            now=args["now"],
        )
    return flow.apply(s, action, **args)


def command(action, expected, args):
    require(type(expected) is int and expected >= 0, "Expected a revision")
    return dump({"action": action, "expected": expected, "args": args})


SCHEMA = """

        CREATE TABLE IF NOT EXISTS flows(name TEXT,version INTEGER,body TEXT NOT NULL,PRIMARY KEY(name,version));
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,name TEXT,version INTEGER,revision INTEGER,body TEXT,due INTEGER,FOREIGN KEY(name,version) REFERENCES flows);
        CREATE INDEX IF NOT EXISTS versions ON runs(name,version,id);
        CREATE INDEX IF NOT EXISTS timers ON runs(due,id) WHERE due IS NOT NULL;
        CREATE TABLE IF NOT EXISTS events(run TEXT REFERENCES runs,id TEXT,revision INTEGER,cmd TEXT,body TEXT,PRIMARY KEY(run,id),UNIQUE(run,revision));
        CREATE TABLE IF NOT EXISTS wake(run TEXT REFERENCES runs,kind TEXT,at INTEGER,PRIMARY KEY(run,kind));
        CREATE INDEX IF NOT EXISTS ready ON wake(kind,at,run);
        CREATE TABLE IF NOT EXISTS seats(run TEXT REFERENCES runs,path TEXT,seat TEXT,due INTEGER,PRIMARY KEY(run,path,seat));
        CREATE TABLE IF NOT EXISTS gauges(run TEXT PRIMARY KEY REFERENCES runs,status TEXT,retries INTEGER);
        CREATE INDEX IF NOT EXISTS statuses ON gauges(status,retries);
        CREATE TABLE IF NOT EXISTS leases(run TEXT REFERENCES runs,path TEXT,until_at INTEGER,PRIMARY KEY(run,path));
        CREATE INDEX IF NOT EXISTS expiry ON leases(until_at);
        CREATE TABLE IF NOT EXISTS lanes(run TEXT PRIMARY KEY REFERENCES runs,lane TEXT,priority INTEGER);
        CREATE INDEX IF NOT EXISTS lane_ready ON lanes(lane,priority,run);
        CREATE TABLE IF NOT EXISTS pulses(worker TEXT PRIMARY KEY,at INTEGER,lane TEXT);
        CREATE INDEX IF NOT EXISTS page_seats ON seats(seat,(coalesce(due,-1)),run,path);
        CREATE INDEX IF NOT EXISTS inbox ON seats(seat,due,run,path);
"""


class Store:
    """One connection per thread. Use a local file for multiple workers."""

    def __init__(self, path=":memory:"):
        self._sqlite = sqlite3.connect(path, timeout=10)
        self.db: Database = self._sqlite
        self._sqlite.executescript("PRAGMA foreign_keys=ON;" + SCHEMA)
        self._lookup = lru_cache(maxsize=64)(self._load)

        self._backfill()

    def _backfill(self):
        with self._transaction(""):
            for run, body in self.db.execute(
                "SELECT id,body FROM runs r WHERE NOT EXISTS (SELECT 1 FROM gauges WHERE run=r.id)"
            ):
                self._project(run, unpack(body).data, None)

    def _project(self, run, data, old):
        def gauges(d):
            return d["status"], sum(
                1 for t in d["active"].values() if t.get("attempt") and not t.get("blocked")
            )

        def leased(d):
            return {(p, t["due"]) for p, t in d["active"].items() if t.get("lease")}

        if old is None or gauges(old) != gauges(data):
            self.db.execute(
                "INSERT INTO gauges VALUES(?,?,?) ON CONFLICT(run) DO UPDATE SET status=excluded.status,retries=excluded.retries",
                (run, *gauges(data)),
            )
        a, b = leased(old) if old else set(), leased(data)
        if a != b:
            if a:
                self.db.execute("DELETE FROM leases WHERE run=?", (run,))
            self.db.executemany("INSERT INTO leases VALUES(?,?,?)", ((run, p, d) for p, d in b))

    @contextmanager
    def _transaction(self, run=None, initial=False):
        if self._sqlite.in_transaction:
            yield
            return
        with self._sqlite:
            if run is not None:
                self.db.execute("BEGIN IMMEDIATE")
            yield

    @contextmanager
    def _flush_transaction(self, run):
        if not self._sqlite.in_transaction:
            with self._transaction(run):
                yield
            return
        self._sqlite.execute("SAVEPOINT flowroom_flush")
        try:
            yield
        except BaseException:
            self._sqlite.execute("ROLLBACK TO flowroom_flush")
            raise
        finally:
            self._sqlite.execute("RELEASE flowroom_flush")

    def _pipeline(self):
        return nullcontext()

    def close(self):
        self._lookup.cache_clear()
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def register(self, flow: Flow):
        with self._transaction():
            self.db.execute(
                "INSERT INTO flows VALUES(?,?,?) ON CONFLICT(name,version) DO NOTHING",
                (flow.name, flow.version, flow._json),
            )
            require(
                self._lookup(flow.name, flow.version)._json == flow._json,
                "Definition already pinned",
            )

    def _load(self, name, version):
        row = self.db.execute(
            "SELECT body FROM flows WHERE name=? AND version=?", (name, version)
        ).fetchone()
        require(row, "Register the definition first")
        return Flow.load(json.loads(row[0]))

    def get(self, run: str) -> Snapshot:
        row = self.db.execute("SELECT body FROM runs WHERE id=?", (run,)).fetchone()
        if not row:
            raise KeyError(run)
        return unpack(row[0])

    def start(
        self, run: str, flow: Flow, *, key: str = "start", now: int = 0, **facts
    ) -> Snapshot:
        self.register(flow)
        return self._write(run, key, command("start", 0, dict(now=now, **facts)), flow)

    def send(
        self, run: str, action: str, *, key: str, expected: int, now: int, **args
    ) -> Snapshot:
        require(action != "start", "Use start()")
        return self._write(run, key, command(action, expected, dict(now=now, **args)))

    def _write(self, run, key, body, initial=None):
        require(all(type(v) is str and v.strip() for v in (run, key)), "Use nonempty IDs")
        cmd = json.loads(body)
        with self._transaction(run, initial is not None):
            prior = self.db.execute(
                "SELECT cmd,body FROM events WHERE run=? AND id=?", (run, key)
            ).fetchone()
            if prior:
                state = decode(self, run, prior[1])
                require(
                    prior[0] == body
                    and (
                        initial is None
                        or (state.data["name"], state.data["version"])
                        == (initial.name, initial.version)
                    ),
                    "Command key reused",
                )
                return state
            if initial is not None:
                require(
                    not self.db.execute("SELECT 1 FROM runs WHERE id=?", (run,)).fetchone(),
                    "Run exists",
                )
                flow, s = initial, None
            else:
                s = self.get(run)
                previous = s.data
                require(previous["revision"] == cmd["expected"], "Stale revision")
                flow = self._lookup(previous["name"], previous["version"])
            out = transition(flow, s, cmd, self._lookup)
            data = out.data
            with self._pipeline():
                self.db.execute(
                    """INSERT INTO runs VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                    version=excluded.version,revision=excluded.revision,body=excluded.body,due=excluded.due""",
                    (
                        run,
                        data["name"],
                        data["version"],
                        data["revision"],
                        out._json,
                        min(
                            (
                                t["due"]
                                for t in data["active"].values()
                                if t.get("due") is not None
                            ),
                            default=None,
                        ),
                    ),
                )
                self.db.execute(
                    "INSERT INTO events VALUES(?,?,?,?,?)",
                    (run, key, data["revision"], body, out._json),
                )
                if s is not None and any(
                    t.get("due") is not None for t in previous["active"].values()
                ):
                    self.db.execute("DELETE FROM wake WHERE run=?", (run,))
                for kind in ("timer", "effect"):
                    deadline = min(
                        (
                            t["due"]
                            for t in data["active"].values()
                            if t.get("due") is not None
                            and (t["kind"] == "effect") == (kind == "effect")
                        ),
                        default=None,
                    )
                    if deadline is not None and (
                        kind == "effect" or data["status"] == "running"
                    ):
                        self.db.execute("INSERT INTO wake VALUES(?,?,?)", (run, kind, deadline))
                old = set(inbox_rows(s)) if s else set()
                new = set(inbox_rows(out))
                self.db.executemany(
                    "DELETE FROM seats WHERE run=? AND path=? AND seat=?",
                    ((run, p, k) for p, k, _ in old - new),
                )
                self.db.executemany(
                    "INSERT INTO seats VALUES(?,?,?,?)", ((run, *row) for row in new - old)
                )
                self._project(run, data, previous if s else None)
            return out

    def inbox(self, seat, *, limit=100):
        require(type(limit) is int and 0 < limit <= 1000, "Use 1–1000")
        return self.db.execute(
            "SELECT run,path,due FROM seats WHERE seat=? ORDER BY due NULLS FIRST,run,path LIMIT ?",
            (seat, limit),
        ).fetchall()

    def case(self, run):
        from .history import Case

        return Case(self, run)

    def preview(self, plan, *, now: int, after: str = "", limit: int = 100):
        """Preview a bounded page of active cases pinned to the source version."""
        require(positive(limit) and limit <= 1000, "Invalid limit")
        rows = self.db.execute(
            """SELECT r.id,r.revision FROM runs r JOIN gauges g ON r.id=g.run
        WHERE r.name=? AND r.version=? AND g.status='running' AND r.id>? ORDER BY r.id LIMIT ?""",
            (plan.source.name, plan.source.version, after, limit),
        ).fetchall()
        return list(plan.batch(self, rows, now=now, reason="dry run", job="preview"))

    def reconcile(self, run: str, *, now: int, delivered):
        """Read-only reconciliation against a host-owned receipt lookup."""
        state = self.replay(run)
        report = []
        for path, t in state.data["active"].items():
            if t["kind"] != "effect":
                continue
            disposition = (
                "blocked"
                if t.get("blocked")
                else "ready"
                if now >= t["due"]
                else "leased"
                if t.get("lease")
                else "delayed"
            )
            report.append(
                {
                    "path": path,
                    "token": t["token"],
                    "state": disposition,
                    "delivered": bool(delivered(run, t["token"])),
                }
            )
        return report

    def pipeline(self, *, atomic: bool = True, limit: int = 1000):
        from .pipeline import Pipeline

        return Pipeline(self, atomic=atomic, limit=limit)

    def bulk(self, flow, records, **options):
        from .pipeline import bulk

        return bulk(self, flow, records, **options)

    def batch(self, run, commands):
        with self._transaction(run):
            return [self.send(run, **c) for c in commands]

    def page(self, seat, *, after=None, limit=100):
        require(positive(limit) and limit <= 1000, "Invalid limit")
        sql = "SELECT run,path,due FROM seats WHERE seat=?"
        params = [seat]
        if after is not None:
            r, p, d = after
            sql += " AND (coalesce(due,-1),run,path)>(?,?,?)"
            params.extend([-1 if d is None else d, r, p])
        return self.db.execute(
            sql + " ORDER BY coalesce(due,-1),run,path LIMIT ?", (*params, limit)
        ).fetchall()

    def inspect(self, run):
        from .storage import inspect

        return inspect(self, run)

    def compaction_plan(self, run, *, checkpoint_every=100, retain_latest=1):
        from .storage import plan

        return plan(self, run, checkpoint_every=checkpoint_every, retain_latest=retain_latest)

    def stream(self, run, *, after=0, page_size=256):
        return stream(self, run, after=after, page_size=page_size)

    def history(self, run):
        return list(self.stream(run))

    def replay(self, run, *, checkpoint=None):
        with self._transaction(run):
            current = self.get(run)
            s = checkpoint
            if s is not None:
                require(self.case(run).at(revision=s.revision) == s, "Checkpoint mismatch")
            for _, cmd, record in self.stream(run, after=s.revision if s else 0):
                d = (s or record).data
                require(
                    cmd["expected"] == (s.revision if s else 0), "History revision mismatch"
                )
                s = transition(self._lookup(d["name"], d["version"]), s, cmd, self._lookup)
                require(record == s, "History diverged")
            require(current == s, "Stored state diverged")
            return s

    def sweep(self, now, *, limit=100):
        """Advance deadlines. Return claimed work separately through claim()."""
        changed = []
        for run in self._ready(now, "timer", limit):
            s = self.get(run)
            if s.status == "running" and any(
                t["kind"] != "effect" and t.get("due", now + 1) <= now
                for t in s.data["active"].values()
            ):
                try:
                    self.send(
                        run, "tick", expected=s.revision, key=f"timer/{s.revision}", now=now
                    )
                except Conflict:
                    if self.get(run).revision == s.revision:
                        raise
                else:
                    changed.append(run)
        return changed

    def _ready(self, now, kind, limit):
        require(type(limit) is int and 0 < limit <= 1000, "Use 1–1000")
        return [
            row[0]
            for row in self.db.execute(
                "SELECT run FROM wake WHERE kind=? AND at<=? ORDER BY at,run LIMIT ?",
                (kind, now, limit),
            )
        ]

    def due(self, now, limit=100):
        require(type(limit) is int and 0 < limit <= 1000, "Use 1–1000")
        return [
            r[0]
            for r in self.db.execute(
                "SELECT id FROM runs WHERE due<=? ORDER BY due,id LIMIT ?", (now, limit)
            )
        ]

    def claim(self, now, *, seconds=60, limit=100):
        """Claim one effect. A fresh random key keeps competing workers distinct."""
        require(positive(limit) and limit <= 1000, "Invalid limit")
        from .dispatch import Dispatch

        return Dispatch(self).claim(now, lease=seconds, limit=limit)

    def _claim_ready(self, now, seconds, runs, *, handlers=None):
        from uuid import uuid4

        for run in runs:
            s = self.get(run)
            for path, t in s.data["active"].items():
                if t["kind"] == "effect" and t["due"] is not None and t["due"] <= now:
                    if handlers is not None and t["name"] not in handlers:
                        continue
                    try:
                        out = self.send(
                            run,
                            "claim",
                            expected=s.revision,
                            key="claim/" + uuid4().hex,
                            now=now,
                            path=path,
                            token=t["token"],
                            seconds=seconds,
                        )
                    except Conflict:
                        if self.get(run).revision == s.revision:
                            raise
                        break
                    return {
                        "run": run,
                        "path": path,
                        "token": t["token"],
                        "lease": out.revision,
                        "name": t["name"],
                    }
        return None

    def renew(self, job, *, now, seconds=60):
        s = self.get(job["run"])
        return self.send(
            job["run"],
            "renew",
            expected=s.revision,
            key=f"renew/{job['lease']}/{s.revision}",
            now=now,
            path=job["path"],
            lease=job["lease"],
            token=job["token"],
            seconds=seconds,
        )

    def metrics(self, now):
        """Counts and queue ages without case identifiers or fact payloads."""
        result = {
            "runs": 0,
            "assignments": 0,
            "events": 0,
            "active_leases": 0,
            "expired_leases": 0,
            "retries": 0,
        }
        for status, n, retries in self.db.execute(
            "SELECT status,count(*),sum(retries) FROM gauges GROUP BY status"
        ):
            result["runs"] += n
            result["status_" + status] = n
            result["retries"] += int(retries)
        for name, op in (("active", ">"), ("expired", "<=")):
            result[name + "_leases"] = self.db.execute(
                "SELECT count(*) FROM leases WHERE until_at " + op + "?", (now,)
            ).fetchone()[0]
        for table, k in [("seats", "assignments"), ("events", "events")]:
            result[k] = self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        for kind in ("timer", "effect"):
            count, oldest = self.db.execute(
                "SELECT count(*),min(at) FROM wake WHERE kind=? AND at<=?", (kind, now)
            ).fetchone()
            result[kind + "_ready"] = count
            result[kind + "_lag_seconds"] = now - oldest if oldest is not None else 0
        return result

    def prometheus(self, now):
        return "".join(
            f"# TYPE flowroom_{k} gauge\nflowroom_{k} {v}\n"
            for k, v in sorted(self.metrics(now).items())
        )

    def trace(self, run):
        return [
            {
                "revision": s.revision,
                "action": cmd["action"],
                "time": s.data["clock"],
                "status": s.status,
                "pending": s.pending,
            }
            for _, cmd, s in self.history(run)
        ]

    def settle(self, job, *, now, success, jitter=0):
        require(type(success) is bool, "Use a boolean outcome")
        action = "ack" if success else "fail"
        run = job["run"]
        key = f"settle/{job['lease']}"
        require(positive(job["lease"]), "Invalid lease")
        for _ in range(8):
            prior = self.db.execute(
                "SELECT cmd,body FROM events WHERE run=? AND id=?", (run, key)
            ).fetchone()
            if prior:
                c = json.loads(prior[0])
                require(
                    c["action"] == action
                    and all(c["args"][k] == job[k] for k in ("token", "lease", "path")),
                    "Settlement conflict",
                )
                return decode(self, run, prior[1])
            s = self.get(run)
            try:
                return self.send(
                    run,
                    action,
                    key=f"settle/{job['lease']}",
                    expected=s.revision,
                    now=now,
                    path=job["path"],
                    token=job["token"],
                    lease=job["lease"],
                    **({"jitter": jitter} if jitter else {}),
                )
            except Conflict:
                if self.get(run).revision == s.revision:
                    raise
        raise Conflict("Concurrent updates, retry settlement")
