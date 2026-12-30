"""Executable Django chapter. Each invocation uses a private in-memory database."""

from django.conf import settings

settings.configure(
    INSTALLED_APPS=["flowroom"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    DEFAULT_AUTO_FIELD="django.db.models.BigAutoField",
    SECRET_KEY="local-demo",
)
import django

django.setup()
from django.core.management import call_command

from flowroom import Conflict
from flowroom.django import inbox, send, start
from flowroom.models import Entry
from flowroom.samples import example


def allow(actor, row, request):
    return (
        row.pk == "po"
        and request["action"] == "vote"
        and actor == "Ada"
        and request["args"]["seat"] == "finance"
    )


def run_demo():
    call_command("migrate", verbosity=0)
    start("po", example("procurement"), actor="desk", now=10, high=False)
    assert inbox("finance").get()["path"] == "routine"
    args = {
        "key": "vote",
        "now": 11,
        "expected": 1,
        "authorize": allow,
        "path": "routine",
        "seat": "finance",
    }
    try:
        send("po", "vote", actor="Ben", **args)
    except PermissionError:
        pass
    else:
        raise AssertionError("Permission check failed")
    result = send("po", "vote", actor="Ada", **args)
    assert send("po", "vote", actor="Ada", **args) == result
    assert (
        result.pending == ("sign",)
        and inbox("buyer").count() == 1
        and not inbox("finance").exists()
    )
    try:
        send("po", "vote", actor="Ada", **(args | {"key": "later"}))
    except Conflict:
        pass
    else:
        raise AssertionError("Stale write")
    assert Entry.objects.count() == 2
    import json
    from contextlib import redirect_stdout
    from io import StringIO
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from django.core.management.base import CommandError

    from flowroom.django import DjangoWorkflow
    from flowroom.models import Actor

    class Onboard(DjangoWorkflow):
        model = Actor
        seats = ("manager",)

    obj = Actor.objects.create(name="Joe", role="staff")
    assert Onboard.start(obj, actor="Ada", now=0).pending == ("review",)
    with TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as text:
        path = Path(tmp) / "f.json"
        path.write_text(json.dumps(Onboard.build().document))
        call_command("flowroom", "describe", str(path))
        assert "manager" in text.getvalue()
        try:
            call_command("flowroom", "verify", str(path))
        except CommandError:
            pass
        else:
            raise AssertionError
    print("Django tutorial passed")


if __name__ == "__main__":
    run_demo()
