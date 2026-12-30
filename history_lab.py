"""Compare logical event payloads before and after lossless compaction."""

import io
import json
import time
from dataclasses import asdict
from pathlib import Path

from flowroom import Flow, Store, choose, end, wait
from flowroom.storage import archive, restore


def measure(name):
    flow = Flow(
        name,
        1,
        "review",
        review=wait("approved", "test"),
        test=choose("approved", "done", "review"),
        done=end(),
    )
    with Store() as db, Store() as other:
        db.start("run", flow, items=[{"sku": i, "quantity": i % 20} for i in range(100)])
        for i in range(1, 1001):
            db.send(
                "run",
                "signal",
                key=str(i),
                expected=i,
                now=i,
                event="approved",
                path="review",
                value=i == 1000,
                token=i,
            )
        initial = db.replay("run")
        plan = db.compaction_plan("run", checkpoint_every=100)
        stats = plan.execute(db)
        assert stats.history_bytes < plan.before * 0.4
        start = time.monotonic()
        assert db.replay("run") == initial
        elapsed = time.monotonic() - start
        file = io.StringIO()
        archive(db, "run", file)
        file.seek(0)
        assert restore(other, file) == initial
        assert all(a == b for a, b in zip(db.stream("run"), other.stream("run"), strict=True))
        return {"plan": asdict(plan), "result": asdict(stats), "replay_seconds": elapsed}


if __name__ == "__main__":
    Path("history.json").write_text(
        json.dumps({d: measure(d) for d in ["maintenance", "procurement"]}, indent=2)
    )
