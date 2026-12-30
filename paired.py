"""Matched database comparison with balanced order and identical input commands."""

import json
import os
import statistics
import subprocess
import sys
from pathlib import Path

assert os.environ["FLOW_LAB"] and __debug__
script = """
import sys,time,json
from flowroom import Flow,first,task,end,PostgresStore
i=int(sys.argv[1])
opts={"compact":True} if sys.argv[2]=="compact" else {}
with PostgresStore("",install=i==0,**opts) as db:
 for d,roles in [("maintenance",("safety","quality")),("procurement",("finance","director"))][::1 if i%2 else -1]:
    f=Flow(d+"vote",1,"review",review=task(first(*roles),"done"),done=end())
    db.register(f)
    def wal():
        return db.connection.execute("SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(),'0/0')").fetchone()[0]
    start=wal()
    timings=[]
    for j in range(100):
        key=f"{d}.{i}.{j}"
        t=time.perf_counter_ns()
        db.start(key,f)
        s=db.send(key,"vote",path="review",seat=roles[0],actor="Ada",expected=1,key="v",now=2)
        timings.append((time.perf_counter_ns()-t)/1e6)
        assert s.status=="completed"
    delta=int(wal()-start)
    assert db.replay(key)==s
    print(json.dumps([d,timings,delta]))
"""
versions = {
    k: Path(p).resolve()
    for k, p in zip(["M30", "M55", "M60", "compact"], [*sys.argv[1:], ".", "."], strict=True)
}


def run():
    from itertools import permutations

    data = {}
    for k, p in versions.items():
        assert (p / "flowroom").is_dir()
        subprocess.run([Path(os.environ["FLOW_BIN"]) / "createdb", k.lower()], check=True)
    orders = [
        o
        for i, o in enumerate(permutations(versions))
        if sum(a > b for j, a in enumerate(o) for b in o[j + 1 :]) % 2 == 0
    ]
    for i in range(13):
        for version in orders[i % 12]:
            env = dict(os.environ, PGDATABASE=version.lower())
            env.pop("PYTHONPATH", None)
            out = subprocess.check_output(
                [sys.executable, "-B", "-c", script, str(i), version],
                env=env,
                cwd=versions[version],
                text=True,
            )
            if not i:
                continue
            for line in out.splitlines():
                domain, times, wal = json.loads(line)
                data.setdefault(domain, {}).setdefault(version, []).append(
                    {"ms": times, "wal_bytes": wal}
                )
    Path("paired.json").write_text(json.dumps(data))
    for domain, results in data.items():
        scores = {}
        for version, rows in results.items():
            avg = statistics.median(statistics.mean(r["ms"]) for r in rows)
            scores[version] = avg
            dist = sorted(t for row in rows for t in row["ms"])
            print(
                domain,
                version,
                "median_mean",
                avg,
                "p50,p95,p99",
                statistics.median(dist),
                dist[1139],
                dist[1187],
                "wal",
                statistics.median(row["wal_bytes"] for row in rows) / 100,
                flush=True,
            )
        print(domain, "M60 relative to M55", scores["M60"] / scores["M55"], flush=True)


run()
