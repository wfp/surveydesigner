from core.admin import AdminUserTrackingMixin
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from organization.permissions import has_global_mutation_authority

from .forms import CountryImportForm
from .models import Country
from .services import CountryImportError, import_countries


@admin.register(Country)
class CountryAdmin(AdminUserTrackingMixin, admin.ModelAdmin):
    change_list_template = "admin/countries/country/change_list.html"
    list_display = (
        "name",
        "iso3",
        "iso2",
        "adm0_code",
        "regional_bureau",
        "organization_names",
        "is_active",
    )
    list_filter = ("regional_bureau", "organizations", "is_active")
    search_fields = ("name", "iso3", "iso2")
    filter_horizontal = ("organizations",)
    fields = (
        "is_active",
        "name",
        "iso3",
        "iso2",
        "adm0_code",
        "regional_bureau",
        "organizations",
    )

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("organizations")

    @admin.display(description="Organizations")
    def organization_names(self, obj):
        return ", ".join(org.name for org in obj.organizations.all()) or "-"

    # Countries are global reference data: only global admins change them.
    # The admin also asks these on its login page, for an anonymous user.
    def _is_global_admin(self, request):
        return request.user.is_authenticated and has_global_mutation_authority(
            request.user
        )

    def has_module_permission(self, request):
        return self._is_global_admin(request) or super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        return self._is_global_admin(request) or super().has_view_permission(
            request, obj
        )

    def has_add_permission(self, request):
        return self._is_global_admin(request)

    def has_change_permission(self, request, obj=None):
        return self._is_global_admin(request)

    def has_delete_permission(self, request, obj=None):
        return self._is_global_admin(request)

    def get_urls(self):
        info = self.model._meta.app_label, self.model._meta.model_name
        return [
            path(
                "import/",
                self.admin_site.admin_view(self.import_view),
                name="%s_%s_import" % info,
            ),
        ] + super().get_urls()

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context["can_import_countries"] = self.has_add_permission(request)
        return super().changelist_view(request, extra_context)

    def import_view(self, request):
        if not self.has_add_permission(request):
            raise PermissionDenied
        form = CountryImportForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            try:
                result = import_countries(
                    form.cleaned_data["file"].read(),
                    organizations=form.cleaned_data["organizations"],
                    user=request.user,
                )
            except CountryImportError as exc:
                form.add_error("file", str(exc))
            else:
                self.message_user(
                    request,
                    f"Countries imported: {result.created} created, "
                    f"{result.updated} updated, {result.unchanged} unchanged.",
                    messages.SUCCESS,
                )
                if result.skipped:
                    shown = " ".join(result.errors)
                    more = result.skipped - len(result.errors)
                    if more > 0:
                        shown += f" …and {more} more."
                    self.message_user(
                        request,
                        f"{result.skipped} rows were skipped. {shown}",
                        messages.WARNING,
                    )
                if result.special_areas:
                    self.message_user(
                        request,
                        "Not imported as countries (WFP disputed or special areas,"
                        " their rows only go to Global surveys): "
                        + ", ".join(result.special_areas),
                        messages.INFO,
                    )
                return redirect(reverse("admin:countries_country_changelist"))
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Import countries",
            "form": form,
        }
        return TemplateResponse(
            request, "admin/countries/country/import_form.html", context
        )
