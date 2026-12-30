"""Backend invariants, fault boundaries and cross-room protocols."""

import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock

from flowroom import (
    Capability,
    Conflict,
    Directory,
    Dispatch,
    Flow,
    Review,
    Rooms,
    Store,
    Team,
    choose,
    effect,
    end,
    events,
    first,
    preflight,
    reconnect,
    task,
    wait,
)
from flowroom.cli import audit, main, simulate
from flowroom.operations import dashboard, observe, read_only
from flowroom.pipeline import parallel_bulk
from flowroom.storage import archive, decode, expand_history, restore

from .test_exchange import failure, race


def simple():
    return Flow("review", 1, "q", q=task(first("lead"), "done"), done=end())


def mail():
    return Flow("mail", 1, "m", m=effect("mail", "done", undo="undo"), done=end())


VOTE = {"now": 1, "path": "q", "actor": "a", "seat": "lead", "key": "one", "expected": 1}


class Durability(TestCase):
    def setUp(self):
        self.db = Store()
        self.addCleanup(self.db.close)
        self.flow = simple()

    def test_outer_transaction(self):
        self.db.register(self.flow)
        with self.db._transaction("outer"):
            self.db.start("outer", self.flow)
            with self.assertRaises(Conflict), self.db.pipeline() as p:
                p.start("inner", self.flow)
                p.send("inner", "vote", **(VOTE | {"expected": 0}))
            self.assertRaises(KeyError, self.db.get, "inner")
        self.assertEqual(self.db.get("outer").revision, 1)

    def test_atomic_start_and_vote(self):
        with self.db.pipeline() as p:
            p.start("a", self.flow)
            p.send("a", "vote", **VOTE)
        self.assertEqual(p.results[-1], self.db.replay("a"))
        self.assertEqual(p.results[-1].status, "completed")
        self.assertRaises(Conflict, p.flush)

    def test_rollback(self):
        with self.assertRaises(Conflict), self.db.pipeline() as p:
            p.start("a", self.flow)
            p.send("a", "vote", **(VOTE | {"expected": 0}))
        self.assertRaises(KeyError, self.db.get, "a")
        self.assertTrue(p.closed)

    def test_abort(self):
        with self.assertRaises(RuntimeError), self.db.pipeline() as p:
            p.start("a", self.flow)
            raise RuntimeError
        self.assertRaises(KeyError, self.db.get, "a")

    def test_per_item(self):
        with self.db.pipeline(atomic=False) as p:
            p.start("a", self.flow)
            p.start("a", self.flow, changed=True)
            p.send("a", "vote", **VOTE)
        self.assertIsInstance(p.results[1], Conflict)
        self.assertEqual(p.results[2].status, "completed")

    def test_empty_flush(self):
        with self.db.pipeline() as p:
            self.assertEqual(p.flush(), [])

    def test_bounds(self):
        with self.db.pipeline(limit=1) as p:
            self.assertRaises(Conflict, p.start, "", self.flow)
            p.start("a", self.flow)
            self.assertRaises(Conflict, p.start, "b", self.flow)
        self.assertRaises(Conflict, self.db.pipeline, limit=0)

    def test_adaptive(self):
        rows = list(
            self.db.bulk(
                self.flow, ((str(i), {"n": i}) for i in range(20)), size=2, adaptive=True
            )
        )
        self.assertEqual([x.data["facts"]["n"] for x in rows], list(range(20)))

    def test_pool(self):
        with TemporaryDirectory() as base:

            def factory():
                return Store(Path(base) / "x")

            factory().close()
            out = list(
                parallel_bulk(
                    factory,
                    self.flow,
                    ((str(i), {"n": i}) for i in range(10)),
                    workers=2,
                    size=3,
                )
            )
            self.assertEqual([x.data["facts"]["n"] for x in out], list(range(10)))
            with factory() as db:
                self.assertEqual(db.metrics(0)["runs"], 10)

    def populate(self):
        f = Flow("loop", 1, "q", q=wait("more", "c"), c=choose("more", "q", "d"), d=end())
        self.db.start("a", f, payload="a" * 2500)
        for i in range(1, 12):
            self.db.send(
                "a",
                "signal",
                key=str(i),
                token=i,
                expected=i,
                path="q",
                now=i,
                event="more",
                value=True,
            )
        Dispatch(self.db, "rush").route("a", priority=3)

    def test_delta(self):
        self.populate()
        before = self.db.history("a")
        plan = self.db.compaction_plan("a", checkpoint_every=4)
        self.assertGreater(plan.estimated_savings, 0)
        plan.execute(self.db)
        self.assertLess(self.db.inspect("a").checkpoints, 12)
        self.assertEqual(before[2:], list(self.db.stream("a", after=2, page_size=2)))
        self.assertEqual(before[2][2], self.db.case("a").at(revision=3))
        self.assertEqual(
            before[2][2],
            self.db.send(
                "a",
                "signal",
                key="2",
                token=2,
                expected=2,
                path="q",
                now=2,
                event="more",
                value=True,
            ),
        )
        self.assertRaises(Conflict, self.db.compaction_plan, "a")
        self.assertEqual(expand_history(self.db, "a").checkpoints, 12)
        self.assertEqual(self.db.history("a"), before)

    def test_stale(self):
        self.populate()
        plan = self.db.compaction_plan("a")
        self.db.send("a", "cancel", key="z", expected=12, now=15, reason="stop")
        self.assertRaises(Conflict, plan.execute, self.db)

    def test_missing_anchor(self):
        self.assertRaises(Conflict, decode, self.db, "a", "@1:{}")

    def test_archive(self):
        self.populate()
        self.db.compaction_plan("a").execute(self.db)
        f = io.StringIO()
        archive(self.db, "a", f)
        with Store() as other:
            f.seek(0)
            self.assertEqual(restore(other, f), self.db.get("a"))
            self.assertEqual(other.history("a"), self.db.history("a"))
            self.assertEqual(
                other.db.execute("SELECT * FROM lanes").fetchone(), ("a", "rush", 3)
            )
            f.seek(0)
            self.assertRaises(Conflict, restore, other, f)

    def test_archive_rollback(self):
        self.populate()
        f = io.StringIO()
        archive(self.db, "a", f)
        with Store() as other:
            self.assertRaises(
                Conflict, restore, other, io.StringIO(f.getvalue().rsplit("\n", 2)[0])
            )
            self.assertRaises(KeyError, other.get, "a")

    def test_reconnect(self):
        with TemporaryDirectory() as base:
            calls = []

            def op(db):
                s = db.start("a", self.flow)
                calls.append(s)
                if len(calls) == 1:
                    raise ConnectionError
                return s

            self.assertEqual(reconnect(lambda: Store(Path(base) / "db"), op), calls[0])
            self.assertEqual(len(calls), 2)
        self.assertRaises(
            ConnectionError, reconnect, Store, MagicMock(side_effect=ConnectionError)
        )

    def test_rollout(self):
        from dataclasses import replace

        w = Capability("w", "mail", frozenset([("mail", 1)]), frozenset(["mail", "undo"]), 0)
        routes = {"mail": [mail()]}
        self.assertTrue(preflight([w], routes, now=0)["safe"])
        for x in [
            replace(w, clock=3),
            replace(w, handlers={"mail"}),
            replace(w, versions=set()),
            replace(w, draining=True),
            replace(w, lane="x"),
        ]:
            self.assertFalse(preflight([x], routes, now=0)["safe"])
        self.assertRaises(Conflict, preflight, [w, w], routes, now=0)


