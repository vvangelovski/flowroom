import unittest

from flowroom import (
    Conflict,
    Flow,
    Store,
    choose,
    delay,
    effect,
    end,
    first,
    minimize,
    parallel,
    task,
)
from flowroom.analysis import capacity
from flowroom.samples import example
from flowroom.verification import (
    always_requires,
    compensation_is_complete,
    deadlines_are_reachable,
    eventually_completes,
)


class Review(unittest.TestCase):
    def test_graph(self):
        for message, nodes in [
            ("Unreachable", {"a": end(), "b": end()}),
            ("path to end", {"a": delay(1, "a")}),
        ]:
            with self.assertRaisesRegex(Conflict, message):
                Flow("review", 1, "a", **nodes)
        loop = Flow(
            "loop", 1, "a", a=task(first("x"), "b"), b=choose("again", "a", "done"), done=end()
        )
        self.assertNotEqual(
            loop.verify([eventually_completes()], limit=6).results[0].status, "proven"
        )
        self.assertEqual(capacity({"x": {"A"}, "y": {"A"}}), 1)
        f = Flow("book", 1, "a", a=effect("book", "done"), done=end())
        self.assertEqual(f.verify([compensation_is_complete()]).results[0].status, "violated")

    def test_witness(self):
        f = Flow(
            "repair",
            1,
            "route",
            route=choose("urgent", "done", "sign"),
            sign=task(first("lead"), "done"),
            done=end(),
        )
        rules = [always_requires("sign"), deadlines_are_reachable()]
        report = f.verify(rules)
        self.assertEqual(report, f.verify(rules))
        self.assertEqual([r.status for r in report.results], ["violated", "violated"])
        self.assertTrue(f.verify(rules, limit=1).truncated)
        v = f.verify(rules, cases=[{"urgent": True, "unused": 1}]).results[0]
        small = minimize(f, v).scenario
        self.assertEqual(small["facts"], {"urgent": True})
        self.assertEqual(f.start(**small["facts"]).status, "completed")
        self.assertEqual(f.start(urgent=False).pending, ("sign",))
        safe = Flow("safe", 1, "sign", sign=task(first("lead"), "done"), done=end())
        self.assertEqual(safe.verify(rules).results[0].status, "proven")

    def test_invariants(self):
        f = example()
        data = {"items": [1]}
        with Store() as db:
            s = db.start("x", f, high=True, extra=data)
            data["items"].append(2)
            self.assertEqual(s.data["facts"]["extra"]["items"], [1])
            self.assertEqual((s.revision, s.status, s.pending), (1, "running", ("panel",)))
            other = db.start("y", f, high=False)
            self.assertEqual(other.pending, ("routine",))
            args = {
                "path": "panel",
                "seat": "audit",
                "actor": "a",
                "expected": 1,
                "key": "a",
                "now": 1,
            }
            for override in [{"path": "sign"}, {"now": -1}]:
                with self.assertRaises(Conflict):
                    db.send("x", "vote", **(args | override))
            voted = db.send("x", "vote", **args)
            self.assertEqual(voted.revision, 2)
            self.assertEqual(db.send("x", "vote", **args), voted)
            for change in [
                {"actor": "b"},
                {"key": "b"},
                {"key": "c", "expected": 2, "seat": "quality"},
            ]:
                with self.assertRaises(Conflict):
                    db.send("x", "vote", **(args | change))
            self.assertEqual(len(db.history("x")), 2)
            self.assertEqual(db.replay("x"), voted)
            self.assertEqual(db.get("y"), other)
            self.assertEqual(
                db.send("x", "tick", expected=2, key="due", now=86400).pending, ("escalate",)
            )

    def test_join(self):
        child = Flow("child", 1, "t", t=delay(2, "done"), done=end())
        f = Flow("pair", 1, "p", p=parallel(left=child, right=child, then="done"), done=end())
        s = f.start()
        self.assertEqual(len(s.pending), 2)
        with self.assertRaises(Conflict):
            f.apply(s, "tick", now=1)
        done = f.apply(s, "tick", now=2)
        self.assertEqual(done.status, "completed")
        with self.assertRaises(Conflict):
            f.apply(done, "cancel", reason="late", now=3)
        cancelled = f.apply(s, "cancel", reason="early", now=1)
        self.assertFalse(cancelled.pending)
        self.assertEqual(cancelled.status, "cancelled")

    def test_delivery(self):
        from tempfile import TemporaryDirectory

        from flowroom.worker import work_once

        f = Flow(
            "notify",
            1,
            "sign",
            sign=task(first("boss"), "send"),
            send=effect("notify", "done", attempts=1),
            done=end(),
        )
        with TemporaryDirectory() as root:
            with Store(root + "/db") as db:
                args = {
                    "expected": 1,
                    "path": "sign",
                    "seat": "boss",
                    "actor": "boss",
                    "now": 0,
                    "key": "vote",
                }
                db.start("x", f)
                with self.assertRaises(Conflict), db.pipeline() as p:
                    p.send("x", "vote", **args)
                    p.send("x", "vote", **(args | {"key": "late"}))
                self.assertEqual(db.get("x").revision, 1)
                self.assertIsNone(db.claim(0))
                voted = db.send("x", "vote", **args)
                timer = Flow("timer", 1, "t", t=delay(2, "done"), done=end())
                for key in ["cancel", "open"]:
                    db.start(key, timer)
                db.send("cancel", "cancel", key="stop", reason="test", expected=1, now=1)
            with Store(root + "/db") as db:
                self.assertEqual(db.send("x", "vote", **args), voted)
                self.assertEqual(db.sweep(2), ["open"])
                self.assertEqual(db.get("cancel").status, "cancelled")
                self.assertEqual(db.replay("x"), voted)
                with self.assertRaises(KeyError):
                    work_once(db, {}, clock=lambda: 2)
                self.assertEqual(db.get("x").status, "blocked")
                self.assertIsNone(db.claim(3))

    def test_archive(self):
        from io import StringIO

        from flowroom.storage import archive, restore

        with Store() as db, Store() as target:
            s = db.start("x", example(), high=False)
            db.send("x", "cancel", reason="test", expected=1, key="stop", now=1)
            with self.assertRaises(Conflict):
                db.replay("x", checkpoint=example().start(high=True))
            self.assertEqual(db.replay("x", checkpoint=s), db.get("x"))
            file = StringIO()
            archive(db, "x", file)
            text = file.getvalue()
            with self.assertRaisesRegex(Conflict, "Incomplete"):
                restore(target, StringIO("".join(text.splitlines(True)[:-1])))
            restore(target, StringIO(text))
            with self.assertRaisesRegex(Conflict, "Existing"):
                restore(target, StringIO(text))
            self.assertEqual(target.history("x"), db.history("x"))

    def test_roles(self):
        from flowroom import Cover, Team

        team = Team(
            {"finance": frozenset("ABC"), "buyer": frozenset("AB")},
            supervisors=frozenset({"lead"}),
            covers=(Cover("finance", "C", "D", 1, 3),),
        )
        with Store() as db:
            db.start("p", example("procurement"), high=False, requester="B")
            self.assertFalse(team.queue(db, "B", now=1))
            self.assertTrue(team.queue(db, "D", now=1))
            self.assertFalse(team.queue(db, "D", now=3))
            desk = team.desk(db, now=3)
            for i, (action, actor, to) in enumerate(
                [
                    ("assign", "A", None),
                    ("delegate", "A", "C"),
                    ("delegate", "C", "A"),
                    ("release", "lead", None),
                ],
                1,
            ):
                desk.act(
                    "p",
                    action,
                    actor=actor,
                    seat="finance",
                    path="routine",
                    expected=i,
                    key=str(i),
                    now=3,
                    reason="cover",
                    **({"to": to} if to else {}),
                )
            self.assertEqual(db.history("p")[-1][1]["args"]["reason"], "cover")
            with self.assertRaises(PermissionError):
                desk.act(
                    "p",
                    "vote",
                    actor="",
                    seat="finance",
                    path="routine",
                    expected=5,
                    key="empty",
                    now=3,
                )
            self.assertEqual(len(db.history("p")), 5)
            desk.act(
                "p",
                "vote",
                actor="A",
                seat="finance",
                path="routine",
                expected=5,
                key="ok",
                now=3,
            )
            self.assertFalse(team.queue(db, "A", now=3))

    def test_escalate(self):
        from flowroom import Team

        with Store() as db:
            db.start("r", example(), high=True)
            old = Team({"safety": frozenset({"A"})})
            self.assertTrue(old.queue(db, "A", now=1))
            db.sweep(86400)
            self.assertFalse(old.queue(db, "A", now=86400))
            new = Team({"supervisor": frozenset({"B"})})
            self.assertTrue(new.queue(db, "B", now=86400))

    def test_versions(self):
        old = Flow("v", 1, "a", a=task(first("x"), "done"), done=end())
        new = Flow("v", 2, "b", b=task(first("x"), "done"), done=end())
        s = old.start(now=3)
        plan = old.upgrade_to(new)
        with self.assertRaises(Conflict):
            plan.preview(s, now=3)
        with self.assertRaises(Conflict):
            plan.rename("a", "b").rename("a", "done")
        with self.assertRaises(Conflict):
            plan.rename("a", "b").convert(s, 2)
        with self.assertRaises(Conflict):
            new.upgrade_to(old)
        with Store() as db:
            db.start("x", old, now=3)
            for action, now in [("future", 4), ("cancel", 2)]:
                with self.assertRaises(Conflict):
                    db.send("x", action, key=action, now=now, expected=1, reason="probe")
            self.assertEqual(db.replay("x"), db.replay("x"))
