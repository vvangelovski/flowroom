"""Opt-in only. Uses the staged peer packages."""

from dataclasses import replace
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from unittest import TestCase

from flowroom import Store

from .coordinator import sql
from .export import A, B, G, finish, host
from .model import Hold


class Native(TestCase):
    def setUp(self) -> None:
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name) / "db"
        self.h = host(self.root)
        self.h.install()
        self.h.admit(A)

    def test_missing_gate_blocks_even_an_exact_retry(self) -> None:
        gate = self.root / "writer.lock"
        gate.unlink()
        with self.assertRaises(Hold):
            self.h.admit(A)
        self.assertFalse(gate.exists())

    def test_identity(self) -> None:
        h = self.h
        finish(h, A)
        finish(h, B)
        with sql(h.anchor) as c:
            n = c.execute("select v from watermark").fetchone()
        for bad in (
            G,
            replace(A, data=b"other"),
            replace(A, actor="Z"),
            replace(A, revision=3),
        ):
            with self.assertRaises(Hold):
                h.admit(bad)
        self.assertEqual(h.admit(A), A.bound)
        finish(h, A)
        with sql(h.anchor) as c:
            self.assertEqual(n, c.execute("select v from watermark").fetchone())
        west = replace(A, tenant="west", data=b"other")
        finish(h, west)
        for i in [A, B, west]:
            self.assertEqual(h.verdict(i), "verified")

    def test_expiry(self) -> None:
        h = self.h
        w = h.claim(A, 1)
        with self.assertRaises(Hold):
            h.advance(w, 4)
        new = h.claim(A, 4)
        for expected in ["pinned", "logged", "done"]:
            with self.assertRaises(Hold):
                h.advance(w, 2)
            self.assertEqual(h.advance(new, 4), expected)
        self.assertEqual(h.verdict(A), "verified")

    def test_revoke(self) -> None:
        w = self.h.claim(A, 0)
        self.h.advance(w, 0)
        self.h.authorize = lambda _: False
        with self.assertRaises(Hold):
            self.h.advance(w, 1)
        with sql(self.root / "event") as c:
            self.assertEqual(c.execute("select count(*) from pins").fetchone(), (0,))

    def test_cancel(self) -> None:
        h = self.h
        w = h.claim(A, 1)
        h.advance(w, 1)
        h.advance(w, 2)
        with self.assertRaises(Hold):
            h.cancel(A, 2, "Z", "return")
        h.cancel(A, 4, "M", "return")
        h.cancel(A, 5, "M", "return")
        with self.assertRaises(Hold):
            h.cancel(A, 5, "M", "changed")
        with self.assertRaises(Hold):
            h.advance(w, 2)
        self.assertEqual(h.verdict(A), "quarantine")
        with Store(h.flow) as db:
            self.assertEqual(db.replay(A.run).status, "cancelled")
            self.assertEqual(db.db.execute("select count(*) from reversals").fetchone(), (1,))
        for k in ("artifact", "event"):
            with sql(h.root / k) as c:
                self.assertEqual(c.execute("select receipt from pins").fetchall(), [(A.bound,)])

    def test_rollback(self) -> None:
        h = self.h
        old = self.root / "old"
        copyfile(h.flow, old)
        finish(h, A)
        copyfile(old, h.flow)
        self.assertEqual(h.verdict(A), "quarantine")
        with self.assertRaises(Hold):
            h.claim(A, 8)

    def test_sink_restore(self) -> None:
        h = self.h
        old = self.root / "old"
        copyfile(self.root / "artifact", old)
        w = h.claim(A, 1)
        h.advance(w, 1)
        copyfile(old, self.root / "artifact")
        self.assertEqual(h.verdict(A), "quarantine")
        with self.assertRaises(Hold):
            h.advance(w, 1)

    def test_epoch_corruption(self) -> None:
        finish(self.h, A)
        with sql(self.root / "event") as c:
            c.execute("update pins set epoch=1")
        self.assertEqual(self.h.verdict(A), "quarantine")

    def test_check_window(self) -> None:
        h = self.h

        def lose(phase: str) -> None:
            if phase == "checked":
                with sql(self.root / "event") as c:
                    c.execute("delete from pins")

        h.hook = lose
        finish(h, A)
        with Store(h.flow) as db:
            self.assertEqual(db.replay(A.run).status, "completed")
        self.assertEqual(h.verdict(A), "quarantine")
        with self.assertRaises(Hold):
            finish(h, A)

    def test_compensate_completed(self) -> None:
        h = self.h
        finish(h, A)
        with Store(h.flow) as db:
            before = db.history(A.run)
        for _ in range(2):
            h.compensate(A, "M", "withdrawn")
            self.assertEqual(h.verdict(A), "quarantine")
        with self.assertRaises(Hold):
            h.compensate(A, "M", "different")
        with self.assertRaises(Hold):
            finish(h, A)
        with Store(h.flow) as db:
            self.assertEqual(before, db.history(A.run))
            self.assertEqual(db.replay(A.run).status, "completed")
            self.assertEqual(
                db.db.execute("select * from reversals").fetchall(),
                [(A.run, "M", "withdrawn", A.bound)],
            )
        for k in ("artifact", "event"):
            with sql(h.root / k) as c:
                self.assertEqual(c.execute("select receipt from pins").fetchall(), [(A.bound,)])

    def test_other_authorized_actor(self) -> None:
        self.h.authorize = lambda i: i.actor in ("A", "B")
        with self.assertRaises(Hold):
            self.h.admit(replace(A, actor="B"))

    def test_stale_after_partial(self) -> None:
        h = self.h
        w = h.claim(A, 1)
        h.advance(w, 1)
        replacement = h.claim(A, 4)
        with self.assertRaises(Hold):
            h.advance(w, 1)
        self.assertEqual(h.advance(replacement, 4), "logged")
        self.assertEqual(h.advance(replacement, 5), "done")
        self.assertEqual(h.verdict(A), "verified")
        with sql(h.root / "artifact") as c:
            c.execute("update pins set epoch=?", (w.epoch + 1,))
        self.assertEqual(h.verdict(A), "quarantine")

    def test_key_scope(self) -> None:
        h = self.h
        with self.assertRaises(Hold):
            h.admit(replace(A, key="case-8"))
        other = replace(A, key="case-8", op="different")
        finish(h, other)
        finish(h, A)
        self.assertEqual(h.verdict(other), "verified")
        self.assertEqual(h.verdict(A), "verified")
        with sql(h.flow) as db:
            db.execute("update winners set k='wrong' where run=?", (A.run,))
        self.assertEqual(h.verdict(A), "quarantine")
