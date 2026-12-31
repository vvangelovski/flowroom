"""Small deterministic persistence cases shared with the disposable PG runner."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from flowroom import Conflict, Flow, Store, delay, effect, end
from flowroom.access import Desk
from flowroom.samples import example
from flowroom.worker import work_once


class Boundaries(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "cases"
        self.connect = lambda: Store(path)

    def test_second_connection_cannot_take_live_claim(self):
        with self.connect() as owner, self.connect() as peer:
            owner.start("live", Flow("live", 1, "a", a=effect("book", "done"), done=end()))
            job = owner.claim(0, seconds=3)
            self.assertIsNone(peer.claim(0))
            owner.settle(job, success=True, now=1)
            self.assertEqual(peer.get("live").status, "completed")

    def test_duplicate_timer(self):
        with self.connect() as db:
            db.start("timer", Flow("pause", 1, "pause", pause=delay(4, "done"), done=end()))
            args = {"key": "delivery", "expected": 1, "now": 4}
            result = db.send("timer", "tick", **args)
        with self.connect() as db:
            self.assertEqual(db.send("timer", "tick", **args), result)
            with self.assertRaises(Conflict):
                db.send("timer", "tick", key="late", expected=1, now=4)
            self.assertEqual(len(db.history("timer")), 2)
            self.assertEqual(db.replay("timer").status, "completed")

    def test_revoked_panel_member(self):
        with self.connect() as db:
            allowed = {"finance", "director"}
            desk = Desk(db, lambda actor, *_: actor in allowed)
            db.start("po", example("procurement"), high=True)

            def vote(actor, revision):
                return desk.act(
                    "po",
                    "vote",
                    actor=actor,
                    seat=actor,
                    path="panel",
                    key=actor,
                    expected=revision,
                    now=revision,
                )

            partial = vote("finance", 1)
            allowed.remove("finance")
            with self.assertRaises(PermissionError):
                vote("finance", 1)
            with self.assertRaises(PermissionError):
                vote("director", 2)
            self.assertEqual(db.replay("po"), partial)
            allowed.add("finance")
            self.assertEqual(vote("director", 2).pending, ("sign",))

    def test_restart_after_delivery(self):
        delivered = set()
        with self.connect() as db:
            db.start("job", Flow("book", 1, "a", a=effect("reserve", "done"), done=end()))
            stale = db.claim(0, seconds=2)
            delivered.add((stale["run"], stale["token"]))
        with self.connect() as db:
            self.assertIsNone(db.claim(1))
            seen = []

            def reserve(run, token):
                seen.append((run, token))
                delivered.add((run, token))
                with self.assertRaises(Conflict):
                    db.settle(stale, now=2, success=True)

            self.assertTrue(work_once(db, {"reserve": reserve}, clock=lambda: 2))
            self.assertEqual(seen, [(stale["run"], stale["token"])])
            self.assertEqual(len(delivered), 1)
            self.assertEqual(db.replay("job").status, "completed")

    def test_new_version_during_panel(self):
        with self.connect() as db:
            model = example()
            db.start("repair", model, high=True)
            db.send(
                "repair",
                "vote",
                key="first",
                expected=1,
                now=1,
                path="panel",
                seat="audit",
                actor="audit",
            )
            new = Flow(model.name, 2, "done", done=end())
            db.register(new)
            self.assertEqual(db.start("new", new).status, "completed")
        with self.connect() as db:
            result = db.send(
                "repair",
                "vote",
                key="second",
                expected=2,
                now=2,
                path="panel",
                seat="quality",
                actor="quality",
            )
            self.assertEqual(result.data["version"], 1)
            self.assertEqual(result.pending, ("sign",))
            self.assertEqual(db.replay("repair"), result)
