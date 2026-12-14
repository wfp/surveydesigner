"""Country selection through the survey APIs (generate, external files, save)."""

import io
import zipfile

import pytest
from countries.models import Country
from django.core.files.base import ContentFile
from questions.const import QuestionType
from questions.models import ChoiceGroupFile
from saved_surveys.models import SavedSurvey

pytestmark = pytest.mark.django_db

ADMIN1 = b"name,label,iso3\naf_1,Badakhshan,AFG\ntd_1,Batha,TCD\n"


@pytest.fixture()
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    return tmp_path


@pytest.fixture()
def afghanistan(organization_1):
    country = Country.objects.create(
        name="Afghanistan", iso3="AFG", regional_bureau="RBB"
    )
    country.organizations.add(organization_1)
    return country


@pytest.fixture()
def chad(organization_2):
    country = Country.objects.create(name="Chad", iso3="TCD")
    country.organizations.add(organization_2)
    return country


@pytest.fixture()
def country_question(media_root, submodule_1, root_question_1):
    choices_file = ChoiceGroupFile.objects.create(
        name="admin1",
        csv_file=ContentFile(ADMIN1, name="admin1.csv"),
        is_country_specific=True,
    )
    root_question_1.type = QuestionType.SELECT_ONE_FROM_FILE
    root_question_1.choices = None
    root_question_1.choices_file = choices_file
    root_question_1.save()
    return root_question_1


def _client(api_client, user, *organizations):
    api_client.force_authenticate(user)
    api_client.credentials(
        HTTP_SURVEY_DESIGNER_ORGANIZATIONS=",".join(
            str(org.pk) for org in organizations
        )
    )
    return api_client


def _payload(submodule, country=None):
    return {
        "name": "Country survey",
        "submodules": [submodule.pk],
        "submodules_order": [submodule.pk],
        "sub_questions": [],
        "languages": [],
        "survey_type": None,
        "country": country.pk if country else None,
    }


def test_generate_zip_contains_only_the_country_rows(
    api_client, user, organization_1, submodule_1, country_question, afghanistan
):
    client = _client(api_client, user, organization_1)

    response = client.post(
        "/api/generate/", _payload(submodule_1, afghanistan), format="json"
    )

    assert response.status_code == 200, response.content[:500]
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert archive.read("admin1.csv") == b"name,label,iso3\naf_1,Badakhshan,AFG\n"


def test_external_files_reports_each_file_for_the_country(
    api_client, user, organization_1, submodule_1, country_question, afghanistan
):
    client = _client(api_client, user, organization_1)

    response = client.post(
        "/api/external-files/", _payload(submodule_1, afghanistan), format="json"
    )

    assert response.status_code == 200
    body = response.json()
    assert body["country"]["iso3"] == "AFG"
    assert body["warnings"] == []
    assert body["files"] == [
        {
            "filename": "admin1.csv",
            "kind": "choices",
            "kinds": ["choices"],
            "source": "admin1",
            "status": "country_rows",
            "rows": 1,
            "country": "AFG",
            "missing_columns": [],
        }
    ]


def test_external_files_for_a_global_survey(
    api_client, user, organization_1, submodule_1, country_question
):
    client = _client(api_client, user, organization_1)

    response = client.post("/api/external-files/", _payload(submodule_1), format="json")

    assert response.status_code == 200
    body = response.json()
    assert body["country"] is None
    assert body["files"][0]["status"] == "global"
    assert body["files"][0]["rows"] == 2


def test_external_files_warns_when_the_country_has_no_rows(
    api_client, user, organization_1, submodule_1, country_question
):
    mali = Country.objects.create(name="Mali", iso3="MLI")
    mali.organizations.add(organization_1)
    client = _client(api_client, user, organization_1)

    response = client.post(
        "/api/external-files/", _payload(submodule_1, mali), format="json"
    )

    body = response.json()
    assert body["files"][0]["status"] == "missing"
    assert [warning["code"] for warning in body["warnings"]] == [
        "EXTERNAL_FILE_COUNTRY_MISSING"
    ]


def test_country_outside_the_selected_organizations_is_rejected(
    api_client, user, organization_1, submodule_1, country_question, chad
):
    client = _client(api_client, user, organization_1)

    response = client.post("/api/generate/", _payload(submodule_1, chad), format="json")

    assert response.status_code == 400
    assert "country" in response.content.decode()


def test_saved_survey_stores_and_returns_the_country(
    api_client_authenticated_admin,
    survey_category_1,
    survey_type_1,
    organization_1,
    submodule_1,
    afghanistan,
    chad,
):
    survey_category_1.organizations.add(organization_1)
    survey_type_1.organizations.add(organization_1)
    data = {
        "name": "Afghanistan survey",
        "survey_type": survey_type_1.id,
        "survey_category": survey_category_1.id,
        "organizations": [organization_1.id],
        "country": afghanistan.id,
        "submodules": [submodule_1.id],
        "modules_order": [submodule_1.module_id],
        "submodules_order": [submodule_1.id],
        "indicators": [],
        "attributes": [],
        "subquestions": {},
        "languages": [],
        "indicator_areas_order": [],
        "indicators_order": {},
    }

    response = api_client_authenticated_admin.post(
        "/api/saved-surveys/", data=data, format="json"
    )

    assert response.status_code == 201, response.content
    assert SavedSurvey.objects.get().country == afghanistan
    listed = api_client_authenticated_admin.get("/api/saved-surveys/").json()
    assert listed[0]["country"]["iso3"] == "AFG"

    data["country"] = chad.id
    response = api_client_authenticated_admin.post(
        "/api/saved-surveys/", data=data, format="json"
    )
    assert response.status_code == 400
    assert "Country must belong" in response.content.decode()


def test_saved_survey_partial_updates_keep_country_and_organizations_consistent(
    api_client_authenticated_admin,
    admin,
    survey_category_1,
    survey_type_1,
    organization_1,
    organization_2,
    afghanistan,
    chad,
):
    survey = SavedSurvey.objects.create(
        name="Afghanistan survey",
        owner=admin,
        survey_category=survey_category_1,
        survey_type=survey_type_1,
        country=afghanistan,
    )
    survey.organizations.add(organization_1)
    url = f"/api/saved-surveys/{survey.uuid}/"

    def patch(data):
        return api_client_authenticated_admin.patch(url, data=data, format="json")

    # Moving the survey to an organization without its country.
    response = patch({"organizations": [organization_2.id]})
    assert response.status_code == 400
    assert "Country must belong" in response.content.decode()
    # Choosing a country of another organization.
    response = patch({"country": chad.id})
    assert response.status_code == 400
    # An inactive country can't be chosen.
    Country.objects.filter(pk=afghanistan.pk).update(is_active=False)
    assert patch({"country": afghanistan.id}).status_code == 400
    Country.objects.filter(pk=afghanistan.pk).update(is_active=True)

    assert (
        patch({"organizations": [organization_1.id, organization_2.id]}).status_code
        == 200
    )
    assert patch({"country": chad.id}).status_code == 200
    assert (
        patch({"country": None, "organizations": [organization_1.id]}).status_code
        == 200
    )
    survey.refresh_from_db()
    assert survey.country is None
    assert list(survey.organizations.all()) == [organization_1]
