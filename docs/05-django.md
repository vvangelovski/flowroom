# Django integration

Install the package with its django extra in an environment with Django 5.2 or later. Add flowroom to INSTALLED_APPS and run `python manage.py migrate` against a development database. Use PostgreSQL for concurrent writers. The standalone Store has its own SQLite file. A Django transaction does not cover that file.

## Run a complete example in memory

The following example starts a fresh Django process. Run `python django_demo.py` from source for an extended version including stale commands and permission denial.

```python
from django.conf import settings

settings.configure(
    INSTALLED_APPS=["flowroom"],
    SECRET_KEY="tutorial-only",
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
import django

django.setup()
from django.core.management import call_command
from django.db import transaction
from flowroom.django import start, send, inbox
from flowroom.samples import example
from flowroom.models import Instance

call_command("migrate", verbosity=0)
start("P-22", example("procurement"), actor="intake", now=100, high=False)
entry = inbox("finance").get()
assert entry["instance_id"] == "P-22"
```

## Authorize under the row lock

```python
def authorize(actor, row, request):
    return (
        row.pk == "P-22"
        and actor == "Eva"
        and request["action"] == "vote"
        and request["args"]["seat"] == "finance"
    )


command = dict(
    key="form-37",
    expected=entry["instance__revision"],
    now=101,
    authorize=authorize,
    path=entry["path"],
    seat="finance",
)
try:
    send("P-22", "vote", actor="Other", **command)
except PermissionError:
    assert inbox("finance").count() == 1
else:
    raise AssertionError("Unauthorized vote")
accepted = send("P-22", "vote", actor="Eva", **command)
assert accepted.pending == ("sign",)
assert send("P-22", "vote", actor="Eva", **command) == accepted
assert inbox("buyer").count() == 1
```

Derive actor from the authenticated request. Check the tenant, object, operation and role in the callback. The example uses a single fixed case. Apply object-level filters to inbox queries before exposing them. Permission is rechecked on retries, so a revoked user can lose access to a prior receipt. The host controls who may start a workflow.

## Roll back a domain write and workflow together

```python
try:
    with transaction.atomic():
        start("P-23", example("procurement"), actor="intake", now=102, high=True)
        raise RuntimeError("Order insert failed")
except RuntimeError:
    assert not Instance.objects.filter(pk="P-23").exists()
```

Use an outer atomic block on the same database for related model changes. The adapter locks the instance on send, updates the snapshot, records an entry and rebuilds the active seats. A duplicate start raises a database integrity error. Send supports command replay. Keep network calls outside locks. For external delivery persist work and use an idempotent consumer. The supplied polling worker targets Store. Django deployments supply their own scheduler and effect dispatch through send.

## Connect other Rooms selectively

| Integration | Suggested boundary |
|---|---|
| Decisionroom | Evaluate a policy first and pass a boolean fact into choose. Archive the receipt with the case |
| Ticketroom | Keep ownership, assignment and delegation in the ticket service. Forward a vote after checking current ownership |
| Ledgerroom | Record an application event in the same transaction when supported |
| Mailroom | Use the run ID and activation token for destination deduplication |
| Backroom | Filter an inbox by object access and expose explicit commands for each action |

The combined PostgreSQL lab exercises the earlier decision and ticket APIs with a Backroom desk. The other rows describe integration patterns. They are optional and do not add imports to the core.

## Mount a small approval desk

Use authentication middleware and an application-owned policy. In your root URL configuration, pass the resulting list to Django's include under a path such as `approvals/`. The default URL patterns provide an inbox by seat and a form POST by case ID. The example uses RequestFactory with a synthetic authenticated user.

```python
from types import SimpleNamespace
from django.test import RequestFactory
from flowroom.django import desk_urls
import json

start("P-24", example("procurement"), actor="intake", now=100, high=False)


def identity(request):
    return request.user.username if request.user.is_authenticated else None


def access(actor, row, command):
    return (
        actor == "Eva"
        and row.pk == "P-24"
        and command["action"] == "vote"
        and command["args"]["seat"] == "finance"
    )


urls = desk_urls(authorize=access, identity=identity, clock=lambda: 102)
request = RequestFactory().get("/approvals/inbox/finance/")
request.user = SimpleNamespace(is_authenticated=True, username="Eva")
response = urls[0].callback(request, seat="finance")
tasks = json.loads(response.content)["tasks"]
assert len(tasks) == 1 and tasks[0]["run"] == "P-24"
```

## Verify the request boundary

The vote endpoint requires POST and CSRF protection. An application form should send the CSRF token, a stable key, expected revision, seat and path. The server supplies the actor and time. A fresh vote returns the status and new revision. A malformed form returns 400, denied access returns 403 and a stale command returns 409.

```python
url = "/approvals/vote/P-24/"
payload = dict(
    key="form-41", seat="finance", expected=tasks[0]["expected"], path=tasks[0]["path"]
)
request = RequestFactory().post(url, payload)
request.user = SimpleNamespace(is_authenticated=True, username="Eva")
assert urls[1].callback(request, run="P-24").status_code == 403
assert Instance.objects.get(pk="P-24").revision == 1
```

The inbox returns at most 100 authorized rows. Applications with large per-seat queues should filter the queryset at the database boundary as well. A retry uses the original command time for receipt equality and rechecks permission against the current clock.

## Bind a simple approval to a model

Use this recipe for a single all-of approval stage. The tutorial uses a local Actor row so you can run it without adding another Django application. Choose a model with a stable primary key. Changing the class name changes the generated workflow name.

```python
from flowroom.models import Actor
from flowroom.django import DjangoWorkflow


class Onboarding(DjangoWorkflow):
    model = Actor
    seats = ("supervisor",)
    version = 1


person = Actor.objects.create(name="Jo", role="buyer")
snapshot = Onboarding.start(person, actor="hr", now=100)
assert snapshot.pending == ("review",)
assert snapshot.data["facts"]["object_pk"] == str(person.pk)
```

Repeated starts for the same model key and class encounter the unique instance key. Use the explicit start function for multiple cases against one object. Authorize who can start a case in your application.

## Run the management command

With flowroom installed, use `python manage.py flowroom describe model.json` to print the reference or `python manage.py flowroom verify model.json` to enforce the strict gate.

```python
from contextlib import redirect_stdout
from tempfile import TemporaryDirectory
from io import StringIO
from pathlib import Path
import json

with TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as text:
    path = Path(tmp) / "model.json"
    path.write_text(json.dumps(Onboarding.build().document))
    call_command("flowroom", "describe", str(path))
    assert "supervisor" in text.getvalue()
```
