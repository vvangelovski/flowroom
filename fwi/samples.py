import json
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

import ledgerroom as lr

from flowroom import Conflict, Fleet, Flow, Store
from flowroom.samples import example

from .checks import raises
from .host import Lab
from .oracle import DOC, EVENT


def scenario(domain: str, mode: str, factory: Callable[[str], Flow] = example) -> None:
    seats = (
        ("safety", "quality", "manager")
        if domain == "maintenance"
        else ("finance", "director", "buyer")
    )
    with TemporaryDirectory() as folder:
        lab = Lab(Path(folder))
        lab.journals()
        with Store(lab.flow) as db:
            db.start(
                "r",
                factory(domain),
                high=True,
                tenant="east",
                request="r1",
                artifact="case-7",
                text="alpha",
                actor="A",
                expected=0,
            )
            for i, seat in enumerate(seats, 1):
                db.send(
                    "r",
                    "vote",
                    key=seat,
                    now=i,
                    expected=i,
                    seat=seat,
                    path="panel" if i < 3 else "sign",
                    actor=str(i),
                )
            assert db.replay("r").pending == ("reserve",)
            if mode == "cancel":
                db.send("r", "cancel", key="stop", now=4, expected=4, reason="withdrawn")
                assert db.claim(5) is None and not lab.rows()
                assert db.replay("r").status == "cancelled"
                return
            fleet = Fleet(db)
            member = fleet.join("w", 4)
            job = fleet.claim(member, {"reserve"}, 4, lease=2)
            assert job
            if mode == "replace":
                new = fleet.join("w", 5)
                with raises(Conflict):
                    fleet.finish(member, job, now=5, success=True)
                renewed = fleet.claim(new, {"reserve"}, 6, lease=2)
                assert (
                    renewed
                    and job["token"] == renewed["token"]
                    and job["lease"] != renewed["lease"]
                )
                member, job = new, renewed
            lab.publish()
            event = lab.event()
            if mode != "gap":
                lab.log.append(event)
            else:
                assert not lab.log.read("east", "case-7") and db.replay("r").pending == (
                    "reserve",
                )
        with Store(lab.flow) as db:
            fleet = Fleet(db, install=False)
            if mode in ("gap", "restart"):
                assert db.replay("r").pending == ("reserve",)
                fresh = fleet.claim(member, {"reserve"}, 6, lease=2)
                assert fresh and fresh["token"] == job["token"]
                job = fresh
            if mode in ("gap", "restart", "duplicate"):
                assert lab.publish() == 1
                assert lab.log.append(event) == event
            assert lab.rows() == [DOC] and lab.log.read("east", "case-7") == (event,)
            assert (
                event.tenant,
                event.stream,
                event.revision,
                event.event_id,
                event.kind,
                json.loads(event.body),
            ) == EVENT
            now = 7 if mode in ("replace", "gap", "restart") else 5
            waiting = fleet.finish(member, job, now=now, success=True)
            if mode == "duplicate":
                assert fleet.finish(member, job, now=now, success=True) == waiting
            assert waiting.pending == ("response",)
            if mode == "undo":
                db.send(
                    "r",
                    "cancel",
                    expected=waiting.revision,
                    key="stop",
                    now=6,
                    reason="returned",
                )
                undo = db.claim(7)
                assert undo and undo["name"] == "release"
                db.settle(undo, now=7, success=False)
                assert db.claim(7) is None
            else:
                db.send(
                    "r",
                    "signal",
                    expected=waiting.revision,
                    key="reply",
                    now=8,
                    path="response",
                    event="confirmed",
                    token=waiting.data["active"]["response"]["token"],
                    value=True,
                )
        with Store(lab.flow) as db:
            if mode == "undo":
                assert db.replay("r").status == "compensating"
                retry = db.claim(8)
                assert undo and retry and retry["token"] == undo["token"]
                release = lr.Event("east", "case-7", 2, "undo-r1", "released", '{"pin":1}')
                assert lab.log.append(release) == lab.log.append(release)
                done = db.settle(retry, now=8, success=True)
                assert db.settle(retry, now=9, success=True) == done
                assert lab.log.read("east", "case-7") == (event, release)
                assert db.replay("r").status == "cancelled"
            else:
                assert db.get("r") == db.replay("r") and db.get("r").status == "completed"
            assert lab.rows() == [DOC]


def scenarios() -> None:
    for domain in ("maintenance", "procurement"):
        for mode in ("happy", "gap", "duplicate", "replace", "restart", "cancel", "undo"):
            scenario(domain, mode)
            print(domain, mode, "cancelled" if mode in ("cancel", "undo") else "completed")
