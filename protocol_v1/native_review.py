"""Phase-two controls on the local adapter only."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from .coordinator import sql
from .export import A, finish, host, observe
from .model import Hold
from .verify import evaluate


class ReceiptReview(TestCase):
    def setUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.h = host(Path(temp.name) / "db")
        self.h.install()
        finish(self.h, A)
        self.assertEqual(self.h.verdict(A), "verified")

    def test_event_bytes(self) -> None:
        for bad in (b'{"actor":"B",' + A.bound.encode()[1:], A.bound, None):
            with self.subTest(kind=type(bad).__name__):
                with sql(self.h.root / "event") as db:
                    db.execute("update pins set content=?", (bad,))
                self.assertEqual(self.h.verdict(A), "quarantine")

    def test_reversal_survives_stale_phase(self) -> None:
        self.h.compensate(A, "M", "withdrawn")
        row = observe(self.h, A, "complete")
        self.assertEqual(row["verdict"], "quarantine")
        self.assertEqual(
            evaluate(row["intent"], row["artifact"], row["event"], row["settled"]), "verified"
        )
        with sql(self.h.flow) as db:
            db.execute("update winners set phase='done'")
        self.assertEqual(self.h.verdict(A), "quarantine")
        with self.assertRaises(Hold):
            finish(self.h, A)

    def test_numeric_type_alias(self) -> None:
        for name, query in [
            ("event", "update pins set n=1.0"),
            ("artifact", "update pins set n=1.0"),
            ("workflow.db", "update winners set n=1.0"),
        ]:
            with self.subTest(name=name):
                with sql(self.h.root / name) as db:
                    db.execute(query)
                self.assertEqual(self.h.verdict(A), "quarantine")
            with sql(self.h.root / name) as db:
                db.execute(query.replace("1.0", "1"))
            self.assertEqual(self.h.verdict(A), "verified")

    def test_numeric_fences(self) -> None:
        for table, field in [("permits", "epoch"), ("winners", "epoch"), ("watermark", "v")]:
            with self.subTest(table=table):
                with sql(self.h.flow) as db:
                    db.execute(f"update {table} set {field}=cast({field} as real)")
                    # SQLite integer affinity keeps a watermark integral.
                    if db.execute(f"select typeof({field}) from {table}").fetchone() == (
                        "integer",
                    ):
                        db.execute(f"update {table} set {field}=0.5")
                self.assertEqual(self.h.verdict(A), "quarantine")
            if table != "watermark":
                with sql(self.h.flow) as db:
                    db.execute(f"update {table} set {field}=cast({field} as integer)")
                self.assertEqual(self.h.verdict(A), "verified")
