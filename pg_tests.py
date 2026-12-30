"""Private test cluster only. Launch through pg_lab.py."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from threading import Barrier
from time import perf_counter

from flowroom import Conflict, Flow, PostgresStore, Store, delay, effect, end, first, task
from flowroom.samples import example

assert __debug__ and os.environ["PGHOST"] == "127.0.0.1" and os.environ["PGUSER"] == "lab"


def trial(name):
    f = example(name)
    roles = ("safety", "quality") if name == "maintenance" else ("finance", "director")
    with PostgresStore("") as db:
        for i in range(20):
            db.start(f"{name}-{i}", f, high=False)
        assert len(db.inbox(roles[0])) == 20
        barrier = Barrier(2)

        def contender(actor):
            wins = 0
            with PostgresStore("") as client:
                for i in range(20):
                    barrier.wait(10)
                    try:
                        client.send(
                            f"{name}-{i}",
                            "vote",
                            key=actor,
                            expected=1,
                            now=1,
                            path="routine",
                            seat=actor,
                            actor=actor,
                        )
                    except Conflict:
                        continue
                    wins += 1
            return wins

        with ThreadPoolExecutor(2) as pool:
            assert sum(pool.map(contender, roles)) == 20
        for i in range(20):
            assert db.replay(f"{name}-{i}").revision == 2
        unit = Flow(name + "effect", 1, "book", book=effect("reserve", "done"), done=end())
        db.start(name, unit)
        script = """import os,json
from flowroom import PostgresStore
db=PostgresStore("")
job=db.claim(1,seconds=2)
print(json.dumps(job),flush=True)
os._exit(72)"""
        child = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
        assert child.returncode == 72, child.stderr
        old = json.loads(child.stdout)
        assert not db.claim(2)
        new = db.claim(3, seconds=4)
        assert new["token"] == old["token"] and new["lease"] != old["lease"]
        try:
            db.settle(old, now=3, success=True)
        except Conflict:
            pass
        else:
            raise AssertionError("stale worker")
        db.renew(new, now=5, seconds=20)
        assert db.claim(8) is None
        db.settle(new, now=9, success=True)
        assert db.replay(name).status == "completed"
        for i in range(100):
            db.start(f"{name}job{i}", unit)

        def drain(_):
            seen = []
            with PostgresStore("") as c:
                while job := c.claim(10):
                    seen.append(job["run"])
                    c.settle(job, now=11, success=True)
            return seen

        start = perf_counter()
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(drain, range(8)))
        elapsed = perf_counter() - start
        flat = sum(results, [])
        assert len(set(flat)) == len(flat) == 100
        assert all(db.replay(k).status == "completed" for k in flat)
        # An interrupted transaction must leave the prior receipt, assignments and log intact.
        db.start(name + "kill", f, high=False)
        crash = subprocess.run(
            [
                sys.executable,
                "-c",
                f"""import os
