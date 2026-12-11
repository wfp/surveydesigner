# tests/test_choices_import.py
# tests/utils_workbook.py
from io import BytesIO

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from openpyxl import Workbook, load_workbook
from questions.models import Choice, ChoiceGroup
from questions.services.questions_import.choices import ChoicesImport
from questions.services.workbook import save_virtual_workbook


def build_choices_wb(choices_rows, languages=("en", "English"), with_other_sheets=True):
    """
    choices_rows: list of dicts like:
      {"choice_list": "Yesnodkref", "name": "1", "labels": {"en": "Yes"}}
    Returns BytesIO of an xlsx that includes the required sheets for DataImport.
    """
    wb = Workbook()
    ws_survey = wb.active
    ws_survey.title = "survey"
    ws_survey.append(
        [
            "module_name",
            "module_label",
            "submodule_name",
            "submodule_label",
            "type",
            "choice_list",
            "name",
            "label::English (en)",
            "hint",
            "suffix1",
            "suffix2",
            "recall_period",
            "relevant",
            "constraint",
            "constraint_message",
            "calculation",
            "description",
            "repeat",
            "repeat_count",
            "appearance",
            "parameters",
            "default",
            "disabled",
            "required",
            "read_only",
        ]
    )

    # choices
    ws_choices = wb.create_sheet("choices")
    ws_choices.append(["choice_list", "name", "label::English (en)"])
    for row in choices_rows:
        label = row["labels"].get("en") or ""
        ws_choices.append([row["choice_list"], row["name"], label])

    if with_other_sheets:
        wb.create_sheet("suffixes").append(
            ["name", "description", "type", "choicelist", "suffix"]
        )
        wb.create_sheet("recall_periods").append(["name", "description"])
        wb.create_sheet("required_groups").append(
            ["submodule_name", "suffix1", "suffix2", "recall_period"]
        )
        ws_ind = wb.create_sheet("indicators")
        ws_ind.append(
            ["indicator_name", "indicator_label", "question_name"]
        )  # keep empty body

    # return as BytesIO
    return BytesIO(save_virtual_workbook(wb))


@pytest.mark.django_db
def test_import_sets_order_from_row_index_for_new_choices(admin):
    rows = [
        {"choice_list": "Yesnodkref", "name": "1", "labels": {"en": "Yes"}},
        {"choice_list": "Yesnodkref", "name": "0", "labels": {"en": "No"}},
        {
            "choice_list": "Yesnodkref",
            "name": "777",
            "labels": {"en": "Prefer not to answer"},
        },
        {"choice_list": "Yesnodkref", "name": "888", "labels": {"en": "Don't Know"}},
    ]
    xlsx = build_choices_wb(rows, with_other_sheets=False)

    wb = load_workbook(xlsx)
    ci = ChoicesImport(
        choices_sheet=wb["choices"],
        languages_dict=dict(settings.LANGUAGES),
        user=admin,
    )
    ci.process()
    assert ci.is_valid()

    created = ci.create(skip_saving=False)
    cg = created["Yesnodkref"]
    names_orders = list(
        Choice.objects.filter(choice_group=cg)
        .order_by("order", "id")
        .values_list("name", "order")
    )
    assert names_orders == [("1", 1), ("0", 2), ("777", 3), ("888", 4)]


