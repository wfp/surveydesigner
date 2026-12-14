import logging
import os
import re
import uuid

from core.models import (
    BaseTranslationMixin,
    BaseWFPModelMixin,
    SoftDeleteMixin,
    TimestampMixin,
    UserTrackingMixin,
)
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, router, transaction
from django.utils.functional import cached_property

from .const import QuestionType
from .managers import BaseQuestionQuerySet

logger = logging.getLogger(__name__)


class QuestionFieldsMixin(models.Model):
    """
    Contains fields common to both root and sub questions.
    """

    hint = models.TextField("Hint (en)", blank=True)
    relevant = models.TextField(blank=True)
    constraint = models.TextField(blank=True)
    constraint_message = models.TextField("Constraint Message (en)", blank=True)
    appearance = models.CharField(blank=True, max_length=255)
    required = models.TextField(blank=True)
    parameters = models.TextField(blank=True)
    disabled = models.TextField(blank=True)
    read_only = models.TextField(blank=True)
    default = models.TextField(blank=True)
    choice_filter = models.TextField(blank=True)
    calculation = models.TextField(blank=True)
    pulldata_files = models.ManyToManyField(
        "questions.PulldataFile",
        blank=True,
        verbose_name="Pull data files",
        help_text=(
            "CSV files used by pulldata() in this question. Each file name must "
            "match the call: pulldata('wfl_0_2_girls', ...) needs wfl_0_2_girls.csv."
        ),
    )

    class Meta:
        abstract = True


# Questions:


class BaseQuestion(models.Model):
    root_question = models.OneToOneField(
        "questions.RootQuestion",
        related_name="base_question",
        blank=True,
        null=True,
        on_delete=models.CASCADE,
    )
    sub_question = models.OneToOneField(
        "questions.SubQuestion",
        related_name="base_question",
        blank=True,
        null=True,
        on_delete=models.CASCADE,
    )
    repeat_section = models.OneToOneField(
        "questions.RepeatSection",
        related_name="base_question",
        blank=True,
        null=True,
        on_delete=models.CASCADE,
    )
    order = models.PositiveIntegerField(default=0, blank=False, null=False)

    objects = BaseQuestionQuerySet.as_manager()

    class Meta:
        verbose_name = "Question"
        permissions = [("can_bulk_upload", "Can bulk upload")]
        ordering = ("-order",)
        indexes = [models.Index(fields=["order"])]

    def __str__(self):
        return self.instance.name

    @cached_property
    def instance(self):
        return self.root_question or self.sub_question or self.repeat_section

    @cached_property
    def real_root_question(self):
        return self.root_question or (
            self.sub_question.root_question if self.sub_question else None
        )

    @cached_property
    def name(self):
        return self.instance.name

    @cached_property
    def constraint(self):
        return (
            self.instance.constraint
            if not isinstance(self.instance, RepeatSection)
            else None
        )

    @cached_property
    def type(self):
        return (
            self.instance.type if not isinstance(self.instance, RepeatSection) else None
        )

    def get_type_display(self):
        return self.instance.get_type_display()

    @cached_property
    def description(self):
        return self.instance.description

    @staticmethod
    def get_question_names(formula: str):
        return re.findall(r"\$\{(.+?)\}", formula)

    @classmethod
    def get_base_questions(cls, names: list):
        return cls.objects.filter_by_names(names)


