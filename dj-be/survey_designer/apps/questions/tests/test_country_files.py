import io
import os

import pytest
from core.utils import get_model_admin_base_url
from countries.models import Country
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import load_workbook
from questions.const import QuestionType
from questions.models import ChoiceGroupFile, CountryFileOverride, PulldataFile
from questions.services import (
    XLSForm,
    XMLConversion,
    build_generated_artifact,
    country_files,
)
from questions.services.country_files import (
    STATUS_COUNTRY_ROWS,
    STATUS_GLOBAL,
    STATUS_MISSING,
    STATUS_NOT_COUNTRY_SPECIFIC,
    STATUS_OVERRIDE,
    CountryFileError,
    build_coverage,
    country_code_counts,
    filter_country_rows,
    read_csv_headers,
)
from questions.services.form_validation import validate_generated_artifact

ADMIN1 = (
    b"name,label,iso3\n"
    b"af_1,Badakhshan,AFG\n"
    b"af_2,Badghis,afg\n"
    b"td_1,Batha,TCD\n"
    b"ap_1,Arunachal Pradesh,xAP\n"
)


@pytest.fixture()
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    return tmp_path


@pytest.fixture()
def afghanistan():
    return Country.objects.create(name="Afghanistan", iso3="AFG", regional_bureau="RBB")


@pytest.fixture()
def chad():
    return Country.objects.create(name="Chad", iso3="TCD", regional_bureau="RBD")


@pytest.fixture()
def mali():
    return Country.objects.create(name="Mali", iso3="MLI", regional_bureau="RBD")


@pytest.fixture()
def admin1_file(media_root):
    return ChoiceGroupFile.objects.create(
        name="admin1",
        csv_file=ContentFile(ADMIN1, name="admin1.csv"),
        is_country_specific=True,
        country_column="iso3",
    )


@pytest.fixture()
def admin1_question(root_question_1, admin1_file):
    root_question_1.type = QuestionType.SELECT_ONE_FROM_FILE
    root_question_1.choices = None
    root_question_1.choices_file = admin1_file
    root_question_1.save()
    return root_question_1


def _artifact(submodule, country=None):
    form = XLSForm(
        name="Country survey",
        submodule_ids=[submodule.id],
        sub_question_ids=[],
        submodules_order=[submodule.id],
        country=country,
    )
    return build_generated_artifact(form)


def _metadata(artifact, name):
    sheet = load_workbook(io.BytesIO(artifact.xlsx_bytes), read_only=True)["survey"]
    rows = list(sheet.iter_rows(values_only=True))
    headers = list(rows[0])
    for row in rows[1:]:
        if row[headers.index("name")] == name:
            return row[headers.index("default")]
    raise AssertionError(f"{name} not in survey sheet")


# Service


def test_filter_keeps_header_and_matching_rows_ignoring_case():
    content, rows = filter_country_rows(ADMIN1, "iso3", "afg")

    assert rows == 2
    assert content == b"name,label,iso3\naf_1,Badakhshan,AFG\naf_2,Badghis,afg\n"


def test_filter_keeps_bom_and_crlf_line_endings():
    content = b'\xef\xbb\xbfname,label,iso3\r\nx,"Quoted, label",TCD\r\ny,Other,AFG\r\n'

    filtered, rows = filter_country_rows(content, "iso3", "TCD")

    assert rows == 1
    assert filtered == b'\xef\xbb\xbfname,label,iso3\r\nx,"Quoted, label",TCD\r\n'


def test_filter_without_matches_returns_header_only():
    content, rows = filter_country_rows(ADMIN1, "iso3", "MLI")
    assert (content, rows) == (b"name,label,iso3\n", 0)


def test_missing_country_column_is_an_error():
    with pytest.raises(CountryFileError):
        filter_country_rows(ADMIN1, "adm0", "AFG")


def test_country_code_counts():
    assert country_code_counts(ADMIN1, "iso3") == {"AFG": 2, "TCD": 1, "XAP": 1}