@pytest.mark.django_db
def test_reimport_does_not_change_existing_nonzero_orders(admin):
    # Initial import
    rows = [
        {"choice_list": "Yesnodkref", "name": "1", "labels": {"en": "Yes"}},
        {"choice_list": "Yesnodkref", "name": "0", "labels": {"en": "No"}},
        {
            "choice_list": "Yesnodkref",
            "name": "777",
            "labels": {"en": "Prefer not to answer"},
        },
    ]
    wb1 = load_workbook(build_choices_wb(rows, with_other_sheets=False))
    ci1 = ChoicesImport(wb1["choices"], dict(settings.LANGUAGES), admin)
    ci1.process()
    assert ci1.is_valid()
    ci1.create()

    cg = ChoiceGroup.objects.get(name="Yesnodkref")
    # Guard: current orders are 1,2,3
    assert list(
        Choice.objects.filter(choice_group=cg)
        .order_by("order")
        .values_list("name", flat=True)
    ) == ["1", "0", "777"]

    # Re-import with different row order + one new item
    rows_re = [
        {
            "choice_list": "Yesnodkref",
            "name": "777",
            "labels": {"en": "Prefer not to answer"},
        },  # moved to top
        {"choice_list": "Yesnodkref", "name": "1", "labels": {"en": "Yes"}},
        {"choice_list": "Yesnodkref", "name": "0", "labels": {"en": "No"}},
        {
            "choice_list": "Yesnodkref",
            "name": "888",
            "labels": {"en": "Don't Know"},
        },  # new
    ]
    wb2 = load_workbook(build_choices_wb(rows_re, with_other_sheets=False))
    ci2 = ChoicesImport(wb2["choices"], dict(settings.LANGUAGES), admin)
    ci2.process()
    assert ci2.is_valid()
    ci2.create()

    # Existing orders should stay the same; new one gets appended with next index
    names_orders = list(
        Choice.objects.filter(choice_group=cg)
        .order_by("order", "id")
        .values_list("name", "order")
    )
    assert names_orders == [("1", 1), ("0", 2), ("777", 3), ("888", 4)]


class TestChoicesImportPreview(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            email="choices-preview@example.com",
            password="test_user",
            is_superuser=True,
            is_staff=True,
        )

    def test_preview_of_unchanged_existing_choice_group_has_no_updates(self):
        rows = [
            {"choice_list": "Yesnodkref", "name": "1", "labels": {"en": "Yes"}},
            {"choice_list": "Yesnodkref", "name": "0", "labels": {"en": "No"}},
            {
                "choice_list": "Yesnodkref",
                "name": "777",
                "labels": {"en": "Prefer not to answer"},
            },
        ]

        wb_initial = load_workbook(build_choices_wb(rows, with_other_sheets=False))
        initial_import = ChoicesImport(
            wb_initial["choices"], dict(settings.LANGUAGES), self.admin
        )
        initial_import.process()
        self.assertTrue(initial_import.is_valid())
        initial_import.create()

        wb_preview = load_workbook(build_choices_wb(rows, with_other_sheets=False))
        preview_import = ChoicesImport(
            wb_preview["choices"], dict(settings.LANGUAGES), self.admin
        )
        preview_import.process()
        self.assertTrue(preview_import.is_valid())
        preview_import.create(skip_saving=True)

        self.assertEqual(dict(preview_import.to_be_created), {})
        self.assertEqual(dict(preview_import.to_be_updated), {})


@pytest.mark.django_db
def test_reimport_repairs_zero_or_null_order(admin):
    rows = [
        {"choice_list": "Yesnodkref", "name": "A", "labels": {"en": "A"}},
        {"choice_list": "Yesnodkref", "name": "B", "labels": {"en": "B"}},
        {"choice_list": "Yesnodkref", "name": "C", "labels": {"en": "C"}},
    ]
    wb1 = load_workbook(build_choices_wb(rows, with_other_sheets=False))
    ci1 = ChoicesImport(wb1["choices"], dict(settings.LANGUAGES), admin)
    ci1.process()
    assert ci1.is_valid()
    ci1.create()

    cg = ChoiceGroup.objects.get(name="Yesnodkref")
    # Manually break one order to 0
    Choice.objects.filter(choice_group=cg, name="B").update(order=0)

    # Re-import same rows -> "B" should be repaired to 2
    wb2 = load_workbook(build_choices_wb(rows, with_other_sheets=False))
    ci2 = ChoicesImport(wb2["choices"], dict(settings.LANGUAGES), admin)
    ci2.process()
    assert ci2.is_valid()
    ci2.create()

    names_orders = list(
        Choice.objects.filter(choice_group=cg)
        .order_by("order", "id")
        .values_list("name", "order")
    )
    assert names_orders == [("A", 1), ("B", 2), ("C", 3)]


