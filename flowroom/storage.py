"""Opt-in, lossless historical encoding. Keep command keys and every revision."""

from __future__ import annotations

import base64
import json
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .store import Store

from .graph import Flow, Snapshot, dump, positive, require


def compress(text):
    return "~" + base64.b64encode(zlib.compress(text.encode())).decode()


_FIELDS = ("name", "version", "definition", "revision", "serial", "clock", "status", "active")
_TASK = ("need", "seats", "token", "votes")
_EMPTY: dict = {"facts": {}, "groups": {}, "undo": []}


def pack(state):
    """Lossless positional encoding for plain empty-input human snapshots."""
    data = state.data
    if data.keys() != _EMPTY.keys() | set(_FIELDS) or any(
        data[k] != v for k, v in _EMPTY.items()
    ):
        return state._json
    if any(
        t.keys() != set(_TASK) | {"kind"} or t["kind"] != "task"
        for t in data["active"].values()
    ):
        return state._json
    data["active"] = {p: [t[k] for k in _TASK] for p, t in data["active"].items()}
    data["definition"] = base64.b64encode(bytes.fromhex(data["definition"])).decode()
    return "!1" + dump([data[k] for k in _FIELDS])


def expand(text: str) -> str:
    if text.startswith("!1"):
        data = dict(zip(_FIELDS, json.loads(text[2:]), strict=True))
        data["active"] = {
            p: dict(zip(_TASK, values, strict=True), kind="task")
            for p, values in data["active"].items()
        }
        data["definition"] = base64.b64decode(data["definition"], validate=True).hex()
        return dump(_EMPTY | data)
    if text.startswith("~"):
        return zlib.decompress(base64.b64decode(text[1:])).decode()
    return text


def decode(
    store: Store, run: str, raw: str, cache: dict[int, dict[str, Any]] | None = None
) -> Snapshot:
    text = expand(raw)
    if not text.startswith("@"):
        return Snapshot(text)
    n, patch = text[1:].split(":", 1)
    base = int(n)
    if cache is None:
        cache = {}
    if base not in cache:
        row = store.db.execute(
            "SELECT body FROM events WHERE run=? AND revision=?", (run, base)
        ).fetchone()
        require(row and expand(row[0]).startswith("{"), "Missing checkpoint")
        cache.clear()
        cache[base] = json.loads(expand(row[0]))
    return Snapshot(dump(cache[base] | json.loads(patch)))


def stream(
    store: Store, run: str, *, after: int = 0, page_size: int = 256
) -> Iterator[tuple[str, dict[str, Any], Snapshot]]:
    require(
        positive(page_size) and page_size <= 4096 and type(after) is int and after >= 0,
        "Invalid range",
    )
    stop = store.get(run).revision
    cache: dict[int, dict[str, Any]] = {}
    while after < stop:
        page = store.db.execute(
            "SELECT id,revision,cmd,body FROM events WHERE run=? AND revision>? AND revision<=? ORDER BY revision LIMIT ?",
            (run, after, stop, page_size),
        ).fetchall()
        require(page, "History gap")
        for key, rev, cmd, body in page:
            require(rev == after + 1, "Missing revision")
            s = decode(store, run, body, cache)
            require(s.revision == rev, "Wrong snapshot")
            yield key, json.loads(cmd), s
            after = rev


@dataclass(frozen=True, slots=True)
class Footprint:
    events: int
    history_bytes: int
    checkpoints: int


def inspect(store: Store, run: str) -> Footprint:
    store.get(run)
    row = store.db.execute(
        "SELECT count(*),sum(length(cmd)+length(body)),sum(CASE WHEN substr(body,1,1)='@' THEN 0 ELSE 1 END) FROM events WHERE run=?",
        (run,),
    ).fetchone()
    return Footprint(*map(int, row))


def encode(store, run, every, retain):
    count = store.get(run).revision
    anchor: dict = {}
    base = 0
    for _key, cmd, state in stream(store, run):
        data = state.data
        rev = data["revision"]
        raw = state._json
        if rev > count - retain:
            yield rev, raw, len(dump(cmd))
            continue
        candidate = min((raw, compress(raw)), key=len)
        if (rev - 1) % every == 0 or not anchor.keys() <= data.keys():
            anchor, base = data, rev
        else:
            patch = {
                k: v for k, v in data.items() if k not in anchor or dump(anchor[k]) != dump(v)
            }
            candidate = min((candidate, "@" + str(base) + ":" + dump(patch)), key=len)
        yield rev, candidate, len(dump(cmd))