class Diagnostics(TestCase):
    def test_required(self):
        f = Flow("x", 1, "r", r=choose("b", "q", "d"), q=task(first("lead"), "d"), d=end())
        report = f.analyze(cases=[{"b": False}], required=["q"])
        self.assertEqual({x.code for x in report.findings}, {"FR201", "FR205", "FR208"})
        self.assertRaises(AssertionError, report.check, "FR205")
        report.check("FR204")
        self.assertRaises(Conflict, f.analyze, required=["none"])

    def test_invalid_actor(self):
        team = Team({"lead": {"a"}})
        report = simple().analyze(cases=[{"requester": "a"}], team=team, now=2)
        self.assertEqual(report.completed, 0)
        self.assertIn("FR206", {x.code for x in report.findings})
        case = next(x.scenario for x in report.findings if x.code == "FR204")
        self.assertEqual(simulate(case)[-1]["status"], "completed")

    def test_analyze_errors(self):
        result = failure(1).analyze(failures=True)
        self.assertEqual(result.completed, 3)
        self.assertIn("FR202", {x.code for x in result.findings})

    def test_cycle(self):
        f = Flow("x", 1, "q", q=events(again="q", done="d"), d=end())
        r = f.analyze(depth=3)
        self.assertTrue(r.truncated)
        self.assertIn("FR203", {x.code for x in r.findings})
        self.assertTrue(f.analyze(limit=1).truncated)
        self.assertTrue(f.analyze(limit=1, cases=[{}, {"x": 1}]).truncated)

    def test_invalid_facts(self):
        f = Flow(
            "x", 1, "q", q=task(first("lead"), "c"), c=choose("missing", "d", "q"), d=end()
        )
        self.assertIn("FR207", {x.code for x in f.analyze().findings})

    def test_race(self):
        self.assertEqual(race(2).analyze().completed, 3)

    def test_metrics(self):
        with TemporaryDirectory() as base:
            file = Path(base) / "test a?b#c"
            with Store(file) as db:
                Dispatch(db).pulse("a", 0)
                db.start("private", race(5), secret="hidden")
                metrics = dashboard(db, now=90)
                self.assertEqual(metrics["workers"][0]["stale"], 1)
                self.assertNotIn("hidden", json.dumps(metrics))
                meter = MagicMock()
                self.assertEqual(observe(db, now=90, meter=meter, tracer=MagicMock()), metrics)
                meter.create_gauge.assert_called()
            original = file.read_bytes()
            self.assertEqual(read_only(file, now=90), metrics)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["ops", str(file), "90"]), 0)
            self.assertEqual(file.read_bytes(), original)
            self.assertRaises(FileNotFoundError, read_only, Path(base) / "missing", now=0)

    def test_cli(self):
        with TemporaryDirectory() as base:
            p = Path(base) / "s.json"
            obj = {"flow": simple().document}
            p.write_text(json.dumps(obj))
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["audit", str(p)]), 0)
            self.assertEqual(json.loads(output.getvalue()), json.loads(json.dumps(audit(obj))))


