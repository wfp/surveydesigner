import io

import pytest
from countries.models import Country
from countries.services import CountryImportError, import_countries
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse

pytestmark = pytest.mark.django_db


def _scope(client, *organizations):
    client.credentials(
        HTTP_SURVEY_DESIGNER_ORGANIZATIONS=",".join(
            str(org.pk) for org in organizations
        )
    )


# Model


def test_codes_are_normalised_to_upper_case():
    country = Country.objects.create(name="Afghanistan", iso3="afg", iso2="af")
    assert (country.iso3, country.iso2) == ("AFG", "AF")


def test_iso3_must_be_three_letters_and_unique_ignoring_case():
    Country.objects.create(name="Afghanistan", iso3="AFG")
    with pytest.raises(ValidationError) as exc:
        Country(name="Other", iso3="afg").full_clean()
    assert "iso3" in exc.value.message_dict
    with pytest.raises(ValidationError) as exc:
        Country(name="Bad", iso3="A1").full_clean()
    assert "iso3" in exc.value.message_dict


# Import


def test_import_accepts_plain_columns_and_links_organizations(organization_1):
    content = b"name,iso3,iso2,adm0_code,regional_bureau\nAfghanistan,AFG,AF,1,rbb\nChad,TCD,TD,50,RBD\n"

    result = import_countries(content, organizations=[organization_1])

    assert (result.created, result.updated, result.skipped) == (2, 0, 0)
    afghanistan = Country.objects.get(iso3="AFG")
    assert afghanistan.regional_bureau == "RBB"
    assert afghanistan.adm0_code == "1"
    assert list(afghanistan.organizations.all()) == [organization_1]


def test_import_reads_wfp_boundary_exports_one_country_per_code():
    # Shape of the WFP admin1 export: many rows per country, trailing empty
    # columns, a NUL byte from the geometry column, disputed x-codes.
    content = (
        b"objectid,iso3,adm1_name,adm1_altnm,adm1_id,adm0_name,adm0_id,mapclr,rb,,,\n"
        b"1,AFG,Badakhshan,,10,Afghanistan,1,AFG,RBB,,,\n"
        b"2,AFG,Badghis,,11,Afghanistan,1,AFG,RBB,,,\n"
        b"3,BLZ,Belize,,603,Belize,28,BLZ,-,,,\n"
        b"4,xAP,N/A,,70036,Arunachal Pradesh,15,IND,RBB,,\x00,\n"
        b"5,???,broken,,,,,,,,,\n"
    )

    result = import_countries(content)

    assert result.created == 2
    assert result.skipped == 1
    assert "not a three-letter code" in result.errors[0]
    assert result.special_areas == ["xAP"]
    assert set(Country.objects.values_list("iso3", flat=True)) == {"AFG", "BLZ"}
    assert Country.objects.get(iso3="AFG").adm0_code == "1"
    assert Country.objects.get(iso3="BLZ").regional_bureau == ""


def test_import_updates_existing_countries_without_clearing_values(organization_1):
    Country.objects.create(name="Afghanistan", iso3="AFG", adm0_code="1")

    result = import_countries(b"name,iso3,rb\nAfghanistan,afg,RBB\n")

    assert (result.created, result.updated) == (0, 1)
    country = Country.objects.get(iso3="AFG")
    assert country.regional_bureau == "RBB"
    assert country.adm0_code == "1"

    result = import_countries(b"name,iso3\nAfghanistan,AFG\n")
    assert result.unchanged == 1


def test_import_needs_name_and_iso3_columns():
    with pytest.raises(CountryImportError):
        import_countries(b"country_code\nAFG\n")
    with pytest.raises(CountryImportError):
        import_countries(b"")


def test_import_management_command(tmp_path, organization_1):
    path = tmp_path / "countries.csv"
    path.write_bytes(b"name,iso3\nHaiti,HTI\n")
    out = io.StringIO()

    call_command(
        "import_countries", str(path), "--organization", organization_1.name, stdout=out
    )

    assert "1 created" in out.getvalue()
    assert Country.objects.get(iso3="HTI").organizations.get() == organization_1


# API


