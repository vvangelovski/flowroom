from itertools import product

from flowroom import Conflict, Dispatch, Fleet, Flow, Store, effect, end

from .audit import scan
from .business import admitted, manual_control
from .check import compare, mutant, record


def chapter(num, n):
    blocks = [
        code
        for path, _, kind, code in scan()
        if path.startswith("docs/" + num + "-") and kind == "python"
    ][:n]
    compare(len(blocks), n)
    s = {}
    exec("\n".join(blocks), s)
    if num == "25":
        a, b = s["calls"]
        actual = (len(s["calls"]), a == b, b.revision)
    elif num == "32":
        a, b = s["sent"]
        actual = (a["token"] == b["token"], a["lease"] == b["lease"], s["done"].status)
    elif num == "33":
        actual = (
            s["second"].pending[0],
            s["second"].data["active"]["panel"]["need"],
            s["change"]["new"][0],
        )
    else:
        actual = tuple(s[k]["run"] for k in ("first", "second", "last"))
        mutant(actual, ("A", "B", "C"))
    compare(actual, manual_control(num))
    return num, n, actual


def trial(tenant, flow):
    with Store() as db:
        fleet = Fleet(db)
        for key, name, version, owner in [
            ("A", "book", 1, "east"),
            ("B", "book" if flow else "pay", 2, "east" if tenant else "west"),
        ]:
            f = Flow(name, version, "a", a=effect("send", "done"), done=end())
            Dispatch(db, key).publish(key, f)
            fleet.assign(key, owner)

        def claim(member, lane, now, versions=None):
            return fleet.claim(
                member,
                {"send"},
                now,
                lane=lane,
                lease=3,
                per_flow=1,
                per_tenant=1,
                versions=versions,
            )

        old = fleet.join("desk", 0)
        job = claim(old, "A", 0)
        compare(job["run"], "A")
        compare(claim(old, "B", 1, {("book", 1)}), None)
        before = claim(old, "B", 1)
        compare(bool(before), admitted(tenant, flow, 1))
        if tenant and not flow:
            mutant(bool(before), admitted(False, flow, 1))
        if before:
            fleet.finish(old, before, now=1, success=True)
        new = fleet.join("desk", 2)
        try:
            fleet.finish(old, job, now=2, success=True)
        except Conflict as exc:
            compare(str(exc), "Worker superseded")
        else:
            raise AssertionError("old generation settled")
        compare(claim(new, "A", 2), None)
        if not before:
            late = claim(new, "B", 3)
            compare(bool(late), admitted(tenant, flow, 3))
            fleet.finish(new, late, now=3, success=True)
        again = claim(new, "A", 3)
        compare(again["token"], job["token"])
        fleet.finish(new, again, now=3, success=True)
        compare([db.replay(key).status for key in "AB"], ["completed", "completed"])
        return tenant, flow, bool(before)


if __name__ == "__main__":
    record(
        "chapters", [chapter(num, n) for num, n in [("25", 5), ("32", 5), ("33", 6), ("41", 7)]]
    )
    record("fleet", [trial(t, f) for t, f in product((False, True), repeat=2)])