def test_headers_are_read_from_stored_files_and_pending_uploads(admin1_file):
    assert read_csv_headers(admin1_file.csv_file) == ["name", "label", "iso3"]
    upload = SimpleUploadedFile("x.csv", b"\xef\xbb\xbf a ,b\n1,2\n")
    assert read_csv_headers(upload) == ["a", "b"]
    assert upload.read() == b"\xef\xbb\xbf a ,b\n1,2\n"


# Models


def test_country_column_must_exist_in_the_choice_file(admin1_file):
    admin1_file.country_column = "country"
    with pytest.raises(ValidationError) as exc:
        admin1_file.full_clean()
    assert "country_column" in exc.value.message_dict


def test_country_column_must_exist_in_the_pulldata_file(media_root):
    pulldata_file = PulldataFile(
        file=SimpleUploadedFile("lookup.csv", b"id,display\n1,One\n"),
        is_country_specific=True,
        country_column="iso3",
    )
    with pytest.raises(ValidationError) as exc:
        pulldata_file.full_clean()
    assert "country_column" in exc.value.message_dict


def test_override_keeps_the_parent_filename_and_counts_rows(admin1_file, afghanistan):
    override = CountryFileOverride(
        country=afghanistan,
        choice_group_file=admin1_file,
        file=SimpleUploadedFile(
            "afg_admin1_2026.csv", b"name,label,iso3\nk,Kabul,AFG\n"
        ),
    )
    override.full_clean()
    override.save()

    assert override.row_count == 1
    assert os.path.basename(override.file.name) == admin1_file.export_filename


def test_override_needs_the_parent_columns(admin1_file, afghanistan):
    override = CountryFileOverride(
        country=afghanistan,
        choice_group_file=admin1_file,
        file=SimpleUploadedFile("afg.csv", b"name,label\nk,Kabul\n"),
    )
    with pytest.raises(ValidationError) as exc:
        override.full_clean()
    assert "missing: iso3" in str(exc.value)


def test_override_needs_a_country_specific_parent(admin1_file, afghanistan):
    admin1_file.is_country_specific = False
    admin1_file.save()
    override = CountryFileOverride(
        country=afghanistan,
        choice_group_file=admin1_file,
        file=SimpleUploadedFile("afg.csv", ADMIN1),
    )
    with pytest.raises(ValidationError):
        override.full_clean()


def test_coverage_lists_missing_overrides_and_unmatched_codes(
    admin1_file, afghanistan, chad, mali
):
    CountryFileOverride.objects.create(
        country=chad,
        choice_group_file=admin1_file,
        file=ContentFile(b"name,label,iso3\nn,N'Djamena,TCD\n", name="x.csv"),
        row_count=1,
    )

    coverage = build_coverage(admin1_file)

    assert [(row.country.iso3, row.status, row.rows) for row in coverage.rows] == [
        ("MLI", STATUS_MISSING, 0),
        ("TCD", STATUS_OVERRIDE, 1),
        ("AFG", STATUS_COUNTRY_ROWS, 2),
    ]
    assert (coverage.covered, coverage.total, coverage.missing) == (2, 3, 1)
    assert coverage.unmatched_codes == ("XAP",)


# Generated artifacts


def test_global_survey_gets_the_whole_country_specific_file(
    submodule_1, admin1_question
):
    artifact = _artifact(submodule_1)

    assert artifact.external_files == {"admin1.csv": ADMIN1}
    assert artifact.external_file_report[0]["status"] == STATUS_GLOBAL
    assert artifact.external_file_report[0]["rows"] == 4
    assert _metadata(artifact, "sd_metadata_country") is None


