import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from flowroom import (
    Conflict,
    Fleet,
    Flow,
    Store,
    Team,
    Worker,
    always_requires,
    choose,
    compensation_is_complete,
    deadlines_are_reachable,
    effect,
    end,
    eventually_completes,
    first,
    never_self_approves,
    quorum,
    task,
)
from flowroom.cli import main
from flowroom.inspectors import inspect_model
from flowroom.samples import example
from flowroom.verification import mandatory


def approval(v=1, path="review"):
    return Flow("order", v, path, **{path: task(first("a"), "done"), "done": end()})


def delivery():
    return Flow("ship", 1, "box", box=effect("pack", "done"), done=end())


class Checks(TestCase):
    def test_structural(self):
        f = approval()
        rules = [always_requires("review"), eventually_completes(), compensation_is_complete()]
        r = f.verify(rules)
        r.assert_valid()
        self.assertFalse(mandatory(f, "x/y"))
        self.assertFalse(r.diff(r))
        with self.assertRaises(Conflict):
            r.results[0].pytest()
        other = f.verify([deadlines_are_reachable(), never_self_approves()])
        self.assertEqual(len(r.diff(other)), 5)
        self.assertEqual([v.status for v in other.results], ["violated"] * 2)
        for v in other.results:
            compile(v.pytest(), "generated", "exec")
        with self.assertRaises(AssertionError):
            other.assert_valid()
        f.verify([never_self_approves()], team=Team({"a": frozenset(["Ada"])})).assert_valid()
        self.assertEqual(
            delivery().verify([compensation_is_complete()]).results[0].status, "violated"
        )
        self.assertEqual(
            f.verify([eventually_completes()], team=Team({})).results[0].status, "violated"
        )

    def test_limits(self):
        f = example()
        rule = always_requires("panel")
        self.assertEqual(f.verify([rule], limit=1).results[0].status, "inconclusive")
        self.assertEqual(
            f.verify([eventually_completes()], limit=1).results[0].status, "inconclusive"
        )
        self.assertEqual(f.verify([rule]).results[0].status, "violated")
        self.assertEqual(
            approval().verify([never_self_approves()], cases=[{}]).results[0].status, "bounded"
        )
        with self.assertRaises(Conflict):
            f.verify([])

    def test_rollout(self):
        f = approval()
        plan = f.upgrade_to(approval(2, "new"))
        self.assertEqual(plan.suggestions(), {"review": "new"})
        plan = plan.rename("review", "new")
        with Store() as db:
            for k in "abc":
                db.start(k, f)
            self.assertEqual(plan.shadow(db, "a")["changes"], [])
            self.assertEqual(len(list(plan.rehearse(db, now=0, limit=1))), 3)

            def open_job(reason="tested"):
                return plan.rollout(db, job="test", reason=reason, canary=1)

            j = open_job()
            self.assertEqual(j.status(), open_job().status())
            with self.assertRaises(Conflict):
                open_job("changed")
            with self.assertRaises(Conflict):
                j.promote()
            self.assertEqual(j.step(now=1, accept=lambda *a: False).problem, "a")
            j.resume(run="a", expected=1, now=1)
            self.assertEqual(j.step(now=1).phase, "review")
            self.assertEqual(j.step(now=1).phase, "review")
            j.promote()
            for k in "bc":
                db.send(
                    k, "vote", path="review", actor="Ada", seat="a", expected=1, key="v", now=2
                )
                self.assertEqual(j.step(now=2).problem, k)
                with self.assertRaises(Conflict):
                    j.exclude(run=k, expected=1, reason="closed")
                j.exclude(run=k, expected=2, reason="closed")
            self.assertEqual(j.status().phase, "done")
            self.assertEqual(j.exclusions(), [("b", 2, "closed"), ("c", 2, "closed")])
            self.assertEqual(db.get("a"), db.replay("a"))
            self.assertEqual(plan.shadow(db, "a")["revision"], 2)

    def test_shadow(self):
        f = approval()
        p = f.upgrade_to(approval(2, "new"))
        with Store() as db:
            db.start("a", f)
            self.assertEqual(p.shadow(db, "a")["changes"], [1])
            self.assertEqual(
                p.rollout(db, job="bad", reason="test").step(now=1).phase, "paused"
            )
            c = db.case("a")
            args = {"path": "review", "actor": "Ada", "seat": "a"}
            self.assertIsNone(c.why_not("vote", **args))
            self.assertTrue(c.why_not("vote", **(args | {"seat": "bogus"})))
            self.assertIn("review", c.explain())
            s = c.fork().simulate(approver="Ada", seat="a", path="review")
            self.assertEqual(s.state.status, "completed")
            self.assertEqual(db.get("a").revision, 1)
            db.send("a", "vote", **args, expected=1, key="v", now=1)
            self.assertIn("conflict", p.shadow(db, "a"))
            self.assertEqual(p.rename("review", "new").shadow(db, "a")["changes"], [])
            self.assertNotIn("conflict", p.rename("review", "new").shadow(db, "a"))

    def test_fairness(self):
        with Store() as db:
            fleet = Fleet(db)
            f = delivery()
            for k in "abc":
                db.start(k, f)
                fleet.assign(k, "A" if k != "c" else "B")
            m = fleet.join("box", 1)
            self.assertIsNone(fleet.claim(m, {}, 1))
            self.assertIsNone(fleet.claim(m, {"pack"}, 1, versions=set()))
            a = fleet.claim(m, {"pack"}, 1)
            self.assertEqual(a["run"], "a")
            with self.assertRaises(Conflict):
                fleet.assign("a", "B")
            self.assertIsNone(fleet.claim(m, {"pack"}, 1, per_flow=1))
            self.assertEqual(fleet.claim(m, {"pack"}, 1)["run"], "c")
            self.assertIsNone(fleet.claim(m, {"pack"}, 1, per_tenant=1))
            fleet.drain("box")
            self.assertIsNone(fleet.claim(m, {"pack"}, 1))
            new = fleet.join("box", 2)
            self.assertIsNone(fleet.claim(m, {"pack"}, 2))
            with self.assertRaises(Conflict):
                fleet.finish(m, a, now=2, success=True)
            with self.assertRaisesRegex(Conflict, "Wrong worker"):
                fleet.finish(new, a, now=2, success=True)
            self.assertEqual(fleet.members(), [("box", 2, 0)])
            self.assertEqual(fleet.claim(new, {"pack"}, 2)["run"], "b")

    def test_worker(self):
        with TemporaryDirectory() as root:

            def factory():
                return Store(Path(root) / "s.db")

            with factory() as db:
                db.start("a", delivery())
            meter = MagicMock()
            w = Worker(
                factory,
                {"pack": lambda *a: None},
                concurrency=2,
                queues=("other", "default"),
                meter=meter,
                tracer=MagicMock(),
                clock=lambda: 1,
            )
            self.assertEqual(w.run(once=True), 1)
            meter.create_counter.return_value.add.assert_called_once()
            with factory() as db:
                self.assertEqual(db.replay("a").status, "completed")
                db.start("b", delivery())
            errors = []
            w = Worker(factory, {"pack": lambda *a: 1 / 0}, clock=lambda: 2)
            w.run(once=True, on_error=errors.append)
            self.assertIsInstance(errors[0], ZeroDivisionError)
            with factory() as db:
                db.start("c", delivery())
            with self.assertRaises(ZeroDivisionError):
                w.run(once=True)
            w = Worker(factory, {"pack": lambda *a: None}, clock=lambda: 2)
            with patch.object(w.stopping, "wait", side_effect=lambda *a: w.stop()):
                w.run()

    def test_cli(self):
        with TemporaryDirectory() as root, redirect_stdout(StringIO()) as out:
            file = Path(root) / "f.json"
            file.write_text(json.dumps(approval().document))
            self.assertEqual(main(["describe", str(file)]), 0)
            self.assertIn("review", out.getvalue())
            self.assertEqual(main(["verify", str(file)]), 1)
            self.assertTrue(inspect_model(approval().document)["tests"])
            file.write_text(json.dumps({"flow": approval().document, "facts": {}, "steps": []}))
            with patch(
                "sys.stdin",
                StringIO(
                    'bad\n{"action":"vote","seat":"a","actor":"A","now":0,"path":"review"}\nundo\nquit\n'
                ),
            ):
                self.assertEqual(main(["shell", str(file)]), 0)
            self.assertIn("completed", out.getvalue())


