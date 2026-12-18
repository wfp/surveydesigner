import pytest
from django.urls import reverse
from django_rq import views as rq_views
from rest_framework.renderers import BrowsableAPIRenderer


def test_non_superuser_can_use_json_api_without_browsable_renderer(
    logged_client,
):
    response = logged_client.get("/api/organizations/", HTTP_ACCEPT="application/json")

    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/json")


def test_non_superuser_cannot_render_browsable_api(logged_client):
    response = logged_client.get("/api/organizations/", HTTP_ACCEPT="text/html")

    assert response.status_code == 406
    assert response["Content-Type"].startswith("application/json")
    assert b"BrowsableAPIRenderer" not in response.content


def test_superuser_can_render_browsable_api(logged_admin_client):
    response = logged_admin_client.get("/api/organizations/", HTTP_ACCEPT="text/html")

    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/html")
    assert isinstance(response.accepted_renderer, BrowsableAPIRenderer)


@pytest.mark.parametrize(
    "route_name,args,accept",
    [
        ("schema", [], "application/json"),
        ("swagger-ui", [], "text/html"),
        ("redoc", [], "text/html"),
    ],
)
def test_schema_views_are_superuser_only(logged_client, route_name, args, accept):
    response = logged_client.get(reverse(route_name, args=args), HTTP_ACCEPT=accept)

    assert response.status_code == 403


@pytest.mark.parametrize(
    "route_name,args,accept",
    [
        ("schema", [], "application/json"),
        ("swagger-ui", [], "text/html"),
        ("redoc", [], "text/html"),
    ],
)
def test_superuser_can_access_schema_views(
    logged_admin_client, route_name, args, accept
):
    response = logged_admin_client.get(
        reverse(route_name, args=args), HTTP_ACCEPT=accept
    )

    assert response.status_code == 200


@pytest.mark.parametrize(
    "route_name,args",
    [
        ("rq_home", []),
        ("rq_home_json", []),
        ("rq_jobs", [0]),
        ("rq_finished_jobs", [0]),
        ("rq_clear", [0]),
        ("rq_worker_details", [0, "worker"]),
        ("rq_scheduler_jobs", [0]),
    ],
)
def test_rq_routes_reject_non_superusers(logged_client, route_name, args):
    response = logged_client.get(reverse(route_name, args=args))

    assert response.status_code == 403


def test_rq_routes_reject_non_staff_non_superusers(django_client, user):
    user.is_staff = False
    user.save(update_fields=["is_staff"])
    django_client.force_login(user)

    response = django_client.get(reverse("rq_home"))

    assert response.status_code == 403


def test_rq_routes_redirect_anonymous_users_to_admin_login(django_client):
    response = django_client.get(reverse("rq_home"))

    assert response.status_code == 302
    assert response.url.startswith("/admin/login/")


def test_superuser_can_access_rq_route(logged_admin_client, mocker):
    mocker.patch.object(rq_views, "get_statistics", return_value={})

    response = logged_admin_client.get(reverse("rq_home_json"))

    assert response.status_code == 200
    assert response.json() == {}
