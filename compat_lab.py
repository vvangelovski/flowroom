"""Restore live M30 and M55 SQLite and PostgreSQL records. Only run via cluster.py."""

import json
import os
import subprocess
import sys
from pathlib import Path

from flowroom import PostgresStore, Store
from flowroom.storage import expand_history

assert os.environ["FLOW_LAB"] and __debug__
script = """
import sys
from flowroom import Store,PostgresStore
from flowroom.samples import example
mode,path,op=sys.argv[1:]
with Store(path) if mode=="sqlite" else PostgresStore("",install=op=="create") as db:
 for domain in ("maintenance","procurement"):
    f=example(domain)
    for i in range(30):
        run=f"{domain}-{i}"
        seat=f.document["nodes"]["panel"]["seats"][0]
        if op=="create":
            db.start(run,f,high=True)
            db.send(run,"vote",seat=seat,actor="A",expected=1,now=1,key="a",path="panel")
        else:
            assert db.replay(run)==db.get(run)
            assert db.get(run).pending==("sign",)
"""
data = {}
for version, base in zip(("M30", "M55"), sys.argv[1:], strict=True):
    assert (Path(base) / "flowroom").is_dir()
    dbname = version.lower()
    subprocess.run([Path(os.environ["FLOW_BIN"]) / "createdb", dbname], check=True)
    for mode in ("sqlite", "pg"):
        path = str(Path(os.environ["FLOW_LAB"]) / (version + ".sqlite"))

        def legacy(op, base=base, mode=mode, path=path, dbname=dbname):
            env = dict(os.environ, PGDATABASE=dbname)
            env.pop("PYTHONPATH", None)
            subprocess.run(
                [sys.executable, "-B", "-c", script, mode, path, op],
                check=True,
                cwd=base,
                env=env,
            )

        legacy("create")
        with (
            Store(path)
            if mode == "sqlite"
            else PostgresStore("dbname=" + dbname, install=True) as db
        ):
            assert db.metrics(0)["runs"] == 60
            for domain, seat in [("maintenance", "quality"), ("procurement", "director")]:
                assert len(db.inbox(seat)) == 30
                for i in range(30):
                    run = f"{domain}-{i}"
                    assert db.replay(run) == db.get(run)
                    args = {
                        "seat": seat,
                        "actor": "B",
                        "expected": 2,
                        "now": 2,
                        "key": "b",
                        "path": "panel",
                    }
                    state = db.send(run, "vote", **args)
                    assert state.pending == ("sign",)
                    db.compaction_plan(run, retain_latest=0).execute(db)
                    assert db.send(run, "vote", **args) == state
                    expand_history(db, run)
                    assert db.replay(run) == state
        legacy("read")
        data[version + "_" + mode] = 60
Path("compatibility.json").write_text(json.dumps(data, indent=2))
print(data)
