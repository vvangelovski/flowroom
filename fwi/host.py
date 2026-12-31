"""Small host-owned SQLite journals. Never use as production backends."""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from typing import Any

from ledgerroom import Capabilities, Collision, Conflict, Event
from storeroom.core import Document, Unverified

from flowroom import Flow, Store, effect, end


@contextmanager
def tx(path: Path, write: bool = False) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db


class Journal:
    capabilities = Capabilities(True, False)

    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self, tenant: str, stream: str) -> tuple[Event, ...]:
        with tx(self.path) as db:
            return tuple(
                Event(*r)
                for r in db.execute(
                    "select * from events where tenant=? and stream=? order by n",
                    (tenant, stream),
                )
            )

    def append(self, event: Event, *, mid: bool = False) -> Event:
        with tx(self.path, True) as db:
            row = db.execute(
                "select * from events where tenant=? and id=?", (event.tenant, event.event_id)
            ).fetchone()
            if row:
                if Event(*row) != event:
                    raise Collision(event.event_id)
                return event
            nums = [
                r[0]
                for r in db.execute(
                    "select n from events where tenant=? and stream=? order by n",
                    (event.tenant, event.stream),
                )
            ]
            if event.revision != len(nums) + 1 or nums != list(range(1, event.revision)):
                raise Conflict(event.stream)
            db.execute(
                "insert into events values(?,?,?,?,?,?)",
                (
                    event.tenant,
                    event.stream,
                    event.revision,
                    event.event_id,
                    event.kind,
                    event.body,
                ),
            )
            if mid:
                os._exit(73)
            return event


class Lab:
    def __init__(self, root: Path) -> None:
        self.flow = root / "workflow.db"
        self.art = root / "art.db"
        self.log = Journal(root / "events.db")

    def journals(self) -> None:
        with tx(self.art, True) as db:
            db.execute(
                "create table docs(tenant,key,n,id,actor,source,data,digest,primary key(tenant,key,n),unique(tenant,key,id))"
            )
        with tx(self.log.path, True) as db:
            db.execute(
                "create table events(tenant,stream,n,id,kind,body,primary key(tenant,id),unique(tenant,stream,n))"
            )

    def init(self) -> None:
        self.journals()
        with Store(self.flow) as db:
            db.start(
                "r",
                Flow("upload", 1, "put", put=effect("save", "done", attempts=2), done=end()),
                tenant="east",
                key_name="case-7",
                request="r1",
                actor="A",
                text="alpha",
                expected=0,
                source=None,
            )

    def facts(self) -> dict[str, Any]:
        with Store(self.flow) as db:
            f: dict[str, Any] = db.replay("r").data["facts"]
        f["key"] = f.pop("key_name")
        return f

    def rows(self) -> list[tuple[Any, ...]]:
        with tx(self.art) as db:
            return list(db.execute("select * from docs order by tenant,key,n"))

    def publish(
        self,
        request: str = "r1",
        data: bytes = b"alpha",
        expected: int = 0,
        *,
        actor: str = "A",
        tenant: str = "east",
        source: int | None = None,
    ) -> int:
        with tx(self.art, True) as db:
            doc = Document(tenant, "case-7")
            for n, r, a, s, b, d in db.execute(
                "select n,id,actor,source,data,digest from docs where tenant=? and key='case-7' order by n",
                (tenant,),
            ):
                if n != doc.head + 1 or sha256(b).hexdigest() != d:
                    raise Unverified("history")
                if r == request and a != actor:
                    raise PermissionError("actor changed")
                if s is None:
                    doc, _ = doc.publish(b, request=r, expected=n - 1)
                else:
                    doc, _ = doc.restore(s, request=r, expected=n - 1)
                if doc.read(n) != b:
                    raise Unverified("source")
            if source is None:
                new, number = doc.publish(data, request=request, expected=expected)
            else:
                new, number = doc.restore(source, request=request, expected=expected)
            if new.head != doc.head:
                payload = new.read(number)
                db.execute(
                    "insert into docs values(?,?,?,?,?,?,?,?)",
                    (
                        tenant,
                        "case-7",
                        number,
                        request,
                        actor,
                        source,
                        payload,
                        sha256(payload).hexdigest(),
                    ),
                )
            return number

    def event(self) -> Event:
        tenant, key, n, r, a, s, b, d = self.rows()[0]
        return Event(
            tenant,
            key,
            n,
            r,
            "published",
            json.dumps(
                {"actor": a, "digest": d, "size": len(b), "source": s, "expected": n - 1}
            ),
        )

    def guard(self, *, allowed: bool = True) -> None:
        f = self.facts()
        if not allowed or (f["tenant"], f["actor"]) != ("east", "A"):
            raise PermissionError
        data = f["text"].encode()
        target = (
            f["tenant"],
            f["key"],
            1,
            f["request"],
            f["actor"],
            f["source"],
            data,
            sha256(data).hexdigest(),
        )
        rows = self.rows()
        history = self.log.read(f["tenant"], f["key"])
        if rows and rows != [target] or history and (not rows or history != (self.event(),)):
            raise Unverified("receipt mismatch")
        with Store(self.flow) as db:
            status = db.get("r").status
        if status not in ("running", "completed") or status == "completed" and not history:
            raise Unverified("unsafe state")

    def repair(self, now: int, cut: str = "", allowed: bool = True) -> str:
        self.guard(allowed=allowed)
        with Store(self.flow) as db:
            if db.get("r").status == "completed":
                return "done"
            job = db.claim(now, seconds=2)
            if not job:
                return "busy"
            stop(cut, "before")
            f = self.facts()
            self.publish(
                f["request"],
                f["text"].encode(),
                f["expected"],
                actor=f["actor"],
                tenant=f["tenant"],
                source=f["source"],
            )
            stop(cut, "published")
            self.log.append(self.event(), mid=cut == "mid")
            stop(cut, "appended")
            self.guard()
            if self.log.read("east", "case-7") != (self.event(),):
                raise Unverified("missing append")
            stop(cut, "checked")
            db.settle(job, now=now, success=True)
            stop(cut, "advanced")
            return "done"


def stop(cut: str, point: str) -> None:
    if cut == point:
        os._exit(73)