from flowroom import PostgresStore
db=PostgresStore("")
with db.connection.transaction():
 db.send("{name}kill","vote",path="routine",seat="{roles[0]}",actor="one",expected=1,key="crash",now=1)
 os._exit(75)""",
            ]
        )
        assert crash.returncode == 75 and db.replay(name + "kill").revision == 1
        timer = Flow(name + "clock", 1, "pause", pause=delay(2, "done"), done=end())
        db.start(name + "timer", timer)
        assert db.sweep(2) == [name + "timer"] and not db.sweep(2)
        assert db.replay(name + "timer").status == "completed"
        return {
            "vote_races": 20,
            "workers": 8,
            "completed_by_worker": list(map(len, results)),
            "drain_seconds": elapsed,
            "reclaimed": True,
            "crash_rollback": True,
        }


def speed(name):
    roles = ("safety", "quality") if name == "maintenance" else ("finance", "director")
    f = Flow(name + "vote", 1, "review", review=task(first(*roles), "done"), done=end())
    times = {"postgres": [], "sqlite_memory": []}
    with Store() as sq, PostgresStore("") as pg:
        for i in range(6):
            for label, db in [("postgres", pg), ("sqlite_memory", sq)][:: 1 if i % 2 else -1]:
                t = perf_counter()
                for j in range(50):
                    k = f"{name}vote{i}-{j}"
                    db.start(k, f)
                    s = db.send(
                        k,
                        "vote",
                        path="review",
                        seat=roles[0],
                        actor="Ada",
                        expected=1,
                        key="v",
                        now=2,
                    )
                    assert s.status == "completed"
                ms = (perf_counter() - t) * 20
                if i:
                    times[label].append(ms)
    return {k: {"median_ms": median(v), "samples_ms": v} for k, v in times.items()}


try:
    PostgresStore("")
except Exception as exc:
    import psycopg

    assert isinstance(exc, psycopg.errors.UndefinedTable)
else:
    raise AssertionError("Unexpected pre-existing schema")
with PostgresStore("", install=True) as setup:
    assert setup.metrics(0)["runs"] == 0
    with setup.connection.transaction():
        try:
            setup.register(example())
        except ValueError:
            pass
        else:
            raise AssertionError("Nested registration")
data = {
    name: trial(name) | {"one_vote": speed(name)} for name in ("maintenance", "procurement")
}
Path("postgres.json").write_text(json.dumps(data, indent=2))
print(data)


def operations(domain):
    from flowroom import Dispatch

    unit = Flow(domain + "jobs", 1, "book", book=effect("send", "done"), done=end())
    with PostgresStore("") as db:
        q = Dispatch(db, "notify")
        for i in range(40):
            q.publish(domain + str(i), unit, priority=i)
        assert db.claim(100) is None

        def drain(i):
            with PostgresStore("") as worker:
                queue = Dispatch(worker, "notify")
                queue.pulse(str(i), 100)
                keys = []
                while job := queue.claim(100):
                    keys.append(job["run"])
                    worker.settle(job, now=100, success=True)
                return keys

        with ThreadPoolExecutor(4) as executor:
            keys = sum(executor.map(drain, range(4)), [])
        assert len(keys) == len(set(keys)) == 40
        assert len(q.stale(101)) == 4
        model = example(domain)
        run = domain + "batch"
        db.start(run, model, high=True)
        cmd = {
            "action": "vote",
            "expected": 1,
            "key": "a",
            "now": 1,
            "seat": model.document["nodes"]["panel"]["seats"][0],
            "actor": "Ada",
            "path": "panel",
        }
        try:
            db.batch(run, [cmd, cmd | {"key": "b"}])
        except Conflict:
            pass
        else:
            raise AssertionError("Batch committed")
        state = db.get(run)
        assert state.revision == 1
        target = Flow.load(model.document | {"version": 2})
        upgraded = model.upgrade_to(target).apply(
            db, run, expected=1, key="next", reason="upgrade", now=1
        )
        assert db.case(run).verify(state) == upgraded
        return {"delivered": len(keys), "rollback": True, "upgrade": True}


Path("operations.json").write_text(json.dumps({d: operations(d) for d in data}, indent=2))


def native_pipeline():
    from flowroom import quorum
    from flowroom.storage import expand_history

    f = Flow("bulk50", 1, "q", q=task(quorum(2, "x", "y"), "d"), d=end())
    with PostgresStore("") as db:
        with db.pipeline() as p:
            p.start("flow50", f)
            p.send("flow50", "vote", key="a", expected=1, now=2, path="q", seat="x", actor="A")
            p.send("flow50", "vote", key="b", expected=2, now=3, path="q", seat="y", actor="B")
        assert p.results[-1] == db.replay("flow50")
        db.compaction_plan("flow50").execute(db)
        assert expand_history(db, "flow50").events == 3
        for _ in range(2):
            with db.pipeline() as p:
                p.start("flow50", f)
                p.start("another50", f)
            assert p.results[0].revision == 1
        with db.pipeline() as p:
            p.start("timed50", example("maintenance"), high=True)
        assert db.get("timed50").due == 86400
        with db.pipeline() as p:
            p.start("effect50", Flow("ef50", 1, "e", e=effect("print", "d"), d=end()))
        assert "effect50" in db.due(0, limit=1000)
        try:
            with db.pipeline() as p:
                p.start("fresh50", f)
                p.send("another50", "vote", expected=10, key="bad", now=0)
        except Conflict:
            pass
        else:
            raise AssertionError
        assert not db.db.execute("SELECT id FROM runs WHERE id='fresh50'").fetchone()


native_pipeline()


def fleet_and_rollout():
    from flowroom import Fleet

    with PostgresStore("") as db:
        f = Flow("move55", 1, "a", a=task(first("m"), "d"), d=end())
        for i in range(20):
            db.start(f"move55-{i}", f)
        plan = f.upgrade_to(Flow.load(f.document | {"version": 2}))
        j = plan.rollout(db, job="r55", reason="upgrade", canary=2)
        assert j.step(now=1).phase == "review"
        j.promote()

        def move(i):
            with PostgresStore("", install=False) as client:
                from flowroom.rollout import Rollout

                job = Rollout(client, plan, "r55", "upgrade", 2)
                return job.step(now=2, limit=5)

        with ThreadPoolExecutor(4) as pool:
            list(pool.map(move, range(4)))
        assert j.status().applied == 20
        fleet = Fleet(db)
        flow = Flow("box55", 1, "a", a=effect("pack55", "d"), d=end())
        for i in range(12):
            run = f"box55-{i}"
            db.start(run, flow)
            fleet.assign(run, "ab"[i % 2])

        def take(i):
            with PostgresStore("", install=False) as client:
                scheduler = Fleet(client, install=False)
                member = scheduler.join(str(i), 1)
                return member, scheduler.claim(
                    member, {"pack55"}, 1, versions={("box55", 1)}, per_tenant=2
                )

        with ThreadPoolExecutor(8) as pool:
            rows = list(pool.map(take, range(8)))
        jobs = [(m, x) for m, x in rows if x]
        assert len(jobs) == len({x["run"] for m, x in jobs}) == 4
        for member, job in jobs:
            fleet.finish(member, job, now=2, success=True)
            assert db.replay(job["run"]).status == "completed"


fleet_and_rollout()


def packed_receipts():
    from flowroom import Desk, quorum
    from flowroom.storage import expand_history

    model = Flow("packed", 1, "q", q=task(quorum(2, "a", "b"), "d"), d=end())
    with PostgresStore("", compact=True) as client, PostgresStore("") as reader:
        start = client.start("short", model)
        assert reader.get("short") == start
        assert (
            reader.db.execute("SELECT body FROM runs WHERE id='short'")
            .fetchone()[0]
            .startswith("!1")
        )
        assert Desk(reader, lambda *a: True).inbox("Ada", "a")
        vote = {"path": "q", "seat": "a", "actor": "Ada", "expected": 1, "key": "a", "now": 1}
        receipt = client.send("short", "vote", **vote)
        assert receipt == reader.send("short", "vote", **vote) == reader.replay("short")
        assert reader.case("short").at(revision=1) == start
        expand_history(reader, "short")
        assert (
            reader.db.execute("SELECT body FROM runs WHERE id='short'").fetchone()[0]
            == receipt._json
        )
        final = client.send(
            "short", "vote", path="q", seat="b", actor="Ben", expected=2, key="b", now=2
        )
        assert reader.replay("short") == final
        client.start("mixed", model)
        assert reader.send("mixed", "vote", **vote) == client.replay("mixed")
        assert client.start("withfacts", model, tag=17) == reader.replay("withfacts")


packed_receipts()


def wider_receipts():
    from flowroom import everyone

    with PostgresStore("") as db:
        names = [f"role{i}" for i in range(6)]
        f = Flow("wide", 1, "q", q=task(everyone(*names), "d"), d=end())
        for key in ("wide-A", "wide-B"):
            db.start(key, f)
            for i, name in enumerate(names):
                db.send(
                    key,
                    "vote",
                    seat=name,
                    path="q",
                    actor=name,
                    expected=i + 1,
                    key=name,
                    now=i,
                )
            assert db.replay(key).status == "completed"


wider_receipts()


def projection_boundary():
    with PostgresStore("", compact=True) as db:
        flow = Flow(
            "task_to_timer", 1, "q", q=task(first("a"), "timer"), timer=delay(10, "d"), d=end()
        )
        db.start("edge", flow)
        args = {
            "path": "q",
            "actor": "Jo",
            "seat": "a",
            "key": "approve",
            "expected": 1,
            "now": 2,
        }
        after = db.send("edge", "vote", **args)
        assert after.due == 12
        assert db.send("edge", "vote", **args) == after == db.replay("edge")
        assert "edge" in db.due(12, limit=1000)


projection_boundary()


def prepared_retries():
    f = Flow("prepared", 1, "q", q=task(first("a"), "d"), d=end())
    for compact in (True, False):
        prefix = f"cached{compact}"
        with PostgresStore("", compact=compact) as db:
            first_state = db.start(prefix, f, key="key1")
            second = db.start(prefix + "b", f, key="key2")
            assert first_state == second == db.replay(prefix + "b")
            assert db.start(prefix + "b", f, key="key2") == second
            assert db.start(prefix + "facts", f, amount=2).data["facts"] == {"amount": 2}
            assert db.start(prefix + "time", f, now=1).data["clock"] == 1
            try:
                db.start(prefix + "b", f, key="key2", amount=4)
            except ValueError:
                pass
            else:
                raise AssertionError("Receipt accepted a different command")
            assert db.get(prefix + "b") == second


prepared_retries()
