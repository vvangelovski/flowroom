"""Cooperating local writers only. Each numbered boundary commits separately."""

import fcntl
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from flowroom import Flow, Store, effect, end

from .model import Codec, Hold, Intent, Owner, need

KINDS = ("artifact", "event")
FLOW = Flow("publish", 1, "save", save=effect("save", "done"), done=end())


@contextmanager
def sql(path: Path, create: bool = False) -> Iterator[sqlite3.Connection]:
    if not create:
        need(path.is_file())
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.execute("begin immediate")
        yield db


class Host:
    def __init__(
        self,
        root: Path,
        codec: Codec,
        authorize: Callable[[Intent], bool],
        hook: Callable[[str], None] = lambda _: None,
    ):
        self.root = root
        self.codec = codec
        self.authorize = authorize
        self.hook = hook
        self.flow = root / "workflow.db"
        self.anchor = root / "anchor.db"

    def install(self) -> None:
        self.root.mkdir()
        (self.root / "writer.lock").touch(exist_ok=False)
        with Store(self.flow) as db:
            db.db.execute(
                "create table winners(run text primary key,tenant,k,n,body,phase,epoch,until_at,unique(tenant,k,n))"
            )
            db.db.execute("create table permits(run,kind,epoch,primary key(run,kind))")
            db.db.execute("create table reversals(run primary key,actor,reason,body)")
        for path in (self.flow, self.anchor):
            with sql(path, True) as conn:
                conn.execute("create table watermark(v integer)")
                conn.execute("insert into watermark values(0)")
        for kind in KINDS:
            with sql(self.root / kind, True) as conn:
                conn.execute(
                    "create table pins(tenant,k,n,op,epoch,receipt,content,primary key(tenant,k,n),unique(tenant,op))"
                )

    @contextmanager
    def locked(self) -> Iterator[Store]:
        need(self.flow.is_file() and self.anchor.is_file())
        # On macOS flock on anchor.db competes with SQLite's own locks.
        gate = self.root / "writer.lock"
        need(gate.is_file())
        with gate.open("r+b") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with Store(self.flow) as db:
                with sql(self.anchor) as a:
                    need(
                        a.execute("select v from watermark").fetchall()
                        == db.db.execute("select v from watermark").fetchall()
                    )
                yield db

    @contextmanager
    def _mutation(self, db: Store) -> Iterator[None]:
        # A torn witness update fails closed on the next entry.
        db.db.execute("begin immediate")
        try:
            yield
            db.db.execute("update watermark set v=v+1")
            with sql(self.anchor) as a:
                a.execute("update watermark set v=v+1")
            self.hook("anchor")
            db.db.execute("commit")
        except BaseException:
            db.db.execute("rollback")
            raise

    def _phase(self, db: Store, i: Intent) -> str:
        row = db.db.execute(
            "select body,phase,tenant,k,n from winners where run=? and typeof(n)='integer' and typeof(epoch)='integer' and typeof(until_at)='integer'",
            (i.run,),
        ).fetchone()
        need(row and row[0] == i.bound and row[2:] == (i.tenant, i.key, i.revision))
        s = db.replay(i.run)
        need(s.data["facts"] == {"intent": i.bound})
        phase = str(row[1])
        # A stale status index must never override an append-only reversal.
        reversal = db.db.execute("select body from reversals where run=?", (i.run,)).fetchone()
        need(reversal == ((i.bound,) if phase in ("reversed", "cancel") else None))
        need(
            s.status
            == {"done": "completed", "reversed": "completed", "cancel": "cancelled"}.get(
                phase, "running"
            )
        )
        return phase

    def admit(self, i: Intent) -> str:
        with self.locked() as db:
            need(self.authorize(i))
            if db.db.execute("select 1 from winners where run=?", (i.run,)).fetchone():
                self._phase(db, i)
                return i.bound
            prev = db.db.execute(
                "select body from winners where tenant=? and k=? order by n desc limit 1",
                (i.tenant, i.key),
            ).fetchone()
            if prev:
                old = Intent.parse(prev[0])
                need(old.revision + 1 == i.revision and self._inspect(db, old) == "done")
            else:
                need(i.revision == 1)
            with self._mutation(db):
                db.db.execute(
                    "insert into winners values(?,?,?,?,?,'new',0,0)",
                    (i.run, i.tenant, i.key, i.revision, i.bound),
                )
                db.start(i.run, FLOW, intent=i.bound)
            return i.bound

    def _present(self, db: Store, i: Intent, kind: str) -> bool:
        with sql(self.root / kind) as conn:
            self.codec.validate(conn, i, kind, False)
            rows = conn.execute(
                "select n,op,epoch,receipt from pins where tenant=? and k=? order by n",
                (i.tenant, i.key),
            ).fetchall()
            last = 0
            for n, op, epoch, text in rows:
                row = db.db.execute(
                    "select body,epoch from winners where tenant=? and k=? and n=? and typeof(n)='integer' and typeof(epoch)='integer'",
                    (i.tenant, i.key, n),
                ).fetchone()
                need(
                    row
                    and row[0] == text
                    and Intent.parse(text).op == op
                    and type(epoch) is int
                    and last < epoch <= row[1]
                    and db.db.execute(
                        "select epoch from permits where run=? and kind=? and typeof(epoch)='integer'",
                        (Intent.parse(text).run, kind),
                    ).fetchone()
                    == (epoch,)
                )
                last = epoch
            need(len(rows) >= i.revision - 1)
            return len(rows) >= i.revision

    def _inspect(self, db: Store, i: Intent) -> str:
        phase = self._phase(db, i)
        pins = tuple(self._present(db, i, k) for k in KINDS)
        expected = {
            "new": (False, False),
            "writing": (True, False),
            "pinned": (True, False),
            "sending": (True, True),
            "logged": (True, True),
            "done": (True, True),
        }
        need(expected.get(phase) == pins)
        return phase

    def verdict(self, i: Intent) -> str:
        try:
            with self.locked() as db:
                return "verified" if self._inspect(db, i) == "done" else "pending"
        except (Hold, sqlite3.Error, LookupError, ValueError, TypeError):
            return "quarantine"

    def claim(self, i: Intent, now: int) -> Owner:
        with self.locked() as db:
            need(self.authorize(i) and self._inspect(db, i) != "done")
            s = db.get(i.run)
            with self._mutation(db):
                out = db.send(
                    i.run,
                    "claim",
                    key=f"claim/{s.revision}",
                    expected=s.revision,
                    now=now,
                    path="save",
                    token=1,
                    seconds=3,
                )
                epoch = db.db.execute("select v+1 from watermark").fetchone()[0]
                db.db.execute(
                    "update winners set epoch=?,until_at=? where run=?", (epoch, now + 3, i.run)
                )
                need(out.revision == s.revision + 1)
            return Owner(i, epoch, now + 3)

    def _fence(self, db: Store, w: Owner, now: int) -> int:
        i = w.intent
        need(self.authorize(i) and type(now) is int and w.until - 3 <= now < w.until)
        row = db.db.execute(
            "select epoch,until_at from winners where run=?", (i.run,)
        ).fetchone()
        need(row == (w.epoch, w.until))
        state = db.get(i.run)
        task = state.data["active"]["save"]
        need(task["due"] == w.until and task["lease"] == state.revision)
        return int(state.revision)

    def _record(self, db: Store, i: Intent, phase: str) -> None:
        with self._mutation(db):
            db.db.execute("update winners set phase=? where run=?", (phase, i.run))

    def advance(self, w: Owner, now: int) -> str:
        i = w.intent
        with self.locked() as db:
            need(self.authorize(i))
            phase = self._inspect(db, i)
            if phase == "done":
                return phase
            self._fence(db, w, now)
            if phase in ("writing", "sending"):
                result = "pinned" if phase == "writing" else "logged"
                self._record(db, i, result)
                return result
            if phase == "logged":
                self.hook("checked")
                lease = self._fence(db, w, now)
                with self._mutation(db):
                    db.settle(
                        {"run": i.run, "path": "save", "token": 1, "lease": lease},
                        now=now,
                        success=True,
                    )
                    db.db.execute("update winners set phase='done' where run=?", (i.run,))
                self.hook("settled")
                return "done"
            kind = KINDS[phase == "pinned"]
            with self._mutation(db):
                db.db.execute("insert into permits values(?,?,?)", (i.run, kind, w.epoch))
                db.db.execute(
                    "update winners set phase=? where run=?",
                    ("writing" if phase == "new" else "sending", i.run),
                )
            self.hook("before-" + kind)
            with sql(self.root / kind) as conn:
                self._fence(db, w, now)
                if kind == "event":
                    need(self._present(db, i, "artifact"))
                self.codec.validate(conn, i, kind, True)
                prior = conn.execute(
                    "select max(epoch) from pins where tenant=? and k=?", (i.tenant, i.key)
                ).fetchone()[0]
                need(prior is None or prior < w.epoch)
                conn.execute(
                    "insert into pins values(?,?,?,?,?,?,?)",
                    (
                        i.tenant,
                        i.key,
                        i.revision,
                        i.op,
                        w.epoch,
                        i.bound,
                        i.data if kind == "artifact" else i.bound.encode(),
                    ),
                )
                self.hook("mid-" + kind)
            self.hook(kind)
            need(self._present(db, i, kind))
            result = "pinned" if phase == "new" else "logged"
            self._record(db, i, result)
            return result

    def cancel(self, i: Intent, now: int, actor: str, reason: str) -> None:
        with self.locked() as db:
            need(actor == "M" and reason.strip())
            phase = self._phase(db, i)
            if phase == "cancel":
                need(
                    db.db.execute("select * from reversals where run=?", (i.run,)).fetchone()
                    == (i.run, actor, reason, i.bound)
                )
                return
            need(self._inspect(db, i) != "done")
            s = db.get(i.run)
            with self._mutation(db):
                if s.data["active"]["save"].get("lease"):
                    if now >= s.data["active"]["save"]["due"]:
                        s = db.send(
                            i.run,
                            "claim",
                            key="cancel-claim",
                            expected=s.revision,
                            now=now,
                            path="save",
                            token=1,
                            seconds=1,
                        )
                    s = db.settle(
                        {"run": i.run, "path": "save", "token": 1, "lease": s.revision},
                        now=now,
                        success=False,
                    )
                db.send(
                    i.run, "cancel", key="cancel", expected=s.revision, now=now, reason=reason
                )
                db.db.execute(
                    "insert into reversals values(?,?,?,?)", (i.run, actor, reason, i.bound)
                )
                db.db.execute("update winners set phase='cancel' where run=?", (i.run,))

    def compensate(self, i: Intent, actor: str, reason: str) -> None:
        """Append a local reversal after completion. Never erase a remote receipt."""
        with self.locked() as db:
            need(actor == "M" and reason.strip())
            if self._phase(db, i) == "reversed":
                need(
                    db.db.execute("select * from reversals where run=?", (i.run,)).fetchone()
                    == (i.run, actor, reason, i.bound)
                )
                return
            need(self._inspect(db, i) == "done")
            with self._mutation(db):
                db.db.execute(
                    "insert into reversals values(?,?,?,?)", (i.run, actor, reason, i.bound)
                )
                db.db.execute("update winners set phase='reversed' where run=?", (i.run,))
