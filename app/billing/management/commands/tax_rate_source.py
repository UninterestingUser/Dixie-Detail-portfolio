"""Test the state's sales tax rate service named by the TAX_RATES_*
settings, and print what it found. Changes nothing.

    python manage.py tax_rate_source

It prints the settings, the layer or table and its fields, then the areas
the weekly check would compare: every county's unincorporated rate and each
area in the five counties. The last line is "Tax rate source: OK" (exit
status 0) or "Tax rate source: unavailable: <reason>" (exit status 3), the
same reasons the weekly check logs (decision 0173).
"""

from django.core.management.base import BaseCommand

from billing import tax_rates
from geo import service_area

from .import_tax_rates import SOURCE_UNAVAILABLE


class Command(BaseCommand):
    help = "Test the configured state sales tax rate service and print what it found."

    def handle(self, *args, **options):
        source = tax_rates.configured_source()
        self.stdout.write(f"Service: {source.url} (TAX_RATES_SERVICE_URL)")
        self.stdout.write(f"Layer or table: {source.layer} (TAX_RATES_LAYER)")
        for role, name in source.fields.items():
            self.stdout.write(f"Field for the {role}: {name} (TAX_RATES_FIELD_{role.upper()})")
        try:
            self.inspect(source)
        except tax_rates.SourceUnavailable as error:
            self.stdout.write(f"Tax rate source: unavailable: {error}")
            raise SystemExit(SOURCE_UNAVAILABLE) from error
        self.stdout.write("Tax rate source: OK")

    def inspect(self, source):
        layer = tax_rates.describe_layer(source)
        geometry = layer.get("geometryType") or "no geometry"
        self.stdout.write(f"Found: {layer.get('name')} ({layer.get('type')}, {geometry})")
        names = [field.get("name") for field in layer.get("fields") or []]
        self.stdout.write(f"Its fields: {', '.join(str(name) for name in names) or 'none'}")
        problem = tax_rates.layer_problem(source, layer, geometry=False)
        if problem:
            raise tax_rates.SourceUnavailable(problem)
        boundaries = tax_rates.layer_problem(source, layer, geometry=True)
        self.stdout.write("Boundaries for the import: " + ("yes" if boundaries is None else f"no. {boundaries}"))
        rows = tax_rates.fetch_rows(geometry=False, source=source)
        counties = {county.upper() for county in service_area.counties()}
        here = sorted((row for row in rows if row.county.upper() in counties), key=lambda row: row.code)
        self.stdout.write(f"Areas: {len(rows)}, of which {len(here)} in the five counties:")
        for row in here:
            self.stdout.write(f"  {row.code} {row.name} ({row.county} County): local rate {row.local_rate}%")
