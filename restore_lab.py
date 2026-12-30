"""Called by pg_lab.py either side of a real dump/restore boundary."""

import json
import os
import sys
from pathlib import Path

from flowroom import Dispatch, Flow, PostgresStore, effect, end

assert __debug__ and os.environ["PGHOST"] == "127.0.0.1" and os.environ["PGUSER"] == "lab"
operation = sys.argv[1]
path = Path(sys.argv[2])
with PostgresStore("") as db:
    queue = Dispatch(db, "backup")
    if operation == "stage":
        f = Flow("backup", 1, "hold", hold=effect("reserve", "ok"), ok=end())
        jobs = []
        for domain in ("maintenance", "procurement"):
            queue.publish("restore-" + domain, f)
            jobs.append(queue.claim(5, lease=10))
        path.write_text(json.dumps(jobs))
    elif operation == "commit":
        keys = set()
        for job in json.loads(path.read_text()):
            keys.add((job["run"], job["token"]))
            db.settle(job, now=6, success=True)
        path.with_suffix(".keys").write_text(json.dumps(sorted(keys)))
    else:
        assert operation == "verify" and os.environ["PGDATABASE"] == "restored"
        old = json.loads(path.read_text())
        keys = {tuple(x) for x in json.loads(path.with_suffix(".keys").read_text())}
        assert len(keys) == 2 and not queue.claim(14)
        for old_job in old:
            report = db.reconcile(old_job["run"], now=15, delivered=lambda r, t: (r, t) in keys)
            assert report[0]["delivered"] and report[0]["state"] == "ready"
        for _ in range(2):
            job = queue.claim(15)
            assert (job["run"], job["token"]) in keys
            assert all(job["run"] != x["run"] or job["lease"] != x["lease"] for x in old)
            db.settle(job, now=16, success=True)
        assert not queue.claim(17)
        total = 0
        for (run,) in db.db.execute("SELECT id FROM runs ORDER BY id"):
            s = db.replay(run)
            if run.startswith("restore-"):
                assert s.status == "completed"
            total += 1
        assert db.metrics(17)["runs"] == total
        Path("restore.json").write_text(
            json.dumps(
                {
                    "replayed": total,
                    "external_receipts": len(keys),
                    "suppressed_redeliveries": 2,
                },
                indent=2,
            )
        )
