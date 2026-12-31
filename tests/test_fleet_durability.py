from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from flowroom import Conflict, Fleet, Flow, Store, Worker, effect, end


class Durability(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "queue.sqlite"
        self.flow = Flow("send", 1, "a", a=effect("send", "done"), done=end())

    def test_absent_worker(self):
        with Store(self.path) as db:
            Fleet(db).drain("absent")
            db.start("x", self.flow)
        with Store(self.path) as db:
            self.assertEqual(db.replay("x").revision, 1)

    def test_receipt_survives_close(self):
        for mode in ("control", "pulse", "drain"):
            with self.subTest(mode=mode):
                path = self.path.with_name(mode)
                with Store(path) as db:
                    fleet = Fleet(db)
                    db.start("x", self.flow)
                    member = fleet.join("w", 0)
                    job = fleet.claim(member, {"send"}, 1, lease=5)
                    if mode == "pulse":
                        self.assertEqual(fleet.pulse(member, 2), (0,))
                    if mode == "drain":
                        fleet.drain("w")
                    done = fleet.finish(member, job, now=3, success=True)
                    self.assertEqual((done.status, done.revision), ("completed", 3))
                    self.assertEqual(db.replay("x"), done)
                with Store(path) as db:
                    self.assertEqual(db.replay("x"), done)
                    self.assertEqual(db.settle(job, now=4, success=True), done)
                    with self.assertRaises(Conflict):
                        db.settle(job, now=4, success=False)
                    self.assertIsNone(db.claim(7))

    def test_outer_rollback(self):
        with Store(self.path) as db:
            fleet = Fleet(db)
            member = fleet.join("w", 0)
            db.db.execute("BEGIN")
            fleet.pulse(member, 1)
            fleet.drain("w")
            db.db.execute("ROLLBACK")
            self.assertEqual(fleet.members(), [("w", 0, 0)])
            db.start("x", self.flow)
            job = fleet.claim(member, {"send"}, 2)
            with self.assertRaises(Conflict):
                fleet.finish(member, job | {"lease": 999}, now=3, success=True)
            self.assertEqual(fleet.members(), [("w", 2, 0)])

    def test_worker_exit(self):
        with patch("flowroom.fleet.ThreadPoolExecutor") as pool:
            pool.return_value.__enter__.return_value.map.side_effect = map
            worker = Worker(
                lambda: Store(self.path), {"send": lambda *_: None}, clock=lambda: 1
            )
            self.assertEqual(worker.run(once=True), 0)
        with Store(self.path) as db:
            self.assertEqual(Fleet(db).members(), [("worker-0", 1, 1)])

    def test_exit_after_replacement(self):
        ticks = iter((1, 2))

        def clock():
            now = next(ticks)
            if now == 2:
                # The original worker has joined and is about to poll.
                with Store(self.path) as db:
                    Fleet(db, install=False).join("worker-0", now)
            return now

        with patch("flowroom.fleet.ThreadPoolExecutor") as pool:
            pool.return_value.__enter__.return_value.map.side_effect = map
            worker = Worker(lambda: Store(self.path), {"send": lambda *_: None}, clock=clock)
            self.assertEqual(worker.run(once=True), 0)
        with Store(self.path) as db:
            self.assertEqual(Fleet(db).members(), [("worker-0", 2, 0)])
