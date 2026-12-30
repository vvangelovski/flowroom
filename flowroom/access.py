"""Policy boundary for human actions. Authentication is the host's responsibility."""

from collections.abc import Callable
from dataclasses import dataclass

from .graph import require
from .store import Store


@dataclass(frozen=True, slots=True)
class Desk:
    store: Store
    allowed: Callable[[str, str, str, str, str], bool]

    def check(self, actor, action, run, path, seat):
        if not self.allowed(actor, action, run, path, seat):
            raise PermissionError("Seat permission denied")

    def inbox(self, actor, seat, *, limit=100):
        require(type(limit) is int and 0 < limit <= 1000, "Use 1–1000")
        rows = self.store.db.execute(
            """SELECT s.run,s.path,s.due,r.body FROM seats s JOIN runs r ON s.run=r.id
            WHERE s.seat=? ORDER BY s.due NULLS FIRST,s.run,s.path""",
            (seat,),
        )
        from .store import unpack

        visible = []
        for run, path, due, body in rows:
            active = unpack(body).data["active"][path]
            if (
                active.get("owners", {}).get(seat, actor) == actor
                and actor not in active["votes"].values()
                and self.allowed(actor, "vote", run, path, seat)
            ):
                visible.append((run, path, due))
                if len(visible) >= limit:
                    break
        return visible

    def act(self, run, action, *, actor, path, seat, key, expected, now, **kwargs):
        require(
            action in ("vote", "assign", "delegate", "release", "withdraw"),
            "Expected human action",
        )
        self.check(actor, action, run, path, seat)
        if action == "delegate":
            self.check(kwargs["to"], "vote", run, path, seat)
        if action == "vote":
            snapshot = self.store.get(run)
            if snapshot.revision == expected:
                for prior, voter in (
                    snapshot.data["active"].get(path, {}).get("votes", {}).items()
                ):
                    self.check(voter, "vote", run, path, prior)
        return self.store.send(
            run,
            action,
            actor=actor,
            path=path,
            seat=seat,
            key=key,
            expected=expected,
            now=now,
            **kwargs,
        )

    def bulk(self, commands):
        """Independent receipts, safe to resume using the original keys."""
        from .graph import Conflict

        for command in commands:
            try:
                yield command["key"], self.act(**command)
            except (Conflict, PermissionError) as error:
                yield command["key"], error