class Policy(TestCase):
    def setUp(self):
        self.db = Store()
        self.addCleanup(self.db.close)
        self.rule = Review.candidates("a", "b").require(2).distinct_departments()
        self.org = Directory({"a": "red", "b": "red", "c": "blue"}, {"a": "b", "b": "c"})
        self.team = Team({"a": {"a", "b", "c"}, "b": {"a", "b", "c"}})
        self.desk = self.rule.desk(self.db, self.team, self.org, now=1)
        self.db.start("r", Flow("f", 1, "q", q=self.rule.node("d"), d=end()), requester="other")

    def test_chain(self):
        self.assertEqual(self.org.chain("a"), ("b", "c"))
        self.assertRaises(Conflict, Directory({}, {"a": "b", "b": "a"}).chain, "a")

    def test_diversity(self):
        self.desk.act("r", "vote", **(VOTE | {"seat": "a"}))
        self.assertFalse(self.desk.inbox("b", "b"))
        self.assertTrue(self.desk.inbox("c", "b"))
        self.assertIsNone(self.rule.suggest(self.desk, "r", "q", "a", ["a", "b"]))
        self.assertEqual(self.rule.suggest(self.desk, "r", "q", "b", ["a", "b", "c"]), "c")
        self.assertEqual(
            self.desk.act(
                "r", "vote", **(VOTE | {"actor": "c", "expected": 2, "seat": "b", "key": "two"})
            ).status,
            "completed",
        )

    def test_calendar(self):
        self.assertEqual(self.rule.due_in(1, escalate="boss").node("d")["timeout"], 36000)

    def test_dynamic(self):
        d = Review.candidates("a").desk(
            self.db, self.team, self.org, now=1, resolve=lambda seat, facts, org: org.chain("a")
        )
        self.assertFalse(d.inbox("a", "a"))
        self.assertEqual(self.rule.suggest(d, "r", "q", "a", ["b", "c"], load={"b": 5}), "c")

    def test_rooms(self):
        r = Rooms(self.db)
        self.assertTrue(r.viewroom(self.desk, "a", "a"))
        cmd = {"run": "r", "path": "q", "key": "k", "now": 1, "expected": 1, "seat": "a"}
        self.assertEqual(list(r.fieldroom(self.desk, "a", [cmd]))[0][1].revision, 2)
        rows = []
        self.assertEqual(r.ticketroom("r", lambda *x: rows.append(x)), 2)
        self.assertEqual(len(rows[-1][-1]), 1)
        self.assertEqual(r.ledgerroom("r", lambda *x: rows.append(x), after=1), 2)
        self.assertEqual(rows[-1][-1]["action"], "vote")

    def test_queue(self):
        rooms = Rooms(self.db)
        Dispatch(self.db, "mail").publish("letter", mail())
        seen = []
        self.assertTrue(rooms.mailroom(lambda **kw: seen.append(kw), clock=lambda: 1))
        self.assertEqual(seen[0]["idempotency_key"], ("letter", 1))
        self.assertIsNone(rooms.engineroom("bulk", seen.append, now=1))
        Dispatch(self.db, "bulk").publish("later", mail())
        job = rooms.engineroom("bulk", seen.append, now=1)
        self.assertEqual(seen[-1], job)
        self.db.settle(job, now=2, success=True)

    def test_delegation_cycle(self):
        command = {"run": "r", "path": "q", "seat": "a", "now": 2, "reason": "leave"}
        self.desk.act(action="assign", actor="a", expected=1, key="1", **command)
        self.desk.act(action="delegate", actor="a", to="b", expected=2, key="2", **command)
        self.assertRaises(
            Conflict,
            self.desk.act,
            action="delegate",
            actor="b",
            to="a",
            expected=3,
            key="3",
            **command,
        )
        self.assertFalse(self.desk.allowed("other", "vote", "r", "q", "other"))
        d = self.rule.desk(
            self.db, Team({"a": {"other"}}, exclude=(), supervisors={"admin"}), self.org, now=1
        )
        self.assertFalse(d.allowed("other", "vote", "r", "q", "a"))
        self.assertTrue(d.allowed("admin", "release", "r", "q", "a"))

    def test_upgrade_race(self):
        old = race(5)
        newer = Flow.load(old.document | {"version": 2})
        self.assertEqual(old.upgrade_to(newer).convert(old.start(), 1).due, 5)
        doc = newer.document
        doc["nodes"]["offer"]["routes"]["decline"] = "order"
        self.assertRaises(Conflict, old.upgrade_to(Flow.load(doc)).convert, old.start(), 1)

    def test_converge(self):
        f = Flow("x", 1, "q", q=events(yes="d", no="d"), d=end())
        self.assertEqual(f.analyze().completed, 1)
        self.assertEqual(Flow.from_bpmn(f.to_bpmn()).document, f.document)
        self.assertRaises(Conflict, f.apply, f.start(), "vote", path="q", now=1)

    def test_deadline_bounds(self):
        from flowroom import Calendar

        self.assertRaises(ValueError, Calendar().due, 0, hours=100000)

    def test_no_route(self):
        self.assertEqual(mail().analyze().completed, 1)

    def test_voter_cannot_claim_other_seat(self):
        self.db.send("r", "vote", **(VOTE | {"seat": "a"}))
        self.assertRaises(
            Conflict,
            self.db.send,
            "r",
            "assign",
            key="take",
            expected=2,
            path="q",
            seat="b",
            now=2,
            reason="cover",
            actor="a",
        )

    def test_working_hours_at_entry(self):
        from flowroom import Calendar, delay

        rule = Review.candidates("a")
        self.assertRaises(ValueError, rule.scheduled, "d", start=0)
        rule = rule.due_in(2, escalate="d")
        node = rule.scheduled("d", start=0, days=8)
        f = Flow("fixed", 1, "p", p=delay(60, "q"), q=node, d=end())
        for at in (0, 16 * 3600, 33 * 3600, 40 * 3600):
            s = f.apply(f.start(now=at), "tick", now=at + 60)
            self.assertEqual(s.due, Calendar().due(at + 60, hours=2))
        self.assertRaises(Conflict, f.to_bpmn)
        old = Flow("fixed", 1, "q", q=node, d=end())
        self.assertRaises(Conflict, old.start, now=900000)
        self.assertRaises(
            Conflict,
            Flow,
            "broken",
            1,
            "q",
            q=node | {"working": [[10, 20], [19, 40]]},
            d=end(),
        )
        new = Flow.load(old.document | {"version": 2})
        self.assertEqual(
            old.upgrade_to(new).deadlines("restart").convert(old.start(), 10 * 3600).due,
            12 * 3600,
        )

    def test_reverse_rewiring(self):
        def build(v, left, right):
            return Flow(
                "x", v, "start_here", start_here=choose("q", left, right), a=end(), b=end()
            )

        self.assertRaises(
            Conflict, build(1, "a", "b").upgrade_to(build(2, "b", "a")).reverse, version=3
        )

    def test_upgrade_diagnostic(self):
        f = self.db._lookup("f", 1)
        plan = f.upgrade_to(Flow.load(f.document | {"version": 2}))
        r = f.analyze(upgrade=plan, team=Team({"a": {"x"}, "b": {"x", "y"}}))
        self.assertIn("FR209", {x.code for x in r.findings})
        self.assertRaises(Conflict, simple().analyze, upgrade=plan)
        r = f.analyze(team=Team({"a": {"x"}, "b": {"x"}}))
        self.assertIn("FR210", {x.code for x in r.findings})

    def test_indirect_cycle(self):
        f = Flow("x", 1, "a", a=wait("reply", "b"), b=choose("reply", "a", "d"), d=end())
        self.assertEqual(
            {x.path for x in f.analyze(depth=4).findings if x.code == "FR203"}, {"a", "b"}
        )


class Bindings(TestCase):
    def test_policy_version(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from flowroom import BoundPreview

        def factory(domain, version):
            return lambda facts: {"facts": facts.copy(), "route": f"{domain}{version}"}

        bind = Mock(side_effect=factory)
        api = SimpleNamespace(
            definition=lambda domain, v: {"version": v}, roles=lambda d, r: [r]
        )
        b = BoundPreview(api, bind)
        for i in range(3):
            row = SimpleNamespace(
                domain="x",
                definition={"version": 1},
                state="pending",
                policy=1,
                decision=factory("x", 1)({"n": i}),
                votes={},
                pk=i,
                revision=1,
            )
            result = b.preview(row, workflow=2, policy=2)
            self.assertEqual(result["new"], ["x2"])
            self.assertEqual(result["decision"]["facts"]["n"], i)
        self.assertEqual(bind.call_count, 2)
        b.clear()
        b.decide("x", 1, {})
        self.assertEqual(bind.call_count, 3)
        self.assertRaises(ValueError, BoundPreview, api, bind, size=0)
