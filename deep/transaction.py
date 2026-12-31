"""Inject a single aborted SQLite journal insert into isolated synthetic cases."""

import sqlite3

from flowroom import Store
from flowroom.samples import example

from .business import purchase_row
from .check import compare, mutant, record


def fault(timing, backend):
    from django.db import IntegrityError, connection

    from flowroom.django import send, start
    from flowroom.models import Assignment, Entry, Instance

    order = example("procurement")
    key = timing + backend
    args = {
        "key": "vote",
        "expected": 1,
        "actor": "J",
        "path": "routine",
        "seat": "finance",
        "now": 1,
    }
    with Store() as db:
        if backend == "store":
            db.start(key, order, high=False)

            def submit():
                return db.send(key, "vote", **args)

            def read():
                s = db.replay(key)
                seats = tuple(
                    role for role in ("buyer", "director", "finance") if db.inbox(role)
                )
                return (s.revision, len(db.history(key)), seats, s.pending[0])

            execute = db.db.execute
            table = "events"
            error = sqlite3.IntegrityError
        else:
            start(key, order, high=False, actor="desk", now=0)

            def submit():
                return send(key, "vote", authorize=lambda *_: True, **args)

            def read():
                row = Instance.objects.get(pk=key)
                seats = tuple(
                    sorted(
                        Assignment.objects.filter(instance=row).values_list("seat", flat=True)
                    )
                )
                return (
                    row.revision,
                    Entry.objects.filter(instance=row).count(),
                    seats,
                    next(iter(row.state["active"])),
                )

            def execute(sql):
                with connection.cursor() as cursor:
                    cursor.execute(sql)

            table = Entry._meta.db_table
            error = IntegrityError
        compare(read(), purchase_row(False))
        execute(
            f"CREATE TEMP TRIGGER test_stop {timing} INSERT ON {table} WHEN NEW.revision=2 BEGIN SELECT RAISE(ABORT,'journal stopped'); END"
        )
        try:
            submit()
        except error as exc:
            compare(str(exc), "journal stopped")
        else:
            raise AssertionError("trigger missed vote")
        finally:
            execute("DROP TRIGGER test_stop")
        after = read()
        compare(after, purchase_row(False))
        mutant(after, (2, *after[1:]))
        submit()
        compare(read(), purchase_row(True))
        return after, read()


if __name__ == "__main__":
    from django_demo import call_command

    call_command("migrate", verbosity=0)
    record(
        "atomic",
        [(t, b, fault(t, b)) for b in ("store", "django") for t in ("BEFORE", "AFTER")],
    )