class RootQuestion(BaseWFPModelMixin, QuestionFieldsMixin):
    submodule = models.ManyToManyField(
        "modules.Submodule",
        related_name="root_questions",
    )
    type = models.CharField(max_length=255, choices=QuestionType.choices)
    choices = models.ForeignKey(
        "ChoiceGroup",
        related_name="root_questions",
        on_delete=models.CASCADE,
        blank=True,
        null=True,
    )
    choices_file = models.ForeignKey(
        "ChoiceGroupFile",
        related_name="root_questions",
        on_delete=models.CASCADE,
        blank=True,
        null=True,
    )
    relevant_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="root_question_relevant_dependencies", blank=True
    )
    constraint_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="root_question_constraint_dependencies", blank=True
    )
    choice_filter_dependencies = models.ManyToManyField(
        BaseQuestion,
        related_name="root_question_choice_filter_dependencies",
        blank=True,
    )
    calculation_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="root_question_calculation_dependencies", blank=True
    )
    required_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="root_question_required_dependencies", blank=True
    )
    read_only_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="root_question_read_only_dependencies", blank=True
    )
    default_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="root_question_default_dependencies", blank=True
    )

    class Meta:
        verbose_name = "Root Question"
        ordering = ("base_question__order",)
        indexes = [models.Index(fields=["type"])]

    def clean(self):
        if self.type in (
            QuestionType.SELECT_ONE_FROM_FILE,
            QuestionType.SELECT_MULTIPLE_FROM_FILE,
        ):
            if not self.choices_file:
                raise ValidationError(
                    f"choices_file is required for question type '{self.type}'."
                )
            if self.choices:
                raise ValidationError(
                    "Cannot set both 'choices' and 'choices_file'. Use 'choices_file' for file-based question types."
                )
        elif self.type in (QuestionType.SELECT_ONE, QuestionType.SELECT_MULTIPLE):
            if not self.choices:
                raise ValidationError(
                    f"choices is required for question type '{self.type}'."
                )
            if self.choices_file:
                raise ValidationError(
                    "Cannot set both 'choices' and 'choices_file'. Use 'choices' for regular question types."
                )
        super().clean()

    def get_xls_type(self):
        if (
            self.type in (QuestionType.SELECT_ONE, QuestionType.SELECT_MULTIPLE)
            and self.choices
        ):
            return f"{self.type} {self.choices.name}"
        elif self.type in (
            QuestionType.SELECT_ONE_FROM_FILE,
            QuestionType.SELECT_MULTIPLE_FROM_FILE,
        ):
            if self.choices_file and self.choices_file.csv_file:
                filename = os.path.basename(self.choices_file.csv_file.name)
                return f"{self.type} {filename}"
        elif self.type == QuestionType.AGGREGATE:
            # Aggregate is Survey Designer's name for a calculated field. It
            # is not an XLSForm/pyxform question type, so emit the equivalent
            # calculate type while keeping the calculation column unchanged.
            return QuestionType.CALCULATE
        return self.type

    def duplicate(self):
        prefix = self.name.casefold()
        duplicates_count = sum(
            1
            for existing_name in RootQuestion.objects.values_list("name", flat=True)
            if existing_name.casefold().startswith(prefix)
        )

        translations = self.translations.all()
        sub_questions = self.sub_questions.all()

        new_question = self
        new_question.id = None
        new_question.name = f"{new_question.name}_{duplicates_count}"
        new_question.save()

        for translation in translations:
            translation.id = None
            translation.root_question = new_question
            translation.save()

        for sub_question in sub_questions:
            sub_question_translations = sub_question.translations.all()
            new_sub_question = sub_question
            new_sub_question.id = None
            new_sub_question.root_question = new_question
            new_sub_question.save()

            for sub_question_translation in sub_question_translations:
                sub_question_translation.id = None
                sub_question_translation.sub_question = new_sub_question
                sub_question_translation.save()

        return new_question


