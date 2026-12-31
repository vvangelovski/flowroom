from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest import TestCase
from unittest.mock import patch

from flowroom import (
    Conflict,
    Cover,
    Directory,
    Fleet,
    Flow,
    Review,
    Store,
    Team,
    Worker,
    effect,
    end,
)
from hardening.model import AUTH, TRACES, Queue


class Serial(TestCase):
    def trace(self, script: str) -> None:
        oracle = Queue()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"
            with Store(path) as db:
                db.start(
                    "r", Flow("send", 1, "a", a=effect("send", "done", attempts=2), done=end())
                )
                members = [Fleet(db).join("worker-0", 0)]
            jobs: list[tuple[tuple[str, str], dict[str, Any]]] = []

            def step(op: str, now: int) -> str:
                member = members[-1]
                if op == "join":
                    members.append(fleet.join("worker-0", now))
                elif op == "stop":
                    with patch("flowroom.fleet.ThreadPoolExecutor") as pool:
                        pool.return_value.__enter__.return_value.map.side_effect = map
                        worker = Worker(
                            lambda: Store(path), {"send": lambda *_: None}, clock=lambda: now
                        )
                        worker.stop()
                        self.assertEqual(worker.run(once=True), 0)
                    return "idle"
                elif op == "drain":
                    fleet.drain("worker-0")
                elif op in ("pulse", "stale"):
                    r = fleet.pulse(members[0] if op == "stale" else member, now)
                    return str(r[0]) if r else "none"
                elif op == "take":
                    job = fleet.claim(member, {"send"}, now, lease=2)
                    if not job:
                        return "none"
                    self.assertEqual((job["run"], job["token"]), ("r", 1))
                    jobs.append((member, job))
                    return str(job["lease"])
                elif op == "retry":
                    db.send(
                        "r",
                        "retry",
                        path="a",
                        token=1,
                        now=now,
                        reason="ready",
                        key="retry",
                        expected=db.get("r").revision,
                    )
                else:
                    who, job = jobs[0 if op == "oldack" else -1]
                    try:
                        return str(
                            fleet.finish(who, job, now=now, success=op != "fail").revision
                        )
                    except Conflict:
                        return "conflict"
                return "ok"

            def check(db: Store) -> None:
                s = db.get("r")
                self.assertEqual(s, db.replay("r"))
                task = s.data["active"].get("a", {})
                _, beat, flag = Fleet(db, install=False).members()[0]
                self.assertEqual(
                    (s.revision, s.status, task.get("due"), task.get("lease"), beat, flag),
                    oracle.state(),
                )

            for item in script.split():
                op, now = item[:-1], int(item[-1])
                expected = oracle.step(op, now)
                with Store(path) as db:
                    fleet = Fleet(db, install=False)
                    self.assertEqual(step(op, now), expected, item)
                    check(db)
                with Store(path) as reopened:
                    check(reopened)

    def test_interleavings(self) -> None:
        for name, script in TRACES.items():
            with self.subTest(name=name):
                self.trace(script)

    def test_auth(self) -> None:
        review = Review.candidates("finance")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "auth.db"
            with Store(path) as db:
                db.start("r", Flow("approve", 1, "sign", sign=review.node("done"), done=end()))
            rev = 1
            for actor, action, now, at, result, owner in AUTH:
                team = Team(
                    {"finance": frozenset("AC" if at < 6 else "A")},
                    supervisors=frozenset("M"),
                    covers=(Cover("finance", "C", "D", 2, 4),),
                )
                with Store(path) as db:
                    desk = review.desk(db, team, Directory({}), now=1)
                    try:
                        receipt = desk.act(
                            "r",
                            action,
                            actor=actor,
                            path="sign",
                            seat="finance",
                            now=now,
                            authorize_at=at,
                            expected=2 if now == 2 else rev,
                            key=str(now),
                            reason="shift",
                            **(
                                {"to": "D" if actor == "A" else "A"}
                                if action == "delegate"
                                else {}
                            ),
                        )
                    except Conflict as exc:
                        self.assertEqual(str(exc), "Delegation cycle")
                        actual = "cycle"
                    except PermissionError:
                        actual = "denied"
                    else:
                        actual = "repeat" if receipt.revision == rev else "ok"
                    self.assertEqual(actual, result)
                    rev += int(result == "ok")
                    state = db.get("r")
                    self.assertEqual(state.revision, rev)
                    self.assertEqual(
                        state.data["active"].get("sign", {}).get("owners", {}).get("finance"),
                        owner,
                    )
                with Store(path) as db:
                    self.assertEqual(db.replay("r"), state)
            self.assertEqual(state.status, "completed")

    def test_missing_start(self) -> None:
        with Store() as db:
            first = db.start("r", Flow("send", 1, "a", a=effect("send", "done"), done=end()))
            self.assertEqual(db.replay("r"), first)
            db.db.execute(
                "UPDATE events SET cmd=? WHERE run=? AND revision=1",
                ('{"action":"tick","args":{"now":0},"expected":0}', "r"),
            )
            with self.assertRaisesRegex(Conflict, "Missing initial snapshot"):
                db.replay("r")
            self.assertEqual(db.get("r"), first)
