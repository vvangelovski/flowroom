"""Aggregate operations data without returning actors, case keys or payloads."""

import sqlite3
from contextlib import closing
from pathlib import Path

from .graph import require


def dashboard(store, *, now: int, stale: int = 60) -> dict:
    require(stale > 0, "Invalid heartbeat window")
    db = store.db
    flows = [
        {"name": n, "version": v, "status": s, "cases": c}
        for n, v, s, c in db.execute(
            "SELECT r.name,r.version,g.status,count(*) FROM runs r JOIN gauges g ON r.id=g.run GROUP BY 1,2,3 ORDER BY 1,2,3"
        )
    ]
    deadlines = [
        {"name": n, "overdue_seats": c, "oldest_seconds": now - t}
        for n, c, t in db.execute(
            "SELECT r.name,count(*),min(s.due) FROM runs r JOIN seats s ON r.id=s.run WHERE s.due<=? GROUP BY 1 ORDER BY 1",
            (now,),
        )
    ]
    lanes = [
        {"lane": lane, "workers": c, "stale": x}
        for lane, c, x in db.execute(
            "SELECT lane,count(*),sum(CASE WHEN at<? THEN 1 ELSE 0 END) FROM pulses GROUP BY 1 ORDER BY 1",
            (now - stale,),
        )
    ]
    return {
        "at": now,
        "metrics": store.metrics(now),
        "flows": flows,
        "deadlines": deadlines,
        "workers": lanes,
    }


def read_only(path, *, now: int) -> dict:
    from types import MethodType, SimpleNamespace

    from .store import Store

    uri = Path(path).resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        proxy = SimpleNamespace(db=db)
        proxy.metrics = MethodType(Store.metrics, proxy)
        return dashboard(proxy, now=now)


def observe(store, *, now: int, meter, tracer):
    with tracer.start_as_current_span("flowroom.inspect") as span:
        report = dashboard(store, now=now)
        for name, value in report["metrics"].items():
            meter.create_gauge("flowroom." + name).set(value)
        span.set_attribute("flowroom.groups", len(report["flows"]))
        return report
