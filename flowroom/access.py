"""Policy boundary for human actions. Authentication is the host's responsibility."""

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

from .graph import Snapshot, require
from .store import Store


@dataclass(frozen=True, slots=True)
class Desk:
    store: Store
    allowed: Callable[[str, str, str, str, str], bool]

    _as_of: int = field(default=0, repr=False, kw_only=True)
    _at: Callable[[int], "Desk"] | None = field(default=None, repr=False, kw_only=True)

    def check(self, actor: str, action: str, run: str, path: str, seat: str) -> None:
        if not self.allowed(actor, action, run, path, seat):
            raise PermissionError("Seat permission denied")

    def inbox(
        self, actor: str, seat: str, *, limit: int = 100
    ) -> list[tuple[str, str, int | None]]:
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

    def _check_delegate(
        self, run: str, path: str, seat: str, expected: int, target: str
    ) -> None:
        self.check(target, "vote", run, path, seat)

    def act(
        self,
        run: str,
        action: str,
        *,
        actor: str,
        path: str,
        seat: str,
        key: str,
        expected: int,
        now: int,
        authorize_at: int | None = None,
        **kwargs: Any,
    ) -> Snapshot:
        """Use command time for new writes and current policy time for exact retries."""
        require(type(now) is int and now >= 0, "Use integer UTC seconds")
        if authorize_at is None:
            authorize_at = now
        require(type(authorize_at) is int and authorize_at >= now, "Invalid authorization time")
        require(
            action in ("vote", "assign", "delegate", "release", "withdraw"),
            "Expected human action",
        )
        policy: Desk = self
        snapshot = None
        if self._at is not None:
            snapshot = self.store.get(run)
            authorize_at = max(self._as_of, authorize_at, snapshot.data["clock"])
            policy = self._at(authorize_at)
        policy.check(actor, action, run, path, seat)
        if authorize_at != now:
            snapshot = snapshot or self.store.get(run)
            require(
                type(expected) is int and expected < snapshot.revision,
                "Separate authorization time requires a past revision",
            )
        if action == "delegate":
            policy._check_delegate(run, path, seat, expected, kwargs["to"])
        if action == "vote":
            snapshot = snapshot or self.store.get(run)
            if snapshot.revision == expected:
                for prior, voter in (
                    snapshot.data["active"].get(path, {}).get("votes", {}).items()
                ):
                    policy.check(voter, "vote", run, path, prior)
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

    def bulk(
        self, commands: Iterable[Mapping[str, Any]]
    ) -> Iterator[tuple[str, Snapshot | ValueError | PermissionError]]:
        """Independent receipts, safe to resume using the original keys."""
        from .graph import Conflict

        for command in commands:
            try:
                yield command["key"], self.act(**command)
            except (Conflict, PermissionError) as error:
                yield command["key"], error
