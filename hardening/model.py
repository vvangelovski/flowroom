"""Finite trace oracle. A step names an operation and a logical second."""

from dataclasses import dataclass

TRACES = {
    "expiry": "take1 ack3 take3 oldack4 ack4 ack5 fail5",
    "replace": "take1 join2 stale2 oldack2 take2 take3 ack4",
    "drain": "take1 drain2 pulse2 ack2 take3",
    "retry": "take1 fail1 fail1 take1 take2 fail2 take3 retry3 fail3 take3 ack4",
    "first": "take1 oldack2",
    "lost": "take1 take2 take3 ack3 ack4",
    "heartbeat": "take1 ack2 pulse5 ack2",
    "shutdown": "take1 stop2 ack2",
    "delayed": "pulse5 pulse3",
    "rejoin": "drain1 take1 join2 take2 ack2",
}


@dataclass
class Queue:
    rev: int = 1
    status: str = "running"
    due: int | None = 0
    generation: int = 0
    beat: int = 0
    draining: bool = False
    failures: int = 0
    lease: int | None = None
    claimant: int | None = None
    receipt: str | None = None
    receipt_revision: int = 0
    claims: int = 0

    def step(self, op: str, now: int) -> str:
        if op == "join":
            self.generation += 1
            self.beat, self.draining = now, False
        elif op == "drain":
            self.draining = True
        elif op == "stop":
            return "idle"
        elif op == "stale":
            assert self.generation
            return "none"
        elif op in ("take", "pulse"):
            self.beat = max(self.beat, now)
            if op == "pulse":
                return str(int(self.draining))
            if self.draining or self.due is None or now < self.due:
                return "none"
            self.rev += 1
            self.claims += 1
            self.lease = self.rev
            self.claimant = self.generation
            self.due = now + 2
            self.receipt = None
            return str(self.lease)
        elif op == "retry":
            assert self.status == "blocked"
            self.status, self.due, self.failures = "running", now, 0
            self.rev += 1
        else:
            assert op in ("ack", "fail", "oldack")
            if op == "oldack":
                if self.claims != 1:
                    return "conflict"
                op = "ack"
            if self.claimant != self.generation:
                return "conflict"
            if self.receipt:
                if self.receipt != op:
                    return "conflict"
            else:
                if self.due is None or now >= self.due:
                    return "conflict"
                self.rev += 1
                self.receipt_revision = self.rev
                self.receipt = op
                self.lease = None
                if op == "ack":
                    self.status, self.due = "completed", None
                else:
                    self.failures += 1
                    self.due = now + 1
                    if self.failures == 2:
                        self.due, self.status = None, "blocked"
            self.beat = max(self.beat, now)
            return str(self.receipt_revision)
        return "ok"

    def state(self) -> tuple[int, str, int | None, int | None, int, int]:
        return self.rev, self.status, self.due, self.lease, self.beat, int(self.draining)


# actor, action, original command second, current policy second, result, retained owner
AUTH = (
    ("A", "assign", 1, 1, "ok", "A"),
    ("A", "delegate", 2, 2, "ok", "D"),
    ("D", "delegate", 3, 3, "cycle", "D"),
    ("A", "delegate", 2, 3, "repeat", "D"),
    ("A", "delegate", 2, 4, "denied", "D"),
    ("D", "vote", 4, 4, "denied", "D"),
    ("M", "release", 4, 4, "ok", None),
    ("C", "assign", 5, 5, "ok", "C"),
    ("C", "vote", 6, 6, "denied", "C"),
    ("M", "release", 7, 7, "ok", None),
    ("A", "vote", 8, 8, "ok", None),
)
