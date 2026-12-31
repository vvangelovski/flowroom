"""Adversarial fixtures. SQL edits here represent deliberate loss or damage."""

import json
from dataclasses import replace
from hashlib import sha256
from tempfile import TemporaryDirectory

import ledgerroom as lr
import storeroom.core as sr

from flowroom import Conflict, Store

from .checks import fixture, raises, raw, scan
from .host import tx
from .oracle import DOC, EVENT, FACTS, classify


def retries() -> None:
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        with Store(lab.flow) as db:
            for now in (1, 2):
                job = db.claim(now)
                assert job
                s = db.settle(job, now=now, success=False)
                assert db.settle(job, now=now, success=False) == s
        with Store(lab.flow) as db:
            assert db.replay("r").status == "blocked" and db.claim(5) is None
        with raises(sr.Unverified):
            lab.repair(5)
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        lab.publish()
        before = raw(lab)
        with raises(PermissionError):
            lab.repair(1, allowed=False)
        assert before == raw(lab) and scan(lab) == "append"
        with Store(lab.flow) as db:
            db.send("r", "cancel", now=2, key="stop", expected=1, reason="withdrawn")
        with raises(sr.Unverified):
            lab.repair(3)
        assert scan(lab) == "quarantine" and lab.rows() == [DOC]
        note = lr.Event(
            "east",
            "review",
            1,
            "resolve-r1",
            "hold",
            '{"request":"r1","operator":"M","reason":"withdrawn"}',
        )
        assert lab.log.append(note) == lab.log.append(note)
        with raises(lr.Collision):
            lab.log.append(replace(note, body="{}"))
        assert lab.log.read("east", "review") == (note,)
        assert not lab.log.read("east", "case-7")
    print("retries: exhausted blocked, denied unchanged, cancelled orphan held with audit")


def reconcile() -> None:
    faults = [
        ("document lost", "delete from docs"),
        ("wrong actor", "update docs set actor='B'"),
        ("wrong tenant", "update docs set tenant='west'"),
        ("digest", "update docs set digest='bad'"),
        ("changed source", "update docs set source=1"),
        ("event rollback", "delete from events"),
        ("wrong event tenant", "update events set tenant='west'"),
        ("event gap", "update events set n=2"),
        ("wrong body", "update events set body='{}'"),
        (
            "duplicate content",
            "insert into events select tenant,stream,2,'other',kind,body from events",
        ),
    ]
    for name, sql in faults:
        with TemporaryDirectory() as folder:
            lab = fixture(folder)
            assert lab.repair(1) == "done"
            snapshot = raw(lab)
            assert scan(lab) == "visible"
            with tx(lab.art if "docs" in sql else lab.log.path, True) as db:
                db.execute(sql)
            broken = raw(lab)
            assert broken != snapshot and scan(lab) == "quarantine", name
            for t in (3, 4):
                with raises(sr.Unverified):
                    lab.repair(t)
                assert raw(lab) == broken
            if name == "event gap":
                with raises(lr.Conflict):
                    lab.log.append(lr.Event("east", "case-7", 3, "late", "test", "{}"))
    assert classify("completed", FACTS, [DOC], [EVENT, EVENT]) == "quarantine"
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        lab.publish()
        e = lab.event()
        lab.log.append(e)
        lab.publish("r2", b"beta", 1)
        other = replace(
            e,
            revision=2,
            event_id="r3",
            body=json.dumps(dict(EVENT[5], digest=sha256(b"gamma").hexdigest())),
        )
        lab.log.append(other)
        assert lab.rows()[1][3] == "r2" and lab.log.read("east", "case-7")[1].event_id == "r3"
        assert lab.rows()[0] == DOC and lab.publish() == 1
        with raises(sr.Unverified):
            lab.repair(1)
        assert scan(lab) == "quarantine"
        with tx(lab.art, True) as db:
            db.execute("delete from docs where n=1")
        with raises(sr.Unverified):
            lab.publish()
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        lab.publish()
        e = lab.event()
        lab.log.append(e)
        with tx(lab.art, True) as db:
            db.execute("delete from docs")
        assert scan(lab) == "quarantine"
        with raises(sr.Unverified):
            lab.repair(1)
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        assert lab.repair(1) == "done"
        with tx(lab.flow, True) as db:
            db.execute("delete from events where revision=2")
        with raises(Conflict):
            scan(lab)
    print(
        "reconciliation: ten faults held twice, split winners, missing pin and workflow gap rejected"
    )


def rollback() -> None:
    from shutil import copyfile

    from .oracle import BODY

    wrong = (*EVENT[:5], BODY | {"expected": False})
    assert classify("completed", FACTS, [DOC], [wrong]) == "quarantine"
    assert classify("completed", FACTS | {"expected": False}, [DOC], [EVENT]) == "quarantine"
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        backup = lab.art.with_suffix(".before")
        copyfile(lab.art, backup)
        lab.repair(1)
        assert scan(lab) == "visible"
        old = lab.log.read("east", "case-7")
        copyfile(backup, lab.art)
        assert scan(lab) == "quarantine"
        with raises(sr.Unverified):
            lab.repair(2)
        assert lab.publish(data=b"beta") == 1
        with raises(lr.Collision):
            lab.log.append(lab.event())
        assert lab.log.read("east", "case-7") == old
        with raises(sr.Unverified):
            lab.repair(3)
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        backup = lab.flow.with_suffix(".before")
        copyfile(lab.flow, backup)
        stale = raw(lab)
        lab.repair(1)
        intact = raw(lab)[1:]
        assert stale[1:] != intact and scan(lab) == "visible"
        copyfile(backup, lab.flow)
        assert scan(lab) == "settle"
        assert lab.repair(3) == "done" and raw(lab)[1:] == intact and scan(lab) == "visible"
    print(
        "rollback: type mutant denied, raw r1 reused after restore, surviving event collides, intent replay safe"
    )


def window() -> None:
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        with Store(lab.flow) as db:
            job = db.claim(1, seconds=2)
            assert job
            lab.publish()
            e = lab.event()
            lab.log.append(e)
            lab.guard()
            checked = lab.log.read("east", "case-7")
            assert checked == (e,)
            with tx(lab.log.path, True) as journal:
                journal.execute("delete from events")
            done = db.settle(job, now=2, success=True)
            assert done.status == "completed"
            # A cached positive answer would now be wrong.
            assert checked and scan(lab) == "quarantine"
            with raises(sr.Unverified):
                lab.guard()
    print(
        "last-check mutant: loss before settlement accepted by workflow, live reader quarantines"
    )