class SubQuestion(BaseWFPModelMixin, QuestionFieldsMixin):
    root_question = models.ForeignKey(
        RootQuestion, related_name="sub_questions", on_delete=models.CASCADE
    )
    suffix = models.ForeignKey(
        "questions.Suffix",
        related_name="sub_questions",
        on_delete=models.CASCADE,
        blank=True,
        null=True,
    )
    suffix_2 = models.ForeignKey(
        "questions.Suffix",
        related_name="sub_questions_as_second",
        on_delete=models.CASCADE,
        blank=True,
        null=True,
    )
    recall_period = models.ForeignKey(
        "questions.RecallPeriod",
        related_name="sub_questions",
        on_delete=models.CASCADE,
        blank=True,
        null=True,
    )
    relevant_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="sub_question_relevant_dependencies", blank=True
    )
    constraint_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="sub_question_constraint_dependencies", blank=True
    )
    choice_filter_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="sub_question_choice_filter_dependencies", blank=True
    )
    calculation_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="sub_question_calculation_dependencies", blank=True
    )
    required_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="sub_question_required_dependencies", blank=True
    )
    read_only_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="sub_question_read_only_dependencies", blank=True
    )
    default_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="sub_question_default_dependencies", blank=True
    )

    class Meta:
        ordering = ("base_question__order",)
        unique_together = ["root_question", "suffix", "suffix_2", "recall_period"]
        verbose_name = "Question"

    def save(self, *args, **kwargs):
        self.name = self.build_name()
        super().save(*args, **kwargs)

    def build_name(self):
        suffix_name = self.suffix.name if self.suffix_id else ""
        suffix_2_name = self.suffix_2.name if self.suffix_2_id else ""
        recall_period_name = self.recall_period.name if self.recall_period_id else ""
        return (
            f"{self.root_question.name}{suffix_name}{suffix_2_name}{recall_period_name}"
        )

    @property
    def type(self):
        if self.suffix_2:
            return self.suffix_2.type
        if self.suffix:
            return self.suffix.type
        return self.root_question.type

    @cached_property
    def choices(self):
        if self.suffix_2:
            if self.suffix_2.choices_file:
                return self.suffix_2.choices_file
            return self.suffix_2.choices
        if self.suffix:
            if self.suffix.choices_file:
                return self.suffix.choices_file
            return self.suffix.choices
        if self.root_question.choices_file:
            return self.root_question.choices_file
        return self.root_question.choices

    def get_type_display(self):
        if self.suffix_2:
            return self.suffix_2.get_type_display()
        if self.suffix:
            return self.suffix.get_type_display()
        return self.root_question.get_type_display()

    def get_xls_type(self):
        if (
            self.type in (QuestionType.SELECT_ONE, QuestionType.SELECT_MULTIPLE)
            and self.choices
        ):
            return f"{self.type} {self.choices.name}"
        elif self.type in (
            QuestionType.SELECT_ONE_FROM_FILE,
            QuestionType.SELECT_MULTIPLE_FROM_FILE,
        ):
            if (
                self.choices
                and hasattr(self.choices, "csv_file")
                and self.choices.csv_file
            ):
                filename = os.path.basename(self.choices.csv_file.name)
                return f"{self.type} {filename}"
        elif self.type == QuestionType.AGGREGATE:
            # Aggregate is Survey Designer's name for a calculated field. It
            # is not an XLSForm/pyxform question type, so emit the equivalent
            # calculate type while keeping the calculation column unchanged.
            return QuestionType.CALCULATE
        return self.type


class SubQuestionProxy(SubQuestion):
    class Meta:
        proxy = True
        verbose_name = "Sub Question"


class RecallPeriod(BaseWFPModelMixin):
    label = ""  # override BaseWFPModelMixin label field
    description_markdown = models.TextField(blank=True)


class Suffix(BaseWFPModelMixin):
    label = ""  # override BaseWFPModelMixin label field
    type = models.CharField(max_length=255, choices=QuestionType.choices)
    choices = models.ForeignKey(
        "ChoiceGroup",
        related_name="suffixes",
        on_delete=models.CASCADE,
        blank=True,
        null=True,
    )
    choices_file = models.ForeignKey(
        "ChoiceGroupFile",
        related_name="suffixes",
        on_delete=models.CASCADE,
        blank=True,
        null=True,
    )
    nested_suffixes = models.ManyToManyField(
        "self", symmetrical=False, related_name="parent_suffixes", blank=True
    )

    class Meta:
        verbose_name_plural = "Suffixes"
        indexes = [models.Index(fields=["type"])]


class NestedSuffix(Suffix):
    class Meta:
        proxy = True
        verbose_name_plural = "Nested Suffixes"


