import unittest

from flowroom import (
    Conflict,
    Flow,
    Store,
    Team,
    choose,
    delay,
    end,
    first,
    minimize,
    quorum,
    task,
)


def gate(v=1, role="finance"):
    return Flow("pay", v, "review", review=task(first(role), "done"), done=end())


class Features(unittest.TestCase):
    def test_rules(self):
        f = gate()
        q = f.verify()
        q.requires("review").requires(
            "review"
        ).requires_compensation().completes().explore().assert_valid()
        self.assertEqual(q.rules, ())
        q.forbids_self_approval().explore(
            team=Team({"finance": frozenset(["Jo"])})
        ).assert_valid()
        self.assertEqual(q.requires_deadlines().explore().results[0].status, "violated")
        for n in [-1, True, 0, 2.1]:
            with self.assertRaises(Conflict):
                q.limits_duration(seconds=n)
        f = Flow("long", 1, "a", a=delay(3, "end"), end=end())
        self.assertEqual(
            f.verify().limits_duration(seconds=2).explore().results[0].status, "violated"
        )
        f.verify().limits_duration(seconds=3).explore().assert_valid(allow_bounded=True)

    def test_minimal(self):
        f = Flow("orders", 1, "a", a=choose("high", "q", "d"), q=task(first("a"), "d"), d=end())
        result = f.verify().requires("q").explore(cases=[{"high": False, "unused": 1}])
        reduced = minimize(f, result.results[0])
        self.assertEqual(reduced.scenario["facts"], {"high": False})
        self.assertEqual(len(result.results[0].scenario["facts"]), 2)
        with self.assertRaises(Conflict):
            minimize(gate(), reduced)
        self.assertEqual(
            minimize(
                gate(), gate().verify().forbids_self_approval().explore().results[0]
            ).scenario["facts"],
            {"requester": "requester"},
        )

    def test_delta(self):
        model = gate()
        with Store() as db:
            db.start("one", model)
            db.send(
                "one",
                "vote",
                expected=1,
                key="ok",
                now=1,
                seat="finance",
                actor="Ada",
                path="review",
            )
            match = model.compare(gate(2))
            self.assertEqual(match.changed(), ())
            match.replay(db, ["one"]).assert_no_approval_regressions()
            with self.assertRaises(Conflict):
                match.replay(db, []).assert_no_approval_regressions()
            broken = model.compare(gate(2, "legal"))
            self.assertEqual(broken.changed(), ("review",))
            delta = broken.replay(db, ["one"])
            self.assertEqual(delta.changes[0].revision, 1)
            with self.assertRaises(AssertionError):
                delta.assert_no_approval_regressions()
            with self.assertRaises(Conflict):
                gate(2).compare(model).replay(db, ["one"])

    def test_invalid(self):
        with self.assertRaises(Conflict):
            gate().compile(cache_size=-1)
        with self.assertRaises(Conflict):
            gate().compile(cache_size=4).start(now=True)
        with self.assertRaises(Conflict):
            gate().compile().after_votes("review", {"no"})
        with self.assertRaises(Conflict):
            gate().verify(now=0)
        with Store() as db:
            original = gate()
            db.start("a", original)
            target = Flow(
                "pay", 2, "a", a=choose("missing", "q", "d"), q=task(first("a"), "d"), d=end()
            )
            self.assertTrue(original.compare(target).replay(db, ["a"]).changes)

    def test_rejected_vote(self):
        f = Flow("order", 1, "q", q=task(first("a"), "d"), d=end())
        g = Flow(
            "order",
            2,
            "q",
            q=task(first("a"), "route"),
            route=choose("new", "d", "x"),
            d=end(),
            x=end(),
        )
        with Store() as db:
            db.start("a", f)
            db.send("a", "vote", actor="A", seat="a", path="q", expected=1, key="v", now=1)
            self.assertEqual(f.compare(g).replay(db, ["a"]).changes[0].revision, 2)


class Differential(unittest.TestCase):
    """Compare transitions against the uncached interpreter and an independent threshold."""


def case(width, need, reverse, cache):
    def check(self):
        seats = tuple(f"s{i}" for i in range(width))
        order = seats[::-1] if reverse else seats
        f = Flow("gate", 1, "q", q=task(quorum(need, *seats), "d"), d=end())
        c = f.compile(cache_size=cache)
        a = f.start(payload=[width])
        b = c.start(payload=[width])
        b.data["facts"]["payload"].clear()
        self.assertEqual(a, c.start(payload=[width]))
        done = set()
        for i, seat in enumerate(order[:need]):
            args = {"path": "q", "actor": seat, "seat": seat, "now": i}
            a = f.apply(a, "vote", **args)
            b = c.apply(b, "vote", **args)
            self.assertEqual(a, b)
            done.add(seat)
            self.assertEqual(c.after_votes("q", done), "d" if i + 1 >= need else "q")
            self.assertEqual(a.status, "completed" if len(done) >= need else "running")
        c.clear()

    return check


for width in range(1, 12):
    for need in range(1, width + 1):
        for reverse in (False, True):
            for cache in (0, 2):
                setattr(
                    Differential,
                    f"test_gate_{width}_{need}_{reverse}_{cache}",
                    case(width, need, reverse, cache),
                )


class AssignmentTests(unittest.TestCase):
    def test_hall(self):
        from flowroom.analysis import capacity

        self.assertEqual(capacity({"a": {"Jo", "Kai"}, "b": {"Kai"}}), 2)
        self.assertEqual(capacity({"a": {"Jo"}, "b": {"Jo"}, "c": {"Sam", "Kai"}}), 2)
        team = Team(
            {"a": frozenset({"Jo"}), "b": frozenset({"Jo"}), "c": frozenset({"Sam", "Kai"})}
        )
        f = Flow("gate", 1, "q", q=task(quorum(3, "a", "b", "c"), "d"), d=end())
        result = f.analyze(team=team)
        self.assertTrue(
            any(x.code == "FR210" and x.scenario["steps"] == [] for x in result.findings)
        )

    def test_feasible_assignment(self):
        team = Team({"a": frozenset({"Jo"}), "b": frozenset({"Kai"})})
        f = Flow("gate", 1, "q", q=task(quorum(2, "a", "b"), "d"), d=end())
        self.assertFalse(any(x.code == "FR210" for x in f.analyze(team=team).findings))
