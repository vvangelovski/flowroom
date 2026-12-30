"""Virtual clocks and bounded, side-effect-free trace exploration."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from .graph import Conflict, Flow, Snapshot, dump, positive, require


@dataclass
class Scenario:
    flow: Flow
    steps: list[dict] = field(default_factory=list, init=False)
    state: Snapshot = field(init=False)
    now: int = field(default=0, init=False)
    facts: dict = field(default_factory=dict, init=False)

    def given(self, **facts) -> Scenario:
        self.state = self.flow.start(**facts)
        self.steps.clear()
        self.facts = self.state.data["facts"]
        self.now = 0
        return self

    def expect(self, *paths: str) -> Scenario:
        if set(self.state.pending) != set(paths):
            raise AssertionError((self.state.pending, paths))
        return self

    def send(self, action: str, **args) -> Scenario:
        command = {"action": action, "now": self.now, **args}
        self.state = self.flow.apply(self.state, **command)
        self.now = self.state.data["clock"]
        self.steps.append(command)
        return self

    def approve(self, seat: str, *, by: str, path: str | None = None) -> Scenario:
        choices = [
            p
            for p, t in self.state.data["active"].items()
            if seat in t.get("seats", []) and (path is None or p == path)
        ]
        require(len(choices) == 1, "Specify one open path")
        return self.send("vote", seat=seat, actor=by, path=choices[0])

    def advance(self, *, seconds: int = 0, days: int = 0) -> Scenario:
        target = self.now + seconds + 86400 * days
        require(type(target) is int and target >= self.now, "Invalid time")
        for _ in range(4096):
            due = min(
                (
                    t["due"]
                    for t in self.state.data["active"].values()
                    if t["kind"] != "effect" and "due" in t
                ),
                default=None,
            )
            if due is None or due > target:
                self.now = target
                return self
            self.now = max(self.now, due)
            self.send("tick")
        raise Conflict("Clock budget exceeded")

    def deliver(self, path: str, *, fail: bool = False) -> Scenario:
        token = self.state.data["active"][path]["token"]
        self.send("claim", token=token, path=path, seconds=60)
        return self.send(
            "fail" if fail else "ack", path=path, token=token, lease=self.state.revision
        )

    def signal(self, path: str, value) -> Scenario:
        t = self.state.data["active"][path]
        return self.send("signal", path=path, event=t["event"], token=t["token"], value=value)

    def export(self) -> dict:
        return {"flow": self.flow.document, "facts": self.facts, "steps": self.steps.copy()}

    def assert_completed(self) -> Scenario:
        if self.state.status != "completed":
            raise AssertionError(self.state.explain())
        return self


@dataclass(frozen=True, slots=True)
class Report:
    states: int
    completed: int
    truncated: bool
    missing: frozenset[str]
    deadlocks: tuple
    transitions: frozenset[tuple[str, str]]
    errors: tuple

    def assert_no_deadlocks(self) -> None:
        if self.truncated or self.deadlocks or self.errors:
            raise AssertionError((self.truncated, self.deadlocks, self.errors))

    def assert_all_tasks_reachable(self) -> None:
        if self.missing:
            raise AssertionError(sorted(self.missing))


def choices(d, failures):
    now = d["clock"]
    timers = []
    for path, t in d["active"].items():
        base = {"path": path, "now": now}
        if t["kind"] != "effect" and "due" in t:
            timers.append(t["due"])
        if t["kind"] == "task":
            for seat in t["seats"]:
                if seat not in t["votes"]:
                    yield base | {"action": "vote", "seat": seat, "actor": path + "/" + seat}
        if t["kind"] == "events":
            for event in t["routes"]:
                yield base | {"action": "signal", "event": event, "token": t["token"]}
        if t["kind"] == "wait":
            for value in (True, False):
                yield base | {
                    "action": "signal",
                    "token": t["token"],
                    "event": t["event"],
                    "value": value,
                }
        if t["kind"] == "effect" and not t.get("blocked"):
            if t.get("lease") and now < t["due"]:
                for action in ("ack", "fail") if failures else ("ack",):
                    yield base | {"action": action, "lease": t["lease"], "token": t["token"]}
            else:
                yield base | {
                    "action": "claim",
                    "token": t["token"],
                    "now": max(now, t["due"]),
                    "seconds": 60,
                }
    if timers and d["status"] == "running":
        yield {"action": "tick", "now": max(now, min(timers))}


def explore(
    flow: Flow,
    *,
    cases=({},),
    max_states: int = 10000,
    max_steps: int = 100,
    failures: bool = False,
) -> Report:
    require(positive(max_states) and positive(max_steps), "Positive limits required")
    todo: deque = deque()
    visited: set[str] = set()
    missing = {path for path, (_, node) in flow._nodes.items() if node["kind"] == "task"}
    transitions: set[tuple[str, str]] = set()
    deadlocks = []
    errors = []
    completed = 0
    truncated = False

    def add(state, steps):
        nonlocal truncated
        key = dump(state.data)
        if key in visited:
            return
        if len(visited) >= max_states:
            truncated = True
            return
        visited.add(key)
        todo.append((state, steps))

    for facts in cases:
        add(flow.start(**facts), ())
        if truncated:
            break
    require(visited, "Supply cases")
    while todo:
        state, steps = todo.popleft()
        missing.difference_update(state.pending)
        if state.status == "completed":
            completed += 1
            continue
        if len(steps) >= max_steps:
            truncated = True
            continue
        valid = False
        for cmd in choices(state.data, failures):
            try:
                out = flow.apply(state, **cmd)
            except Conflict as error:
                errors.append((steps + (cmd,), str(error)))
                continue
            valid = True
            transitions.add((cmd.get("path", "*"), cmd["action"]))
            add(out, steps + (cmd,))
        if not valid:
            deadlocks.append(steps)
    return Report(
        len(visited),
        completed,
        truncated,
        frozenset(missing),
        tuple(deadlocks),
        frozenset(transitions),
        tuple(errors),
    )
