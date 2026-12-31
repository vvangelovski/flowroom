"""Fixed behavior on the hardening branch. Historical probes remain in deep/."""

import unittest
from io import StringIO

from flowroom import Conflict, Cover, Directory, Flow, Review, Store, Team, delay, effect, end
from flowroom.samples import example
from flowroom.storage import archive, restore
from flowroom.worker import work_once


class PolicyTime(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(Store())
        self.team = Team(
            {"finance": frozenset({"A", "C"}), "director": frozenset({"B"})},
            supervisors=frozenset({"lead"}),
            covers=(Cover("finance", "C", "D", 2, 4),),
        )
        self.desk = self.team.desk(self.db, now=1)
        self.db.start("p", example("procurement"), high=True)

    def act(self, actor, now, *, action="vote", seat="finance", rev=1, desk=None, **args):
        return (desk or self.desk).act(
            "p",
            action,
            actor=actor,
            seat=seat,
            path="panel",
            now=now,
            key=str(rev),
            expected=rev,
            **args,
        )

    def test_retained_boundaries(self):
        for when in (1, 4, 5):
            desk = self.team.desk(self.db, now=min(when, 2))
            with self.assertRaises(PermissionError):
                self.act("D", when, desk=desk)
        with self.assertRaises(PermissionError):
            self.act("C", 2)
        self.assertEqual(self.act("D", 2).revision, 2)

    def test_prior_vote_and_retry(self):
        desk = self.team.desk(self.db, now=2)
        first = self.act("D", 2, desk=desk)
        self.assertEqual(self.act("D", 2, desk=desk, authorize_at=3), first)
        with self.assertRaises(PermissionError):
            self.act("D", 2, desk=desk, authorize_at=4)
        with self.assertRaises(PermissionError):
            self.act("D", 2, desk=self.team.desk(self.db, now=4))
        with self.assertRaises(PermissionError):
            self.act("B", 4, seat="director", rev=2, desk=desk)
        self.assertEqual(self.db.replay("p"), first)
        self.act("lead", 4, action="withdraw", rev=2, reason="cover ended")
        self.act("C", 4, rev=3)
        self.assertEqual(self.act("B", 4, seat="director", rev=4).pending, ("sign",))

    def test_owner_requires_release(self):
        desk = self.team.desk(self.db, now=2)
        self.act("A", 2, action="assign", reason="on duty", desk=desk)
        with self.assertRaises(PermissionError):
            self.act("A", 4, action="delegate", rev=2, to="D", reason="expired", desk=desk)
        self.act("A", 3, action="delegate", rev=2, to="D", reason="leave", desk=desk)
        with self.assertRaises(PermissionError):
            self.act("D", 4, rev=3, desk=desk)
        with self.assertRaises(Conflict):
            self.act("C", 4, rev=3, desk=desk)
        self.act("lead", 4, rev=3, action="release", reason="return")
        self.assertEqual(self.act("C", 4, rev=4).revision, 5)

    def test_review_and_bulk(self):
        desk = Review.candidates("finance", "director").desk(
            self.db, self.team, Directory({}), now=2
        )
        args = {
            "run": "p",
            "path": "panel",
            "seat": "finance",
            "expected": 1,
            "key": "v",
            "now": 4,
            "action": "vote",
        }
        results = list(desk.bulk([args | {"actor": a} for a in ("D", "C")]))
        self.assertIsInstance(results[0][1], PermissionError)
        self.assertEqual(results[1][1].revision, 2)

    def test_revocation_and_case_clock_on_old_receipts(self):
        desk = self.team.desk(self.db, now=2)
        first = self.act("D", 2, desk=desk, action="assign", reason="cover")
        self.assertEqual(self.act("D", 2, desk=desk, action="assign", reason="cover"), first)
        self.team.groups["finance"] = frozenset({"A"})
        with self.assertRaises(PermissionError):
            self.act("D", 2, desk=desk, action="assign", reason="cover")
        self.team.groups["finance"] = frozenset({"A", "C"})
        self.act("lead", 4, action="release", rev=2, reason="expired")
        with self.assertRaises(PermissionError):
            self.act("D", 2, desk=desk, action="assign", reason="cover")
        self.assertEqual(len(self.db.history("p")), 3)

    def test_invalid_times(self):
        for invalid in (False, -1, 2.0):
            with self.assertRaises(Conflict):
                self.team.desk(self.db, now=invalid)
            with self.assertRaises(Conflict):
                self.act("A", invalid)
        with self.assertRaises(Conflict):
            self.act("A", 3, authorize_at=2)
        with self.assertRaises(Conflict):
            self.act("A", 2, authorize_at=3)


def timer():
    return Flow("timer", 1, "t", t=delay(1, "done"), done=end())


def delivery():
    return Flow("order", 1, "reserve", reserve=effect("reserve", "done"), done=end())


class Receipts(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(Store())

    def test_sweep_independent(self):
        for run in "ab":
            self.db.start(run, timer(), key="timer/1")
        self.assertEqual(self.db.sweep(0), [])
        self.assertEqual(self.db.sweep(1), ["a", "b"])
        self.assertEqual(self.db.sweep(1), [])
        for run in "ab":
            self.assertEqual(self.db.replay(run).status, "completed")
            self.assertEqual(self.db.start(run, timer(), key="timer/1").revision, 1)
            with self.assertRaises(Conflict):
                self.db.send(run, "tick", key="timer/1", expected=1, now=1)

    def test_worker_no_false_redelivery(self):
        self.db.start("x", delivery(), key="settle/2")
        calls = []

        def receiver(run, token):
            calls.append((run, token))

        for now, expected in [(0, True), (2, False)]:
            observed = work_once(
                self.db, {"reserve": receiver}, clock=lambda now=now: now, lease=2
            )
            self.assertEqual(observed, expected)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.db.replay("x").status, "completed")

    def test_renew_and_settle(self):
        self.db.start("x", delivery(), key="renew/2/2")
        job = self.db.claim(0, seconds=2)
        self.db.renew(job, now=1, seconds=4)
        self.assertIsNone(self.db.claim(2))
        done = self.db.settle(job, now=3, success=True)
        self.assertEqual(self.db.settle(job, now=8, success=True), done)
        for changed in ({"token": 99}, {"path": "wrong"}):
            with self.assertRaises(Conflict):
                self.db.settle(job | changed, now=4, success=True)
        with self.assertRaises(Conflict):
            self.db.settle(job, now=4, success=False)

    def test_legacy_and_archive(self):
        for kind in ("legacy", "new"):
            self.db.start(kind, delivery(), key="start" if kind == "legacy" else "settle/2")
            job = self.db.claim(0)
            if kind == "legacy":
                done = self.db.send(
                    kind,
                    "ack",
                    key="settle/2",
                    expected=2,
                    now=1,
                    token=job["token"],
                    lease=job["lease"],
                    path=job["path"],
                )
            else:
                done = self.db.settle(job, now=1, success=True)
            data = StringIO()
            archive(self.db, kind, data)
            data.seek(0)
            with Store() as restored:
                restore(restored, data)
                self.assertEqual(restored.settle(job, now=9, success=True), done)
                with self.assertRaises(Conflict):
                    restored.settle(job, now=9, success=False)
                self.assertEqual(restored.history(kind), self.db.history(kind))
                self.assertEqual(restored.replay(kind), done)

    def test_reserved_keys(self):
        key = "@flowroom/timer/1"
        with self.assertRaises(Conflict):
            self.db.start("x", timer(), key=key)
        with self.assertRaises(Conflict), self.db.pipeline() as p:
            p.start("x", timer(), key=key)
        self.db.start("x", timer())
        with self.assertRaises(Conflict):
            self.db.send("x", "tick", key=key, expected=1, now=1)
        self.db.sweep(1)
        with self.assertRaises(Conflict):
            self.db.send("x", "tick", key=key, expected=1, now=1)

    def test_old_reserved_spelling(self):
        # Restore a pre-reservation archive where the host used the new spelling.
        self.db.start("x", timer(), key="before")
        data = StringIO()
        archive(self.db, "x", data)
        old = "@flowroom/timer/1"
        with Store() as restored:
            restore(restored, StringIO(data.getvalue().replace('"before"', '"' + old + '"')))
            self.assertEqual(restored.start("x", timer(), key=old).revision, 1)
            self.assertEqual(restored.sweep(1), ["x"])
            self.assertEqual(restored.history("x")[0][0], old)
            self.assertEqual(restored.replay("x").status, "completed")

    def test_existing_internal_spelling_and_old_failed_settlement(self):
        for run, key in (("app", "@flowroom/settle/2"), ("old", "ordinary")):
            self.db.start(run, delivery(), key="before")
            data = StringIO()
            archive(self.db, run, data)
            with Store() as db:
                restore(db, StringIO(data.getvalue().replace('"before"', '"' + key + '"')))
                job = db.claim(0)
                if run == "old":
                    failed = db.send(
                        run,
                        "fail",
                        key="settle/2",
                        expected=2,
                        now=0,
                        path="reserve",
                        token=job["token"],
                        lease=job["lease"],
                    )
                else:
                    failed = db.settle(job, now=0, success=False)
                again = db.claim(1)
                done = db.settle(again, now=1, success=True)
                self.assertEqual(db.settle(job, now=7, success=False), failed)
                with self.assertRaises(Conflict):
                    db.settle(job, now=7, success=True)
                self.assertEqual(db.replay(run), done)
                self.assertEqual(db.history(run)[0][0], key)

    def test_redelivery_after_lost_ack(self):
        from unittest.mock import patch

        self.db.start("x", delivery(), key="settle/2")
        calls = []
        received = set()

        def reserve(run, token):
            calls.append((run, token))
            received.add((run, token))

        def step(now):
            return work_once(self.db, {"reserve": reserve}, clock=lambda: now, lease=2)

        with (
            patch.object(self.db, "settle", side_effect=ConnectionError),
            self.assertRaises(ConnectionError),
        ):
            step(0)
        self.assertFalse(step(1))
        self.assertTrue(step(2))
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(received), 1)
        self.assertEqual(self.db.replay("x").status, "completed")

    def test_duplicate_manual_timer_and_ordinary_names(self):
        self.db.start("x", timer())
        done = self.db.send("x", "tick", key="timer/1", expected=1, now=1)
        self.assertEqual(self.db.sweep(1), [])
        self.assertEqual(self.db.send("x", "tick", key="timer/1", expected=1, now=1), done)
        self.assertEqual(len(self.db.history("x")), 2)
        self.db.start("p", timer())
        with self.assertRaises(Conflict), self.db.pipeline() as p:
            p.send("p", "tick", key="@flowroom/timer/1", expected=1, now=1)
        self.assertEqual(self.db.replay("p").revision, 1)
