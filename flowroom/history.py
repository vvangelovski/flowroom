"""Read-only historical views. A fork has no store or external dispatch."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .store import Store
from dataclasses import dataclass

from .graph import Flow, Snapshot, positive, require
from .storage import decode


@dataclass(frozen=True, slots=True)
class Sandbox:
    flow: Flow
    state: Snapshot

    def simulate(self, *, approver: str, seat: str, path: str, now=None) -> Sandbox:
        return self.send(
            "vote",
            path=path,
            seat=seat,
            actor=approver,
            now=self.state.data["clock"] if now is None else now,
        )

    def send(self, action: str, **args) -> Sandbox:
        return Sandbox(self.flow, self.flow.apply(self.state, action, **args))


@dataclass(frozen=True, slots=True)
class Case:
    store: Store
    run: str

    def at(self, *, revision: int) -> Snapshot:
        require(positive(revision), "Invalid revision")
        row = self.store.db.execute(
            "SELECT body FROM events WHERE run=? AND revision=?", (self.run, revision)
        ).fetchone()
        if not row:
            raise KeyError((self.run, revision))
        return decode(self.store, self.run, row[0])

    def explain(self, revision: int | None = None) -> str:
        return self.fork(revision).state.explain()

    def why_not(self, action: str, *, revision: int | None = None, **args) -> str | None:
        branch = self.fork(revision)
        args.setdefault("now", branch.state.data["clock"])
        try:
            branch.send(action, **args)
        except (ValueError, KeyError) as exc:
            return str(exc)
        return None

    def fork(self, revision: int | None = None) -> Sandbox:
        if revision is None:
            revision = self.store.get(self.run).revision
        s = self.at(revision=revision)
        d = s.data
        return Sandbox(self.store._lookup(d["name"], d["version"]), s)

    def timeline(self, after: int = 0, limit: int = 100):
        require(
            positive(limit) and limit <= 1000 and type(after) is int and after >= 0,
            "Invalid page",
        )
        import json

        return [
            (rev, json.loads(cmd), decode(self.store, self.run, body))
            for rev, cmd, body in self.store.db.execute(
                "SELECT revision,cmd,body FROM events WHERE run=? AND revision>? ORDER BY revision LIMIT ?",
                (self.run, after, limit),
            )
        ]

    def verify(self, checkpoint: Snapshot) -> Snapshot:
        require(checkpoint == self.at(revision=checkpoint.revision), "Checkpoint mismatch")
        return self.store.replay(self.run, checkpoint=checkpoint)
