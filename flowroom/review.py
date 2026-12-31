"""Compile an approval policy once, resolve candidates per request."""

from __future__ import annotations

from collections.abc import Callable, Container, Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from .access import Desk
from .graph import positive, require, task
from .people import Calendar, Team
from .stages import quorum
from .store import Store


@dataclass(frozen=True, slots=True)
class Directory:
    departments: dict[str, str]
    managers: dict[str, str] = field(default_factory=dict)

    def chain(self, member: str) -> tuple[str, ...]:
        seen = {member}
        result = []
        while member in self.managers:
            member = self.managers[member]
            require(member not in seen, "Management cycle")
            seen.add(member)
            result.append(member)
        return tuple(result)


@dataclass(frozen=True, slots=True)
class Review:
    seats: tuple[str, ...]
    count: int = 1
    separate: bool = False
    hours: int | None = None
    fallback: str | None = None

    @classmethod
    def candidates(cls, *roles: str) -> Review:
        quorum(1, *roles)
        return cls(roles)

    def require(self, count: int) -> Review:
        quorum(count, *self.seats)
        return replace(self, count=count)

    def distinct_departments(self) -> Review:
        return replace(self, separate=True)

    def due_in(self, hours: int, *, escalate: str) -> Review:
        require(positive(hours) and escalate.isidentifier(), "Invalid escalation")
        return replace(self, hours=hours, fallback=escalate)

    def node(
        self, then: str, *, start: int = 0, calendar: Calendar | None = None
    ) -> dict[str, Any]:
        seconds = (
            (calendar or Calendar()).due(start, hours=self.hours) - start
            if self.hours
            else None
        )
        return task(
            quorum(self.count, *self.seats), then, timeout=seconds, expired=self.fallback
        )

    def scheduled(
        self, then: str, *, start: int, calendar: Calendar | None = None, days: int = 366
    ) -> dict[str, Any]:
        """Calculate the deadline at activation within a fixed calendar horizon."""
        if not self.hours:
            raise ValueError("Specify due_in first")
        windows = (calendar or Calendar()).windows(start, days=days)
        require(windows, "No working hours")
        return task(
            quorum(self.count, *self.seats),
            then,
            timeout=self.hours * 3600,
            expired=self.fallback,
        ) | {"working": windows, "valid_from": start}

    def desk(
        self,
        store: Store,
        team: Team,
        directory: Directory,
        *,
        now: int,
        resolve: Callable[[str, dict[str, Any], Directory], Container[str]] | None = None,
    ) -> Desk:
        base = team.desk(store, now=now)

        def allowed(actor: str, action: str, run: str, path: str, seat: str) -> bool:
            if seat not in self.seats or not base.allowed(actor, action, run, path, seat):
                return False
            if action in ("release", "withdraw"):
                return True
            d = store.get(run).data
            if actor == d["facts"].get("requester"):
                return False
            if resolve and actor not in resolve(seat, d["facts"], directory):
                return False
            if not self.separate:
                return True
            own = directory.departments.get(actor)
            votes = d["active"].get(path, {}).get("votes", {})
            return bool(own) and all(
                other == seat
                or (directory.departments.get(v) and directory.departments[v] != own)
                for other, v in votes.items()
            )

        return ReviewDesk(
            store,
            allowed,
            _as_of=now,
            _at=lambda at: self.desk(store, team, directory, now=at, resolve=resolve),
        )

    def suggest(
        self,
        desk: Desk,
        run: str,
        path: str,
        seat: str,
        actors: Iterable[str],
        *,
        load: Mapping[str, float] | None = None,
    ) -> str | None:
        active = desk.store.get(run).data["active"].get(path, {})
        if seat not in active.get("seats", ()) or seat in active["votes"]:
            return None
        eligible = (
            a
            for a in actors
            if active.get("owners", {}).get(seat, a) == a
            and a not in active["votes"].values()
            and desk.allowed(a, "vote", run, path, seat)
        )
        return min(eligible, key=lambda a: ((load or {}).get(a, 0), a), default=None)


class ReviewDesk(Desk):
    """Forbid delegation back to any holder in this assignment chain."""

    def _check_delegate(
        self, run: str, path: str, seat: str, expected: int, target: str
    ) -> None:
        super()._check_delegate(run, path, seat, expected, target)
        current = self.store.get(run)
        if current.revision == expected:
            # An upgrade can rename a live task without changing its run-local token.
            token = current.data["active"].get(path, {}).get("token")
            holders = set()
            for _, _cmd, state in self.store.stream(run):
                owner = next(
                    (
                        task.get("owners", {}).get(seat)
                        for task in state.data["active"].values()
                        if task["token"] == token
                    ),
                    None,
                )
                if owner:
                    holders.add(owner)
                else:
                    holders.clear()
            require(target not in holders, "Delegation cycle")
