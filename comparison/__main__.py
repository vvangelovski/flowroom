import argparse
import json
import os
from tempfile import TemporaryDirectory

import django
from django.conf import settings


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    parser = argparse.ArgumentParser()
    parser.add_argument("--cluster", action="store_true", help="Only via cluster.py comparison")
    cluster = parser.parse_args().cluster
    with TemporaryDirectory() as tmp:
        database = {"ENGINE": "django.db.backends.sqlite3", "NAME": tmp + "/cases.sqlite3"}
        if cluster:
            if (
                not os.environ.get("FLOW_LAB")
                or os.environ.get("PGHOST") != "127.0.0.1"
                or os.environ.get("PGUSER") != "lab"
            ):
                raise RuntimeError("Run via cluster.py comparison")
            database = {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": "postgres",
                "USER": "lab",
                "HOST": "127.0.0.1",
                "PORT": os.environ["PGPORT"],
            }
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
            DATABASES={"default": database},
        )
        django.setup()
        from django.core.management import call_command
        from django.db import connection

        from .adapters import Flowroom, Journal, Plain, Viewflow, exercise
        from .cases import CASES

        call_command("migrate", verbosity=0)
        with connection.schema_editor() as editor:
            for model in (Plain, Journal):
                editor.create_model(model)
        try:
            for case in CASES:
                for adapter in (Plain, Flowroom, Viewflow):
                    print(json.dumps([case.key, adapter.__name__, exercise(adapter, case)]))
        finally:
            connection.close()


main()
