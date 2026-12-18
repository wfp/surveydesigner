from functools import wraps

from django.contrib.auth import REDIRECT_FIELD_NAME
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.urls import URLPattern, reverse
from django_rq import urls as django_rq_urls


def _is_active_superuser(user):
    return user.is_active and user.is_superuser


def _superuser_required(view):
    @wraps(view)
    def _view(request, *args, **kwargs):
        if _is_active_superuser(request.user):
            return view(request, *args, **kwargs)

        if request.user.is_authenticated:
            raise PermissionDenied

        return redirect_to_login(
            request.get_full_path(),
            reverse("admin:login"),
            REDIRECT_FIELD_NAME,
        )

    return _view


# Keep django-rq's URL patterns and names intact while adding a superuser check
# before its existing staff-member checks.
urlpatterns = [
    URLPattern(
        pattern.pattern,
        _superuser_required(pattern.callback),
        pattern.default_args,
        pattern.name,
    )
    for pattern in django_rq_urls.urlpatterns
]
