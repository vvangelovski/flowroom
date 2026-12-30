"""Compile an approval policy once, resolve candidates per request."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from .access import Desk
from .graph import positive, require, task
from .people import Calendar, Team
from .stages import quorum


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

    def node(self, then: str, *, start: int = 0, calendar: Calendar | None = None) -> dict:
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
    ) -> dict:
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

    def desk(self, store, team: Team, directory: Directory, *, now: int, resolve=None) -> Desk:
        base = team.desk(store, now=now)

        def allowed(actor, action, run, path, seat):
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

        return ReviewDesk(store, allowed)

    def suggest(self, desk: Desk, run: str, path: str, seat: str, actors, *, load=None):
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

    def act(self, run, action, *, actor, path, seat, key, expected, now, **kwargs):
        self.check(actor, action, run, path, seat)
        if action == "delegate" and self.store.get(run).revision == expected:
            holders = set()
            for _, _cmd, state in self.store.stream(run):
                owner = state.data["active"].get(path, {}).get("owners", {}).get(seat)
                if owner:
                    holders.add(owner)
                else:
                    holders.clear()
            require(kwargs.get("to") not in holders, "Delegation cycle")
        return super().act(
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