def test_country_list_is_scoped_to_selected_organizations(
    api_client_authenticated, organization_1, organization_2
):
    mine = Country.objects.create(name="Afghanistan", iso3="AFG", regional_bureau="RBB")
    mine.organizations.add(organization_1)
    other = Country.objects.create(name="Chad", iso3="TCD")
    other.organizations.add(organization_2)
    inactive = Country.objects.create(name="Mali", iso3="MLI", is_active=False)
    inactive.organizations.add(organization_1)

    _scope(api_client_authenticated, organization_1)
    response = api_client_authenticated.get("/api/countries/")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": mine.pk,
            "name": "Afghanistan",
            "iso3": "AFG",
            "iso2": "",
            "regional_bureau": "RBB",
        }
    ]


def test_country_list_is_empty_without_selected_organizations(api_client_authenticated):
    Country.objects.create(name="Afghanistan", iso3="AFG")

    response = api_client_authenticated.get("/api/countries/")

    assert response.status_code == 200
    assert response.json() == []


# Admin


def test_global_admin_imports_countries_from_the_admin(
    logged_global_admin_client, organization_1
):
    url = reverse("admin:countries_country_import")
    assert logged_global_admin_client.get(url).status_code == 200

    response = logged_global_admin_client.post(
        url,
        {
            "file": SimpleUploadedFile("c.csv", b"name,iso3\nYemen,YEM\n"),
            "organizations": [organization_1.pk],
        },
    )

    assert response.status_code == 302
    country = Country.objects.get(iso3="YEM")
    assert country.created_by.email == "global_admin@example.com"
    assert list(country.organizations.all()) == [organization_1]
    changelist = logged_global_admin_client.get(
        reverse("admin:countries_country_changelist")
    )
    assert "Import countries (CSV)" in changelist.content.decode()


def test_only_global_admins_can_change_countries(django_client):
    from countries.admin import CountryAdmin
    from django.contrib import admin

    staff = get_user_model().objects.create_user(
        email="staff@example.com", password="pw", is_staff=True
    )
    request = type("Request", (), {"user": staff})()
    model_admin = CountryAdmin(Country, admin.site)

    assert not model_admin.has_add_permission(request)
    assert not model_admin.has_change_permission(request)
    assert not model_admin.has_delete_permission(request)
    django_client.force_login(staff)
    response = django_client.get(reverse("admin:countries_country_import"))
    assert response.status_code == 403


def test_admin_login_page_renders_before_login(django_client):
    # The admin asks every ModelAdmin for its permissions here, as AnonymousUser.
    assert django_client.get(reverse("admin:login")).status_code == 200


def test_survey_definitions_include_the_scoped_countries(
    api_client_authenticated, organization_1, organization_2
):
    mine = Country.objects.create(name="Haiti", iso3="HTI", regional_bureau="RBP")
    mine.organizations.add(organization_1)
    Country.objects.create(name="Chad", iso3="TCD").organizations.add(organization_2)

    _scope(api_client_authenticated, organization_1)
    response = api_client_authenticated.get("/api/surveys/")

    assert [country["iso3"] for country in response.json()["countries"]] == ["HTI"]


def test_import_keeps_error_messages_short_for_binary_garbage():
    garbage = "\\xce\\xd01A@0" * 200
    result = import_countries(f"name,iso3\nBroken,{garbage}\n".encode())

    assert result.skipped == 1
    assert len(result.errors[0]) < 80


def test_import_uses_a_later_row_when_the_first_has_no_name():
    result = import_countries(b"iso3,adm0_name\nAFG,\nAFG,Afghanistan\n")

    assert Country.objects.get().name == "Afghanistan"
    assert result.created == 1
    assert result.errors == ["Line 2: AFG has no name."]


def test_import_reports_a_rename_to_another_countrys_name():
    Country.objects.create(name="Chad", iso3="TCD")
    Country.objects.create(name="Mali", iso3="MLI")

    result = import_countries(b"name,iso3\nChad,MLI\n")

    assert Country.objects.get(iso3="MLI").name == "Mali"
    assert result.errors == [
        "MLI: not renamed to 'Chad', another country already has that name."
    ]
