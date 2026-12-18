import os

import pytest
from core.storage_backends import PublicMediaStorage
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from questions.models import ChoiceGroupFile

pytestmark = pytest.mark.django_db

ORIGINAL = b"name,label\none,Original\n"
REPLACEMENT = b"name,label\none,Updated\n"


def upload(filename="admin0.csv", content=ORIGINAL):
    return SimpleUploadedFile(filename, content, content_type="text/csv")


@pytest.fixture(params=("filesystem", "s3"))
def choice_storage(request, tmp_path, mocker):
    if request.param == "filesystem":
        storage = FileSystemStorage(location=str(tmp_path))
    else:
        # Exercise S3's real non-overwriting naming behavior without AWS requests.
        storage = PublicMediaStorage(bucket_name="choice-file-tests")
        objects = {}

        def save(name, content):
            content.seek(0)
            objects[name] = content.read()
            return name

        mocker.patch.object(storage, "exists", side_effect=lambda name: name in objects)
        mocker.patch.object(storage, "_save", side_effect=save)
        mocker.patch.object(
            storage, "_open", side_effect=lambda name, mode: ContentFile(objects[name])
        )
        mocker.patch.object(
            storage, "size", side_effect=lambda name: len(objects[name])
        )

    mocker.patch.object(ChoiceGroupFile._meta.get_field("csv_file"), "storage", storage)
    return storage


@pytest.mark.parametrize("filename", ("ADMIN0_lookup.csv", "a" * 240 + ".csv"))
def test_repeated_uploads_preserve_filename_and_previous_bytes(
    choice_storage, filename
):
    choice_file = ChoiceGroupFile(name="ADMIN0Code", csv_file=upload(filename))
    choice_file.full_clean()
    choice_file.save()
    versions = [(choice_file.csv_file.name, ORIGINAL)]

    for content in (REPLACEMENT, b"name,label\none,Final\n"):
        choice_file.csv_file = upload(filename, content)
        choice_file.full_clean()
        choice_file.save()
        choice_file.refresh_from_db()
        versions.append((choice_file.csv_file.name, content))
        assert os.path.basename(choice_file.csv_file.name) == filename

    assert len({name for name, _ in versions}) == len(versions)
    for name, content in versions:
        assert os.path.basename(name) == filename
        with choice_storage.open(name, "rb") as stored:
            assert stored.read() == content


def test_legacy_path_is_preserved_until_file_is_replaced(choice_storage):
    legacy_name = choice_storage.save("choice_lists/admin0.csv", ContentFile(ORIGINAL))
    choice_file = ChoiceGroupFile.objects.create(
        name="ADMIN0Code", csv_file=legacy_name
    )
    choice_file.notes = "Metadata update"
    choice_file.save(update_fields=("notes",))
    choice_file.refresh_from_db()
    assert choice_file.csv_file.name == legacy_name

    choice_file.csv_file = upload(content=REPLACEMENT)
    choice_file.full_clean()
    choice_file.save()
    choice_file.refresh_from_db()

    assert os.path.basename(choice_file.csv_file.name) == "admin0.csv"
    assert choice_file.csv_file.name != legacy_name
    with choice_storage.open(legacy_name, "rb") as stored:
        assert stored.read() == ORIGINAL
    with choice_storage.open(choice_file.csv_file.name, "rb") as stored:
        assert stored.read() == REPLACEMENT


def test_same_named_files_cannot_overwrite_another_records_bytes(choice_storage):
    first = ChoiceGroupFile.objects.create(name="First", csv_file=upload())
    # Direct writes can bypass the existing cross-record filename validator.
    second = ChoiceGroupFile.objects.create(
        name="Second", csv_file=upload(content=REPLACEMENT)
    )

    assert first.csv_file.name != second.csv_file.name
    assert os.path.basename(first.csv_file.name) == "admin0.csv"
    assert os.path.basename(second.csv_file.name) == "admin0.csv"
    with choice_storage.open(first.csv_file.name, "rb") as stored:
        assert stored.read() == ORIGINAL
    with choice_storage.open(second.csv_file.name, "rb") as stored:
        assert stored.read() == REPLACEMENT


def test_cross_record_filename_validation_is_preserved(choice_storage):
    ChoiceGroupFile.objects.create(name="First", csv_file=upload())
    second = ChoiceGroupFile(name="Second", csv_file=upload())

    with pytest.raises(
        ValidationError, match="CSV filename 'admin0.csv' already exists"
    ):
        second.full_clean()


@pytest.mark.parametrize("choice_storage", ("filesystem",), indirect=True)
def test_admin_reupload_keeps_the_uploaded_filename(
    logged_admin_client, choice_storage
):
    choice_file = ChoiceGroupFile.objects.create(name="ADMIN0Code", csv_file=upload())
    original_name = choice_file.csv_file.name
    response = logged_admin_client.post(
        reverse("admin:questions_choicegroupfile_change", args=(choice_file.pk,)),
        {
            "name": choice_file.name,
            "csv_file": upload(content=REPLACEMENT),
            "is_active": "on",
        },
    )

    assert response.status_code == 302
    choice_file.refresh_from_db()
    assert os.path.basename(choice_file.csv_file.name) == "admin0.csv"
    with choice_storage.open(choice_file.csv_file.name, "rb") as stored:
        assert stored.read() == REPLACEMENT
    with choice_storage.open(original_name, "rb") as stored:
        assert stored.read() == ORIGINAL