@pytest.mark.django_db
def test_multiple_choice_lists_have_independent_row_order(admin):
    rows = [
        {"choice_list": "Yesno", "name": "1", "labels": {"en": "Yes"}},
        {"choice_list": "Yesno", "name": "0", "labels": {"en": "No"}},
        {"choice_list": "Sex", "name": "0", "labels": {"en": "Female"}},
        {"choice_list": "Sex", "name": "1", "labels": {"en": "Male"}},
    ]
    wb = load_workbook(build_choices_wb(rows, with_other_sheets=False))
    ci = ChoicesImport(wb["choices"], dict(settings.LANGUAGES), admin)
    ci.process()
    assert ci.is_valid()
    ci.create()

    yesno = ChoiceGroup.objects.get(name="Yesno")
    sex = ChoiceGroup.objects.get(name="Sex")
    assert list(
        Choice.objects.filter(choice_group=yesno)
        .order_by("order")
        .values_list("name", flat=True)
    ) == ["1", "0"]
    assert list(
        Choice.objects.filter(choice_group=sex)
        .order_by("order")
        .values_list("name", flat=True)
    ) == ["0", "1"]


class TestCaseInsensitiveChoicesImport(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            email="choices-import@example.com",
            password="test_user",
            is_superuser=True,
            is_staff=True,
        )
        self.choice_group = ChoiceGroup.objects.create(name="YesNoDkRef")

    def test_reuses_existing_choice_group_for_case_variant_name(self):
        rows = [
            {"choice_list": "yesnodkref", "name": "1", "labels": {"en": "Yes"}},
            {"choice_list": "yesnodkref", "name": "0", "labels": {"en": "No"}},
        ]
        wb = load_workbook(build_choices_wb(rows, with_other_sheets=False))
        ci = ChoicesImport(wb["choices"], dict(settings.LANGUAGES), self.admin)
        ci.process()

        self.assertTrue(ci.is_valid())

        created = ci.create()

        self.assertEqual(
            ChoiceGroup.objects.filter(name__iexact="yesnodkref").count(), 1
        )
        self.assertEqual(created["yesnodkref"].id, self.choice_group.id)


def _metadata_import(admin, headers, values):
    sheet = Workbook().active
    sheet.append(["choice_list", "name", "label::English (en)", *headers])
    sheet.append(["Metadata", "A", "Alpha", *values])
    importer = ChoicesImport(sheet, dict(settings.LANGUAGES), admin)
    importer.process()
    assert importer.is_valid(), importer.non_form_errors
    return importer


@pytest.mark.django_db
def test_choice_metadata_preview_and_reimport(admin):
    external_id = "9508742a-09ac-4c87-b526-fa533d09afac"
    initial = _metadata_import(admin, ["iD", "PREFIX"], [external_id, "007"])
    group = initial.create()["Metadata"]
    choice = group.choices.get(name="A")
    assert (choice.external_id, choice.prefix) == (external_id, "007")

    for headers, values in [([], []), (["ID", "prefix"], [None, " "])]:
        unchanged = _metadata_import(admin, headers, values)
        unchanged.create(skip_saving=True)
        assert not unchanged.to_be_updated
        unchanged.create()
        choice.refresh_from_db()
        assert (choice.external_id, choice.prefix) == (external_id, "007")

    changed = _metadata_import(admin, ["Prefix"], ["008"])
    changed.create(skip_saving=True)
    assert changed.to_be_updated == {"Choice List": ["Metadata"]}
    choice.refresh_from_db()
    assert choice.prefix == "007"
    changed.create()
    choice.refresh_from_db()
    assert group.choices.count() == 1
    assert (choice.external_id, choice.prefix) == (external_id, "008")


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("headers", "error"),
    [
        (["choice_list", "ID"], "Incorrect choices spreadsheet. Missing columns."),
        (["choice_list", "name", "ID", "id"], "Duplicate choices column: id"),
        (
            ["choice_list", "name", "label::English (en)"],
            "Duplicate choices column: label::English (en)",
        ),
    ],
)
def test_invalid_choices_headers_report_an_error(admin, headers, error):
    sheet = Workbook().active
    sheet.append([*headers, "label::English (en)"])
    sheet.append(["Metadata", "001", "Alpha"])
    importer = ChoicesImport(sheet, dict(settings.LANGUAGES), admin)
    importer.process()
    assert importer.non_form_errors == [error]
