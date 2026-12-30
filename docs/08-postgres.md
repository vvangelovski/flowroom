# Run multiple workers on PostgreSQL

Use SQLite for a single-machine queue. Choose PostgresStore when independent processes need shared durable work and concurrent writers. The Django adapter has its own tables. Switching adapters does not transfer live cases.

## Try an isolated cluster

On non-root Linux with writable /tmp and loopback, install requirements-postgres.txt and run `python pg_lab.py` from the source. The runner starts a temporary database, exercises both domains, runs this chapter inside that database and shuts it down. It replaces postgres.json. Never run pg_tests.py directly against an existing database.

```python
from flowroom import PostgresStore
from flowroom.samples import example

# The lab supplies libpq settings. In your application inject a private DSN.
with PostgresStore("", install=True) as setup:
    setup.start("chapter-8", example("procurement"), high=True)

with PostgresStore("") as worker:
    snap = worker.get("chapter-8")
    assert snap.pending == ("panel",)
    assert worker.replay("chapter-8").revision == snap.revision
```

## Deploy deliberately

1. Install the postgres extra or compatible psycopg 3 with pipeline support. Use a dedicated database. Allow a trusted installer to create the flowroom schema once. Keep CREATE privileges away from untrusted roles. Grant workers schema usage and required table reads and writes.
2. Open one connection per worker after forking. Leave transaction ownership with the store. Register immutable definitions outside enclosing transactions. Installation creates missing tables only. Plan schema changes separately.
3. Commands lock a run row. An advisory lock covers competing starts. A claim selects one unlocked eligible run with SKIP LOCKED. An empty claim can mean contention. Poll with bounded backoff and keep sweeping timers.
4. On a connection failure, discard the connection. Inspect the case through a new store and retry with the original command key and payload. Preserve the destination's deduplication records across database restores.

## Acceptance drill

Confirm one winner per contested vote and 100 settled jobs across eight workers in each domain. The lab also kills a process before commit and a claimant before acknowledgement. A restored system should replay the last committed revision. These checks cover process failure on one machine. Test network partitions, replication and failover in your own environment.

## Upgrade from M30

Back up and stop all writers first. Run the installer once on the existing database with install=True to add projection tables and indexes and backfill current states. On SQLite, opening the file initializes the schema. Allow time for backfill. Compare metrics, the ready queue and sampled full replays to the backup before enabling M50 workers. Older clients do not maintain the new projections. Never mix writer versions. After an upgrade event, use a tested backup or a forward migration to restore earlier logic.

## Choose a write format

The standard store keeps JSON snapshots. Untimed human starts and votes use a single SQL statement per command when eligible. A cached last state can save a read. The update compares the previous revision and serialized state, checks command identity and writes projections and history in the same transaction. A failed match goes through the ordinary path. Timers, external work and upgrades use the general transition machinery. Independent starts and votes still have separate commits.

An optional profile uses `PostgresStore(dsn, compact=True)`. Only simple human states with empty inputs, no compensation stack and no extra task attributes use the positional format. The `!1` prefix distinguishes encoded snapshots. The definition identifier keeps all its bytes. On fresh compact installations the installer also omits the secondary status index. Existing installations retain it. Recheck your filtered status queries and CPU budget before adopting the profile. The paired compact results reflect both changes.

All M55 readers support mixed formats. Upgrade every reader before enabling compact writers. Raw SQL consumers must decode through the API. For a downgrade, stop all writers, back up, then run `flowroom.storage.expand_history(store, run)` for every run with M55. Verify replay and both body columns before restarting earlier readers. Rehearse against a copy first. Expansion changes the stored representation and can increase disk use.

Fleet and Rollout create auxiliary tables on first setup. Give that step to the installer or pre-provision the tables before removing schema privileges. Tenant labels control scheduling only.
