from core.organization_scope import (
    filter_for_selected_organizations,
    get_selected_organization_ids,
)
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated

from .models import Country
from .serializers import CountryListSerializer


class CountryListView(ListAPIView):
    """Active countries linked to the organizations selected for the survey.

    Scoped by the Survey-Designer-Organizations header, like survey categories,
    types and modes. No organization selected means no countries (Global only).
    """

    serializer_class = CountryListSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        return scoped_countries(get_selected_organization_ids(self.request))


def scoped_countries(organization_ids):
    """Active countries linked to any of the selected organizations."""

    return filter_for_selected_organizations(
        Country.objects.filter(is_active=True), organization_ids
    ).order_by("regional_bureau", "name")
