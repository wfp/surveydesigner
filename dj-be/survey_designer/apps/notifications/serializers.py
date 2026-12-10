import bleach
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .localization import localized_content
from .models import Notification, Release, ReleaseTag

# Keep the legacy HTML body sanitized. The Markdown source is returned separately
# for clients that parse and sanitize it after Markdown conversion.
BODY_TAGS = (
    "p",
    "br",
    "strong",
    "em",
    "b",
    "i",
    "u",
    "s",
    "ul",
    "ol",
    "li",
    "h2",
    "h3",
    "h4",
    "blockquote",
    "pre",
    "code",
    "hr",
    "a",
)


class LocalizedContentMixin:
    def to_representation(self, instance):
        data = super().to_representation(instance)
        content = localized_content(
            instance, self.context["request"].query_params.get("lang")
        )
        for field in ("language", "title", "abstract", "body", "body_markdown"):
            if field not in self.fields:
                continue
            value = content["body" if field == "body_markdown" else field]
            if field == "body":
                value = bleach.clean(
                    value,
                    tags=BODY_TAGS,
                    attributes={"a": ["href", "title"]},
                    protocols=("http", "https", "mailto"),
                    strip=True,
                )
            data[field] = value
        return data


class ReleaseTagSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReleaseTag
        fields = ("id", "name")
        read_only_fields = fields


class NotificationListQuerySerializer(serializers.Serializer):
    include_dismissed = serializers.BooleanField(default=False)


class NotificationListSerializer(LocalizedContentMixin, serializers.ModelSerializer):
    tags = serializers.SerializerMethodField()
    is_dismissed = serializers.BooleanField(read_only=True)

    @extend_schema_field(ReleaseTagSerializer(many=True))
    def get_tags(self, instance):
        return (
            ReleaseTagSerializer(instance.release.tags.all(), many=True).data
            if instance.release_id
            else []
        )

    language = serializers.CharField(read_only=True)
    release_id = serializers.IntegerField(read_only=True, allow_null=True)
    is_read = serializers.BooleanField(read_only=True)

    class Meta:
        model = Notification
        fields = (
            "id",
            "release_id",
            "language",
            "title",
            "abstract",
            "publish_at",
            "expires_at",
            "is_read",
            "is_dismissed",
            "tags",
        )
        read_only_fields = fields


class NotificationDetailSerializer(NotificationListSerializer):
    body_markdown = serializers.CharField(
        source="body",
        read_only=True,
        help_text="Original localized Markdown or legacy HTML. Sanitize after rendering.",
    )

    class Meta(NotificationListSerializer.Meta):
        fields = NotificationListSerializer.Meta.fields + ("body", "body_markdown")
        read_only_fields = fields


class ReleaseSerializer(LocalizedContentMixin, serializers.ModelSerializer):
    tags = ReleaseTagSerializer(many=True, read_only=True)
    language = serializers.CharField(read_only=True)
    body_markdown = serializers.CharField(
        source="body",
        read_only=True,
        help_text="Original localized Markdown or legacy HTML. Sanitize after rendering.",
    )

    class Meta:
        model = Release
        fields = (
            "id",
            "business_version",
            "tags",
            "language",
            "title",
            "body",
            "body_markdown",
            "released_at",
            "published_at",
        )
        read_only_fields = fields


class ReleaseListSerializer(ReleaseSerializer):
    class Meta(ReleaseSerializer.Meta):
        fields = (
            "id",
            "business_version",
            "language",
            "title",
            "tags",
            "released_at",
            "published_at",
        )
        read_only_fields = fields


class AcknowledgementRequestSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=("read", "dismiss"))

    def validate(self, attrs):
        extra = set(self.initial_data) - set(self.fields)
        if extra:
            raise serializers.ValidationError(
                {field: "Unexpected field." for field in sorted(extra)}
            )
        return attrs


class AcknowledgementSerializer(serializers.Serializer):
    id = serializers.IntegerField(source="notification_id", read_only=True)
    state = serializers.CharField(read_only=True)
    read_at = serializers.DateTimeField(read_only=True)
    dismissed = serializers.BooleanField(read_only=True)
