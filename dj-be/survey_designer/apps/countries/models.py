import re

from core.models import SoftDeleteMixin, TimestampMixin, UserTrackingMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Upper

ISO3_PATTERN = re.compile(r"^[A-Z]{3}$")
ISO2_PATTERN = re.compile(r"^[A-Z]{2}$")


def normalise_code(value):
    """Country codes are compared case-insensitively and stored upper case."""
    return str(value or "").strip().upper()


class Country(UserTrackingMixin, TimestampMixin, SoftDeleteMixin):
    """A country (WFP country office) that surveys can be built for.

    Country-specific external files are matched to a country by ``iso3``.
    """

    name = models.CharField(max_length=255, unique=True)
    iso3 = models.CharField(
        "ISO3 code",
        max_length=3,
        help_text=(
            "Three-letter code matched against the country column of "
            "country-specific files, e.g. AFG."
        ),
    )
    iso2 = models.CharField("ISO2 code", max_length=2, blank=True)
    adm0_code = models.CharField(
        "WFP adm0 code",
        max_length=32,
        blank=True,
        help_text="The WFP administrative boundaries adm0_id, if known.",
    )
    regional_bureau = models.CharField(
        max_length=20,
        blank=True,
        help_text="WFP regional bureau code, e.g. RBB, RBC, RBD, RBJ, RBN, RBP.",
    )
    organizations = models.ManyToManyField(
        "organization.Organization",
        related_name="countries",
        blank=True,
        help_text="Only users of these organizations can build surveys for it.",
    )

    class Meta:
        ordering = ("name",)
        verbose_name_plural = "Countries"
        constraints = [
            models.UniqueConstraint(
                Upper("iso3"), name="countries_country_iso3_ci_uniq"
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.iso3})"

    def clean(self):
        super().clean()
        self.name = str(self.name or "").strip()
        self.iso3 = normalise_code(self.iso3)
        self.iso2 = normalise_code(self.iso2)
        self.regional_bureau = normalise_code(self.regional_bureau)
        errors = {}
        # WFP boundary data also uses codes such as xAP for disputed areas.
        # The import skips them (their rows only reach Global surveys); one
        # added here by hand is stored upper case and matches either case.
        if not ISO3_PATTERN.match(self.iso3):
            errors["iso3"] = "Enter a three-letter code, e.g. AFG."
        elif (
            Country.objects.filter(iso3__iexact=self.iso3).exclude(pk=self.pk).exists()
        ):
            errors["iso3"] = f"A country with code {self.iso3} already exists."
        if self.iso2 and not ISO2_PATTERN.match(self.iso2):
            errors["iso2"] = "Enter a two-letter code, e.g. AF."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.iso3 = normalise_code(self.iso3)
        self.iso2 = normalise_code(self.iso2)
        self.regional_bureau = normalise_code(self.regional_bureau)
        super().save(*args, **kwargs)