def test_country_survey_gets_only_its_rows_and_country_metadata(
    submodule_1, admin1_question, afghanistan
):
    artifact = _artifact(submodule_1, afghanistan)

    assert artifact.external_files["admin1.csv"] == (
        b"name,label,iso3\naf_1,Badakhshan,AFG\naf_2,Badghis,afg\n"
    )
    assert dict(artifact.external_file_report[0]) == {
        "filename": "admin1.csv",
        "kind": "choices",
        "kinds": ["choices"],
        "source": "admin1",
        "status": STATUS_COUNTRY_ROWS,
        "rows": 2,
        "country": "AFG",
        "missing_columns": [],
    }
    assert artifact.warnings == ()
    assert _metadata(artifact, "sd_metadata_country") == "AFG"


def test_country_override_replaces_the_country_rows(
    submodule_1, admin1_question, admin1_file, afghanistan
):
    override_content = b"name,label,iso3\nkbl,Kabul,AFG\n"
    CountryFileOverride.objects.create(
        country=afghanistan,
        choice_group_file=admin1_file,
        file=ContentFile(override_content, name="whatever.csv"),
    )

    artifact = _artifact(submodule_1, afghanistan)

    assert artifact.external_files == {"admin1.csv": override_content}
    assert artifact.external_file_report[0]["status"] == STATUS_OVERRIDE


def test_country_without_rows_gets_headers_only_and_a_warning(
    submodule_1, admin1_question, mali
):
    artifact = _artifact(submodule_1, mali)

    assert artifact.external_files == {"admin1.csv": b"name,label,iso3\n"}
    assert artifact.external_file_report[0]["status"] == STATUS_MISSING
    assert [warning.code for warning in artifact.warnings] == [
        "EXTERNAL_FILE_COUNTRY_MISSING"
    ]
    assert artifact.warnings[0].severity == "warning"

    result = validate_generated_artifact(artifact, converter_cls=XMLConversion)
    assert result.valid, result.errors
    assert "EXTERNAL_FILE_COUNTRY_MISSING" in [w.code for w in result.warnings]


def test_files_that_are_not_country_specific_are_unchanged(
    submodule_1, admin1_question, admin1_file, afghanistan
):
    admin1_file.is_country_specific = False
    admin1_file.save()

    artifact = _artifact(submodule_1, afghanistan)

    assert artifact.external_files == {"admin1.csv": ADMIN1}
    assert artifact.external_file_report[0]["status"] == STATUS_NOT_COUNTRY_SPECIFIC


def test_country_specific_pulldata_file_is_limited_to_the_country(
    submodule_1, root_question_1, media_root, chad
):
    pulldata_file = PulldataFile.objects.create(
        file=SimpleUploadedFile("admin1.csv", ADMIN1),
        is_country_specific=True,
    )
    root_question_1.calculation = "pulldata('admin1', 'label', 'name', 'td_1')"
    root_question_1.save(update_fields=["calculation"])
    root_question_1.pulldata_files.add(pulldata_file)

    artifact = _artifact(submodule_1, chad)

    assert artifact.external_files == {
        "admin1.csv": b"name,label,iso3\ntd_1,Batha,TCD\n"
    }
    entry = artifact.external_file_report[0]
    assert (entry["kind"], entry["status"], entry["rows"]) == (
        "pulldata",
        STATUS_COUNTRY_ROWS,
        1,
    )


def test_same_file_for_choices_and_pulldata_is_filtered_consistently(
    submodule_1, admin1_question, media_root, afghanistan
):
    pulldata_file = PulldataFile.objects.create(
        file=SimpleUploadedFile("admin1.csv", ADMIN1), is_country_specific=True
    )
    admin1_question.calculation = "pulldata('admin1', 'label', 'name', 'af_1')"
    admin1_question.save(update_fields=["calculation"])
    admin1_question.pulldata_files.add(pulldata_file)

    artifact = _artifact(submodule_1, afghanistan)

    assert list(artifact.external_files) == ["admin1.csv"]
    assert artifact.external_file_report[0]["kinds"] == ["choices", "pulldata"]


# Admin


