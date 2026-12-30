from django.core.management.base import BaseCommand, CommandError

from flowroom.cli import main


class Command(BaseCommand):
    help = "Inspect local Flowroom definitions and scenarios"

    def add_arguments(self, parser):
        parser.add_argument(
            "operation", choices=("check", "verify", "describe", "simulate", "audit")
        )
        parser.add_argument("path")

    def handle(self, operation, path, **options):
        if main([operation, path]):
            raise CommandError("Flowroom validation failed")
