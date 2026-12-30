"""Optional host bridges. No Room is imported when Flowroom starts."""

from dataclasses import dataclass

from .graph import require
from .ports import Ports


@dataclass(frozen=True, slots=True)
class Rooms(Ports):
    def decisionroom(self, run, flow, table, facts, *, now: int, project=None):
        from decisionroom.tables import receipt, verify

        def decide(inputs):
            record = receipt(table, inputs)
            require(verify(record), "Inconsistent decision")
            extra = project(record["route"]) if project else {}
            require(not {"decision", "route"}.intersection(extra), "Reserved output")
            return {"decision": record, "route": record["route"], **extra}

        return self.decide(run, flow, facts, decide, now=now)

    def ticketroom(self, run, upsert, *, after=0, limit=100):
        """Replace the projected open seat set, even when empty. Host fences old revisions."""
        from .store import inbox_rows

        for rev, _, s in self.store.case(run).timeline(after=after, limit=limit):
            upsert(run, rev, sorted(inbox_rows(s)))
            after = rev
        return after

    def ledgerroom(self, run, append, *, after=0, limit=100):
        return self.publish(run, append, after=after, limit=limit)

    def viewroom(self, desk, actor, seat):
        return list(self.rows(desk, actor, seat))

    def backroom(self, desk, actor, seat):
        from backroom.display import Value

        return [
            {k: Value(content=v, raw=v) for k, v in row.items()}
            for row in self.rows(desk, actor, seat)
        ]

    def frontroom(self, desk, identity, seat):
        from frontroom.datablocks import DataBlock

        class Inbox(DataBlock):
            def get_records(block, value, request):
                actor = identity(request)
                return self.viewroom(desk, actor, seat) if actor else []

        return Inbox()

    def fieldroom(self, desk, actor, commands):
        require(desk.store is self.store and actor, "Use authenticated identity")
        for cmd in commands:
            require(
                set(cmd) == {"key", "run", "expected", "seat", "path", "now"},
                "Expected offline vote",
            )
            yield from desk.bulk([cmd | {"action": "vote", "actor": actor}])

    def mailroom(self, enqueue, *, clock):
        from .dispatch import Dispatch

        return Dispatch(self.store, "mail").work(
            "mailroom",
            {"mail": lambda run, token: enqueue(run=run, idempotency_key=(run, token))},
            clock=clock,
        )

    def engineroom(self, lane, submit, *, now, lease=60):
        from .dispatch import Dispatch

        job = Dispatch(self.store, lane).claim(now, lease=lease)
        if not job:
            return None
        submit(job.copy())
        return job
