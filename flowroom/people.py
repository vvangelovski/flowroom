"""Candidate groups, leave cover and local working hours."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .access import Desk
from .graph import positive, require


@dataclass(frozen=True, slots=True)
class Calendar:
    zone: str = "UTC"
    opens: int = 9
    closes: int = 17
    holidays: frozenset[date] = frozenset()

    def windows(self, start: int, *, days: int = 366) -> list[list[int]]:
        """Freeze civil-time rules as UTC spans for reproducible workflow replay."""
        require(
            type(start) is int
            and start >= 0
            and positive(days)
            and days <= 3660
            and 0 <= self.opens < self.closes <= 23,
            "Invalid calendar range",
        )
        zone = ZoneInfo(self.zone)
        first = datetime.fromtimestamp(start, zone).date()
        result = []
        for index in range(days):
            day = first + timedelta(days=index)
            if day.weekday() < 5 and day not in self.holidays:
                a, b = (
                    int(datetime.combine(day, time(hour), zone).timestamp())
                    for hour in (self.opens, self.closes)
                )
                if b > max(a, start):
                    result.append([max(a, start), b])
        return result

    def due(self, start: int, *, hours: int) -> int:
        require(0 <= self.opens < self.closes <= 23 and positive(hours), "Invalid office hours")
        zone = ZoneInfo(self.zone)
        remaining = hours * 3600
        day = datetime.fromtimestamp(start, zone).date()
        for _ in range(3660):
            if day.weekday() < 5 and day not in self.holidays:
                a = max(start, int(datetime.combine(day, time(self.opens), zone).timestamp()))
                b = int(datetime.combine(day, time(self.closes), zone).timestamp())
                if a + remaining <= b:
                    return a + remaining
                remaining -= max(0, b - a)
            day += timedelta(days=1)
        raise ValueError("Deadline exceeds ten years")


@dataclass(frozen=True, slots=True)
class Cover:
    seat: str
    member: str
    substitute: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class Team:
    groups: dict[str, frozenset[str]]
    supervisors: frozenset[str] = frozenset()
    covers: tuple[Cover, ...] = ()
    exclude: tuple[str, ...] = ("requester",)
    separate: bool = True

    def candidates(self, seat: str, now: int) -> set[str]:
        members = set(self.groups.get(seat, ()))
        active = [
            c
            for c in self.covers
            if c.seat == seat and c.start <= now < c.end and c.member in members
        ]
        return (members - {c.member for c in active}) | {c.substitute for c in active}

    def desk(self, store, *, now: int) -> Desk:
        require(type(now) is int and now >= 0, "Use integer UTC seconds")

        def allow(actor, action, run, path, seat):
            if action in ("withdraw", "release"):
                return actor in self.supervisors
            if actor not in self.candidates(seat, now):
                return False
            data = store.get(run).data
            if any(data["facts"].get(k) == actor for k in self.exclude):
                return False
            if self.separate:
                previous: dict = {}
                for _, cmd, state in store.stream(run):
                    current = state.data["active"]
                    if cmd["action"] == "vote":
                        args = cmd["args"]
                        old = previous[args["path"]]
                        if current.get(args["path"], {}).get("token") != old["token"] and (
                            actor == args["actor"] or actor in old["votes"].values()
                        ):
                            return False
                    previous = current
            return True

        return Desk(store, allow, _as_of=now, _at=lambda at: self.desk(store, now=at))

    def queue(self, store, actor: str, *, now: int):
        desk = self.desk(store, now=now)
        return sorted(
            (run, path, seat, due)
            for seat in self.groups
            for run, path, due in desk.inbox(actor, seat, limit=1000)
        )

    def recommend(
        self, store, run: str, path: str, seat: str, *, now: int, loads: dict[str, int]
    ) -> str | None:
        desk = self.desk(store, now=now)
        work = store.get(run).data["active"].get(path, {})
        if seat not in work.get("seats", ()) or seat in work["votes"]:
            return None
        return min(
            (
                a
                for a in self.candidates(seat, now)
                if a not in work["votes"].values()
                and work.get("owners", {}).get(seat, a) == a
                and desk.allowed(a, "vote", run, path, seat)
            ),
            key=lambda a: (loads.get(a, 0), a),
            default=None,
        )
