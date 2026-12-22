from rest_framework import serializers

from .const import MESSAGE_MAX_LENGTH, FeedbackPage
from .models import Feedback, PageTopic

USER_AGENT_MAX_LENGTH = 512


class FeedbackContextSerializer(serializers.Serializer):
    """Where the user was in Survey Designer. Unknown keys are dropped."""

    page_key = serializers.ChoiceField(choices=FeedbackPage.choices, required=False)
    page = serializers.CharField(max_length=255, required=False, allow_blank=True)
    survey_name = serializers.CharField(
        max_length=255, required=False, allow_blank=True
    )
    survey_uuid = serializers.UUIDField(required=False)
    page_url = serializers.CharField(max_length=2048, required=False, allow_blank=True)


class FeedbackSerializer(serializers.ModelSerializer):
    message = serializers.CharField(max_length=MESSAGE_MAX_LENGTH, trim_whitespace=True)
    topics = serializers.ListField(
        child=serializers.SlugField(max_length=32),
        required=False,
        allow_empty=True,
    )
    context = FeedbackContextSerializer(required=False)

    class Meta:
        model = Feedback
        fields = [
            "id",
            "message",
            "topics",
            "sentiment",
            "context",
            "can_contact",
            "date_created",
        ]
        read_only_fields = ["id", "date_created"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Return what was stored (incl. user_agent), not the input shape.
        data["context"] = instance.context
        return data

    def validate(self, attrs):
        context = {
            key: str(value)
            for key, value in attrs.get("context", {}).items()
            if value not in (None, "")
        }
        context.setdefault("page_key", FeedbackPage.GENERAL.value)
        if topics := attrs.get("topics"):
            topics = list(dict.fromkeys(topics))
            labels = dict(
                PageTopic.options_for(context["page_key"])
                .filter(code__in=topics)
                .values_list("code", "label")
            )
            if any(topic not in labels for topic in topics):
                raise serializers.ValidationError(
                    {"topics": "Select topics available for this page."}
                )
            attrs["topics"] = topics
            attrs["topic_labels"] = [labels[topic] for topic in topics]

        request = self.context.get("request")
        user_agent = request.META.get("HTTP_USER_AGENT", "") if request else ""
        if user_agent:
            context["user_agent"] = user_agent[:USER_AGENT_MAX_LENGTH]
        attrs["context"] = context
        return attrs