class Matrix(TestCase):
    """Check the required vote against the explicit successful paths."""


def gate_test(width, need, mode):
    def check(self):
        seats = tuple(f"seat{i}" for i in range(width))
        nodes = {"review": task(quorum(need, *seats), "done"), "done": end()}
        start = "review"
        if mode == "bypass":
            start = "route"
            nodes[start] = choose("high", "review", "done")
        if mode == "timeout":
            nodes["review"].update(timeout=2, expired="done")
        if mode == "retry":
            nodes["review"].update(timeout=2, expired="review")
        flow = Flow("gate", 1, start, **nodes)
        verdict = flow.verify([always_requires("review")], limit=60, depth=5).results[0]
        self.assertEqual(
            verdict.status, "violated" if mode in ("timeout", "bypass") else "proven"
        )
        state = flow.start(high=True)
        for i in range(need):
            self.assertEqual(state.status, "running")
            state = flow.apply(state, "vote", path="review", now=1, seat=seats[i], actor=str(i))
        self.assertEqual(state.status, "completed")

    return check


for width in range(1, 10):
    for need in range(1, width + 1):
        for mode in ("normal", "retry", "timeout", "bypass"):
            setattr(Matrix, f"test_{mode}_{width}_{need}", gate_test(width, need, mode))


class EdgeCases(TestCase):
    def test_policies(self):
        import importlib

        from flowroom import Calendar, compare, wait

        importlib.import_module("flowroom.__main__")
        self.assertEqual(Calendar().windows(64800, days=1), [])
        with self.assertRaises(TypeError):
            compare(MagicMock(), MagicMock(), {})
        team = Team({"a": frozenset(["Ana"])}, separate=False)
        with Store() as db:
            db.start("r", approval())
            self.assertTrue(team.queue(db, "Ana", now=0))
        teamflow = Flow(
            "go",
            1,
            "a",
            a=task(first("a"), "w"),
            w=wait("end", "d", timeout=3, expired="d"),
            d=end(),
        )
        report = teamflow.verify([deadlines_are_reachable()], team=team)
        self.assertEqual(report.results[0].status, "violated")
        timed = Flow("go", 1, "w", w=wait("end", "d", timeout=3, expired="d"), d=end())
        timed.verify([deadlines_are_reachable()]).assert_valid()
        self.assertEqual(
            timed.apply(timed.start(), "signal", event="end", now=1, path="w", token=1).status,
            "completed",
        )
        self.assertFalse(approval().upgrade_to(approval(2)).suggestions())

    def test_unrouted(self):
        from flowroom.storage import archive, restore

        with Store() as a, Store() as b:
            initial = a.start("a", approval())
            file = StringIO()
            archive(a, "a", file)
            file.seek(0)
            self.assertEqual(restore(b, file), initial)
            with patch.object(b, "_ready", return_value=["a"]):
                self.assertEqual(b.sweep(0), [])

    def test_budget(self):
        from flowroom import Scenario

        f = Flow("busy", 1, "q", q=task(first("a"), "d", timeout=1, expired="q"), d=end())
        with self.assertRaisesRegex(Conflict, "budget"):
            Scenario(f).given().advance(days=1)

    def test_workers_wait(self):
        import threading

        from flowroom.dispatch import pool
        from flowroom.worker import serve

        with Store() as db:
            serve(db, {}, idle=0, stop=iter([False, True]).__next__, on_error=self.fail)
        event = threading.Event()
        with patch("flowroom.dispatch.Dispatch.work", side_effect=lambda *a, **k: event.set()):
            pool(Store, {}, workers=1, stop=event, on_error=self.fail)

    def test_busy(self):
        with Store() as db:
            db.start("a", delivery())
            job = db.claim(0)
            states = iter([db.get("a"), db.history("a")[0][2]] * 8)
            with (
                patch.object(db, "send", side_effect=Conflict),
                patch.object(db, "get", side_effect=states),
                self.assertRaisesRegex(Conflict, "Concurrent"),
            ):
                db.settle(job, success=True, now=1)


