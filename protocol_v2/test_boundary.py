"""Model controls and an optional public Flowroom boundary, no peer imports."""

from collections.abc import Callable
from dataclasses import dataclass
from importlib.util import find_spec
from itertools import permutations
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from typing import TypedDict
from unittest import TestCase, skipUnless

from .visibility import Decision, evaluate

R = {"tenant": "east", "op": "r1", "revision": 1, "pin": "alpha"}


@dataclass(frozen=True)
class Request:
    key: str
    actor: str
    expected: int
    kind: str


type History = tuple[Request, ...]


def project(log: History, tip: int | None) -> Decision:
    return evaluate(
        R,
        [{"seq": n, "kind": r.kind, "receipt": R} for n, r in enumerate(log, 1)],
        tip,
        "alpha",
    )


class Authority:
    """One trusted serial actor holding the full immutable command prefix outside a replica."""

    def __init__(self) -> None:
        self.log: History = ()

    def submit(self, r: Request) -> int:
        # Fixed east/r1. Authentication is a host assumption.
        if r.actor not in ("A", "B") or type(r.expected) is not int:
            raise PermissionError
        for seq, old in enumerate(self.log, 1):
            if old.key == r.key:
                if old != r:
                    raise ValueError("identity conflict")
                return seq
        if r.expected != len(self.log) or (r.expected, r.kind) not in (
            (0, "settle"),
            (1, "compensate"),
        ):
            raise ValueError("stale or invalid transition")
        self.log += (r,)
        return len(self.log)

    def fresh_read(self, replica: History) -> Decision:
        # Compare and sample in one model turn. There is no write path from a verdict.
        if (
            any(type(r.expected) is not int for r in replica)
            or replica != self.log[: len(replica)]
        ):
            return False, "conflict"
        return project(replica, len(self.log))


S = Request("issue", "A", 0, "settle")
C = Request("undo", "B", 1, "compensate")


class Boundaries(TestCase):
    def test_race_and_retries(self) -> None:
        for first, second in permutations((C, Request("other", "A", 1, "compensate"))):
            host = Authority()
            host.submit(S)
            self.assertEqual(host.submit(first), 2)
            for bad in (
                second,
                Request("issue", "B", 0, "settle"),
                Request("again", "A", 2, "settle"),
            ):
                with self.assertRaises(ValueError):
                    host.submit(bad)
            with self.assertRaises(PermissionError):
                host.submit(Request("issue", "outsider", 0, "settle"))
            self.assertEqual(host.submit(S), 1)
            self.assertEqual(host.submit(first), 2)
            self.assertEqual(host.log, (S, first))
            self.assertEqual(host.fresh_read(host.log), (True, "reversed"))

    def test_equal_height_spoof(self) -> None:
        host = Authority()
        host.submit(S)
        fork = (Request("forged", "outsider", 0, "settle"),)
        self.assertEqual(project(fork, 1), (True, "active"))
        self.assertEqual(host.fresh_read(fork), (False, "conflict"))
        self.assertEqual(host.fresh_read((S,)), (True, "active"))

    def test_replica_integer_alias(self) -> None:
        host = Authority()
        host.submit(S)
        forged = Request(S.key, S.actor, False, S.kind)
        with self.assertRaises(PermissionError):
            host.submit(forged)
        self.assertEqual(host.fresh_read((forged,)), (False, "conflict"))
        self.assertEqual(host.fresh_read((S,)), (True, "active"))
        host.submit(C)
        fake_undo = Request(C.key, C.actor, True, C.kind)
        self.assertEqual(host.fresh_read((S, fake_undo)), (False, "conflict"))
        self.assertEqual(host.fresh_read((S, C)), (True, "reversed"))

    def test_restore_and_check_use_gap(self) -> None:
        host = Authority()
        host.submit(S)
        cached = host.log
        old = host.fresh_read(cached)
        host.submit(C)
        self.assertEqual(old, (True, "active"))
        self.assertEqual(project(cached, len(cached)), old)
        self.assertEqual(host.fresh_read(cached), (True, "unknown"))
        self.assertEqual(host.fresh_read(host.log), (True, "reversed"))


@skipUnless(find_spec("flowroom") is not None, "native Flowroom package unavailable")
class Native(TestCase):
    def test_reopened_compensation(self) -> None:
        from flowroom import Conflict, Flow, Store, effect, end, wait

        # Public Store construction and history are unannotated.
        open_store: Callable[[Path], Store] = Store

        class Command(TypedDict):
            action: str
            args: dict[str, str]

        def observations(store: Store) -> History:
            history: Callable[[str], list[tuple[object, Command, object]]] = store.history
            # Only successful acknowledgements belong to this projection.
            kinds = {"save": S, "~undo": C}
            return tuple(
                kinds[cmd["args"]["path"]]
                for _, cmd, _ in history("r1")
                if cmd["action"] == "ack"
            )

        flow = Flow(
            "pin",
            1,
            "save",
            save=effect("publish", "hold", undo="release"),
            hold=wait("finish", "done"),
            done=end(),
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "flow.db"
            with open_store(path) as db:
                db.start("r1", flow, tenant="east", pin="alpha")
                job = db.claim(1)
                assert job
                self.assertEqual(job["name"], "publish")
                original = db.settle(job, now=1, success=True)
                self.assertEqual(original.pending, ("hold",))
                self.assertEqual(db.replay("r1"), original)
                self.assertEqual(observations(db), (S,))
                self.assertEqual(project(observations(db), 1), (True, "active"))
            old = Path(folder) / "restored.db"
            copyfile(path, old)
            with open_store(path) as db:
                pending = db.send(
                    "r1",
                    "cancel",
                    key="stop",
                    expected=original.revision,
                    now=2,
                    reason="withdrawn",
                )
                self.assertEqual(pending.status, "compensating")
                # The host must suppress activity during an outstanding reversal.
                self.assertEqual(project(observations(db), None), (True, "unknown"))
            with open_store(path) as db:
                undo = db.claim(3)
                assert undo
                self.assertEqual(undo["name"], "release")
                cancelled = db.settle(undo, now=3, success=True)
                self.assertEqual(cancelled.status, "cancelled")
            with open_store(path) as db:
                before = db.history("r1")
                self.assertEqual(db.settle(job, now=4, success=True), original)
                self.assertEqual(db.settle(undo, now=4, success=True), cancelled)
                with self.assertRaises(Conflict):
                    db.settle(job, now=4, success=False)
                self.assertIsNone(db.claim(5))
                self.assertEqual(db.history("r1"), before)
                self.assertEqual(db.replay("r1"), cancelled)
                self.assertEqual(observations(db), (S, C))
                self.assertEqual(project(observations(db), 2), (True, "reversed"))
            with open_store(old) as restored:
                self.assertEqual(restored.replay("r1"), original)
                self.assertEqual(project(observations(restored), 2), (True, "unknown"))
