"""Run via python -m review150.django_probe in the optional environment."""

import unittest

from django_demo import call_command


class Transactions(unittest.TestCase):
    def test_savepoints(self):
        from datetime import UTC, datetime

        from django.core.exceptions import ValidationError
        from django.db import transaction

        from flowroom import Conflict
        from flowroom.django import start
        from flowroom.models import Actor, Instance
        from flowroom.samples import example

        call_command("migrate", verbosity=0)
        with self.assertRaises(ValidationError):
            Actor(name="", role="test").full_clean()
        with self.assertRaises(Conflict):
            start("bad", example(), actor="a", now=datetime(2026, 1, 1, tzinfo=UTC), high=False)
        events = []
        with transaction.atomic():
            transaction.on_commit(lambda: events.append(1))
            with transaction.atomic():
                start("lost", example(), actor="a", now=0, high=False)
                transaction.on_commit(lambda: events.append(2))
                transaction.set_rollback(True)
            start("kept", example(), actor="a", now=0, high=False)
            transaction.on_commit(lambda: events.append(3))
            self.assertEqual(events, [])
        self.assertEqual(events, [1, 3])
        self.assertEqual(list(Instance.objects.values_list("pk", flat=True)), ["kept"])


if __name__ == "__main__":
    unittest.main()
