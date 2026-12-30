# Declare a Django approval

Install the Django extra, add flowroom to INSTALLED_APPS and run migrations. This chapter uses a private in-memory example. For PostgreSQL concurrent writers run the database lab separately.

## Start an isolated Django project

```python
from django.conf import settings

settings.configure(
    INSTALLED_APPS=["flowroom"],
    SECRET_KEY="local",
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
import django

django.setup()
from django.core.management import call_command

call_command("migrate", verbosity=0)
```

## Use an existing model

```python
from flowroom.models import Actor

person = Actor.objects.create(name="Jo", role="lead")
```

## Declare the stages and example policy

```python
from flowroom.django import Workflow, approval


class Hire(Workflow[Actor]):
    model = Actor
    desk = approval("staff")
    director = approval("lead", when=lambda obj: obj.role == "lead")

    @staticmethod
    def authorize(actor, row, request):
        if request["action"] == "start":
            return actor == "hr"
        return request["action"] == "vote" and actor == {"staff": "Ada", "lead": "Ben"}.get(
            request["args"]["seat"]
        )
```

## Register system checks once

```python
check = Hire.register_checks()
assert check() == []
```

## Start with a trusted identity

```python
case = Hire.start(person, actor="hr", now=1)
assert "desk" in case.explain()
```

## Inspect a staff queryset

```python
assert Hire.cases(seat="staff").count() == 1
```

## Submit a vote

```python
second = case.approve(actor="Ada", seat="staff", key="first", now=2)
assert second.state.pending == ("director",)
```

## Reopen on the next request

```python
assert Hire.resume(person) == second
```

## Approve and inspect the result

```python
finished = second.approve(actor="Ben", seat="lead", key="last", now=3)
assert finished.state.status == "completed"
```

## Check the shorter route

```python
other = Actor.objects.create(name="Pat", role="junior")
routine = Hire.start(other, actor="hr", now=4)
assert routine.approve(actor="Ada", seat="staff", key="vote", now=5).state.status == "completed"
```

The demo names stand in for authenticated identities. Map request.user to a stable identifier in production. Workflow defaults to denial. Start receives a locked model object, while subsequent authorization receives an Instance. Conditions are evaluated against the locked object at start and persisted as Boolean facts. Declare steps directly on the concrete class.