class Regression(TestCase):
    def test_first_visible_page(self):
        from flowroom import Desk

        with Store() as db:
            for key in ("a", "b", "c", "d"):
                db.start(key, approval())
            desk = Desk(db, lambda actor, action, run, path, seat: run != "a")
            self.assertEqual([x[0] for x in desk.inbox("Jo", "a", limit=2)], ["b", "c"])

    def test_untimed_human_only(self):
        from flowroom import analyze

        f = Flow("watch", 1, "q", q=task(first("buyer"), "d"), d=end())
        self.assertEqual([x.path for x in analyze(f).findings if x.code == "FR201"], ["q"])


class Encoding(TestCase):
    def test_plain_fallback(self):
        from flowroom.storage import expand, pack

        model = approval()
        simple = model.start()
        self.assertEqual(expand(pack(simple)), simple._json)
        self.assertTrue(pack(simple).startswith("!1"))
        ready = delivery().start()
        self.assertEqual(pack(ready), ready._json)
        details = model.start(urgent=True)
        self.assertEqual(pack(details), details._json)
        with self.assertRaises(ValueError):
            expand("!1[]")

    def test_archive(self):
        from flowroom.storage import expand_history, pack

        with Store() as db:
            start = db.start("a", approval())
            for sql in ("UPDATE events SET body=?", "UPDATE runs SET body=?"):
                db.db.execute(sql, (pack(start),))
            db.db.execute("DELETE FROM gauges")
            db._backfill()
            self.assertEqual(db.replay("a"), start)
            expand_history(db, "a")
            self.assertEqual(db.db.execute("SELECT body FROM runs").fetchone()[0], start._json)


class Adaptive(TestCase):
    def test_opt_in_binding(self):
        from types import SimpleNamespace

        from flowroom.planner import PreviewBatch

        calls = []

        def bind(domain, version):
            calls.append((domain, version))
            return lambda facts: {"n": facts["n"], "version": version}

        api = SimpleNamespace(roles=None, definition=lambda domain, v: {"version": v})
        adaptive = PreviewBatch(api, bind=bind)
        for i in range(200):
            output = adaptive.decide("orders", 1, {"n": i})
            self.assertEqual(output, {"version": 1, "n": i})
        self.assertFalse(adaptive.enabled)
        self.assertEqual(calls, [("orders", 1)])
        self.assertEqual(adaptive.decide("orders", 2, {"n": 1})["version"], 2)
        self.assertEqual(len(calls), 2)