class ChoiceGroup(BaseWFPModelMixin):
    label = ""  # override BaseWFPModelMixin label field
    description_markdown = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    choice_filter_list = models.ForeignKey(
        "self",
        related_name="choice_filter_lists",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "Choice list"

    def clean(self):
        if self.choice_filter_list == self:
            raise ValidationError(
                "A ChoiceGroup cannot select itself as its choice_filter_list."
            )
        super().clean()


class CountrySpecificFileMixin(models.Model):
    """External CSV whose rows can be limited to the survey's country."""

    is_country_specific = models.BooleanField(
        "Country-specific?",
        default=False,
        help_text=(
            "Surveys built for a country get only that country's rows. "
            "Surveys with no country (Global) still get the whole file."
        ),
    )
    country_column = models.CharField(
        max_length=255,
        blank=True,
        default="iso3",
        help_text="Column holding each row's ISO3 country code.",
    )

    class Meta:
        abstract = True

    @property
    def export_filename(self):
        """The name the file is exported and referenced under."""
        raise NotImplementedError

    def get_file_field(self):
        raise NotImplementedError

    def clean_country_settings(self, headers):
        """Validate the country column against the file's ``headers``."""
        if not self.is_country_specific:
            return
        self.country_column = str(self.country_column or "").strip()
        if not self.country_column:
            raise ValidationError(
                {"country_column": "Choose the column that holds the country code."}
            )
        if headers is not None and self.country_column not in headers:
            raise ValidationError(
                {
                    "country_column": (
                        f"The file has no column '{self.country_column}'. "
                        f"Available columns: {', '.join(headers) or 'none'}."
                    )
                }
            )
        file_field = self.get_file_field()
        if file_field:
            from .services.country_files import CountryFileError, check_country_file

            # Surveys get this file split by country, which needs valid CSV
            # throughout: find a problem now, not in every country's export.
            try:
                check_country_file(file_field, self.country_column)
            except CountryFileError as exc:
                raise ValidationError({file_field.field.name: str(exc)}) from exc


class ChoiceGroupFile(CountrySpecificFileMixin, BaseWFPModelMixin):
    label = ""
    csv_file = models.FileField(upload_to="choice_lists/")
    description_markdown = models.TextField(blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name = "Choice list with external file"

    @property
    def export_filename(self):
        return os.path.basename(self.csv_file.name or "")

    def get_file_field(self):
        return self.csv_file

    def clean(self):
        if self.is_country_specific:
            from .services.country_files import CountryFileError, read_csv_headers

            headers = None
            if self.csv_file:
                try:
                    headers = read_csv_headers(self.csv_file)
                except CountryFileError as exc:
                    raise ValidationError({"csv_file": str(exc)}) from exc
            self.clean_country_settings(headers)

        if self.csv_file:
            filename = os.path.basename(self.csv_file.name)

            if hasattr(self.csv_file, "size"):
                max_size = settings.EXTERNAL_CHOICE_FILE_MAX_BYTES
                if self.csv_file.size > max_size:
                    raise ValidationError(
                        f"File size exceeds the maximum allowed size of {max_size / (1024 * 1024):g}MB. Current file size: {self.csv_file.size / (1024 * 1024):.2f}MB"
                    )

            existing = ChoiceGroupFile.objects.exclude(pk=self.pk if self.pk else None)
            for existing_file in existing:
                if existing_file.csv_file:
                    existing_filename = os.path.basename(existing_file.csv_file.name)
                    if existing_filename.lower() == filename.lower():
                        raise ValidationError(
                            f"A ChoiceGroupFile with the CSV filename '{filename}' already exists."
                        )
        super().clean()

    def save(self, *args, **kwargs):
        if hasattr(self, "_request_user") and self._request_user:
            self.updated_by = self._request_user
        super().save(*args, **kwargs)


def pulldata_file_upload_to(instance, filename):
    # A folder per upload keeps the original name: storage never has to rename
    # the file to avoid a clash, so the name pulldata() uses stays intact.
    return f"pulldata/{uuid.uuid4().hex}/{filename}"


class PulldataFile(CountrySpecificFileMixin, UserTrackingMixin, TimestampMixin):
    """A CSV file that questions read with pulldata().

    Multiple assets may preserve the same basename; any number of questions
    and pulldata() calls can use one selected asset.
    """

    file = models.FileField(upload_to=pulldata_file_upload_to, max_length=255)
    # The name pulldata() uses, e.g. wfl_0_2_girls.csv.
    filename = models.CharField(max_length=255, editable=False)
    description = models.TextField(blank=True)
    # Header names only; this deliberately contains no row-level metadata.
    columns = models.JSONField(default=list, editable=False)
    # Exact upload bytes. Empty values are retained for rows created before
    # SD-185 and are lazily backfilled when duplicate detection compares them.
    sha256 = models.CharField(
        max_length=64, blank=True, default="", editable=False, db_index=True
    )

    class Meta:
        verbose_name = "Pull data file"
        ordering = ("filename",)

    def __str__(self):
        label = self.filename or "(unnamed pull data file)"
        if self.description:
            label = f"{label} — {self.description}"
        if self.pk:
            label = f"{label} [#{self.pk}]"
        return label

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        if "file" in field_names:
            instance._pulldata_loaded_file_name = instance.file.name or ""
        return instance

    def refresh_from_db(self, using=None, fields=None, from_queryset=None):
        super().refresh_from_db(using=using, fields=fields, from_queryset=from_queryset)
        if "file" in self.__dict__ and (fields is None or "file" in fields):
            self._pulldata_loaded_file_name = self.file.name or ""

    def _has_pending_upload(self):
        return bool(self.file and not getattr(self.file, "_committed", True))

    def _refresh_columns_from_pending_upload(self):
        if not self._has_pending_upload():
            return
        from .services.pulldata_csv import PulldataHeaderError, read_pulldata_headers

        try:
            self.columns = read_pulldata_headers(
                self.file.file, filename=os.path.basename(self.file.name or "")
            )
        except PulldataHeaderError as exc:
            raise ValidationError({"file": [str(exc)]}) from exc

    def _refresh_digest_from_pending_upload(self):
        if not self._has_pending_upload():
            return
        from .services.pulldata_csv import sha256_upload

        try:
            self.sha256 = sha256_upload(self.file.file)
        except (OSError, TypeError, ValueError) as exc:
            raise ValidationError(
                {"file": ["Could not read the uploaded CSV file."]}
            ) from exc

    def _validate_attached_replacement_columns(self):
        if self._state.adding or not self._has_pending_upload():
            return
        from .services.pulldata import pulldata_replacement_column_errors

        errors = pulldata_replacement_column_errors(self, self.columns)
        if errors:
            raise ValidationError({"file": errors})

    def _validate_replacement_filename(self, previous_filename):
        filename = os.path.basename(self.file.name or "")
        if filename and previous_filename and filename != previous_filename:
            raise ValidationError(
                {
                    "file": [
                        f"Replacement files must keep the existing filename "
                        f"'{previous_filename}'. Upload a file with that exact "
                        "basename (including letter case)."
                    ]
                }
            )

    def clean(self):
        super().clean()
        if not self._state.adding and self._has_pending_upload():
            loaded_name = getattr(self, "_pulldata_loaded_file_name", "")
            self._validate_replacement_filename(
                self.filename or os.path.basename(loaded_name)
            )
        self._refresh_columns_from_pending_upload()
        self._refresh_digest_from_pending_upload()
        self._validate_attached_replacement_columns()
        # Legacy rows may lack stored headers; export validation still checks.
        self.clean_country_settings(list(self.columns) if self.columns else None)

    @property
    def export_filename(self):
        return self.filename or os.path.basename(self.file.name or "")

    def get_file_field(self):
        return self.file

    @classmethod
    def schedule_storage_delete(cls, storage, name, using):
        if not name or storage is None:
            return

        def delete_if_unowned():
            if cls.objects.using(using).filter(file=name).exists():
                return
            try:
                storage.delete(name)
            except Exception:
                logger.exception("Unable to delete pull data file blob %s", name)

        transaction.on_commit(delete_if_unowned, using=using)

    def save(
        self,
        *args,
        force_insert=False,
        force_update=False,
        using=None,
        update_fields=None,
    ):
        if args:
            force_insert, force_update, using, update_fields = self._parse_save_params(
                *args,
                method_name="save",
                force_insert=force_insert,
                force_update=force_update,
                using=using,
                update_fields=update_fields,
            )
        update_fields = set(update_fields) if update_fields is not None else None
        options = dict(
            force_insert=force_insert,
            force_update=force_update,
            using=using,
            update_fields=update_fields,
        )
        if update_fields is not None and "file" not in update_fields:
            return super().save(**options)

        using = using or router.db_for_write(type(self), instance=self)
        options["using"] = using
        with transaction.atomic(using=using):
            previous = None
            if self.pk is not None and not force_insert:
                previous = (
                    type(self)
                    .objects.using(using)
                    .select_for_update()
                    .filter(pk=self.pk)
                    .first()
                )

            previous_name = (previous.file.name or "") if previous else ""
            current_name = self.file.name or ""
            loaded_name = getattr(self, "_pulldata_loaded_file_name", "")
            file_changed = self._has_pending_upload() or current_name != loaded_name

            if previous and not file_changed:
                # A full metadata save can hold a stale file path and headers.
                if current_name != previous_name:
                    self.file = previous_name
                self.filename = previous.filename
                self.columns = previous.columns
                self.sha256 = previous.sha256
            else:
                if previous:
                    self._validate_replacement_filename(
                        previous.filename or os.path.basename(previous_name)
                    )
                self.filename = os.path.basename(current_name)
                self._refresh_columns_from_pending_upload()
                self._refresh_digest_from_pending_upload()
                self._validate_attached_replacement_columns()
                if not self._has_pending_upload() and current_name != previous_name:
                    # A path reassignment without bytes is not proof that the
                    # old digest still describes this asset.
                    self.sha256 = ""
                if update_fields is not None:
                    update_fields.update(("filename", "columns", "sha256"))

            super().save(**options)
            self._pulldata_loaded_file_name = self.file.name or ""
            if previous and previous_name != self.file.name:
                self.schedule_storage_delete(
                    previous.file.storage, previous_name, using
                )


def country_override_upload_to(instance, filename):
    # A folder per upload lets every override keep the parent's exact filename,
    # which is the name questions and pulldata() calls refer to.
    parent = instance.parent
    name = (parent.export_filename if parent else "") or os.path.basename(filename)
    return f"country_files/{uuid.uuid4().hex}/{name}"


class CountryFileOverride(UserTrackingMixin, TimestampMixin):
    """A country's own version of a country-specific external file.

    It replaces that country's rows of the parent file in exported surveys and
    is exported under the parent's filename.
    """

    country = models.ForeignKey(
        "countries.Country",
        related_name="file_overrides",
        on_delete=models.PROTECT,
    )
    choice_group_file = models.ForeignKey(
        ChoiceGroupFile,
        related_name="country_overrides",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    pulldata_file = models.ForeignKey(
        PulldataFile,
        related_name="country_overrides",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    file = models.FileField(
        "CSV file", upload_to=country_override_upload_to, max_length=512
    )
    row_count = models.PositiveIntegerField(default=0, editable=False)
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name = "Country override file"
        ordering = ("country__name",)
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        choice_group_file__isnull=False, pulldata_file__isnull=True
                    )
                    | models.Q(
                        choice_group_file__isnull=True, pulldata_file__isnull=False
                    )
                ),
                name="country_override_has_one_parent",
            ),
            models.UniqueConstraint(
                fields=("choice_group_file", "country"),
                condition=models.Q(choice_group_file__isnull=False),
                name="country_override_unique_choice_file_country",
            ),
            models.UniqueConstraint(
                fields=("pulldata_file", "country"),
                condition=models.Q(pulldata_file__isnull=False),
                name="country_override_unique_pulldata_file_country",
            ),
        ]

    def __str__(self):
        parent = self.parent
        name = parent.export_filename if parent else "?"
        return f"{name} – {self.country}" if self.country_id else name

    @property
    def parent(self):
        return self.choice_group_file or self.pulldata_file

    def _has_pending_upload(self):
        return bool(self.file and not getattr(self.file, "_committed", True))

    def clean(self):
        super().clean()
        parent = self.parent
        if (self.choice_group_file_id is None) == (self.pulldata_file_id is None):
            raise ValidationError(
                "An override belongs to exactly one choice list or pull data file."
            )
        if not parent.is_country_specific:
            raise ValidationError(
                "Country overrides are only used when the file is country-specific."
            )
        if self.file and self._has_pending_upload():
            from .services.country_files import (
                CountryFileError,
                inspect_override_upload,
            )

            max_size = settings.EXTERNAL_CHOICE_FILE_MAX_BYTES
            if getattr(self.file, "size", 0) > max_size:
                raise ValidationError(
                    {
                        "file": f"File size exceeds the maximum allowed size of {max_size / (1024 * 1024):g}MB."
                    }
                )
            try:
                self.row_count = inspect_override_upload(parent, self.file)
            except CountryFileError as exc:
                raise ValidationError({"file": str(exc)}) from exc


