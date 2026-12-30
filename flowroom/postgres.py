"""Optional psycopg backend. Each worker owns its own connection."""

from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache

from .graph import Flow, Snapshot, require
from .storage import pack
from .store import SCHEMA, Store


class _SQL:
    def __init__(self, connection):
        self.conn = connection

    def execute(self, statement, params=()):
        return self.conn.execute(statement.replace("?", "%s"), params)

    def executemany(self, statement, params):
        rows = list(params)
        if rows:
            with self.conn.cursor() as cursor:
                cursor.executemany(statement.replace("?", "%s"), rows)

    def close(self):
        self.conn.close()


@dataclass(frozen=True, slots=True)
class _Projection:
    snapshot: Snapshot
    revision: int
    status: str
    seats: frozenset
    body: str

    @classmethod
    def make(cls, snapshot, compact):
        data = snapshot.data
        if not _simple(data):
            return None
        seats = frozenset(
            (path, seat, None)
            for path, t in data["active"].items()
            for seat in t["seats"]
            if seat not in t["votes"]
        )
        return cls(
            snapshot,
            data["revision"],
            data["status"],
            seats,
            pack(snapshot) if compact else snapshot._json,
        )


class PostgresStore(Store):
    """Initialize once with install=True before starting workers."""

    def __init__(self, dsn: str, *, install=False, compact=False):
        import psycopg

        self.connection = psycopg.connect(dsn, autocommit=True, prepare_threshold=2)
        self.compact = compact
        self._last: tuple[str, _Projection, Flow] | None = None
        self._prepared_start: tuple | None = None
        try:
            if install:
                with self.connection.transaction():
                    self.connection.execute("CREATE SCHEMA IF NOT EXISTS flowroom")
                    self.connection.execute("SET LOCAL search_path TO flowroom,pg_catalog")
                    schema = "\n".join(
                        line
                        for line in SCHEMA.splitlines()
                        if "INDEX IF NOT EXISTS inbox " not in line
                        and not (compact and "INDEX IF NOT EXISTS statuses " in line)
                    )
                    self.connection.execute(schema.replace("INTEGER", "BIGINT"))
            self.connection.execute("SET search_path TO flowroom,pg_catalog")
            self.connection.execute("SELECT 1 FROM flowroom.runs LIMIT 0")
        except Exception:
            self.connection.close()
            raise
        self.db = _SQL(self.connection)
        self._lookup = lru_cache(maxsize=64)(self._load)

        if install:
            self._backfill()

    def inbox(self, seat, *, limit=100):
        return self.page(seat, limit=limit)

    def _start_many(self, requests):
        import json

        from .store import inbox_rows

        f = requests[0].initial
        states = [f.start(**json.loads(r.body)["args"]) for r in requests]
        rows = []
        seats: list = []
        timers = []
        for r, s in zip(requests, states, strict=True):
            d = s.data
            if any(t["kind"] == "effect" for t in d["active"].values()):
                return []
            rows.append((r.run, r.key, r.body, s._json, s.due, d["status"]))
            if s.due is not None:
                timers.append((r.run, s.due))
            seats.extend((r.run, *x) for x in inbox_rows(s))

        def cols(records, n):
            return (
                [list(c) for c in zip(*records, strict=True)]
                if records
                else [[] for _ in range(n)]
            )

        class Existing(Exception):
            pass

        try:
            with self.connection.transaction():
                count_row = self.connection.execute(
                    """
                WITH incoming AS (SELECT * FROM unnest(%s::text[],%s::text[],%s::text[],%s::text[],%s::bigint[],%s::text[]) AS t(id,k,cmd,body,due,status)),
                created AS (INSERT INTO runs SELECT id,%s,%s,1,body,due FROM incoming ORDER BY id ON CONFLICT(id) DO NOTHING RETURNING id),
                logged AS (INSERT INTO events SELECT id,k,1,cmd,body FROM incoming JOIN created USING(id)),
                metrics AS (INSERT INTO gauges SELECT id,status,0 FROM incoming JOIN created USING(id)),
                opened AS (INSERT INTO seats SELECT id,p,k,d FROM unnest(%s::text[],%s::text[],%s::text[],%s::bigint[]) s(id,p,k,d) JOIN created USING(id)),
                timers AS (INSERT INTO wake SELECT id,'timer',d FROM unnest(%s::text[],%s::bigint[]) q(id,d) JOIN created USING(id))
                SELECT count(*) FROM created""",
                    (*cols(rows, 6), f.name, f.version, *cols(seats, 4), *cols(timers, 2)),
                ).fetchone()
                assert count_row is not None
                count = count_row[0]
                if count != len(rows):
                    raise Existing
        except Existing:
            return []
        return states

    def _pipeline(self):
        return self.connection.pipeline()

    @contextmanager
    def _transaction(self, run=None, initial=False):
        with self.connection.transaction():
            if run is not None:
                if initial:
                    self.connection.execute(
                        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (run,)
                    )
                self.connection.execute("SELECT id FROM runs WHERE id=%s FOR UPDATE", (run,))
            yield

    def claim(self, now, *, seconds=60, limit=100):
        require(type(limit) is int and 0 < limit <= 1000, "Use 1–1000")
        with self.connection.transaction():
            row = self.connection.execute(
                """SELECT r.id FROM wake w JOIN runs r ON w.run=r.id LEFT JOIN lanes l ON l.run=w.run
                WHERE w.kind='effect' AND w.at<=%s AND coalesce(l.lane,'default')='default' ORDER BY w.at-coalesce(l.priority,0),w.run LIMIT 1
                FOR UPDATE OF r SKIP LOCKED""",
                (now,),
            ).fetchone()
            if row:
                return self._claim_ready(now, seconds, [row[0]])
            return None

    def register(self, flow):
        # Do not trust a registration made inside a caller-owned transaction after rollback.
        if self.connection.info.transaction_status:
            raise ValueError("Register flows outside an enclosing transaction")
        key = (flow.name, flow.version)
        if getattr(self, "_registered", None) != (key, flow._json):
            super().register(flow)
            self._registered = (key, flow._json)

    def _write(self, run, key, body, initial=None):
        """One atomic SQL statement for untimed human states, revision-fenced on update."""
        import json

        require(all(type(v) is str and v.strip() for v in (run, key)), "Use nonempty IDs")
        template = self._prepared_start
        if initial is not None and template and template[0] is initial and template[1] == body:
            _, _, statement, head, tail, result = template
            return self._commit_projection(
                statement, (run, *head, key, *tail), run, key, body, initial, result, initial
            )
        cmd = json.loads(body)
        if initial is not None:
            flow = initial
            constant = cmd["args"] == {"now": 0} and type(cmd["args"]["now"]) is int
            result = _Projection.make(initial.start(**cmd["args"]), self.compact)
            if result is None:
                return super()._write(run, key, body, initial)
            old: frozenset = frozenset()
            sql = """INSERT INTO runs(id,name,version,revision,body,due)
                VALUES (%s,%s,%s,1,%s,NULL) ON CONFLICT(id) DO NOTHING RETURNING id,revision,body"""
            params: tuple = (run, flow.name, flow.version, result.body)
        elif cmd["action"] == "vote":
            hint = self._last
            if hint and hint[0] == run and hint[1].revision == cmd["expected"]:
                before, flow = hint[1:]
            else:
                before = _Projection.make(self.get(run), self.compact)
                if before is None or before.revision != cmd["expected"]:
                    return super()._write(run, key, body)
                data = before.snapshot.data
                flow = self._lookup(data["name"], data["version"])
            result = _Projection.make(
                flow.apply(before.snapshot, "vote", **cmd["args"]), self.compact
            )
            if result is None:
                return super()._write(run, key, body)
            old = before.seats
            sql = """UPDATE runs SET revision=revision+1,body=%s WHERE id=%s AND revision=%s AND body=%s
                AND NOT EXISTS (SELECT 1 FROM events WHERE run=%s AND id=%s) RETURNING id,revision,body"""
            params = (result.body, run, cmd["expected"], before.body, run, key)
        else:
            return super()._write(run, key, body)
        new = result.seats
        parts = [
            "changed AS (" + sql + ")",
            """logged AS (INSERT INTO events SELECT id,%s,revision,%s,body FROM changed)""",
        ]
        params += (key, body)
        if initial is not None:
            parts.append("status AS (INSERT INTO gauges SELECT id,%s,0 FROM changed)")
            params += (result.status,)
        elif result.status != "running":
            parts.append(
                "status AS (UPDATE gauges SET status=%s FROM changed WHERE run=changed.id)"
            )
            params += (result.status,)
        if old - new:
            if not new:
                parts.append(
                    "retired AS (DELETE FROM seats USING changed WHERE run=changed.id)"
                )
            else:
                parts.append("""retired AS (DELETE FROM seats USING changed,unnest(%s::text[],%s::text[]) AS t(p,k)
                    WHERE run=changed.id AND path=t.p AND seat=t.k)""")
                params += _columns(old - new)
        if 0 < len(new - old) <= 4:
            opened = new - old
            placeholders = ",".join(["(%s::text,%s::text)"] * len(opened))
            parts.append(
                f"opened AS (INSERT INTO seats SELECT id,p,k,NULL FROM changed,(VALUES {placeholders}) AS t(p,k))"
            )
            params += tuple(value for path, seat, _ in opened for value in (path, seat))
        elif new - old:
            parts.append(
                """opened AS (INSERT INTO seats SELECT id,p,k,NULL FROM changed,unnest(%s::text[],%s::text[]) AS t(p,k))"""
            )
            params += _columns(new - old)
        statement = "WITH " + ",".join(parts) + " SELECT id FROM changed"
        if initial is not None and constant:
            self._prepared_start = (initial, body, statement, params[1:4], params[5:], result)
        return self._commit_projection(statement, params, run, key, body, initial, result, flow)

    def _commit_projection(self, statement, params, run, key, body, initial, result, flow):
        if self.connection.execute(statement, params).fetchone():
            if not self.connection.info.transaction_status:
                self._last = (run, result, flow)
            return result.snapshot
        return super()._write(run, key, body, initial)


def _simple(d):
    return d["status"] in ("running", "completed") and all(
        t["kind"] == "task" and "due" not in t for t in d["active"].values()
    )


def _columns(rows):
    paths, keys, _ = zip(*rows, strict=True)
    return list(paths), list(keys)
