from argparse import ArgumentParser
from typing import Any

from django.core.management.base import BaseCommand

from demo.services import DemoSeedService


class Command(BaseCommand):
    help = "Create the demo personas and the Christmas scenario, in demo mode only."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--bulk",
            type=int,
            metavar="MATTERS",
            help="Add this many bulk matters for the query plans, not the scenario.",
        )

    def handle(self, *args: Any, bulk: int | None, **options: Any) -> None:
        if bulk is None:
            self.stdout.write(DemoSeedService.seed_demo())
        else:
            self.stdout.write(DemoSeedService.seed_bulk(matter_count=bulk))
