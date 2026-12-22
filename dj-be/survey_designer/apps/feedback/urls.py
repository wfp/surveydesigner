from rest_framework import routers

from . import views

router = routers.SimpleRouter()
router.register(r"feedback", views.FeedbackViewSet)
urlpatterns = router.urls
