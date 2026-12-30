import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from flowroom import Conflict, Desk, Flow, Store, delay, effect, end, first, join, task
from flowroom.asyncio import AsyncStore
from flowroom.samples import example


def child():
    return Flow("check", 1, "check", check=task(first("review"), "done"), done=end())


def work():
    return Flow("api", 1, "call", call=effect("notify", "done"), done=end())


class Runtime(unittest.TestCase):
    def test_dynamic(self):
        f = Flow(
            "checks",
            1,
            "all",
            all=join(enabled_by="teams", need=2, then="done", x=child(), y=child(), z=child()),
            done=end(),
        )
        for teams in [[], ["x"], ["x", "x"], ["z", "typo"]]:
            self.assertRaises(Conflict, f.start, teams=teams)
        s = f.start(teams=["x", "y", "z"])
        for i, k in enumerate(("z", "x")):
            s = f.apply(s, "vote", path=f"all/{k}/check", seat="review", actor=str(i), now=i)
        self.assertEqual(s.status, "completed")
        self.assertEqual(s.pending, ())
        self.assertEqual(s.data["groups"], {})
        self.assertRaises(
            Conflict,
            Flow,
            "bad",
            1,
            "race",
            race=join(need=1, a=work(), b=child(), then="done"),
            done=end(),
        )

    def test_race(self):
        t = Flow("timer", 1, "sleep", sleep=delay(1, "done"), done=end())
        f = Flow(
            "race", 1, "go", go=join(then="finish", need=1, first=t, second=t), finish=end()
        )
        self.assertEqual(f.apply(f.start(), "tick", now=1).status, "completed")
        instant = Flow("instant", 1, "end", end=end())
        f = Flow(
            "race",
            1,
            "go",
            go=join(then="finish", need=1, first=instant, second=child()),
            finish=end(),
        )
        self.assertEqual(f.start().pending, ())

    def test_desk(self):
        with Store() as db:
            access = {"a", "b", "c", "lead"}
            desk = Desk(
                db, lambda a, op, *rest: a in access and (op != "withdraw" or a == "lead")
            )
            db.start("job", example(), high=True)

            def act(op, who, i, seat="audit", **args):
                return desk.act(
                    "job",
                    op,
                    actor=who,
                    seat=seat,
                    expected=i,
                    key=str(i),
                    path="panel",
                    now=i,
                    **args,
                )

            self.assertRaises(PermissionError, act, "assign", "outsider", 1, reason="x")
            act("assign", "a", 1, reason="take")
            self.assertEqual(len(desk.inbox("a", "audit", limit=1)), 1)
            self.assertRaises(
                PermissionError, act, "delegate", "a", 2, to="unknown", reason="x"
            )
            act("delegate", "a", 2, to="b", reason="handoff")
            self.assertFalse(desk.inbox("a", "audit"))
            self.assertRaises(Conflict, act, "vote", "a", 3)
            act("vote", "b", 3)
            access.remove("b")
            self.assertRaises(PermissionError, act, "vote", "c", 4, "quality")
            act("withdraw", "lead", 4, reason="revoked")
            act("vote", "a", 5)
            act("vote", "c", 6, "quality")
            self.assertEqual(db.replay("job").pending, ("sign",))

    def test_metrics(self):
        with Store() as s:
            s.start("private", work(), secret="no")
            self.assertEqual(s.metrics(3)["effect_lag_seconds"], 3)
            job = s.claim(3, seconds=4)
            s.renew(job, now=5, seconds=10)
            self.assertEqual(s.metrics(8)["active_leases"], 1)
            self.assertRaises(Conflict, s.renew, job, now=15)
            self.assertNotIn("private", s.prometheus(15))
            self.assertNotIn("secret", str(s.trace("private")))
            self.assertEqual(s.metrics(15)["expired_leases"], 1)
            self.assertEqual(s.trace("private")[-1]["action"], "renew")


class AsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_async(self):
        async with AsyncStore() as db:
            await db.start("case", child())
            self.assertTrue(await db.inbox("review"))
            await db.send(
                "case",
                "vote",
                key="one",
                now=0,
                expected=1,
                actor="a",
                seat="review",
                path="check",
            )
            self.assertEqual((await db.replay("case")).status, "completed")
            self.assertFalse(await db.work_once({}))
            await db.start("send", work())

            async def deliver(run, t):
                self.assertEqual(run, "send")
                await asyncio.sleep(0.03)

            await db.work_once({"notify": deliver}, heartbeat=0.005, clock=lambda: 4)
            self.assertEqual((await db.get("send")).status, "completed")
            self.assertGreater((await db.get("send")).revision, 3)

    async def test_cancel(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "store.db"
            async with AsyncStore(Store, p) as db:
                await db.start("x", work())
                started = asyncio.Event()

                async def slow(*args):
                    started.set()
                    await asyncio.sleep(30)

                worker = asyncio.create_task(
                    db.work_once({"notify": slow}, clock=lambda: 1, lease=5)
                )
                await asyncio.wait_for(started.wait(), timeout=3)
                worker.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await worker
            with Store(p) as s:
                self.assertIsNone(s.claim(5))
                self.assertEqual(s.claim(6)["token"], 1)

    async def test_handler_failure(self):
        def broken():
            raise OSError("offline")

        with self.assertRaises(OSError):
            async with AsyncStore(broken):
                self.fail()
        async with AsyncStore() as db:
            with self.assertRaises(RuntimeError):
                await db.__aenter__()
            await db.start("delivery", work())
            with self.assertRaises(ValueError):
                await db.work_once({}, lease=1, heartbeat=1)

            async def fail(*args):
                raise OSError("retry")

            with self.assertRaises(OSError):
                await db.work_once({"notify": fail}, clock=lambda: 1)
            self.assertEqual((await db.replay("delivery")).revision, 3)


class ReleaseTests(unittest.TestCase):
    def test_departed_owner(self):
        with Store() as db:
            db.start("a", child())
            desk = Desk(
                db, lambda actor, action, *_: action != "release" or actor == "supervisor"
            )
            opts = {"path": "check", "seat": "review", "reason": "shift"}
            desk.act("a", "assign", actor="old", expected=1, key="1", now=1, **opts)
            self.assertFalse(desk.inbox("new", "review"))
            self.assertRaises(
                PermissionError,
                desk.act,
                "a",
                "release",
                actor="new",
                expected=2,
                key="2",
                now=2,
                **opts,
            )
            desk.act("a", "release", actor="supervisor", expected=2, key="2", now=2, **opts)
            self.assertTrue(desk.inbox("new", "review"))
            self.assertEqual(db.replay("a").revision, 3)
