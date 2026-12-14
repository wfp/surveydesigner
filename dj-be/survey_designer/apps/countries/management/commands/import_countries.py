from countries.services import CountryImportError, import_countries
from django.core.management import BaseCommand, CommandError
from organization.models import Organization


class Command(BaseCommand):
    help = (
        "Create or update countries from a CSV (name, iso3, optional iso2, "
        "adm0_code, regional_bureau; WFP adm0_name/adm0_id/rb also accepted)."
    )

    def add_arguments(self, parser):
        parser.add_argument("csv_path")
        parser.add_argument(
            "--organization",
            action="append",
            default=[],
            help="Organization name to link the countries to (repeatable).",
        )

    def handle(self, *args, csv_path, organization, **options):
        organizations = []
        for name in organization:
            org = Organization.objects.filter(name__iexact=name).first()
            if org is None:
                raise CommandError(f"Organization '{name}' does not exist.")
            organizations.append(org)
        try:
            with open(csv_path, "rb") as handle:
                result = import_countries(handle.read(), organizations=organizations)
        except (OSError, CountryImportError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            self.style.SUCCESS(
                f"Countries: {result.created} created, {result.updated} updated, "
                f"{result.unchanged} unchanged, {result.skipped} skipped."
            )
        )
        for error in result.errors:
            self.stdout.write(f"  {error}")
        if result.special_areas:
            self.stdout.write(
                "Not imported (WFP disputed or special areas): "
                + ", ".join(result.special_areas)
            )