def test_change_form_shows_coverage_and_saves_an_override(
    logged_admin_client, admin1_file, afghanistan, chad
):
    url = get_model_admin_base_url(ChoiceGroupFile, "_change", [admin1_file.pk])
    page = logged_admin_client.get(url).content.decode()
    assert "2 of 2 active countries covered" in page
    assert "Country overrides" in page

    form = {
        "is_active": "on",
        "name": "admin1",
        "description": "",
        "description_markdown": "",
        "notes": "",
        "is_country_specific": "on",
        "country_column": "iso3",
        "country_overrides-TOTAL_FORMS": "1",
        "country_overrides-INITIAL_FORMS": "0",
        "country_overrides-MIN_NUM_FORMS": "0",
        "country_overrides-MAX_NUM_FORMS": "1000",
        "country_overrides-0-country": str(chad.pk),
        "country_overrides-0-file": SimpleUploadedFile(
            "chad.csv", b"name,label,iso3\nn,N'Djamena,TCD\n"
        ),
        "country_overrides-0-notes": "CO list",
    }
    response = logged_admin_client.post(url, form)

    assert response.status_code == 302, response.content.decode()[:2000]
    override = admin1_file.country_overrides.get()
    assert override.country == chad
    assert override.row_count == 1
    assert override.created_by.email == "admin@example.com"
    assert os.path.basename(override.file.name) == "admin1.csv"


def test_override_inline_is_hidden_until_the_file_is_country_specific(
    logged_admin_client, admin1_file
):
    admin1_file.is_country_specific = False
    admin1_file.save()
    url = get_model_admin_base_url(ChoiceGroupFile, "_change", [admin1_file.pk])

    page = logged_admin_client.get(url).content.decode()

    assert "Country overrides" not in page
    assert "Not country-specific" in page


# Strict parsing and exact bytes


def test_unterminated_quote_is_an_error_not_a_merged_row():
    content = b'iso3,label\nKEN,"unfinished\nUGA,foreign\n'

    with pytest.raises(CountryFileError, match="not valid CSV"):
        filter_country_rows(content, "iso3", "KEN")
    with pytest.raises(CountryFileError, match="not valid CSV"):
        country_code_counts(content, "iso3")


def test_text_after_a_closing_quote_is_an_error():
    with pytest.raises(CountryFileError, match="not valid CSV"):
        filter_country_rows(b'iso3,label\n"KEN"x,Nairobi\n', "iso3", "KEN")


def test_filter_copies_header_and_rows_byte_for_byte():
    content = (
        b'\xef\xbb\xbf"iso3","label"\r\n'
        b'"KEN","Nairobi, ""city"""\n'
        b"UGA,Kampala\r"
        b'KEN,"two\r\nlines"\r\n'
    )

    filtered, rows = filter_country_rows(content, "iso3", "ken")

    assert rows == 2
    assert filtered == (
        b'\xef\xbb\xbf"iso3","label"\r\n'
        b'"KEN","Nairobi, ""city"""\n'
        b'KEN,"two\r\nlines"\r\n'
    )


def test_filter_keeps_cr_only_line_endings_and_a_last_row_without_one():
    assert filter_country_rows(b"iso3,label\rKEN,Nairobi\rUGA,K\r", "iso3", "KEN") == (
        b"iso3,label\rKEN,Nairobi\r",
        1,
    )
    assert filter_country_rows(b"iso3,label\nUGA,K\nKEN,N", "iso3", "KEN") == (
        b"iso3,label\nKEN,N",
        1,
    )


def test_headers_may_span_lines():
    upload = SimpleUploadedFile("x.csv", b'"long\ndescription",iso3,name\nd,KEN,n\n')

    assert read_csv_headers(upload) == ["long\ndescription", "iso3", "name"]


def test_header_reading_is_bounded(monkeypatch):
    monkeypatch.setattr(country_files, "HEADER_READ_LIMIT", 12)

    with pytest.raises(CountryFileError, match="too long"):
        read_csv_headers(SimpleUploadedFile("x.csv", b"a_long_name,another\n1,2\n"))
    # A cut inside a multi-byte character after a complete header is fine.
    upload = SimpleUploadedFile("x.csv", "iso3,name\n\u00e9\u00e9\u00e9\n".encode())
    assert read_csv_headers(upload) == ["iso3", "name"]


