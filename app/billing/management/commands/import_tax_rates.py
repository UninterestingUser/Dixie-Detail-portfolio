"""Load Tennessee's sales tax rates and rate boundaries, or check the rates.

    python manage.py import_tax_rates --dry-run   # show what would change
    python manage.py import_tax_rates             # load (see billing/tax_rates.py)
    python manage.py import_tax_rates --check     # the weekly check: flag rate changes only

The last line is the summary. With --check (decision 0173):

- exit status 0: the comparison was completed. Any rate change is stored
  to wait for the owner's approval, and shows on Alerts; an area the import
  has not loaded is listed. ops/tax-rate-check.sh pings Healthchecks.
- exit status 3: the source is unavailable. The state's service is missing
  or unreachable, or its layer or fields are not what the TAX_RATES_*
  settings expect. Nothing was compared; the summary line gives the reason.

The import and the dry run stop with an error when the source is unavailable.
"""

from django.core.management.base import BaseCommand, CommandError

from billing import tax_rates

SOURCE_UNAVAILABLE = 3


class Command(BaseCommand):
    help = "Load Tennessee's sales tax rates and boundaries, or check the rates for changes."

    def add_arguments(self, parser):
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument("--dry-run", action="store_true", help="Show what would change and change nothing.")
        modes.add_argument("--check", action="store_true", help="Compare the rates only, and store changes for approval.")

    def handle(self, *args, dry_run=False, check=False, **options):
        mode = "dry_run" if dry_run else "check" if check else "import"
        try:
            rows = tax_rates.fetch_rows(geometry=mode != "check")
        except tax_rates.SourceUnavailable as error:
            if check:
                self.stdout.write(f"Tax rate check: source unavailable, nothing compared: {error}")
                raise SystemExit(SOURCE_UNAVAILABLE) from error
            raise CommandError(f"Source unavailable: {error}") from error
        report = tax_rates.apply(rows, mode=mode)
        for line in report.lines:
            self.stdout.write(line)
        prefix = {"dry_run": "Tax rate import (dry run, nothing changed)", "check": "Tax rate check", "import": "Tax rate import"}[mode]
        self.stdout.write(
            f"{prefix}: {len(rows)} areas from the state, {report.unchanged} unchanged, "
            f"{report.rate_changes} rate change(s) found, {report.new_jurisdictions} new, "
            f"{report.boundaries_changed} boundary change(s); {report.waiting} waiting for approval in the control app"
        )
