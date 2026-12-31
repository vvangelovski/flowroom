"""Contract checks shared by the fresh-process runner."""

import json
import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest import TestCase

import ledgerroom as lr
import storeroom.core as sr

from flowroom import Store

from .host import Lab, tx
from .oracle import DOC, EVENT, FACTS, classify

raises = TestCase().assertRaises


def fixture(folder: str) -> Lab:
    lab = Lab(Path(folder))
    lab.init()
    return lab


def scan(lab: Lab) -> str:
    with Store(lab.flow) as db:
        state = db.replay("r")
        assert state == db.get("r")
    with tx(lab.log.path) as db2:
        events = [
            (*r[:5], json.loads(r[5])) for r in db2.execute("select * from events order by n")
        ]
    return classify(state.status, lab.facts(), lab.rows(), events)


def raw(lab: Lab) -> tuple[Any, ...]:
    with Store(lab.flow) as db:
        return db.history("r"), lab.rows(), lab.log.read("east", "case-7")


def parity(log: lr.Store, e: lr.Event) -> None:
    assert not log.read("east", "case-7")
    with raises(lr.Conflict):
        log.append(replace(e, revision=2, event_id="next"))
    assert not log.read("east", "case-7")
    assert log.append(e) == log.append(e) == e
    with raises(lr.Collision):
        log.append(replace(e, body=e.body.replace('"actor":"A"', '"actor":"B"')))
    for changed in [replace(e, body="{}"), replace(e, stream="other"), replace(e, revision=2)]:
        with raises(lr.Collision):
            log.append(changed)
    for n in (1, 3):
        with raises(lr.Conflict):
            log.append(replace(e, revision=n, event_id="next"))
    west = replace(e, tenant="west", body="{}")
    other = replace(e, stream="other", event_id="alt")
    for x in (west, other):
        assert log.append(x) == x and log.read(x.tenant, x.stream) == (x,)
    second = replace(e, event_id="next", revision=2)
    assert log.append(second) == second
    assert log.append(e) == e and log.read(e.tenant, e.stream) == (e, second)


def peers() -> None:
    root = Path(os.environ["FLOWROOM_PEERS"])
    assert Path(sr.__file__).resolve() == root / "fwi-store/storeroom/core/__init__.py"
    assert Path(lr.__file__).resolve() == root / "fwi-ledger/ledgerroom/__init__.py"
    empty = sr.Document("east", "case-7")
    a, pin = empty.publish(b"alpha", request="r1", expected=0)
    b, _ = a.publish(b"beta", request="r2", expected=1)
    c, _ = a.publish(b"gamma", request="r3", expected=1)
    assert b.read(2) != c.read(2) and b.head == c.head == 2
    assert empty.head == 0 and a.head == pin == 1 and b.read(pin) == b"alpha"
    assert sr.matches_content(b.read(pin), size=5, digest=DOC[-1])
    restored, n = b.restore(pin, request="restore", expected=2)
    assert n == 3 and restored.read(3) == b"alpha" and list(restored.history()) == [3, 2, 1]
    assert restored.publish(b"alpha", request="r1", expected=0) == (restored, 1)
    assert restored.restore(1, request="restore", expected=2) == (restored, 3)
    with raises(sr.Conflict):
        restored.publish(b"alpha", request="restore", expected=2)
    with raises(sr.Conflict):
        restored.restore(3, request="restore", expected=2)
    with raises(LookupError):
        sr.Document("west", "case-7").read(1)
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        assert lab.facts() == FACTS and lab.publish() == lab.publish() == 1
        assert lab.rows() == [DOC]
        with raises(sr.Conflict):
            lab.publish(data=b"beta")
        with raises(sr.Conflict):
            lab.publish("r2", b"beta", 0)
        with raises(PermissionError):
            lab.publish(actor="B")
        e = lab.event()
        assert e == lr.Event(*EVENT[:5], json.dumps(EVENT[5]))
        memory: Callable[[], lr.Store] = lr.MemoryStore
        parity(memory(), e)
        parity(lab.log, e)
        assert Lab(Path(folder)).log.read("east", "case-7")[0] == e
        assert lab.publish("r2", b"beta", 1) == 2
        assert lab.publish("restore", expected=2, source=1) == 3
        assert lab.publish() == 1
        with raises(sr.Conflict):
            lab.publish("r1", expected=3)
        assert lab.publish("r1", b"west", tenant="west") == 1
        assert lab.rows()[0] == DOC and lab.rows()[-1][6] == b"west"
        with tx(lab.art, True) as db:
            db.execute("update docs set data=? where tenant='east' and n=1", (b"ALPHA",))
        with raises(sr.Unverified):
            lab.publish()
        assert not sr.matches_content(b"ALPHA", size=5, digest=DOC[-1])
    print(
        "peers: pinned origins, divergent value forks, restore, corruption, MemoryStore/SQLite parity"
    )


def visibility() -> None:
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        assert scan(lab) == "publish"
        with Store(lab.flow) as db:
            job = db.claim(0)
            assert job
            db.settle(job, now=1, success=True)
        assert scan(lab) == "quarantine"
        with raises(sr.Unverified):
            lab.repair(2)
    with TemporaryDirectory() as folder:
        lab = fixture(folder)
        assert lab.repair(1) == "done" and scan(lab) == "visible"
        before = raw(lab)
        assert lab.repair(2) == "done" and before == raw(lab)
    print("visibility: early ack quarantined, guarded fixed point")
