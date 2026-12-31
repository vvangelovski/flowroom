from unittest import TestCase

from flowroom import Conflict, Directory, Flow, Review, Store, Team, end


class Lineage(TestCase):
    def check_chain(self, paths, release=False):
        review = Review.candidates("finance")
        people = Team({"finance": frozenset("AB")}, supervisors=frozenset({"M"}))

        def definition(version, path):
            return Flow("order", version, path, **{path: review.node("done"), "done": end()})

        with Store() as db:
            flow = definition(1, "x")
            db.start("p", flow)

            def act(actor, action, **args):
                state = db.get("p")
                n = state.revision
                desk = review.desk(db, people, Directory({}), now=n)
                return desk.act(
                    "p",
                    action,
                    actor=actor,
                    path=state.pending[0],
                    seat="finance",
                    key=str(n),
                    now=n,
                    expected=n,
                    reason="shift",
                    **args,
                )

            act("A", "assign")
            act("A", "delegate", to="B")
            for version, path in enumerate(paths, 2):
                new = definition(version, path)
                plan = flow.upgrade_to(new)
                if flow.start_at != path:
                    plan = plan.rename(flow.start_at, path)
                n = db.get("p").revision
                plan.apply(db, "p", key=str(n), expected=n, now=n, reason="move")
                flow = new
            if release:
                act("M", "release")
                act("B", "assign")
                act("B", "delegate", to="A")
                self.assertEqual(
                    db.replay("p").data["active"][flow.start_at]["owners"], {"finance": "A"}
                )
            else:
                before = db.replay("p")
                with self.assertRaisesRegex(Conflict, "Delegation cycle"):
                    act("B", "delegate", to="A")
                self.assertEqual(db.replay("p"), before)

    def test_preserved_activation(self):
        for paths in [(), ("x",), ("y",), ("y", "x")]:
            with self.subTest(paths=paths):
                self.check_chain(paths)

    def test_release_after_rename(self):
        self.check_chain(("y",), release=True)
