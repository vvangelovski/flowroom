import unittest
from concurrent.futures import ThreadPoolExecutor
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from flowroom import (
    Conflict,
    Flow,
    Store,
    call,
    choose,
    delay,
    effect,
    end,
    everyone,
    first,
    parallel,
    quorum,
    task,
    wait,
)
from flowroom.samples import example
from flowroom.worker import serve, work_once


def simple():
    return Flow("unit", 1, "work", work=task(first("a", "b"), "done"), done=end())


class GraphTests(unittest.TestCase):
    def test_reject(self):
        for nodes in [
            {"a": delay(0, "b"), "b": end()},
            {"a": task(first("a"), "b", timeout=1), "b": end()},
            {"a": choose("flag", "a", "b"), "b": end()},
            {"a": delay(1, "a")},
            {"a": end(), "b": end()},
            {"a": delay(1, "missing")},
            {"a": effect("x", "b", attempts=0), "b": end()},
            {"a": parallel(then="b"), "b": end()},
            {"a": {"kind": "x"}},
        ]:
            with self.subTest(nodes=nodes), self.assertRaises(ValueError):
                Flow("f", 1, "a", **nodes)
        self.assertRaises(ValueError, example().start, high=1)
        self.assertRaises(ValueError, example().start)
        self.assertRaises(ValueError, quorum, 2, "a", "a")
        self.assertRaises(ValueError, example, "bad")

    def test_nested(self):
        parent = Flow(
            "parent",
            1,
            "both",
            both=parallel(
                first=simple(),
                second=Flow("wrap", 1, "run", run=call(simple(), "out"), out=end()),
                then="done",
            ),
            done=end(),
        )
        f = Flow.load(parent.document)
        for order in permutations(f.start().pending):
            s = f.start()
            for p in order:
                s = f.apply(s, "vote", path=p, seat="a", actor="a", now=1)
            self.assertEqual(s.status, "completed")
        self.assertEqual(f.topology["both"], ("done",))
        with self.assertRaises(TypeError):
            f.topology["a"] = ()
        self.assertIn("completed", s.explain())
        self.assertRaises(Conflict, f.apply, s, "cancel", now=2, reason="x")

    def test_batch(self):
        f = example()
        records = [{"high": bool(i % 2)} for i in range(30)]
        self.assertEqual(
            list(f.begin_many(records)), list(f.begin_many(records, workers=2, chunk_size=3))
        )
        self.assertRaises(Conflict, list, f.begin_many([], workers=0))
        self.assertEqual(f.after_votes("panel", {"audit"}), "panel")
        self.assertRaises(Conflict, f.after_votes, "panel", {"other"})

    def test_orders(self):
        for d in ("maintenance", "procurement"):
            f = example(d)
            for high in (True, False):
                initial = f.start(high=high)
                path = initial.pending[0]
                t = initial.data["active"][path]
                for seats in permutations(t["seats"], t["need"]):
                    s = initial
                    for seat in seats:
                        s = f.apply(s, "vote", path=path, seat=seat, actor=seat, now=1)
                    self.assertEqual(s.pending, ("sign",))
                    self.assertEqual(initial.revision, 1)
                    self.assertRaises(
                        Conflict, f.apply, s, "vote", path=path, seat=seat, actor=seat, now=2
                    )

    def test_loop(self):
        f = Flow(
            "loop",
            1,
            "ask",
            ask=wait("ok", "check"),
            check=choose("ok", "done", "ask"),
            done=end(),
        )
        s = f.start()
        s = f.apply(s, "signal", now=1, path="ask", event="ok", token=1, value=False)
        self.assertRaises(
            Conflict, f.apply, s, "signal", now=2, path="ask", event="ok", token=1, value=True
        )
        self.assertEqual(
            f.apply(s, "signal", now=2, path="ask", event="ok", token=2, value=True).status,
            "completed",
        )

    def test_timeout(self):
        f = example()
        s = f.start(now=1, high=True)
        self.assertRaises(Conflict, f.apply, s, "tick", now=86400)
        self.assertRaises(
            Conflict, f.apply, s, "vote", now=86401, path="panel", seat="audit", actor="a"
        )
        self.assertEqual(f.apply(s, "tick", now=86401).pending, ("escalate",))
        self.assertRaises(Conflict, f.apply, s, "cancel", now=0, reason="early")

    def test_replay_migrate(self):
        with Store() as db:
            f = example()
            db.start("x", f, high=True)
            db.start("x", f, high=True)
            self.assertRaises(Conflict, db.start, "x", f, high=False)
            s = db.send(
                "x",
                "vote",
                key="a",
                expected=1,
                now=1,
                path="panel",
                seat="safety",
                actor="one",
            )
            self.assertRaises(
                Conflict,
                db.send,
                "x",
                "vote",
                key="b",
                expected=2,
                now=2,
                path="panel",
                seat="audit",
                actor="one",
            )
            self.assertEqual(db.inbox("safety"), [])
            self.assertEqual(db.inbox("audit"), [("x", "panel", 86400)])
            new = Flow(f.name, 2, "work", work=task(everyone("supervisor"), "done"), done=end())
            self.assertEqual(f.preview(s, new, "work")["reset"], {"safety": "one"})
            db.register(new)
            moved = db.send(
                "x",
                "migrate",
                expected=2,
                key="move",
                now=2,
                path="work",
                version=2,
                reason="new policy",
            )
            self.assertEqual(db.replay("x"), moved)
            self.assertEqual(moved.pending, ("work",))
            self.assertRaises(Conflict, db.register, Flow(f.name, 2, "done", done=end()))
            self.assertRaises(
                Conflict, db.send, "x", "cancel", expected=2, now=2, key="old", reason="x"
            )
            self.assertEqual(len(db.history("x")), 3)
            self.assertRaises(KeyError, db.get, "unknown")

    def test_races(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "db"
            with Store(path) as db:
                db.start("x", simple())
            gate = Barrier(2)

            def vote(seat):
                with Store(path) as conn:
                    gate.wait(timeout=5)
                    try:
                        conn.send(
                            "x",
                            "vote",
                            path="work",
                            seat=seat,
                            actor=seat,
                            now=1,
                            key=seat,
                            expected=1,
                        )
                    except Conflict:
                        return False
                    return True

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(sum(pool.map(vote, "ab")), 1)
            with Store(path) as db:
                self.assertEqual(db.replay("x").status, "completed")

    def test_compensation(self):
        f = Flow(
            "effects",
            1,
            "a",
            a=effect("one", "b", undo="undo_one"),
            b=effect("two", "hold", undo="undo_two"),
            hold=wait("go", "done"),
            done=end(),
        )
        with Store() as db:
            db.start("x", f)
            for name in ("one", "two"):
                a = db.claim(0, seconds=5)
                self.assertEqual(a["name"], name)
                self.assertIsNone(db.claim(0))
                s = db.settle(a, now=0, success=True)
                self.assertEqual(s, db.settle(a, now=1, success=True))
                self.assertRaises(Conflict, db.settle, a, now=1, success=False)
            db.send("x", "cancel", key="stop", expected=s.revision, reason="returned", now=1)
            for name in ("undo_two", "undo_one"):
                a = db.claim(2)
                self.assertEqual(a["name"], name)
                db.settle(a, now=2, success=True)
            self.assertEqual(db.replay("x").status, "cancelled")

    def test_worker(self):
        with Store() as db:
            f = Flow(
                "jobs", 1, "reserve", reserve=effect("reserve", "done", attempts=2), done=end()
            )
            db.start("a", f)
            db.start("b", Flow("timer", 1, "pause", pause=delay(2, "done"), done=end()))
            self.assertEqual(db.due(1), ["a"])
            self.assertEqual(db.sweep(2, limit=1), ["b"])
            self.assertEqual(db.sweep(2), [])
            a = db.claim(2, seconds=1)
            b = db.claim(3)
            self.assertEqual(a["token"], b["token"])
            self.assertRaises(Conflict, db.settle, a, now=3, success=True)
            self.assertRaises(
                Conflict, db.send, "a", "cancel", now=3, key="c", expected=3, reason="x"
            )
            db.settle(b, now=3, success=False)
            self.assertIsNone(db.claim(3))
            self.assertRaises(KeyError, work_once, db, {}, clock=lambda: 4)
            self.assertEqual(db.get("a").status, "blocked")
            db.send(
                "a",
                "retry",
                path="reserve",
                token=a["token"],
                reason="fixed",
                expected=db.get("a").revision,
                key="r",
                now=5,
            )
            seen = []
            serve(
                db,
                {"reserve": lambda run, token: seen.append((run, token))},
                clock=lambda: 5,
                stop=lambda: bool(seen),
                on_error=self.fail,
            )
            self.assertFalse(work_once(db, {}, clock=lambda: 6))
            self.assertEqual(db.replay("a").status, "completed")

    def test_wrong_definition(self):
        a = simple()
        b = Flow("unit", 1, "done", done=end())
        self.assertRaises(Conflict, b.apply, a.start(), "cancel", reason="invalid", now=0)

    def test_failed_write_rolls_back(self):
        import sqlite3

        with Store() as db:
            initial = db.start("y", simple())
            db.db.execute(
                "CREATE TRIGGER abort_update BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'stop'); END"
            )
            with self.assertRaises(sqlite3.IntegrityError):
                db.send(
                    "y", "vote", key="v", expected=1, now=1, path="work", actor="a", seat="a"
                )
            self.assertEqual(db.replay("y"), initial)
            self.assertEqual(len(db.inbox("a")), 1)

    def test_independent_worker_claims(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "db"
            with Store(path) as db:
                db.start("x", Flow("reserve", 1, "a", a=effect("book", "end"), end=end()))
            gate = Barrier(2)

            def claim(_):
                with Store(path) as conn:
                    gate.wait(timeout=5)
                    return conn.claim(0)

            with ThreadPoolExecutor(max_workers=2) as pool:
                wins = [x for x in pool.map(claim, range(2)) if x]
            self.assertEqual(len(wins), 1)
            with Store(path) as db:
                db.settle(wins[0], success=True, now=1)
                self.assertEqual(db.replay("x").status, "completed")
