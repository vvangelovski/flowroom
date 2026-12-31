import subprocess
import sys
from tempfile import TemporaryDirectory

import storeroom.core as sr

from flowroom import Conflict, Fleet, Store

from .checks import fixture, raises, raw, scan
from .host import Lab


def command(lab: Lab, op: str, now: int) -> list[str]:
    return [sys.executable, "-B", "-S", "-m", "fwi.child", str(lab.flow.parent), op, str(now)]


def child(lab: Lab, op: str, t: int, exit_code: int = 0) -> str:
    with subprocess.Popen(command(lab, op, t), stdout=subprocess.PIPE, text=True) as p:
        result = p.communicate(timeout=9)[0].strip()
        assert p.returncode == exit_code, (op, p.returncode)
        return result


def pair(lab: Lab, x: str, y: str) -> list[str]:
    workers = [
        subprocess.Popen(
            command(lab, "+" + op, 3), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        for op in (x, y)
    ]
    for p in workers:
        assert p.stdout and p.stdout.readline().strip() == "ready"
    for p in workers:
        assert p.stdin
        p.stdin.write("go\n")
        p.stdin.flush()
    results = []
    for p in workers:
        with p:
            results.append(p.communicate(timeout=9)[0].strip())
            assert p.returncode == 0
    return sorted(results)


def crashes() -> None:
    for op, phase in [
        ("before", "publish"),
        ("published", "append"),
        ("mid", "append"),
        ("appended", "settle"),
        ("checked", "settle"),
        ("advanced", "visible"),
    ]:
        with TemporaryDirectory() as folder:
            lab = fixture(folder)
            child(lab, op, 1, 73)
            assert child(lab, "check", 2) == scan(lab) == phase
            if phase != "visible":
                assert lab.repair(2) == "busy"
            if op == "published":
                child(lab, "appended", 3, 73)
                assert scan(lab) == "settle"
            assert child(lab, "repair", 5) == "done"
            before = raw(lab)
            assert child(lab, "repair", 6) == "done"
            assert raw(lab) == before and scan(lab) == "visible"
            print("cut", op, phase, "visible stable", len(before[0]))


def workers() -> None:
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        assert pair(lab, "claim", "claim") == ["claim", "none"]
        with Store(lab.flow) as db:
            assert db.claim(4) is None
            new = db.claim(5)
            assert new and new["lease"] == 3
            # Losing host cannot prevent a stale publisher from making this write.
            lab.publish()
            assert scan(lab) == "append"
            with raises(Conflict):
                db.settle(new | {"lease": 2}, now=5, success=True)
            assert lab.publish() == 1
            lab.log.append(lab.event())
            db.settle(new, now=5, success=True)
            assert scan(lab) == "visible"
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        with Store(lab.flow) as db:
            fleet = Fleet(db)
            old = fleet.join("slot", 0)
            job = fleet.claim(old, {"save"}, 1, lease=2)
            assert job
            new_member = fleet.join("slot", 2)
            assert fleet.pulse(old, 3) is None
            with raises(Conflict):
                fleet.finish(old, job, now=2, success=True)
            assert fleet.claim(new_member, {"save"}, 2) is None
        assert lab.repair(3) == "done" and scan(lab) == "visible"
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        lab.publish()
        lab.log.append(lab.event())
        assert pair(lab, "beta", "gamma") == ["stale", "won"]
        assert [(r[3], r[6]) for r in lab.rows()[1:]] in [[("r2", b"beta")], [("r3", b"gamma")]]
        assert lab.publish() == 1
        assert pair(lab, "r2", "r3") == ["stale", "won"]
        assert [e.revision for e in lab.log.read("east", "case-7")] == [1, 2]
        with raises(sr.Unverified):
            lab.guard()
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        child(lab, "published", 1, 73)
        assert pair(lab, "repair", "repair") in (["busy", "done"], ["done", "done"])
        assert scan(lab) == "visible"
        assert len(raw(lab)[0]) == 4
    print("races: single lease, stale fenced, one CAS winner per journal, repairers converge")