class Choice(UserTrackingMixin, TimestampMixin, SoftDeleteMixin):
    choice_group = models.ForeignKey(
        ChoiceGroup, related_name="choices", on_delete=models.CASCADE
    )
    name = models.CharField(
        "Option Code",
        max_length=255,
    )
    label = models.TextField()
    choice_filter_name = models.ForeignKey(
        "self",
        related_name="choice_filter_names",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text="Select a choice filter. Displayed as 'option_code': 'label' for the choice.",
    )
    order = models.PositiveIntegerField(default=0, blank=False, null=False)

    class Meta:
        ordering = (
            "order",
            "id",
        )
        unique_together = ["choice_group", "name"]

    def __str__(self):
        return f"{self.name}: {self.label}"


class Calculation(BaseWFPModelMixin):
    # submodule = models.ForeignKey(
    #     "modules.Submodule", related_name="calculations", on_delete=models.CASCADE
    # )
    calculation = models.TextField()
    related_questions = models.ManyToManyField(
        BaseQuestion, related_name="calculations", blank=True
    )


class RepeatSection(BaseWFPModelMixin):
    submodule = models.ManyToManyField(
        "modules.Submodule",
        related_name="repeat_sections",
    )
    questions = models.ManyToManyField(
        BaseQuestion,
        related_name="repeat_sections",
    )
    repeat_count = models.TextField()
    repeat_count_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="repeat_count_dependencies", blank=True
    )
    relevant = models.TextField(blank=True)
    relevant_dependencies = models.ManyToManyField(
        BaseQuestion, related_name="repeat_section_relevant_dependencies", blank=True
    )


