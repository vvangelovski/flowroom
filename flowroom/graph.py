"""Serializable, structured workflows. No I/O during transitions."""

import builtins
import json
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from types import MappingProxyType

from .stages import Stage

MISSING = builtins.sentinel("MISSING") if hasattr(builtins, "sentinel") else object()
freeze = getattr(builtins, "frozendict", MappingProxyType)


class Conflict(ValueError):
    """The requested transition is not valid for this snapshot."""


def require(test: object, message: str) -> None:
    if not test:
        raise Conflict(message)


def dump(x: object) -> str:
    return json.dumps(x, sort_keys=True, allow_nan=False, separators=(",", ":"))


def named(s):
    return type(s) is str and s.isidentifier() and len(s) <= 80


def positive(n: object) -> bool:
    return type(n) is int and n > 0


def task(
    stage: Stage, then: str, *, timeout: int | None = None, expired: str | None = None
) -> dict:
    return dict(kind="task", **stage.snapshot(), then=then, timeout=timeout, expired=expired)


def wait(
    event: str, then: str, *, timeout: int | None = None, expired: str | None = None
) -> dict:
    return {
        "kind": "wait",
        "event": event,
        "then": then,
        "timeout": timeout,
        "expired": expired,
    }


def choose(field: str, yes: str, no: str) -> dict:
    return {"kind": "choose", "field": field, "yes": yes, "no": no}


def delay(seconds: int, then: str) -> dict:
    return {"kind": "delay", "seconds": seconds, "then": then}


def effect(name: str, then: str, *, undo: str | None = None, attempts: int = 3) -> dict:
    return {"kind": "effect", "name": name, "then": then, "undo": undo, "attempts": attempts}


def parallel(*, then: str, **branches) -> dict:
    return {
        "kind": "parallel",
        "then": then,
        "branches": {k: v.document for k, v in branches.items()},
    }


def join(
    *, then: str, need: int | None = None, enabled_by: str | None = None, **branches
) -> dict:
    """Choose a subset of named branches at runtime and join all or a quorum."""
    return {
        "kind": "join",
        "branches": {k: v.document for k, v in branches.items()},
        "then": then,
        "need": need,
        "enabled_by": enabled_by,
    }


def instances(
    stage: Stage,
    count: int,
    then: str,
    *,
    complete: int | None = None,
    sequential: bool = False,
) -> dict:
    """Fixed-width approval instances. Each child has its own vote set."""
    require(
        positive(count)
        and count <= 32
        and (complete is None or positive(complete) and complete <= count),
        "Invalid cardinality",
    )
    if sequential:
        size = complete or count
        nodes = {
            f"item{i}": task(stage, f"item{i + 1}" if i < size - 1 else "done")
            for i in range(size)
        }
        return parallel(then=then, series=Flow("series", 1, "item0", **nodes, done=end()))
    unit = Flow("instance", 1, "review", review=task(stage, "done"), done=end())
    branches = {f"item{i}": unit for i in range(count)}
    return (
        parallel(then=then, **branches)
        if complete is None
        else join(then=then, need=complete, enabled_by=None, **branches)
    )


def call(child, then: str) -> dict:
    return parallel(then=then, child=child)


def end() -> dict:
    return {"kind": "end"}


def events(*, timeout=None, expired=None, **routes):
    return {"kind": "events", "routes": routes, "timeout": timeout, "expired": expired}


def edges(n):
    return tuple(n.get("routes", {}).values()) + tuple(
        n[k]
        for k in ("then", "expired", "yes", "no", "error", "escalation")
        if n.get(k) is not None
    )


def deadline(n, now):
    remaining = n.get("timeout") or n.get("seconds")
    if "working" not in n:
        return now + remaining
    require(now >= n["valid_from"], "Before calendar horizon")
    for a, b in n["working"]:
        first = max(a, now)
        if first + remaining <= b:
            return first + remaining
        remaining -= max(0, b - first)
    raise Conflict("Calendar exhausted. Extend the definition before activation.")


