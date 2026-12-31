"""Read back every native scalar field including internal task identifiers."""

from django.db import connection, transaction

from .check import compare, mutant, record
from .spec import approvals


class Abort(Exception):
    pass


def snapshot(models):
    result = []
    with connection.cursor() as cursor:
        for model in models:
            table = connection.ops.quote_name(model._meta.db_table)
            cursor.execute(f"SELECT * FROM {table} ORDER BY 1")
            result.append(tuple(cursor.fetchall()))
    return tuple(result)


def trial(adapter, models, case):
    from comparison.adapters import Journal

    key = adapter.__name__ + case.key

    def advance(i, actor):
        adapter.advance(case, actor)
        step = adapter.read(case)
        Journal.objects.create(case=key, actor=actor, revision=i, step=step)
        return actor, step

    with transaction.atomic(durable=True):
        trace = [advance(1, "desk")]
    before = snapshot(models)
    try:
        with transaction.atomic(durable=True):
            compare(advance(2, case.actors[0])[1], "panel")
            changed = snapshot(models)
            if changed[:-1] == before[:-1]:
                raise AssertionError("no native change")
            raise Abort
    except Abort:
        pass
    after = snapshot(models)
    compare(after, before)
    mutant(after, changed)
    for i, actor in enumerate(case.actors, 2):
        with transaction.atomic(durable=True):
            trace.append(advance(i, actor))
    compare(trace, approvals(case.domain, True, case.actors)[0])
    return (key, trace, [len(t) for t in before], [len(t) for t in changed])


def main():
    import django
    from django.conf import settings

    settings.configure(
        SECRET_KEY="synthetic",
        INSTALLED_APPS=[
            "django.contrib.auth",
            "django.contrib.contenttypes",
            "viewflow",
            "viewflow.workflow",
            "flowroom",
            "comparison",
        ],
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    )
    django.setup()
    from django.core.management import call_command
    from viewflow.workflow.models import Process, Task

    from comparison.adapters import Flowroom, Journal, Plain, Viewflow
    from comparison.cases import CASES
    from flowroom.models import Assignment, Entry, Instance

    call_command("migrate", verbosity=0)
    with connection.schema_editor() as editor:
        for model in (Plain, Journal):
            editor.create_model(model)
    rows = []
    for case in CASES:
        if case.high:
            for adapter, models in (
                (Plain, [Plain]),
                (Flowroom, [Instance, Entry, Assignment]),
                (Viewflow, [Process, Task, Task.previous.through]),
            ):
                rows.append(trial(adapter, [*models, Journal], case))
    record("rollback", rows)
    connection.close()


if __name__ == "__main__":
    main()