def test_country_specific_files_must_be_valid_csv(admin1_file):
    admin1_file.csv_file = SimpleUploadedFile(
        "admin1.csv", b'name,label,iso3\nk,"Kabul,AFG\n'
    )

    with pytest.raises(ValidationError) as exc:
        admin1_file.full_clean()

    assert "not valid CSV" in str(exc.value.message_dict["csv_file"])


# Overrides that predate a change of the parent file


def _stale_override(parent, country):
    # Created directly: the admin no longer lets this happen (see below), but
    # a file marked country-specific later, or older data, can be like this.
    return CountryFileOverride.objects.create(
        country=country,
        choice_group_file=parent,
        file=ContentFile(b"name,label\nkbl,Kabul\n", name="x.csv"),
        row_count=1,
    )


def test_outdated_override_is_exported_with_a_warning(
    submodule_1, admin1_question, admin1_file, afghanistan
):
    _stale_override(admin1_file, afghanistan)

    artifact = _artifact(submodule_1, afghanistan)

    assert artifact.external_files == {"admin1.csv": b"name,label\nkbl,Kabul\n"}
    assert artifact.external_file_report[0]["missing_columns"] == ["iso3"]
    assert [warning.code for warning in artifact.warnings] == [
        "EXTERNAL_FILE_COUNTRY_OVERRIDE_OUTDATED"
    ]


def test_coverage_flags_outdated_overrides(admin1_file, afghanistan, chad):
    _stale_override(admin1_file, afghanistan)

    coverage = build_coverage(admin1_file)

    flagged = [row for row in coverage.rows if row.problem]
    assert [(row.country, row.problem) for row in flagged] == [
        (afghanistan, "Missing columns: iso3")
    ]
    assert coverage.outdated == 1


def _change_form(parent, **extra):
    return {
        "is_active": "on",
        "name": parent.name,
        "description": "",
        "description_markdown": "",
        "notes": "",
        "is_country_specific": "on",
        "country_column": "iso3",
        "country_overrides-TOTAL_FORMS": "1",
        "country_overrides-INITIAL_FORMS": "1",
        "country_overrides-MIN_NUM_FORMS": "0",
        "country_overrides-MAX_NUM_FORMS": "1000",
        **extra,
    }


def test_replacing_the_file_needs_overrides_with_its_new_columns(
    logged_admin_client, admin1_file, afghanistan
):
    override = CountryFileOverride.objects.create(
        country=afghanistan,
        choice_group_file=admin1_file,
        file=ContentFile(b"name,label,iso3\nk,Kabul,AFG\n", name="x.csv"),
        row_count=1,
    )
    url = get_model_admin_base_url(ChoiceGroupFile, "_change", [admin1_file.pk])
    new_parent = b"name,label,iso3,district\nk,Kabul,AFG,d\n"
    inline = {
        "country_overrides-0-id": str(override.pk),
        "country_overrides-0-country": str(afghanistan.pk),
        "country_overrides-0-notes": "",
    }

    response = logged_admin_client.post(
        url,
        _change_form(
            admin1_file,
            csv_file=SimpleUploadedFile("admin1.csv", new_parent),
            **inline,
        ),
    )

    assert response.status_code == 200
    assert "Missing columns: district" in response.content.decode()
    admin1_file.refresh_from_db()
    assert b"district" not in admin1_file.csv_file.read()

    # Deleting the override in the same save is accepted.
    response = logged_admin_client.post(
        url,
        _change_form(
            admin1_file,
            csv_file=SimpleUploadedFile("admin1.csv", new_parent),
            **inline,
            **{"country_overrides-0-DELETE": "on"},
        ),
    )

    assert response.status_code == 302, response.content.decode()[:2000]
    assert not admin1_file.country_overrides.exists()
