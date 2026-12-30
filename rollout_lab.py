"""Large local SQLite migration drill. Reopen after clean and aborted batches."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from flowroom import Flow, Store
from flowroom.samples import example


def run(domain, n=500000):
    source = example(domain)
    plan = source.upgrade_to(Flow.load(source.document | {"version": 2}))
    args = {"job": "pilot", "reason": "v2", "canary": 50}
    with TemporaryDirectory() as root:
        path = Path(root) / "state.db"
        with Store(path) as db:
            for s in db.bulk(
                source, ((f"run{i:06}", {"high": bool(i % 2)}) for i in range(n)), size=500
            ):
                assert s.revision == 1
            start = monotonic()
            assert sum(1 for _, x in plan.rehearse(db, now=1) if "conflict" not in x) == n
            seconds = monotonic() - start
            job = plan.rollout(db, **args)
            assert job.step(now=1).phase == "review"
            job.promote()
            failed = []

            def interrupt(*args):
                failed.append(1)
                if len(failed) == 18:
                    raise ConnectionError
                return True

            try:
                job.step(now=2, accept=interrupt)
            except ConnectionError:
                assert job.status().applied == 50
            else:
                raise AssertionError
        start = monotonic()
        cycles = 0
        for stop in (30000, 60000, n):
            with Store(path) as db:
                job = plan.rollout(db, **args)
                while job.status().applied < stop:
                    result = job.step(now=2, limit=500)
                    assert result.phase in ("running", "done")
                    cycles += 1
        duration = monotonic() - start
        with Store(path) as db:
            assert plan.rollout(db, **args).status().phase == "done"
            assert db.metrics(2)["events"] == n * 2
            assert (
                db.db.execute(
                    "SELECT count(*) FROM runs WHERE version=2 AND revision=2"
                ).fetchone()[0]
                == n
            )
            for i in range(0, n, 200):
                assert db.replay(f"run{i:06}").revision == 2
        return {
            "cases": n,
            "rehearsal_seconds": seconds,
            "migration_seconds": duration,
            "batches_after_canary": cycles,
            "receipts": 2 * n,
            "rollbacks": 1,
            "reopens": 4,
        }


if __name__ == "__main__":
    out = {}
    for domain in ("maintenance", "procurement"):
        out[domain] = run(domain)
        print(domain, out[domain], flush=True)
    Path("rollout.json").write_text(json.dumps(out, indent=2))