# Translations:


class RootQuestionTranslation(BaseTranslationMixin):
    root_question = models.ForeignKey(
        RootQuestion, related_name="translations", on_delete=models.CASCADE
    )
    hint = models.TextField(blank=True)

    class Meta:
        unique_together = ["root_question", "language"]


class SubQuestionTranslation(BaseTranslationMixin):
    sub_question = models.ForeignKey(
        SubQuestion, related_name="translations", on_delete=models.CASCADE
    )
    hint = models.TextField(blank=True)

    class Meta:
        unique_together = ["sub_question", "language"]


class ChoiceTranslation(BaseTranslationMixin):
    choice = models.ForeignKey(
        Choice, related_name="translations", on_delete=models.CASCADE
    )

    class Meta:
        unique_together = ["choice", "language"]


class RootQuestionConstraintMessageTranslation(BaseTranslationMixin):
    root_question = models.ForeignKey(
        RootQuestion, related_name="constraint_translations", on_delete=models.CASCADE
    )

    class Meta:
        unique_together = ["root_question", "language"]


class SubQuestionConstraintMessageTranslation(BaseTranslationMixin):
    sub_question = models.ForeignKey(
        SubQuestion, related_name="constraint_translations", on_delete=models.CASCADE
    )

    class Meta:
        unique_together = ["sub_question", "language"]


class RepeatSectionTranslation(BaseTranslationMixin):
    repeat_section = models.ForeignKey(
        RepeatSection, related_name="translations", on_delete=models.CASCADE
    )

    class Meta:
        unique_together = ["repeat_section", "language"]
