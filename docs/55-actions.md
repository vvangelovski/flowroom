# Commit a Django action exactly once per transactional receipt

Use action for same-database writes. External calls belong in a durable outbox or a separate worker with provider idempotency. Start this chapter in a new process.

## Create the demonstration schema

```python
from django.conf import settings

settings.configure(
    INSTALLED_APPS=["flowroom"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    SECRET_KEY="dev",
)
import django

django.setup()
from django.core.management import call_command

call_command("migrate", verbosity=0)
```

## Define a database effect

```python
from flowroom.django import Workflow, action
from flowroom.models import Actor


class Mark(Workflow[Actor]):
    model = Actor

    @staticmethod
    def authorize(actor, row, request):
        return actor == "system"

    @action
    def mark(self, obj):
        obj.role += "!"
        obj.save(update_fields=["role"])
```

## Create the subject

```python
a = Actor.objects.create(name="Jo", role="reviewer")
```

## Open work

```python
job = Mark.start(a, actor="system", now=1)
assert job.state.pending == ("mark",)
```

## Check permissions before changing state

```python
try:
    job.execute(actor="guest", key="denied", now=2)
except PermissionError:
    pass
else:
    raise AssertionError
```

## Confirm the denial left no changes

```python
a.refresh_from_db()
assert a.role == "reviewer"
```

## Perform the authorized write

```python
request = {"actor": "system", "key": "mark-1", "now": 3}
done = job.execute(**request)
assert done.state.status == "completed"
```

## Replay the same command from the original case

```python
assert job.execute(**request) == done
```

## Verify a single database change

```python
a.refresh_from_db()
assert a.role == "reviewer!"
```

## Inspect the receipts

```python
from flowroom.models import Entry

assert Entry.objects.filter(instance_id=job.key).count() == 3
```

The example commits the claim, subject change and acknowledgment atomically. Replay needs the same original case, key, actor and command time. After a process restart inspect the current version before dispatch. Never mix remote service calls into the transaction. Django database routers must keep every participating write on the same database.
