"""Small public reproducer for the chapter 29 delegation-chain contract."""

from flowroom import Conflict, Directory, Flow, Review, Store, Team, end

from .policy import return_rule
from .search import exact


def trial(mode: str) -> dict:
    review = Review.candidates("finance")
    people = Team({"finance": frozenset("AB")}, supervisors=frozenset({"M"}))
    v1 = Flow("order", 1, "review", review=review.node("done"), done=end())
    with Store() as db:
        db.start("p", v1)

        def act(actor, op, target=None):
            state = db.get("p")
            n = state.revision
            desk = review.desk(db, people, Directory({}), now=n)
            return desk.act(
                "p",
                op,
                path=state.pending[0],
                seat="finance",
                actor=actor,
                reason="shift",
                key=str(n),
                expected=n,
                now=n,
                **({"to": target} if target else {}),
            )

        act("A", "assign")
        original = act("A", "delegate", "B")
        if mode in ("same", "rename"):
            path = "panel" if mode == "rename" else "review"
            v2 = Flow("order", 2, path, **{path: review.node("done"), "done": end()})
            plan = v1.upgrade_to(v2)
            if mode == "rename":
                plan = plan.rename("review", "panel")
            plan.apply(db, "p", key="upgrade", expected=3, now=3, reason="v2")
        if mode == "release":
            act("M", "release")
            act("B", "assign")
        before = db.replay("p")
        node = before.pending[0]
        task = before.data["active"][node]
        exact(task["owners"], {"finance": "B"})
        exact(task["token"], original.data["active"]["review"]["token"])
        try:
            act("B", "delegate", "A")
            actual = "accepted"
        except Conflict as exc:
            actual = str(exc)
        after = db.replay("p")
        expected = return_rule(mode == "release")
        if mode != "rename":
            exact(actual, expected)
        return {
            "variant": mode,
            "token": task["token"],
            "before": before.revision,
            "after": after.revision,
            "owner": after.data["active"][node]["owners"]["finance"],
            "expected": expected,
            "actual": actual,
        }


def run():
    return [trial(mode) for mode in ("plain", "same", "rename", "release")]


if __name__ == "__main__":
    print(run())
