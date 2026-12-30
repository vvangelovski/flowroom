# Restore a case into an empty store

Use a seekable text stream for a portable case archive. It contains full inputs and history. Keep it private and restore only trusted material.

## Create a routed case

Routing metadata travels with the archive. Worker heartbeats belong to the deployment.

```python
from io import StringIO
from flowroom import Conflict, Dispatch, Store
from flowroom.samples import example
from flowroom.storage import archive, restore

source = Store()
Dispatch(source, "night").publish("P7", example(), priority=4, high=True)
assert source.get("P7").pending == ("panel",)
```

## Capture a consistent case

Each definition is included when first encountered. Archives contain expanded states even after compaction.

```python
file = StringIO()
archive(source, "P7", file)
assert len(file.getvalue().splitlines()) == 3
```

## Run an isolated recovery drill

Keep dispatch stopped while inspecting an imported case. Live handlers could otherwise deliver pending effects.

```python
target = Store()
file.seek(0)
assert restore(target, file) == source.replay("P7")
assert target.history("P7") == source.history("P7")
assert target.inbox("safety") == source.inbox("safety")
```

## Protect an existing case

Restore refuses to overwrite a local case. Choose a separate store for forensic inspection.

```python
file.seek(0)
try:
    restore(target, file)
except Conflict:
    assert target.metrics(0)["runs"] == 1
else:
    raise AssertionError("Existing record replaced")
```

## Reject a truncated archive

The import re-executes commands, compares each result and checks the final count. Immutable definitions can remain after failure.

```python
partial = StringIO(file.getvalue().rsplit("\n", 2)[0])
with Store() as scratch:
    try:
        restore(scratch, partial)
    except Conflict:
        assert scratch.metrics(0)["runs"] == 0
    else:
        raise AssertionError("Incomplete archive accepted")
source.close()
target.close()
```

For database-wide recovery, use the database backup tooling. A case archive does not preserve external services, host permissions or a transaction spanning several cases. Reconcile external receipts before resuming.
