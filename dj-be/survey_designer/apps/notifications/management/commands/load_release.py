import json
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand
from django.db import IntegrityError, transaction
from django.utils.dateparse import parse_datetime
from notifications.const import ReleaseStatus
from notifications.models import Release
from notifications.services import validation_error_message

# Fields the BUILD pipeline may set. Anything else in the file is ignored, so the
# file can never set status, configuration_version, published_at or audit fields.
IMPORTED_FIELDS = (
    "github_tag",
    "github_release_id",
    "github_url",
    "title",
    "body",
    "released_at",
)
DEFAULT_PATH = Path(settings.BASE_DIR) / "lastrelease.json"


class Command(BaseCommand):
    help = (
        "Create a DRAFT Release from the lastrelease.json written by the BUILD "
        "pipeline (GitHub release notes). Idempotent: an existing release is never "
        "modified. Never fails, so it cannot block a deployment."
    )

    def add_arguments(self, parser):
        parser.add_argument("--path", default=str(DEFAULT_PATH))

    def handle(self, *args, **options):
        path = Path(options["path"])
        if not path.is_file():
            self.stdout.write(f"No release file at {path}; nothing to load.")
            return

        try:
            version, fields = self._read(path)
        except ValueError as exc:
            self.stderr.write(self.style.ERROR(f"Release file ignored: {exc}"))
            return

        if Release.objects.filter(business_version=version).exists():
            self.stdout.write(f"Release {version} already exists; left unchanged.")
            return

        release = Release(
            business_version=version, status=ReleaseStatus.DRAFT, **fields
        )
        try:
            release.full_clean()
        except ValidationError as exc:
            self.stderr.write(
                self.style.ERROR(
                    f"Release {version} ignored: {validation_error_message(exc)}"
                )
            )
            return

        try:
            with transaction.atomic():
                release.save()
        except IntegrityError:
            # Another ECS task created the same version concurrently.
            self.stdout.write(f"Release {version} already exists; left unchanged.")
            return
        self.stdout.write(self.style.SUCCESS(f"Created draft release {version}."))

    @staticmethod
    def _read(path):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot read {path}: {exc}") from exc

        data = document.get("fields") if isinstance(document, dict) else None
        if not isinstance(data, dict):
            raise ValueError("missing 'fields' object")
        version = data.get("business_version")
        if not isinstance(version, str) or not version.strip():
            raise ValueError("missing business_version")

        fields = {}
        for name in IMPORTED_FIELDS:
            value = data.get(name)
            if value is None:
                continue
            if not isinstance(value, str):
                raise ValueError(f"{name} must be a string")
            # PostgreSQL rejects NUL bytes even through the ORM.
            fields[name] = value.replace("\x00", "")

        if fields.get("released_at"):
            released_at = parse_datetime(fields["released_at"])
            if released_at is None:
                raise ValueError("released_at is not an ISO 8601 datetime")
            fields["released_at"] = released_at
        else:
            fields.pop("released_at", None)
        return version.strip(), fields
