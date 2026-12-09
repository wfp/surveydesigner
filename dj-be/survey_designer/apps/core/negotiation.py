from rest_framework.negotiation import DefaultContentNegotiation
from rest_framework.renderers import BrowsableAPIRenderer


class SuperuserBrowsableAPINegotiation(DefaultContentNegotiation):
    """Keep DRF's browsable UI available only to active superusers."""

    def select_renderer(self, request, renderers, format_suffix=None):
        user = request.user
        if not (user.is_authenticated and user.is_active and user.is_superuser):
            renderers = [
                renderer
                for renderer in renderers
                if not isinstance(renderer, BrowsableAPIRenderer)
            ]

        return super().select_renderer(request, renderers, format_suffix)
