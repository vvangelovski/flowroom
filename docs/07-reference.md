# API contracts and failure guide

## Definitions

| Constructor | Contract |
|---|---|
| Flow(name, version, start, **nodes) | Identifier names, positive integer version, reachable local start. Choose node names distinct from constructor parameters |
| Flow.load(document) | Compile a JSON definition. Use flow.document to get an editable copy |
| task(stage, then, timeout=None, expired=None) | Human seats. Supply timeout and expired together as keywords |
| first(*seats), everyone(*seats), quorum(n, *seats) | Unique seat names. Distinct actors per task activation |
| choose(field, yes, no) | Route by an existing boolean fact. Integers, null and missing facts fail |
| wait(event, then, timeout=None, expired=None) | Receive a matching event. A supplied value updates the fact named by event |
| delay(seconds, then) | Pause until the relative deadline. Seconds are positive integers |
| effect(name, then, undo=None, attempts=3) | Request an external action. Supply optional keywords. One through twenty failure attempts |
| parallel(then=..., **branches) | Run one through 32 named child definitions, then join all |
| join(then=..., enabled_by=None, need=None, **branches) | Select named branches from a list fact. Finish after need branches or all selected |
| call(child, then) | Enter one embedded child under the branch name child |
| end() | Finish a child or complete the root |

The engine accepts up to 512 nodes across 12 levels of nested children. An automatic transition has a 4,096-step budget. Use JSON-compatible data with string keys and finite numbers. Avoid user-controlled Python callables. Treat definitions as trusted versioned input. Unknown keys and invalid paths can raise ValueError, TypeError or KeyError before a state change.

## Snapshots and commands

Flow.start(now=0, **facts) creates revision one. Flow.apply(snapshot, action, now=..., path=..., **args) returns a new immutable snapshot. Read status, revision, pending, due or explain(). The data property returns a fresh decoded copy. Pending paths are identifiers, never a business-priority ranking.

| Action | Required context |
|---|---|
| vote | Active task path, seat and authenticated actor ID |
| signal | Wait path, integer token, expected event and optional value |
| tick | Current time at or beyond a timer. Advances all due non-effect steps in that run |
| cancel | Nonempty reason. Outstanding leased work must first be reconciled |
| claim | Effect path, token and positive lease duration in seconds |
| renew | Effect path, token, current lease and extension in seconds. Prefer Store.renew(job, now=..., seconds=...) |
| ack or fail | Effect path, token and valid integer lease, strictly before expiry |
| retry | Blocked effect path, token and operator reason |
| migrate | Store.send uses target version, destination task path and reason. Pure callers use Flow.migrate |

Store.start(run, flow, key="start", now=0, **facts) pins the definition. Store.send(run, action, key=..., expected=..., now=..., **args) persists a transition. Keep the start receipt unique within its case. Use stable application keys such as `app/order-17`. The Store scheduler reserves `@flowroom/` for new timer, claim, renewal and settlement receipts. Existing histories remain readable. See [receipt migration and recovery](03-operations.md). Store.register pins a future definition. Store.get returns the latest snapshot. Store.history and Store.replay include the whole run and scale with its length.

Store.inbox(seat, limit=100) returns tuples of run, path and due time. Store.due(now, limit=100) reports due cases. Sweep and claim scan separate indexes for timers and effects. Their limit is a candidate count from one to 1,000. Claim returns one job or None. Store.settle(job, now=..., success=...) records an acknowledgement or failure. A duplicate settlement with the same result returns the original receipt. Never modify a job before settling it.

## Human commands

Use Desk.act with run, action, actor, path, seat, key, expected revision and now. Supply a nonblank reason for all ownership changes and withdrawals. Team and Review desks check the action time on every write. For an exact retry, keep the original now and pass current UTC seconds as authorize_at. See [leave cover and retries](15-workforce.md).

| Action | Effect |
|---|---|
| assign | Claim an open seat as the caller |
| delegate | Hand your seat to another eligible actor using to |
| release | Clear an unvoted assignment. Restrict to trusted supervisors |
| withdraw | Remove a vote and owner on a still-active task. Restrict to trusted supervisors |
| vote | Record the authorized caller and check prior voters |

## Failure guide

| Symptom | Likely cause | Safe recovery |
|---|---|---|
| Wrong definition | Another document has the same name and version | Restore the pinned definition. Use migration for changes |
| Stale revision | Another operator moved the case | Reload the latest snapshot and confirm intent before retrying |
| Command key reused | Retry changed the payload or timestamp | Resubmit the original command or issue a new reviewed command |
| Expired or blocked | A deadline elapsed or an effect exhausted retries | Sweep due timers and inspect active effects |
| Wrong event or activation | A callback arrived for an earlier wait | Correlate with the original activation. Keep stale events out of the new wait |
| Invalid or expired lease | Another worker may hold the delivery | Look up the destination by run and token before redelivery |
| Replay diverges | Recorded history, state or interpreter behavior changed | Stop writes and compare a protected backup with the pinned distribution |
| Slow migration previews | Many unique inputs or cheap rules | Compare the direct preview and batch helper using representative facts |

## Operational limits

SQLite serializes writes and stores a complete snapshot per command. Keep history and fact size bounded. Include all database state in backup and restore drills. Worker claims provide at-least-once delivery when a supervisor keeps polling and the destination accepts retries. There is no distributed transaction with an external destination. The application owns authentication, audit retention, rate limits, encryption, multi-tenant isolation, scheduling and data validation.

## Command line

Run each command after python -m flowroom. Supply file paths as individual arguments and keep the original copy of any live store before maintenance.

| Arguments | Purpose |
|---|---|
| init maintenance or init procurement | Print a definition |
| check FILE | Compile and show static successors |
| simulate FILE | Replay a scenario |
| studio | Serve the loopback simulator |
| export-bpmn FILE or import-bpmn FILE | Convert a definition between JSON and XML |
| history DB RUN or trace DB RUN | Read full commands or a reduced timeline |
| replay DB RUN | Verify the complete history |
| inbox DB SEAT | Show trusted internal assignments |
| metrics DB NOW | Print aggregate gauges |
| tick DB NOW | Advance due work and commit changes |

DB denotes SQLite. NOW is an integer number of seconds. Invalid inputs handled by the CLI return exit code 2. Opening a store may initialize missing tables.

## Common exceptions

Conflict is a ValueError subclass. Inspect the latest state before retrying. PermissionError indicates an authorization failure. KeyError can mean a missing run, revision or handler. TypeError can indicate an incompatible record type. Database driver exceptions require transaction reconciliation before retrying. Log the run, command key and expected revision separately from sensitive business payloads.
