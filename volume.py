"""Disk stress test on SQLite. Dedicated scratch file, bounded transactions."""

import json
import resource
import shutil
import sys
import tempfile
import time
from pathlib import Path

from flowroom import Flow, Store, choose, end, wait


def run(n):
    model = Flow(
        "inspection",
        1,
        "check",
        check=wait("done", "route"),
        route=choose("done", "finish", "check"),
        finish=end(),
    )
    start = time.monotonic()
    with tempfile.TemporaryDirectory(dir=".") as base:
        file = Path(base) / "volume.db"
        with Store(file) as db:
            for i in range(0, n, 100):
                if i % 10000 == 0:
                    print(i, round(time.monotonic() - start), file.stat().st_size, flush=True)
                    if shutil.disk_usage(base).free < 2000000000:
                        raise RuntimeError("Keep 2 GB free")
                with db.pipeline() as p:
                    for j in range(i, min(i + 100, n)):
                        p.start(str(j), model)
                        for rev in range(1, 10):
                            p.send(
                                str(j),
                                "signal",
                                key=str(rev),
                                expected=rev,
                                now=rev,
                                path="check",
                                token=rev,
                                event="done",
                                value=False,
                            )
            report = db.metrics(10)
            assert report["status_running"] == n and report["events"] == 10 * n
            for j in range(0, n, max(1, n // 500)):
                assert db.replay(str(j)).revision == 10
            result = {
                "runs": n,
                "events": 10 * n,
                "elapsed": time.monotonic() - start,
                "disk_bytes": file.stat().st_size,
                "peak_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            }
            Path("volume.json").write_text(json.dumps(result, indent=2))
            print(result)


if __name__ == "__main__":
    run(int(sys.argv[1]))
