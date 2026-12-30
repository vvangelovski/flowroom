import sqlite3
import unittest
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from flowroom import (
    Calendar,
    Conflict,
    Cover,
    Dispatch,
    Flow,
    Ports,
    Scenario,
    Store,
    Team,
    TypedFlow,
    choose,
    delay,
    effect,
    end,
    first,
    join,
    parallel,
    task,
    wait,
)
from flowroom.cli import comparison, simulate
from flowroom.dispatch import pool
from flowroom.notation import compatibility, diagram, layout
from flowroom.samples import example


def single():
    return Flow("a", 1, "check", check=task(first("lead"), "done"), done=end())


def work():
    return Flow("book", 1, "send", send=effect("send", "done", attempts=2), done=end())


def newer(f):
    return Flow.load(f.document | {"version": 2})


def vote(**kw):
    return {
        "expected": 1,
        "now": 1,
        "key": "a",
        "actor": "a",
        "seat": "lead",
        "path": "check",
        "action": "vote",
    } | kw


class Cases(unittest.TestCase):
    def test_history(self):
        with Store() as db:
            s = db.start("x", single())
            c = db.case("x")
            self.assertRaises(KeyError, c.at, revision=99)
            fork = c.fork(1).send("vote", seat="lead", path="check", actor="b", now=2)
            self.assertEqual(db.get("x"), s)
            self.assertIn("active", fork.state.diff(s))
            self.assertRaises(Conflict, db.batch, "x", [vote(), vote(key="bad")])
            self.assertEqual(db.replay("x"), s)
            finished = db.batch("x", [vote()])[0]
            self.assertEqual(c.verify(s), finished)
            self.assertEqual(c.timeline(after=1)[0][0], 2)
            self.assertRaises(Conflict, c.verify, fork.state)

    def test_page(self):
        with Store() as db:
            for k in ("d", "c", "b", "a"):
                db.start(k, example(), high=k in ("a", "d"))
            first = db.page("safety", limit=2)
            self.assertEqual(first + db.page("safety", after=first[-1]), db.inbox("safety"))

    def test_upgrade(self):
        with Store() as db:
            f = example()
            db.start("x", f, high=True)
            s = db.send("x", **vote(path="panel", seat="audit"))
            u = f.upgrade_to(newer(f))
            self.assertRaises(Conflict, u.preview, s, now=2)
            self.assertRaises(Conflict, u.preserve_votes("audit").reset_votes, "audit")
            self.assertEqual(
                u.reset_votes("audit").convert(s, 2).data["active"]["panel"]["votes"], {}
            )
            u = u.preserve_votes("audit")
            self.assertEqual(u.deadlines("restart").convert(s, 2).due, 86402)
            self.assertRaises(Conflict, u.convert, s, 86400)
            cases = [("x", 2), ("missing", 1), ("x", 1)]
            args = {"now": 2, "job": "one", "reason": "pilot"}
            dry = list(u.batch(db, cases, **args))
            self.assertIn("version", dry[0][1])
            self.assertTrue(all("conflict" in v for _, v in dry[1:]))
            a = list(u.batch(db, cases[:1], **args, dry_run=False))
            self.assertEqual(a, list(u.batch(db, cases[:1], **args, dry_run=False)))
            self.assertEqual(db.replay("x").due, 86400)
            self.assertEqual(db.get("x").data["active"]["panel"]["votes"], {"audit": "a"})
            undo = u.reverse(version=3)
            undo.apply(db, "x", now=3, key="undo", expected=3, reason="rollback")
            self.assertEqual(db.replay("x").data["version"], 3)
            self.assertRaises(Conflict, u.reset_votes("safety").reverse, version=3)

    def test_nested(self):
        child = single()
        target = Flow("a", 2, "sign", sign=task(first("lead"), "done"), done=end())

        def model(c, v):
            return Flow("main", v, "go", go=parallel(then="end", a=c, b=child), end=end())

        f = model(child, 1)
        plan = f.upgrade_to(model(target, 2)).rename("go/a/check", "go/a/sign")
        with Store() as db:
            db.start("id", f)
            plan.apply(db, "id", expected=1, now=1, key="switch", reason="rename")
            db.batch(
                "id",
                [
                    vote(path="go/a/sign", expected=2),
                    vote(path="go/b/check", expected=3, key="b"),
                ],
            )
            self.assertEqual(db.replay("id").status, "completed")
        w = Flow("messages", 1, "listen", listen=wait("arrived", "ok"), ok=end())
        self.assertEqual(w.upgrade_to(newer(w)).convert(w.start(), 3).pending, ("listen",))
        self.assertRaises(Conflict, work().upgrade_to(newer(work())).convert, work().start(), 3)

    def test_restore(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "restore.db"
            destination = set()
            with Store() as db, sqlite3.connect(path) as copy:
                db.start("job", work())
                job = db.claim(1, seconds=2)
                db.db.backup(copy)
                destination.add((job["run"], job["token"]))
                db.settle(job, now=2, success=True)
            copy.close()
            with sqlite3.connect(path) as old:
                old.execute("DROP TABLE gauges")
                old.execute("DROP TABLE leases")
            old.close()
            with Store(path) as db:
                self.assertEqual(db.metrics(2)["active_leases"], 1)
                self.assertEqual(db.metrics(3)["expired_leases"], 1)
                new = db.claim(3)
                destination.add((new["run"], new["token"]))
                self.assertEqual(len(destination), 1)
                self.assertRaises(Conflict, db.settle, job, now=3, success=True)
                db.settle(new, now=4, success=True)
                self.assertEqual(db.replay("job").status, "completed")


class Delivery(unittest.TestCase):
    def test_priority(self):
        with Store() as db:
            q = Dispatch(db, "east")
            q.publish("a", work())
            q.publish("b", work(), priority=20)
            q.publish("a", work())
            self.assertRaises(Conflict, q.publish, "a", work(), priority=4)
            self.assertIsNone(db.claim(1))
            q.pulse("w", 1)
            self.assertEqual(q.stale(2), ["w"])
            job = q.claim(1)
            self.assertEqual(job["run"], "b")
            self.assertRaises(Conflict, q.route, "b")
            db.settle(job, now=2, success=True)
            self.assertTrue(q.work("w", {"send": lambda *_: None}, clock=lambda: 2))
            self.assertFalse(q.work("w", {}, clock=lambda: 3))
            self.assertRaises(Conflict, q.publish, "bad", work(), priority=70)
            self.assertRaises(KeyError, db.get, "bad")

    def test_dead_letter(self):
        with Store() as db:
            q = Dispatch(db)
            q.publish("x", work())
            for i in [1, 20]:
                self.assertRaises(KeyError, q.work, "worker", {}, clock=lambda i=i: i, jitter=2)
                if i == 1:
                    self.assertEqual(db.metrics(i)["retries"], 1)
            self.assertEqual(q.blocked(), ["x"])
            db.send(
                "x",
                "retry",
                path="send",
                token=1,
                expected=5,
                now=21,
                key="reset",
                reason="repair",
            )
            self.assertTrue(Ports(db).deliver({"send": lambda *_: None}, clock=lambda: 22))
            self.assertEqual(db.replay("x").status, "completed")

    def test_pool(self):
        with TemporaryDirectory() as tmp:
            stop = Event()
            path = Path(tmp) / "db"
            with Store(path) as db:
                db.start("x", work())
            pool(
                lambda: Store(path),
                {"send": lambda *_: stop.set()},
                stop=stop,
                workers=1,
                on_error=self.fail,
            )
            with Store(path) as db:
                self.assertEqual(db.get("x").status, "completed")
            stop.clear()

            def broken():
                raise OSError()

            self.assertRaises(
                OSError, pool, broken, {}, stop=stop, workers=1, on_error=self.fail
            )
            self.assertTrue(stop.is_set())


class Human(unittest.TestCase):
    def test_hours(self):
        start = datetime(2026, 1, 2, 16, tzinfo=UTC)
        due = Calendar(holidays=frozenset({date(2026, 1, 5)})).due(
            int(start.timestamp()), hours=2
        )
        self.assertEqual(datetime.fromtimestamp(due, UTC), datetime(2026, 1, 6, 10, tzinfo=UTC))

    def test_team(self):
        team = Team(
            {"safety": frozenset({"a", "b", "c"}), "manager": frozenset({"a", "d"})},
            frozenset({"op"}),
            (Cover("safety", "c", "e", 1, 3),),
        )
        with Store() as db:
            db.start("x", example(), high=False, requester="b")
            self.assertEqual(team.candidates("safety", 1), {"a", "b", "e"})
            self.assertFalse(team.queue(db, "b", now=2))
            self.assertTrue(team.queue(db, "c", now=3))
            self.assertEqual(
                team.recommend(db, "x", "routine", "safety", now=1, loads={"a": 1}), "e"
            )
            desk = team.desk(db, now=1)
            cmds = [vote(run="x", path="routine", seat="safety", actor=a) for a in ("b", "a")]
            results = list(desk.bulk(cmds))
            self.assertIsInstance(results[0][1], PermissionError)
            self.assertFalse(team.queue(db, "a", now=2))
            self.assertTrue(desk.allowed("op", "release", "x", "sign", "manager"))
            self.assertIsNone(team.recommend(db, "x", "routine", "safety", now=2, loads={}))
            self.assertEqual(list(Ports(db).rows(desk, "d", "manager"))[0]["run"], "x")

    def test_ports(self):
        @dataclass
        class Facts:
            high: bool

        app = TypedFlow(Facts, example())
        self.assertEqual(app.start(Facts(True)).pending, ("panel",))
        self.assertRaises(TypeError, app.start, {})
        with Store() as db:
            ports = Ports(db)
            ports.decide(
                "a", app.flow, {"amount": 10}, lambda x: {"high": x["amount"] > 5}, now=0
            )
            events = []
            cursor = ports.publish("a", lambda *a: events.append(a))
            self.assertEqual(ports.publish("a", self.fail, after=cursor), 1)
            self.assertEqual(len(events), 1)


class Scenarios(unittest.TestCase):
    def test_scenario(self):
        for d, a, b, c in [
            ("maintenance", "safety", "quality", "manager"),
            ("procurement", "finance", "director", "buyer"),
        ]:
            f = example(d)
            x = Scenario(f).given(high=True).expect("panel").advance(days=1).expect("escalate")
            x.approve("supervisor", by="s").approve(a, by="a").approve(b, by="b").approve(
                c, by="c"
            )
            x.deliver("reserve", fail=True).advance(seconds=2).deliver("reserve").signal(
                "response", True
            ).assert_completed()
            self.assertEqual(simulate(x.export())[-1], x.state.data)
            self.assertRaises(AssertionError, x.expect, "panel")
            self.assertRaises(AssertionError, x.given(high=False).assert_completed)
            self.assertIn("migration", comparison(x.export(), newer(f).document))
            self.assertIn("migration_blocked", comparison(x.export(), f.document))
            self.assertIn(
                "replay_error", comparison(x.approve(a, by="x").export(), single().document)
            )

    def test_search(self):
        f = Flow("case", 1, "go", go=parallel(then="ok", a=single(), b=single()), ok=end())
        report = f.explore()
        report.assert_no_deadlocks()
        report.assert_all_tasks_reachable()
        self.assertTrue(report.completed)
        bad = work().explore(failures=True)
        self.assertTrue(bad.deadlocks)
        self.assertRaises(AssertionError, bad.assert_no_deadlocks)
        self.assertTrue(f.explore(max_states=1).truncated)
        self.assertTrue(f.explore(max_steps=1).truncated)
        x = example().explore(cases=[{"high": False}], max_steps=6)
        self.assertRaises(AssertionError, x.assert_all_tasks_reachable)
        f = Flow("test", 1, "d", d=delay(3, "ok"), ok=end())
        self.assertTrue(f.explore().completed)
        invalid = Flow(
            "missing",
            1,
            "d",
            d=delay(3, "choice"),
            choice=choose("field", "ok", "ok"),
            ok=end(),
        )
        self.assertTrue(invalid.explore().errors)


class BPMN(unittest.TestCase):
    def test_bpmn(self):
        f = Flow(
            "main",
            1,
            "go",
            go=join(then="done", enabled_by="teams", a=single(), b=single()),
            done=end(),
        )
        xml = diagram(f, {"go": (3, 5, 20, 100)})
        self.assertEqual(layout(xml)["node_go"], (3, 5, 20, 100))
        self.assertTrue(compatibility(xml)["accepted"])
        self.assertEqual(f.document, Flow.from_bpmn(xml).document)
        self.assertFalse(
            compatibility(xml.replace("inclusiveGateway", "complexGateway"))["accepted"]
        )

    def test_subsets(self):
        def parse(node, extra=""):
            return Flow.from_bpmn(
                '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"><process id="review"><startEvent id="s"/><sequenceFlow id="a" sourceRef="s" targetRef="x"/>'
                + node
                + '<sequenceFlow id="b" sourceRef="x" targetRef="e"/><endEvent id="e"/></process>'
                + extra
                + "</definitions>"
            )

        f = parse(
            '<userTask id="x"><multiInstanceLoopCharacteristics><loopCardinality>2</loopCardinality></multiInstanceLoopCharacteristics></userTask>'
        )
        self.assertEqual(len(f.start().pending), 2)
        f = parse(
            '<intermediateCatchEvent id="x"><messageEventDefinition messageRef="m"/></intermediateCatchEvent>',
            '<message id="m" name="confirmed"/>',
        )
        self.assertEqual(f.start().data["active"]["x"]["event"], "confirmed")
        child = '<startEvent id="inner"/><sequenceFlow id="innerflow" sourceRef="inner" targetRef="last"/><endEvent id="last"/>'
        f = parse(
            '<callActivity id="x" calledElement="child"/>',
            '<process id="child">' + child + "</process>",
        )
        self.assertEqual(f.start().status, "completed")
        self.assertEqual(
            parse('<subProcess id="x">' + child + "</subProcess>").start().status, "completed"
        )


class Recovery(unittest.TestCase):
    def test_contention(self):
        from unittest.mock import patch

        with Store() as db:
            model = Flow("timer", 1, "tick", tick=delay(2, "ok"), ok=end())
            db.start("timer", model)
            db.start("work", work())
            with patch.object(db, "send", side_effect=Conflict("intentional")):
                self.assertRaises(Conflict, db.sweep, 3)
                self.assertRaises(Conflict, db.claim, 3)
            original = db.send

            def racing(*args, **kwargs):
                original(*args, **kwargs)
                raise Conflict("response lost")

            with patch.object(db, "send", side_effect=racing):
                self.assertEqual(db.sweep(3), [])
                self.assertIsNone(db.claim(3))
            job = db.claim(64)
            with patch.object(db, "send", side_effect=racing):
                self.assertEqual(db.settle(job, now=65, success=True).status, "completed")
            self.assertEqual(db.replay("work").status, "completed")

    def test_worker_shutdown(self):
        from unittest.mock import patch

        from flowroom.cli import main
        from flowroom.worker import serve

        stop = Event()
        with Store() as db:
            db.start("a", work())
            serve(
                db, {}, stop=stop.is_set, on_error=lambda _: stop.set(), idle=0, clock=lambda: 2
            )
        stop.clear()

        def factory():
            db = Store()
            db.start("b", work())
            return db

        pool(
            factory,
            {},
            workers=1,
            stop=stop,
            on_error=lambda _: stop.set(),
            idle=0.001,
            clock=lambda: 2,
        )
        with patch("flowroom.cli.HTTPServer") as server:
            self.assertEqual(main(["studio"]), 0)
            server.return_value.__enter__.return_value.serve_forever.assert_called_once()

    def test_separation(self):
        with Store() as db:
            db.start("x", example(), high=True)
            desk = Team({k: frozenset("abc") for k in ("safety", "quality", "manager")}).desk(
                db, now=1
            )
            desk.act("x", **vote(path="panel", seat="quality"))
            desk.act("x", **vote(path="panel", seat="safety", actor="b", expected=2, key="b"))
            for actor in "ab":
                self.assertFalse(desk.inbox(actor, "manager"))
            self.assertTrue(desk.inbox("c", "manager"))
            self.assertRaises(
                Conflict, desk.act, "x", **vote(path="sign", seat="manager", actor="c")
            )

    def test_profiles(self):
        xml = work().to_bpmn()
        self.assertTrue(compatibility(xml)["accepted"])
        self.assertFalse(compatibility(xml.replace('id="_start"', 'id=""'))["accepted"])
        f = single()
        both = Flow("duo", 1, "pair", pair=parallel(then="ok", one=f, two=f), ok=end())
        import xml.etree.ElementTree as ET

        from flowroom.notation import B

        root = ET.fromstring(both.to_bpmn())
        for item in root[0].findall(B + "subProcess"):
            uid = item.attrib["id"]
            item.clear()
            item.tag = B + "userTask"
            item.set("id", uid)
        other = root[0].findall(B + "parallelGateway")[1]
        root[0].remove(other)
        root[0].insert(0, other)
        self.assertEqual(
            len(Flow.from_bpmn(ET.tostring(root, encoding="unicode")).start().pending), 2
        )
        self.assertFalse(
            compatibility(
                ET.tostring(root, encoding="unicode").replace(
                    'targetRef="_merge_pair"', 'targetRef="lost"'
                )
            )["accepted"]
        )
        self.assertTrue(
            example().explore(cases=[{"high": True}, {"high": False}], max_states=1).truncated
        )
        self.assertTrue(example().explore(cases=[{"high": True}], max_steps=2).truncated)


class AsyncLifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_lost_lease(self):
        import asyncio

        from flowroom.asyncio import AsyncStore

        db = AsyncStore()
        with self.assertRaises(RuntimeError):
            await db._run(lambda: None)
        async with db:
            await db.start("a", work())

            async def slow(*args):
                await asyncio.sleep(5)

            times = iter([0, 0, 5])
            with self.assertRaises(Conflict):
                await db.work_once(
                    {"send": slow}, clock=lambda: next(times), lease=2, heartbeat=0.005
                )
        await db.__aexit__(None, None, None)


class QueryPlans(unittest.TestCase):
    def test_page_plan(self):
        with Store() as db:
            db.start("id", single())
            captured = []
            db.db.set_trace_callback(captured.append)
            db.page("lead", after=("a", "check", None))
            plan = list(db.db.execute("EXPLAIN QUERY PLAN " + captured[0]))
            self.assertIn("page_seats", str(plan))
            self.assertNotIn("TEMP B-TREE", str(plan))
            captured.clear()
            db.metrics(0)
            self.assertFalse(any("body" in sql for sql in captured))

    def test_diagnostics(self):
        with Store() as db:
            f = single()
            db.start("a", f)
            db.start("b", f)
            move = f.upgrade_to(newer(f))
            self.assertEqual(db.preview(move, now=1, after="a")[0][0], "b")
            db.start("stock", work())
            self.assertEqual(db.reconcile("a", now=0, delivered=self.fail), [])

            def lookup(*args):
                return True

            db.claim(0, seconds=1)
            self.assertEqual(
                db.reconcile("stock", now=0, delivered=lookup)[0]["state"], "leased"
            )
            self.assertTrue(db.reconcile("stock", now=1, delivered=lookup)[0]["delivered"])
            self.assertTrue(f.compatibility()["accepted"])
            x = Flow("a", 1, "fork", fork=join(need=1, then="ok", a=f, b=f), ok=end())
            self.assertFalse(x.compatibility()["accepted"])