def validate(n):
    require(isinstance(n, dict), "Expected a node")
    kind = n.get("kind")
    keys = {
        "task": "seats need then timeout expired",
        "wait": "event then timeout expired",
        "events": "routes timeout expired",
        "delay": "seconds then",
        "choose": "field yes no",
        "parallel": "then branches",
        "join": "then branches need enabled_by",
        "effect": "name then undo attempts",
        "end": "",
    }
    extra = set()
    if kind == "effect":
        extra = {"error", "escalation"} & n.keys()
        require(all(named(n[a]) for a in extra), "Invalid handler")
    if kind == "events":
        r = n["routes"]
        require(
            type(r) is dict
            and 1 <= len(r) <= 32
            and not {"expired", "timeout"}.intersection(r)
            and len(r) + bool(n["timeout"]) >= 2
            and all(named(k) and named(v) for k, v in r.items()),
            "Invalid event alternatives",
        )
    if kind == "task" and "working" in n:
        last = n.get("valid_from")
        require(
            type(last) is int
            and last >= 0
            and type(n["working"]) is list
            and 0 < len(n["working"]) <= 3660
            and positive(n.get("timeout")),
            "Invalid calendar",
        )
        for interval in n["working"]:
            require(
                type(interval) is list
                and len(interval) == 2
                and all(type(k) is int for k in interval)
                and last <= interval[0] < interval[1],
                "Overlapping windows",
            )
            last = interval[1]
        extra.update({"working", "valid_from"})
    if kind == "task" and "remind" in n:
        require(n["remind"] is True and n["timeout"], "Expected reminder timer")
        extra.add("remind")
    require(
        kind in keys and set(n) - extra == {"kind", *keys[kind].split()},
        "Unknown node or fields",
    )
    for k in ("then", "yes", "no", "event", "name", "field"):
        if k in n:
            require(named(n[k]), f"Invalid {k}")
    if kind in ("task", "wait", "events"):
        require(
            (n["timeout"] is None and n["expired"] is None)
            or (positive(n["timeout"]) and named(n["expired"])),
            "Supply timeout and expiry together",
        )
    if kind == "task":
        require(type(n["seats"]) is list and all(named(s) for s in n["seats"]), "Invalid seats")
        Stage(tuple(n["seats"]), n["need"])
    if kind == "delay":
        require(positive(n["seconds"]), "Positive delay required")
    if kind == "effect":
        require(
            positive(n["attempts"])
            and n["attempts"] <= 20
            and (n["undo"] is None or named(n["undo"])),
            "Invalid effect",
        )
    if kind in ("join", "parallel"):
        if kind == "join":
            require(n["enabled_by"] is None or named(n["enabled_by"]), "Invalid selector")
            require(
                n["need"] is None or (positive(n["need"]) and n["need"] <= len(n["branches"])),
                "Invalid join quorum",
            )
        require(
            type(n["branches"]) is dict
            and 1 <= len(n["branches"]) <= 32
            and all(named(k) for k in n["branches"]),
            "Expected named branches",
        )


@dataclass(frozen=True, slots=True)
class Snapshot:
    _json: str

    @property
    def data(self):
        return json.loads(self._json)

    @property
    def pending(self):
        return tuple(self.data["active"])

    @property
    def revision(self):
        return self.data["revision"]

    @property
    def status(self):
        return self.data["status"]

    @property
    def due(self):
        return min(
            (t["due"] for t in self.data["active"].values() if t.get("due") is not None),
            default=None,
        )

    def diff(self, other):
        left, right = self.data, other.data
        return {
            k: {"before": left.get(k), "after": right.get(k)}
            for k in sorted(left.keys() | right.keys())
            if left.get(k) != right.get(k)
        }

    def explain(self):
        s = self.data
        return f"{s['name']} v{s['version']} · {s['status']} · " + (
            ", ".join(s["active"]) or "no open work"
        )


