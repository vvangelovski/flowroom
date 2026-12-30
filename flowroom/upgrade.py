"""Immutable migration policy, with explicit decisions for votes and deadlines."""

from __future__ import annotations

from dataclasses import dataclass, replace

from .graph import Conflict, Flow, Snapshot, deadline, dump, require


@dataclass(frozen=True, slots=True)
class Upgrade:
    source: Flow
    target: Flow
    paths: tuple[tuple[str, str], ...] = ()
    keep: tuple[str, ...] = ()
    reset: tuple[str, ...] = ()
    timers: str = "keep"

    def __post_init__(self):
        require(
            self.source.name == self.target.name and self.target.version > self.source.version,
            "Expected newer definition",
        )
        require(
            not set(self.keep).intersection(self.reset) and self.timers in ("keep", "restart"),
            "Conflicting policy",
        )
        require(len(dict(self.paths)) == len(self.paths), "Duplicate source")
        for old, new in self.paths:
            require(
                old in self.source._nodes
                and new in self.target._nodes
                and self.source._nodes[old][0] == self.target._nodes[new][0],
                "Map within a branch",
            )

    def rename(self, old: str, new: str) -> Upgrade:
        return replace(self, paths=(*self.paths, (old, new)))

    def preserve_votes(self, *seats: str) -> Upgrade:
        return replace(self, keep=(*self.keep, *seats))

    def reset_votes(self, *seats: str) -> Upgrade:
        return replace(self, reset=(*self.reset, *seats))

    def deadlines(self, mode: str) -> Upgrade:
        return replace(self, timers=mode)

    def policy(self):
        return {
            "paths": self.paths,
            "keep": self.keep,
            "reset": self.reset,
            "timers": self.timers,
        }

    def convert(self, snapshot: Snapshot, now: int) -> Snapshot:
        d = snapshot.data
        require(
            type(now) is int
            and now >= d["clock"]
            and d["definition"] == self.source._identity
            and d["status"] == "running"
            and not d["undo"],
            "Unsafe checkpoint",
        )
        for group in d["groups"]:
            a = self.source._nodes[group][1]
            b = self.target._nodes.get(group, ("", {}))[1]
            require(
                all(a.get(k) == b.get(k) for k in ("kind", "need", "enabled_by"))
                and set(a["branches"]) == set(b["branches"]),
                "Changed active join",
            )
        active = {}
        for old, t in d["active"].items():
            new = dict(self.paths).get(old, old)
            n = self.target._nodes.get(new, ("", {}))[1]
            kind = t["kind"]
            require(
                new not in active
                and kind == n.get("kind")
                and kind in ("task", "delay", "wait", "events"),
                "Unsafe mapping",
            )
            src = self.source._nodes[old][1]
            if kind == "events":
                require(t["routes"] == n["routes"], "Changed pending event routes")
            if kind == "task":
                require(
                    src.get("remind") == n.get("remind")
                    and (not n.get("remind") or "due" in t),
                    "Resolve active reminder first",
                )
                kept = {}
                for seat, actor in t["votes"].items():
                    require(
                        seat in self.reset or (seat in self.keep and seat in n["seats"]),
                        "Declare vote disposition",
                    )
                    if seat in self.keep:
                        kept[seat] = actor
                require(len(kept) < n["need"], "Would auto-approve")
                require(
                    set(t.get("owners", {})) <= set(n["seats"]), "Release obsolete owners first"
                )
                t.update(votes=kept, seats=n["seats"], need=n["need"])
            if kind == "wait":
                require(n["event"] == t["event"], "Changed pending event")
            seconds = n.get("timeout") or n.get("seconds")
            if "due" in t:
                require(seconds and t["due"] > now, "Resolve old deadline first")
            if seconds and (self.timers == "restart" or "due" not in t):
                t["due"] = deadline(n, now)
            active[new] = t
        d.update(
            active=active,
            clock=now,
            version=self.target.version,
            definition=self.target._identity,
            revision=snapshot.revision + 1,
        )
        return Snapshot(dump(d))

    def preview(self, snapshot: Snapshot, *, now: int):
        return snapshot.diff(self.convert(snapshot, now))

    def apply(
        self, store, run: str, *, expected: int, now: int, key: str, reason: str
    ) -> Snapshot:
        store.register(self.source)
        store.register(self.target)
        return store.send(
            run,
            "upgrade",
            expected=expected,
            now=now,
            key=key,
            reason=reason,
            source=self.source.version,
            version=self.target.version,
            policy=self.policy(),
        )

    def batch(self, store, rows, *, now: int, reason: str, job: str, dry_run=True):
        require(job.strip() and reason.strip(), "Job and reason required")
        for run, rev in rows:
            try:
                if dry_run:
                    state = store.get(run)
                    require(state.revision == rev, "Stale revision")
                    yield run, self.preview(state, now=now)
                else:
                    yield (
                        run,
                        self.apply(
                            store,
                            run,
                            expected=rev,
                            now=now,
                            key=f"upgrade/{job}/{rev}",
                            reason=reason,
                        ),
                    )
            except (Conflict, KeyError) as e:
                yield run, {"conflict": str(e)}

    def suggestions(self):
        """Only suggest uniquely matching tasks. The caller accepts each rename."""
        src = self.source._nodes
        dst = self.target._nodes
        result = {}
        for path, (prefix, n) in src.items():
            if path in dst:
                continue
            candidates = [
                key
                for key, (base, node) in dst.items()
                if base == prefix and key not in src and node == n
            ]
            if (
                len(candidates) == 1
                and sum(
                    node == n and base == prefix and key not in dst
                    for key, (base, node) in src.items()
                )
                == 1
            ):
                result[path] = candidates[0]
        return result

    def rehearse(self, store, *, now: int, limit=500):
        from .rollout import rehearse

        return rehearse(self, store, now=now, limit=limit)

    def shadow(self, store, run):
        from .rollout import shadow

        return shadow(self, store, run)

    def rollout(self, store, *, job: str, reason: str, canary: int = 10):
        from .rollout import Rollout

        return Rollout(store, self, job, reason, canary).prepare()

    def reverse(self, *, version: int) -> Upgrade:
        """Restore earlier logic in a new version only for lossless renames."""
        require(not self.reset and self.timers == "keep", "Destructive policy")
        require(
            len(set(dict(self.paths).values())) == len(self.paths), "Ambiguous reverse mapping"
        )
        mapping = dict(self.paths)
        require(
            mapping.get(self.source.start_at, self.source.start_at) == self.target.start_at,
            "Changed entry",
        )
        for old, (prefix, node) in self.source._nodes.items():
            new = dict(self.paths).get(old, old)
            require(new in self.target._nodes, "Removed node")
            other = self.target._nodes[new][1]
            for port in ("then", "expired", "yes", "no"):
                dest = node.get(port)
                if dest:
                    require(
                        other.get(port)
                        and mapping.get(prefix + dest, prefix + dest) == prefix + other[port],
                        "Changed routing",
                    )
            require(
                {k: v for k, v in node.items() if k not in ("then", "expired", "yes", "no")}
                == {
                    k: v for k, v in other.items() if k not in ("then", "expired", "yes", "no")
                },
                "Changed node semantics",
            )
        require(
            len({dict(self.paths).get(k, k) for k in self.source._nodes})
            == len(self.source._nodes)
            == len(self.target._nodes),
            "Ambiguous nodes",
        )
        restored = Flow.load(self.source.document | {"version": version})
        return Upgrade(self.target, restored, tuple((b, a) for a, b in self.paths), self.keep)
