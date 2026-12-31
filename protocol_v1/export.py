"""Generate observations from fresh local runs and deliberate receipt faults."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from flowroom import Store

from .coordinator import Host, sql
from .integration import Peers
from .model import Intent, encode

A = Intent()
B = Intent("r2", b"beta", 2)
G = Intent("r3", b"gamma", 2)


def host(root: Path) -> Host:
    return Host(root, Peers(), lambda i: i.actor == "A")


def finish(h: Host, i: Intent, now: int = 1) -> None:
    h.admit(i)
    if h.verdict(i) == "verified":
        return
    w = h.claim(i, now)
    for _ in range(4):
        if h.advance(w, now) == "done":
            return
    raise AssertionError("no progress")


def observe(h: Host, i: Intent, name: str) -> dict[str, Any]:
    def project(body: str) -> dict[str, Any]:
        fields: dict[str, Any] = json.loads(body)
        for k in ("bytes", "actor", "source"):
            del fields[k]
        return fields

    with Store(h.flow) as db:
        state = db.replay(i.run)
    result: dict[str, Any] = {
        "case": name,
        "intent": project(state.data["facts"]["intent"]),
        "settled": state.status == "completed",
        "verdict": h.verdict(i),
    }
    for kind in ("artifact", "event"):
        with sql(h.root / kind) as conn:
            row = conn.execute(
                "select receipt from pins where tenant=? and k=? and n=?",
                (i.tenant, i.key, i.revision),
            ).fetchone()
            result[kind] = project(row[0]) if row else None
    return result


def generate() -> bytes:
    rows = []
    for case in (
        "intent_only",
        "published",
        "appended",
        "complete",
        "split",
        "lost_event",
        "lost_artifact",
        "stale",
        "wrong_tenant",
        "corrupt",
    ):
        with TemporaryDirectory() as d:
            h = host(Path(d) / "db")
            h.install()
            i = A
            if case in ("split", "stale"):
                finish(h, A)
                i = B
            h.admit(i)
            steps = {"intent_only": 0, "published": 1, "appended": 2, "stale": 1}.get(case, 3)
            if steps:
                w = h.claim(i, 1)
                for _ in range(steps):
                    h.advance(w, 1)
            if case.startswith("lost_"):
                with sql(h.root / case[5:]) as c:
                    c.execute("delete from pins")
            if case in ("split", "wrong_tenant", "stale", "corrupt"):
                kind = "artifact" if case in ("stale", "corrupt") else "event"
                fields = json.loads(i.bound)
                fields.update(
                    {
                        "wrong_tenant": {"tenant": "west"},
                        "stale": {"fence": 1},
                        "corrupt": {"size": 6},
                        "split": json.loads(G.bound),
                    }[case]
                )
                text = encode(fields)
                with sql(h.root / kind) as c:
                    c.execute(
                        "update pins set receipt=?,op=?,content=? where n=?",
                        (
                            text,
                            fields["op"],
                            text.encode() if kind == "event" else i.data,
                            i.revision,
                        ),
                    )
            rows.append(observe(h, i, case))
    return (json.dumps(rows, indent=2, allow_nan=False) + "\n").encode()


if __name__ == "__main__":
    import sys

    sys.stdout.buffer.write(generate())
