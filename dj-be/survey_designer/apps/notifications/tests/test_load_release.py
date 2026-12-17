import json
from io import StringIO

import pytest
from django.core.management import call_command
from notifications.const import ReleaseStatus
from notifications.models import Release

pytestmark = pytest.mark.django_db


def release_file(tmp_path, **overrides):
    fields = {
        "business_version": "2.0.1",
        "github_tag": "2.0.1",
        "github_release_id": "RE_kwDOAbc123",
        "github_url": "https://github.com/wfp/surveydesigner/releases/tag/2.0.1",
        "title": "Survey Designer 2.0.1",
        "body": "## What's new\n- Faster exports",
        "released_at": "2026-11-30T10:00:00Z",
        "status": "draft",
    }
    fields.update(overrides)
    document = {
        "schema_version": 1,
        "model": "notifications.release",
        "lookup_field": "business_version",
        "source": "github_release",
        "fields": fields,
    }
    path = tmp_path / "lastrelease.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def load(path):
    out, err = StringIO(), StringIO()
    call_command("load_release", path=str(path), stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


def test_creates_draft_release_from_file(tmp_path):
    out, err = load(release_file(tmp_path))

    release = Release.objects.get()
    assert "Created draft release 2.0.1" in out
    assert err == ""
    assert release.business_version == "2.0.1"
    assert release.github_tag == "2.0.1"
    assert release.github_release_id == "RE_kwDOAbc123"
    assert release.github_url.endswith("/releases/tag/2.0.1")
    assert release.title == "Survey Designer 2.0.1"
    assert release.body == "## What's new\n- Faster exports"
    assert release.released_at.isoformat() == "2026-11-30T10:00:00+00:00"
    assert release.status == ReleaseStatus.DRAFT
    assert release.published_at is None
    assert release.configuration_version == ""


def test_missing_file_does_nothing(tmp_path):
    out, err = load(tmp_path / "lastrelease.json")

    assert "nothing to load" in out
    assert err == ""
    assert not Release.objects.exists()


def test_rerun_is_idempotent_and_keeps_admin_edits(tmp_path):
    path = release_file(tmp_path)
    load(path)
    Release.objects.filter(business_version="2.0.1").update(
        title="Edited by admin", configuration_version="1.0.1"
    )

    out, _ = load(path)

    release = Release.objects.get()
    assert "already exists" in out
    assert release.title == "Edited by admin"
    assert release.configuration_version == "1.0.1"


def test_published_release_is_not_modified(tmp_path):
    Release.objects.create(
        business_version="2.0.1",
        title="Published",
        body="Curated",
        status=ReleaseStatus.PUBLISHED,
    )

    load(release_file(tmp_path, title="From GitHub"))

    release = Release.objects.get()
    assert release.title == "Published"
    assert release.status == ReleaseStatus.PUBLISHED


def test_file_cannot_publish_or_set_admin_fields(tmp_path):
    load(
        release_file(
            tmp_path,
            status="published",
            configuration_version="9.9.9",
            published_at="2026-11-30T10:00:00Z",
            is_active=False,
        )
    )

    release = Release.objects.get()
    assert release.status == ReleaseStatus.DRAFT
    assert release.configuration_version == ""
    assert release.published_at is None
    assert release.is_active is True


def test_untrusted_notes_are_stored_literally_without_nul(tmp_path):
    body = "'); DROP TABLE notifications_release;-- $(id) `x` \\ \x00 \u2603"

    load(release_file(tmp_path, body=body))

    assert Release.objects.get().body == body.replace("\x00", "")


@pytest.mark.parametrize(
    "content",
    ("{not json", "[]", '"text"', "{}", '{"fields": []}', '{"fields": {}}'),
)
def test_malformed_file_is_ignored(tmp_path, content):
    path = tmp_path / "lastrelease.json"
    path.write_text(content, encoding="utf-8")

    _, err = load(path)

    assert "Release file ignored" in err
    assert not Release.objects.exists()


@pytest.mark.parametrize(
    "overrides",
    (
        {"business_version": "   "},
        {"title": 123},
        {"released_at": "yesterday"},
    ),
)
def test_invalid_values_are_ignored(tmp_path, overrides):
    _, err = load(release_file(tmp_path, **overrides))

    assert "Release file ignored" in err
    assert not Release.objects.exists()


def test_model_validation_failure_is_ignored(tmp_path):
    _, err = load(release_file(tmp_path, github_url="not-a-url", title=""))

    assert "Release 2.0.1 ignored" in err
    assert not Release.objects.exists()


def test_optional_fields_may_be_missing(tmp_path):
    path = tmp_path / "lastrelease.json"
    path.write_text(
        json.dumps({"fields": {"business_version": "3.0.0", "title": "3.0.0"}}),
        encoding="utf-8",
    )

    load(path)

    release = Release.objects.get()
    assert release.body == ""
    assert release.released_at is None
