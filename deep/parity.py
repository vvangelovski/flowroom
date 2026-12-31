"""Run in an isolated process with the two optional framework packages."""

from types import SimpleNamespace

import django
from django.conf import settings

from .check import compare, mutant, record
from .spec import approvals, calls


def monitor(adapter, events):
    def advance(case, actor):
        try:
            adapter.advance(case, actor)
        except Exception as exc:
            events.append(actor + ":" + type(exc).__name__)
            raise
        events.append(actor + ":ok")

    return SimpleNamespace(__name__=adapter.__name__, advance=advance, read=adapter.read)


def main():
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
    from django.db import connection

    from comparison.adapters import Flowroom, Journal, Plain, Viewflow, exercise
    from comparison.cases import CASES
    from flowroom import Conflict

    call_command("migrate", verbosity=0)
    with connection.schema_editor() as editor:
        for model in (Plain, Journal):
            editor.create_model(model)
    rows = []
    for base in CASES:
        wrong = (base.actors[0], base.actors[0]) if base.high else (base.actors[-1],)
        for tag, actors in [("valid", base.actors), ("invalid", wrong)]:
            trace, expected = approvals(base.domain, base.high, actors)
            case = SimpleNamespace(
                domain=base.domain,
                high=base.high,
                key=base.key + tag,
                actors=actors,
                expected=tuple(s for _, s in trace),
            )
            for adapter in (Plain, Flowroom, Viewflow):
                error = "ok"
                try:
                    events = []
                    exercise(monitor(adapter, events), case)
                except (Conflict, PermissionError) as exc:
                    error = type(exc).__name__
                events.append(error)
                if not base.high:
                    compare(events, calls(adapter.__name__, actors, tag == "valid"))
                    if tag == "invalid":
                        mutant(events, ["desk:ok", "PermissionError"])
                actual = list(
                    Journal.objects.filter(case=adapter.__name__ + "-" + case.key)
                    .order_by("revision")
                    .values_list("actor", "step")
                )
                compare(actual, trace)
                compare(adapter.read(case), trace[-1][1])
                if tag == "valid":
                    mutant(actual, [*trace[:-2], trace[-1], trace[-2]])
                if error != expected:
                    print(
                        "different rejection",
                        case.key,
                        actors,
                        adapter.__name__,
                        expected,
                        error,
                    )
                    compare(
                        (adapter, tag, base.high, error),
                        (Flowroom, "invalid", False, "Conflict"),
                    )
                rows.append((case.key, actors, adapter.__name__, actual, error, events))
    record("parity", rows)
    connection.close()


if __name__ == "__main__":
    main()
