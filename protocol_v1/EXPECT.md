# Blind phase one expectations

Before implementation. Assume trusted caller authentication, an ordered logical clock, one serializing host lock per installation, independent transactional SQLite files and a protected authorization journal. No peer observations. The owner vector is a projection. At revision 1 east/case-7 chooses alpha/r1. At revision 2 exactly one of beta/r2 or gamma/r3 may win. Losing bytes must never reach either effect. A repeated tenant operation with any changed identity, actor, data, target or revision conflicts. An exact accepted retry returns the original authorization even after replacement and does no work. West is independent.

For the projected evidence, independently require exact typed equality of each present receipt with the intent, artifact before event and both before settlement. Only complete verifies. Intent_only, published and appended are pending. Split, lost_event, lost_artifact, stale, wrong_tenant and corrupt quarantine. Reject duplicate keys, aliases such as true for 1, missing cases, altered fixtures and invented labels. Unknown extra fields are invalid.

Native failures must be stricter. Preserve an immutable operation fence while worker epochs can advance. Reject expired ownership even before a newer epoch arrives and reject older epochs after replacement at each sink. A missing previously confirmed receipt is loss. A crash after recording an attempted write with no surviving receipt is ambiguous even if projection says pending. Block automatic repair. An existing exact receipt can resolve a lost reply. A failed operation may not acquire a different winner. Cancellation must prevent later settlement, retain published evidence and audit compensation exactly once. Never infer compensation success from local cancellation.

Exercise one or two revisions per key, two workers at most, one fault per negative fixture. Exit a child before/after durable writes, then reopen and repeat recovery twice. Expect one native effect per accepted operation at most. A receipt lost after final validation can coexist with local completion. Require a fresh independent cross-check and quarantine. Recheck conflict, cancellation, stale worker, missing prefix, tenant isolation, concurrent admissions and repair. Coordinated rollback without surviving evidence cannot be detected locally. No power-loss, remote, fairness or universal liveness proof.

## Additional controls before extending compensation

If an authorized operator compensates an already completed publication, native visibility should be withdrawn without deleting its original receipts or changing Flowroom history. A matching compensation retry must not add another row. An altered reason must conflict. Compensation is a durable local reversal decision, not a remote deletion or proof of a refund. The original shared projection cannot represent reversal. Separately, a second authorized actor cannot adopt an existing operation. An existing writer permit must match its actual sink epoch, even if a different value would still be below the current writer epoch.

## Identity scope

Two keys in one tenant may each choose revision one. They may not reuse one tenant operation ID. A malformed winner index must prevent verification even if both external receipt bodies remain correct. Test by changing just the catalog key in a disposable fixture.