class Flow:
    """A validated definition. Each child has its own local namespace."""

    def __init__(self, name: str, version: int, start: str, **nodes):
        self._compile({"name": name, "version": version, "start": start, "nodes": nodes})

    @classmethod
    def load(cls, document: dict[str, object]) -> "Flow":
        f = cls.__new__(cls)
        f._compile(document)
        return f

    @property
    def document(self):
        return json.loads(self._json)

    def _compile(self, doc):
        self._json = dump(doc)
        self._identity = sha256(self._json.encode("utf-8")).hexdigest()
        nodes_index: dict[str, tuple[str, dict]] = {}
        self._nodes: Mapping[str, tuple[str, dict]] = nodes_index

        def visit(d, prefix, depth):
            require(
                depth <= 12
                and set(d) == {"name", "version", "start", "nodes"}
                and named(d["name"])
                and positive(d["version"]),
                "Invalid definition",
            )
            nodes = d["nodes"]
            require(
                type(nodes) is dict and d["start"] in nodes and all(named(k) for k in nodes),
                "Invalid start or node name",
            )
            require(len(self._nodes) + len(nodes) <= 512, "Graph too large")
            for key, n in nodes.items():
                validate(n)
                require(all(x in nodes for x in edges(n)), f"Unknown target at {key}")
                nodes_index[prefix + key] = (prefix, n)
            seen = set()
            todo = [d["start"]]
            while todo:
                k = todo.pop()
                if k not in seen:
                    seen.add(k)
                    todo.extend(edges(nodes[k]))
            require(seen == set(nodes), f"Unreachable nodes {sorted(set(nodes) - seen)}")
            exits = {k for k, n in nodes.items() if n["kind"] == "end"}
            while more := {k for k, n in nodes.items() if exits.intersection(edges(n))} - exits:
                exits.update(more)
            require(exits == seen, "Every node needs a path to end")
            instant = set()
            for key, n in nodes.items():
                if n.get("remind"):
                    side = nodes[n["expired"]]
                    require(
                        not prefix
                        and side["kind"] == "task"
                        and not side.get("timeout")
                        and nodes[side["then"]]["kind"] == "end"
                        and sum(edges(x).count(n["expired"]) for x in nodes.values()) == 1
                        and d["start"] != n["expired"],
                        "Require isolated root reminder task",
                    )
                    pending = [n["then"]]
                    checked = set()
                    while pending:
                        target = pending.pop()
                        require(target != key, "Reminder loop")
                        if target not in checked:
                            checked.add(target)
                            pending.extend(edges(nodes[target]))
                if n["kind"] in ("parallel", "join"):
                    for branch, sub in n["branches"].items():
                        visit(sub, prefix + key + "/" + branch + "/", depth + 1)
                    possible = sum(
                        sub["start"] in sub_instant[id(sub)] for sub in n["branches"].values()
                    )
                    required = n.get("need") or (
                        1 if n.get("enabled_by") else len(n["branches"])
                    )
                    if possible >= required:
                        instant.add(key)
                    if n.get("need") is not None and required < len(n["branches"]):
                        require(
                            not any(
                                p.startswith(prefix + key + "/") and child["kind"] == "effect"
                                for p, (_, child) in self._nodes.items()
                            ),
                            "Early joins cannot abandon effects",
                        )
                elif n["kind"] in ("choose", "end"):
                    instant.add(key)
            waiting = instant.copy()
            while waiting:
                removable = {k for k in waiting if not waiting.intersection(edges(nodes[k]))}
                require(removable, "Automatic cycle requires a blocking step")
                waiting -= removable
            can_end = {k for k in instant if nodes[k]["kind"] == "end"}
            while (
                extra := {k for k in instant if can_end.intersection(edges(nodes[k]))} - can_end
            ):
                can_end.update(extra)
            sub_instant[id(d)] = can_end

        sub_instant = {}
        copy = self.document
        visit(copy, "", 0)
        self.name = copy["name"]
        self.version = copy["version"]
        self.start_at = copy["start"]
        self._nodes = freeze(nodes_index)

    def start(self, *, now: int = 0, **facts) -> Snapshot:
        require(type(now) is int and now >= 0, "Use integer UTC seconds")
        s = {
            "definition": self._identity,
            "name": self.name,
            "version": self.version,
            "revision": 1,
            "status": "running",
            "facts": facts,
            "active": {},
            "groups": {},
            "undo": [],
            "serial": 0,
            "clock": now,
        }
        self._enter(s, self.start_at)
        return Snapshot(dump(s))

    def _enter(self, s, path):
        queue = deque([path])
        budget = 4096
        while queue:
            budget -= 1
            require(budget >= 0, "Transition budget exceeded")
            p = queue.popleft()
            prefix, n = self._nodes[p]
            kind = n["kind"]
            if kind == "end":
                if not prefix:
                    if not s["active"] and not queue:
                        s["status"] = "completed"
                    continue
                group = prefix.rsplit("/", 2)[0]
                s["groups"][group] -= 1
                if not s["groups"][group]:
                    del s["groups"][group]
                    base, parent = self._nodes[group]
                    if parent.get("need") is not None:
                        stem = group + "/"
                        for bucket in ("active", "groups"):
                            for key in list(s[bucket]):
                                if key.startswith(stem):
                                    del s[bucket][key]
                        queue = deque(k for k in queue if not k.startswith(stem))
                    queue.append(base + parent["then"])
            elif kind == "choose":
                value = s["facts"].get(n["field"], MISSING)
                require(type(value) is bool, f"Expected boolean {n['field']}")
                queue.append(prefix + n["yes" if value else "no"])
            elif kind in ("parallel", "join"):
                names = list(n["branches"])
                if n.get("enabled_by"):
                    selected = s["facts"].get(n["enabled_by"])
                    require(
                        type(selected) is list
                        and selected
                        and all(named(k) and k in names for k in selected)
                        and len(set(selected)) == len(selected),
                        "Choose unique registered branches",
                    )
                    names = [k for k in names if k in selected]
                s["groups"][p] = n.get("need") or len(names)
                require(s["groups"][p] <= len(names), "Not enough selected branches")
                for b in names:
                    d = n["branches"][b]
                    queue.append(p + "/" + b + "/" + d["start"])
            else:
                s["serial"] += 1
                t = {"kind": kind, "token": s["serial"], "votes": {}}
                if kind == "task":
                    t.update(seats=n["seats"], need=n["need"])
                if kind == "events":
                    t["routes"] = n["routes"]
                if kind == "wait":
                    t["event"] = n["event"]
                if n.get("timeout") or n.get("seconds"):
                    t["due"] = deadline(n, s["clock"])
                if kind == "effect":
                    t.update(name=n["name"], attempt=0, due=s["clock"], limit=n["attempts"])
                s["active"][p] = t

    def _undo(self, s):
        s["active"].clear()
        s["groups"].clear()
        if s["undo"]:
            s["serial"] += 1
            s["status"] = "compensating"
            s["active"]["~undo"] = {
                "kind": "effect",
                "name": s["undo"].pop(),
                "attempt": 0,
                "token": s["serial"],
                "due": s["clock"],
                "limit": 3,
            }
        else:
            s["status"] = "cancelled"

    def apply(
        self, snapshot: Snapshot, action: str, *, now: int, path: str = "", **args
    ) -> Snapshot:
        s = snapshot.data
        require(
            (s["name"], s["version"], s["definition"])
            == (self.name, self.version, self._identity),
            "Wrong definition",
        )
        require(
            action
            in (
                "assign",
                "delegate",
                "release",
                "withdraw",
                "cancel",
                "tick",
                "retry",
                "claim",
                "renew",
                "throw",
                "ack",
                "fail",
                "vote",
                "signal",
            ),
            "Unknown action",
        )
        if action in ("throw", "ack", "fail", "retry", "claim", "renew", "signal"):
            require(positive(args.get("token")), "Expected integer activation")
        if action in ("throw", "ack", "fail", "renew"):
            require(positive(args.get("lease")), "Expected integer lease")
        require(type(now) is int and now >= s["clock"], "Clock moved backwards")
        require(s["status"] in ("running", "compensating", "blocked"), "Run closed")
        s["clock"] = now
        s["revision"] += 1
        active = s["active"]
        if action == "cancel":
            require(
                s["status"] == "running" and args.get("reason", "").strip(),
                "Cancellation needs a reason",
            )
            require(
                not any(t.get("lease") for t in active.values()), "Reconcile leased work first"
            )
            s["reason"] = args["reason"]
            self._undo(s)
        elif action == "tick":
            require(s["status"] == "running", "Cannot tick")
            expired = [
                (k, t["token"])
                for k, t in active.items()
                if t["kind"] != "effect" and t.get("due", now + 1) <= now
            ]
            require(expired, "No deadline reached")
            for k, token in expired:
                if k not in active or active[k]["token"] != token:
                    continue
                base, n = self._nodes[k]
                if n.get("remind"):
                    del active[k]["due"]
                else:
                    del active[k]
                self._enter(s, base + (n.get("expired") or n["then"]))
        else:
            require(path in active, "Inactive path")
            t = active[path]
            kind = t["kind"]
            if kind == "effect":
                require(args.get("token") == t["token"], "Stale delivery")
                if action == "retry":
                    require(
                        s["status"] == "blocked"
                        and t.get("blocked")
                        and args.get("reason", "").strip(),
                        "Expected blocked effect and reason",
                    )
                    t.pop("blocked")
                    t.update(attempt=0, due=now)
                    if not any(x.get("blocked") for x in active.values()):
                        s["status"] = "compensating" if path == "~undo" else "running"
                elif action == "renew":
                    require(
                        t.get("lease") == args["lease"]
                        and now < t["due"]
                        and positive(args.get("seconds")),
                        "Lease lost",
                    )
                    t["due"] = max(t["due"], now + args["seconds"])
                elif action == "claim":
                    require(
                        not t.get("blocked")
                        and t["due"] <= now
                        and positive(args.get("seconds")),
                        "Effect unavailable",
                    )
                    t.update(lease=s["revision"], due=now + args["seconds"])
                else:
                    require(
                        action in ("throw", "ack", "fail")
                        and t.get("lease")
                        and args.get("lease") == t["lease"]
                        and now < t["due"],
                        "Invalid or expired lease",
                    )
                    del t["lease"]
                    if action == "throw":
                        route = args.get("route")
                        require(
                            path != "~undo"
                            and route in ("error", "escalation")
                            and route in self._nodes[path][1],
                            "Unhandled boundary",
                        )
                        base, n = self._nodes[path]
                        del active[path]
                        self._enter(s, base + n[route])
                    elif action == "fail":
                        t["attempt"] += 1
                        if t["attempt"] >= t["limit"]:
                            t.update(blocked=True, due=None)
                            s["status"] = "blocked"
                        else:
                            extra = args.get("jitter", 0)
                            require(type(extra) is int and 0 <= extra <= 3600, "Invalid jitter")
                            t["due"] = now + 2 ** (t["attempt"] - 1) + extra
                    elif path == "~undo":
                        self._undo(s)
                    else:
                        base, n = self._nodes[path]
                        if n["undo"]:
                            s["undo"].append(n["undo"])
                        del active[path]
                        self._enter(s, base + n["then"])
            else:
                require(
                    s["status"] == "running" and now < t.get("due", now + 1),
                    "Expired or blocked",
                )
                base, n = self._nodes[path]
                if kind == "task" and action in ("assign", "delegate", "release", "withdraw"):
                    seat, actor = args.get("seat"), args.get("actor")
                    require(
                        seat in t["seats"]
                        and type(actor) is str
                        and actor.strip()
                        and type(args.get("reason")) is str
                        and args["reason"].strip(),
                        "Seat, actor and reason required",
                    )
                    owners = t.setdefault("owners", {})
                    if action == "withdraw":
                        require(seat in t["votes"], "No vote")
                        del t["votes"][seat]
                        owners.pop(seat, None)
                    else:
                        require(seat not in t["votes"], "Withdraw the vote first")
                        if action == "release":
                            require(seat in owners, "No owner")
                            del owners[seat]
                        elif action == "assign":
                            require(
                                seat not in owners and actor not in t["votes"].values(),
                                "Already assigned or voted",
                            )
                            owners[seat] = actor
                        else:
                            owner = args.get("to")
                            require(
                                owners.get(seat) == actor
                                and type(owner) is str
                                and owner.strip()
                                and owner != actor
                                and owner not in t["votes"].values(),
                                "Owner and new delegate required",
                            )
                            owners[seat] = owner
                    ready = False
                elif action == "vote" and kind == "task":
                    seat, actor = args.get("seat"), args.get("actor")
                    require(seat in t["seats"] and seat not in t["votes"], "Seat unavailable")
                    require(
                        type(actor) is str
                        and actor.strip()
                        and actor not in t["votes"].values(),
                        "Distinct actor required",
                    )
                    require(
                        t.get("owners", {}).get(seat, actor) == actor,
                        "Seat belongs to another actor",
                    )
                    t["votes"][seat] = actor
                    ready = len(t["votes"]) >= t["need"]
                elif action == "signal" and kind == "events":
                    event = args.get("event")
                    require(
                        named(event) and event in n["routes"] and args["token"] == t["token"],
                        "Wrong event or activation",
                    )
                    if "value" in args:
                        s["facts"][event] = args["value"]
                    n = {"then": n["routes"][event]}
                    ready = True
                elif action == "signal" and kind == "wait":
                    require(
                        args.get("event") == t["event"] and args.get("token") == t["token"],
                        "Wrong event or activation",
                    )
                    if "value" in args:
                        s["facts"][n["event"]] = args["value"]
                    ready = True
                else:
                    raise Conflict("Invalid action")
                if ready:
                    del active[path]
                    self._enter(s, base + n["then"])
        return Snapshot(dump(s))

    def preview(self, snapshot: Snapshot, target, path: str):
        s = snapshot.data
        require(
            s["status"] == "running"
            and s["definition"] == self._identity
            and s["name"] == self.name == target.name
            and s["version"] == self.version < target.version,
            "Expected a newer definition",
        )
        require(
            len(s["active"]) == 1 and not s["groups"] and not s["undo"] and "/" not in path,
            "Use a single safe checkpoint",
        )
        old, t = next(iter(s["active"].items()))
        require(
            t["kind"] == "task"
            and path in target._nodes
            and target._nodes[path][1]["kind"] == "task",
            "Map one task to another",
        )
        return {
            "old": old,
            "new": path,
            "reset": t["votes"],
            "before": t["seats"],
            "after": target._nodes[path][1]["seats"],
            "revision": s["revision"],
        }

    def migrate(
        self, snapshot: Snapshot, target: "Flow", path: str, *, now: int, reason: str
    ) -> Snapshot:
        self.preview(snapshot, target, path)
        s = snapshot.data
        require(
            reason.strip() and type(now) is int and now >= s["clock"],
            "Expected reason and monotonic time",
        )
        s.update(
            definition=target._identity,
            version=target.version,
            revision=s["revision"] + 1,
            active={},
            clock=now,
        )
        target._enter(s, path)
        return Snapshot(dump(s))

    def upgrade_to(self, target):
        from .upgrade import Upgrade

        return Upgrade(self, target)

    def compile(self, *, cache_size: int = 0):
        from .design import Compiled

        return Compiled(self, cache_size=cache_size)

    def compare(self, other):
        from .design import Comparison

        return Comparison(self, other)

    def verify(self, properties=None, **options):
        if properties is None:
            from .design import Checks

            require(not options, "Pass options to explore()")
            return Checks(self)

        from .verification import verify

        return verify(self, properties, **options)

    def analyze(self, **options):
        from .analysis import analyze

        return analyze(self, **options)

    def explore(self, **options):
        from .testing import explore

        return explore(self, **options)

    def compatibility(self):
        from .notation import compatibility

        try:
            return compatibility(self.to_bpmn())
        except (ValueError, TypeError) as e:
            return {"accepted": False, "reason": str(e)}

    def to_bpmn(self):
        from .bpmn import export_bpmn

        return export_bpmn(self)

    @classmethod
    def from_bpmn(cls, xml):
        from .bpmn import load_bpmn

        return load_bpmn(xml)

    def after_votes(self, path: str, completed: set[str]) -> str:
        """Stateless bridge for hosts that persist their own authorized votes."""
        prefix, n = self._nodes[path]
        require(
            n["kind"] == "task" and completed.issubset(n["seats"]), "Invalid completed seats"
        )
        return prefix + n["then"] if len(completed) >= n["need"] else path

    def begin_many(self, records, *, now=0, workers=1, chunk_size=256):
        """Bounded, ordered iteration. Opt into threads on free-threaded Python."""
        from itertools import batched

        require(positive(workers) and positive(chunk_size), "Positive workers and chunk size")
        if workers == 1:
            for row in records:
                yield self.start(now=now, **row)
            return
        from concurrent.futures import ThreadPoolExecutor

        chunks = iter(batched(records, chunk_size))

        def batch(rows):
            return [self.start(now=now, **row) for row in rows]

        with ThreadPoolExecutor(max_workers=workers) as pool:
            pending: deque = deque()
            for chunk in chunks:
                pending.append(pool.submit(batch, chunk))
                if len(pending) >= workers * 2:
                    yield from pending.popleft().result()
            for future in pending:
                yield from future.result()

    @property
    def topology(self):
        return freeze(
            {k: tuple(prefix + t for t in edges(n)) for k, (prefix, n) in self._nodes.items()}
        )
