import django_rq
from core.send_email import EmailHelper
from core.tasks import send_email
from django.conf import settings
from django.db import transaction
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .const import FeedbackPage
from .models import Feedback, PageTopic
from .serializers import FeedbackSerializer


def notify_feedback_team(feedback):
    to_list = [settings.FEEDBACK_EMAIL]
    reply_to = (
        [feedback.created_by.email]
        if feedback.can_contact and feedback.created_by
        else []
    )
    topics = ", ".join(feedback.topic_labels) or "General"
    mail = EmailHelper(
        "email/new_feedback_notification.html",
        {"feedback": feedback},
        subject=f"New feedback: {topics}",
        to_list=to_list,
        replyto_list=reply_to,
        fail_silently=False,
    )
    django_rq.get_queue("send-email").enqueue(send_email, email_helper=mail)


class FeedbackViewSet(mixins.CreateModelMixin, viewsets.GenericViewSet):
    """Any signed-in user can send feedback; nobody can read it back here."""

    queryset = Feedback.objects.all()
    serializer_class = FeedbackSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["get"])
    def topics(self, request):
        page = request.query_params.get("page_key", FeedbackPage.GENERAL)
        if page not in FeedbackPage.values:
            raise ValidationError({"page_key": "Unknown feedback page."})
        return Response(list(PageTopic.options_for(page).values("code", "label")))

    def perform_create(self, serializer):
        feedback = serializer.save(created_by=self.request.user)
        transaction.on_commit(lambda: notify_feedback_team(feedback))
