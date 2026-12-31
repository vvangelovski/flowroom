"""Small positive and mutation controls, independent of production."""

import unittest

from .graphs import Panel, Rule, dependencies
from .search import exact, explore


class Checker(unittest.TestCase):
    def test_shortest(self):
        edges = {0: [("step", 1), ("finish", 2)], 1: [("again", 1), ("finish", 2)], 2: []}
        g = explore(
            0, edges.__getitem__, lambda s: "completed" if s == 2 else None, states=3, depth=3
        )
        self.assertEqual(g.report()["shortest"], ("finish",))
        self.assertEqual(g.cycle(), (("step",), ("again",)))
        self.assertFalse(g.trapped())
        self.assertIsNone(g.report()["deadlock"])

    def test_open_frontier(self):
        for states, depth in [(1, 3), (4, 0)]:
            report = explore(
                "ab",
                dependencies("a"),
                lambda s: "completed" if not s else None,
                states=states,
                depth=depth,
            ).report()
            self.assertEqual(report["completion"], "unknown")
            self.assertIsNone(report["deadlock"])
            self.assertIsNone(report["trapped"])

    def test_mutations(self):
        r = Rule("a", "b", (False, False), ("A", "A", "B"), 2, True)
        partial = dict(r.choices(Panel()))["xA"]
        exact(list(r.choices(partial)), [])
        with self.assertRaises(AssertionError):
            exact(list(r.choices(partial, False)), [])
        exact(list(dependencies("")("ab")), [])
        with self.assertRaises(AssertionError):
            exact(list(dependencies("a")("ab")), [])

    def test_hall_trap(self):
        r = Rule("done", "b", (True, False), ("AB", "A", "B"), 2, True)
        g = explore(
            Panel(),
            r.choices,
            lambda s: "completed" if s.node == "done" else None,
            states=8,
            depth=3,
        )
        self.assertEqual(g.report()["deadlock"], ("xA",))
        self.assertEqual(g.report()["shortest"], ("xB", "yA"))

    def test_compensation_mutant(self):
        from .effects import Order

        hold = Order("hold", 0, None)
        self.assertEqual(dict(hold.edges())["cancel"].stage, "release")
        with self.assertRaises(AssertionError):
            exact(dict(hold.edges(False))["cancel"].stage, "release")

    def test_expired_delegation(self):
        from .policy import Case

        s = Case(owner="D", clock=3)
        exact("vote-D" in dict(s.edges(True, False)), False)
        with self.assertRaises(AssertionError):
            exact("vote-D" in dict(s.edges(True, False, late=True)), False)
        self.assertIn("vote-A", dict(Case(clock=3).edges(False, False)))

    def test_closed(self):
        from .graphs import replies

        g = explore(
            True,
            replies((False, True)),
            lambda s: None if s else "completed",
            states=2,
            depth=2,
        )
        self.assertIsNone(g.cycle(closed_only=True))
        self.assertIsNotNone(g.cycle())
        mutant = explore(True, replies((False,)), lambda s: None, states=2, depth=2)
        with self.assertRaises(AssertionError):
            exact(mutant.cycle(closed_only=True), g.cycle(closed_only=True))
        edges = {0: [("r", 0), ("exit", 1)], 1: []}
        stuck = explore(0, edges.__getitem__, lambda s: None, states=2, depth=2)
        self.assertEqual(stuck.trapped(), {0, 1})
        self.assertIsNone(stuck.cycle(closed_only=True))