@dataclass(frozen=True, slots=True)
class Compaction:
    run: str
    revision: int
    every: int
    retain: int
    before: int
    after: int

    @property
    def estimated_savings(self) -> int:
        return self.before - self.after

    def execute(self, store):
        from itertools import batched

        with store._transaction(self.run):
            current = store.replay(self.run)
            require(
                current.revision == self.revision
                and inspect(store, self.run).history_bytes == self.before,
                "Stale compaction plan",
            )
            for chunk in batched(encode(store, self.run, self.every, self.retain), 250):
                store.db.executemany(
                    "UPDATE events SET body=? WHERE run=? AND revision=?",
                    ((raw, self.run, rev) for rev, raw, _ in chunk),
                )
            require(
                store.replay(self.run) == current
                and inspect(store, self.run).history_bytes == self.after,
                "Compaction mismatch",
            )
            return inspect(store, self.run)


def plan(
    store: Store, run: str, *, checkpoint_every: int = 100, retain_latest: int = 1
) -> Compaction:
    require(
        positive(checkpoint_every) and type(retain_latest) is int and retain_latest >= 0,
        "Invalid retention",
    )
    with store._transaction(run):
        rev = store.replay(run).revision
        before = inspect(store, run)
        require(
            before.checkpoints == before.events,
            "Existing deltas must be expanded before re-planning",
        )
        total = sum(
            len(raw) + cmd
            for _, raw, cmd in encode(store, run, checkpoint_every, retain_latest)
        )
        return Compaction(
            run, rev, checkpoint_every, retain_latest, before.history_bytes, total
        )


def archive(store, run, file):
    """Write trusted JSON lines to a caller-owned text stream."""
    with store._transaction(run):
        s = store.replay(run)
        lane = store.db.execute(
            "SELECT lane,priority FROM lanes WHERE run=?", (run,)
        ).fetchone()
        file.write(dump({"format": 1, "run": run, "revision": s.revision, "lane": lane}) + "\n")
        seen = set()
        for key, cmd, state in stream(store, run):
            d = state.data
            identity = (d["name"], d["version"])
            if identity not in seen:
                file.write(dump({"definition": store._lookup(*identity).document}) + "\n")
                seen.add(identity)
            file.write(dump({"key": key, "command": cmd, "state": state.data}) + "\n")


def restore(store, file):
    """Use a trusted, seekable archive. Register immutable definitions before the atomic import."""
    header = json.loads(file.readline())
    require(header["format"] == 1 and positive(header["revision"]), "Invalid archive")
    run = header["run"]
    start = file.tell()
    for line in file:
        obj = json.loads(line)
        if "definition" in obj:
            store.register(Flow.load(obj["definition"]))
    file.seek(start)
    with store._transaction(run, True):
        require(
            not store.db.execute("SELECT 1 FROM runs WHERE id=?", (run,)).fetchone(),
            "Existing run",
        )
        n = 0
        for line in file:
            obj = json.loads(line)
            if "definition" in obj:
                continue
            n += 1
            recorded = obj["state"]
            f = store._lookup(recorded["name"], recorded["version"]) if n == 1 else None
            actual = store._write(run, obj["key"], dump(obj["command"]), f)
            require(actual.revision == n and actual._json == dump(recorded), "Archive mismatch")
        require(n == header["revision"], "Incomplete archive")
        if header["lane"]:
            store.db.execute("INSERT INTO lanes VALUES(?,?,?)", (run, *header["lane"]))
        return store.replay(run)


def expand_history(store, run):
    """Return every historic receipt to plain JSON for a downgrade or re-plan."""
    from itertools import batched

    with store._transaction(run):
        current = store.replay(run)
        for page in batched(stream(store, run), 250):
            store.db.executemany(
                "UPDATE events SET body=? WHERE run=? AND revision=?",
                ((state._json, run, state.revision) for _, _, state in page),
            )
        store.db.execute(
            "UPDATE runs SET body=? WHERE id=? AND substr(body,1,2)='!1'", (current._json, run)
        )
        require(store.replay(run) == current, "Expansion mismatch")
        return inspect(store, run)
