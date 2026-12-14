"""Bulk import of countries from a CSV file."""

import csv
import io
from dataclasses import dataclass, field

from django.db import transaction

from .models import ISO2_PATTERN, ISO3_PATTERN, Country, normalise_code

# Accepted header names for each field, in order of preference. The WFP
# boundary exports (adm0_name, adm0_id, rb) can be imported without renaming.
COLUMN_ALIASES = {
    "name": ("name", "country", "country_name", "adm0_name"),
    "iso3": ("iso3", "iso_3", "iso3_code"),
    "iso2": ("iso2", "iso_2", "iso2_code"),
    "adm0_code": ("adm0_code", "adm0_id"),
    "regional_bureau": ("regional_bureau", "bureau", "rb"),
}
MAX_REPORTED_ERRORS = 10


class CountryImportError(ValueError):
    """The file cannot be imported at all."""


@dataclass
class CountryImportResult:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: int = 0
    errors: list = field(default_factory=list)
    # WFP codes for disputed or special areas (lower-case "x", e.g. xAP):
    # they belong to no country, so their rows only reach Global surveys.
    special_areas: list = field(default_factory=list)

    def add_error(self, message):
        self.skipped += 1
        if len(self.errors) < MAX_REPORTED_ERRORS:
            self.errors.append(message)


def _resolve_columns(headers):
    normalised = {
        str(header or "").strip().casefold(): index
        for index, header in enumerate(headers)
    }
    columns = {}
    for target, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in normalised:
                columns[target] = normalised[alias]
                break
    missing = [name for name in ("name", "iso3") if name not in columns]
    if missing:
        raise CountryImportError(
            "The CSV needs a header row with the columns: "
            + ", ".join(missing)
            + " (adm0_name is also accepted for name)."
        )
    return columns


def _read_rows(content):
    if isinstance(content, bytes):
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise CountryImportError("The file must be UTF-8 encoded CSV.") from exc
    else:
        text = content
    # Boundary exports can carry binary geometry; NUL bytes are never useful here.
    text = text.replace("\x00", "")
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        headers = next(reader)
    except StopIteration as exc:
        raise CountryImportError("The file is empty.") from exc
    except csv.Error as exc:
        raise CountryImportError(f"The file is not valid CSV: {exc}") from exc
    return headers, reader


def import_countries(content, *, organizations=(), user=None):
    """Create or update countries from CSV ``content`` (bytes or str).

    Countries are matched by ISO3 code. One row per code is used, so files with
    many rows per country (such as admin1 boundaries) import one country each.
    Non-empty values update existing countries; selected organizations are added.
    """

    headers, reader = _read_rows(content)
    columns = _resolve_columns(headers)
    result = CountryImportResult()
    seen = set()
    rows = []
    line = 1
    while True:
        try:
            row = next(reader)
        except StopIteration:
            break
        except csv.Error as exc:
            line += 1
            result.add_error(f"Line {line}: not valid CSV ({exc}).")
            continue
        line += 1
        if not any(str(value).strip() for value in row):
            continue

        def value(name, row=row):
            index = columns.get(name)
            if index is None or index >= len(row):
                return ""
            return str(row[index]).strip()

        raw_iso3 = value("iso3")
        iso3 = normalise_code(raw_iso3)
        name = value("name")
        if len(raw_iso3) == 3 and raw_iso3.startswith("x"):
            if raw_iso3 not in result.special_areas:
                result.special_areas.append(raw_iso3)
            continue
        if not ISO3_PATTERN.match(iso3):
            shown = raw_iso3 if len(raw_iso3) <= 12 else f"{raw_iso3[:12]}…"
            result.add_error(f"Line {line}: {shown!r} is not a three-letter code.")
            continue
        if iso3 in seen:
            continue
        if not name:
            # A later row for the same code may still have a name.
            result.add_error(f"Line {line}: {iso3} has no name.")
            continue
        seen.add(iso3)
        iso2 = normalise_code(value("iso2"))
        if iso2 and not ISO2_PATTERN.match(iso2):
            iso2 = ""
        rows.append(
            {
                "name": name[:255],
                "iso3": iso3,
                "iso2": iso2,
                "adm0_code": value("adm0_code")[:32],
                # WFP exports use "-" for "no regional bureau".
                "regional_bureau": normalise_code(value("regional_bureau")).strip("-")[
                    :20
                ],
            }
        )

    organizations = list(organizations or ())
    with transaction.atomic():
        for data in rows:
            country = Country.objects.filter(iso3__iexact=data["iso3"]).first()
            if country is None:
                if Country.objects.filter(name__iexact=data["name"]).exists():
                    result.add_error(
                        f"{data['iso3']}: another country is already named '{data['name']}'."
                    )
                    continue
                country = Country.objects.create(
                    **data, created_by=user, updated_by=user
                )
                result.created += 1
            else:
                changed = False
                for key in ("name", "iso2", "adm0_code", "regional_bureau"):
                    if data[key] and getattr(country, key) != data[key]:
                        if (
                            key == "name"
                            and Country.objects.filter(name__iexact=data["name"])
                            .exclude(pk=country.pk)
                            .exists()
                        ):
                            result.add_error(
                                f"{data['iso3']}: not renamed to '{data['name']}', "
                                "another country already has that name."
                            )
                            continue
                        setattr(country, key, data[key])
                        changed = True
                if changed:
                    country.updated_by = user
                    country.save()
                existing_orgs = set(country.organizations.values_list("pk", flat=True))
                if changed or any(org.pk not in existing_orgs for org in organizations):
                    result.updated += 1
                else:
                    result.unchanged += 1
            if organizations:
                country.organizations.add(*organizations)
    return result
