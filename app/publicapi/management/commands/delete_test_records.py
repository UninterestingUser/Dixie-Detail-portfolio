import dataclasses
import json

from django.core.management.base import BaseCommand

from publicapi import test_records


class Command(BaseCommand):
    help = "Delete every test customer (made by api_smoke_test or from a test number) and everything of theirs."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Count what would be deleted and change nothing.")
        parser.add_argument("--json", action="store_true",
                            help="Print the counts as one line of JSON, for ops/launch-check.sh.")

    def handle(self, *args, **options):
        found = test_records.delete(dry_run=options["dry_run"])
        if options["json"]:
            self.stdout.write(json.dumps(dataclasses.asdict(found)))
            return
        prefix = "Would delete: " if options["dry_run"] else ""
        self.stdout.write(prefix + str(found))
