"""Host-owned integration functions. No optional package is imported here."""

from collections.abc import Callable, Iterator, Mapping
from dataclasses import asdict, dataclass, is_dataclass

from .graph import Flow, Snapshot, require
from .store import Store


@dataclass(frozen=True, slots=True)
class TypedFlow[F]:
    model: type[F]
    flow: Flow

    def facts(self, record: F) -> dict:
        if (
            type(record) is not self.model
            or not is_dataclass(record)
            or isinstance(record, type)
        ):
            raise TypeError("Use an instance of the declared dataclass")
        return asdict(record)

    def start(self, record: F, *, now: int = 0) -> Snapshot:
        return self.flow.start(now=now, **self.facts(record))


type Delivery = Callable[[str, int], None]
type Sink = Callable[[str, int, dict], None]


@dataclass(frozen=True, slots=True)
class Ports:
    store: Store

    def decide(
        self,
        run: str,
        flow: Flow,
        facts: dict,
        decision: Callable[[dict], Mapping[str, object]],
        *,
        now: int,
    ) -> Snapshot:
        from copy import deepcopy

        inputs = deepcopy(facts)
        outputs: dict = dict(decision(deepcopy(inputs)))
        require(
            not ({"now", "run", "flow", "key"} & (inputs.keys() | outputs.keys())),
            "Reserved input",
        )
        require(not inputs.keys() & outputs.keys(), "Decision would overwrite inputs")
        return self.store.start(run, flow, now=now, **inputs, **outputs)

    def publish(self, run: str, write: Sink, *, after: int = 0, limit: int = 100) -> int:
        """Send revisions to an idempotent projection. Save returned cursor in the host."""
        for rev, cmd, s in self.store.case(run).timeline(after=after, limit=limit):
            write(run, rev, {"action": cmd["action"], "status": s.status, "pending": s.pending})
            after = rev
        return after

    def rows(self, desk, actor: str, seat: str) -> Iterator[dict]:
        require(desk.store is self.store, "Mismatched store")
        for run, path, due in desk.inbox(actor, seat):
            yield {"run": run, "path": path, "due": due, "seat": seat}

    def deliver(self, handlers: Mapping[str, Delivery], *, clock: Callable[[], float]) -> bool:
        from .worker import work_once

        return work_once(self.store, handlers, clock=clock)
