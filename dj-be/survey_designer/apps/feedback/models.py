from core.models import TimestampMixin, UserTrackingMixin
from django.contrib.postgres.fields import ArrayField
from django.db import models

from .const import MESSAGE_MAX_LENGTH, FeedbackPage, FeedbackSentiment


class FeedbackTopic(models.Model):
    code = models.SlugField(
        max_length=32, unique=True, help_text="Permanent identifier for this topic."
    )
    label = models.CharField(max_length=160)

    class Meta:
        ordering = ["label", "code"]

    def __str__(self):
        return self.label


class FeedbackTopicSet(models.Model):
    page = models.CharField(
        max_length=16, choices=FeedbackPage.choices, primary_key=True
    )

    class Meta:
        verbose_name = "feedback topics by page"
        verbose_name_plural = "feedback topics by page"

    def __str__(self):
        return self.get_page_display()


class PageTopic(models.Model):
    topic_set = models.ForeignKey(FeedbackTopicSet, on_delete=models.CASCADE)
    topic = models.ForeignKey(FeedbackTopic, on_delete=models.PROTECT)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["topic_set", "topic"], name="feedback_unique_topic_per_page"
            )
        ]

    def __str__(self):
        return str(self.topic)

    @classmethod
    def options_for(cls, page):
        return FeedbackTopic.objects.filter(pagetopic__topic_set_id=page).order_by(
            "pagetopic__position", "pagetopic__pk"
        )


class Feedback(UserTrackingMixin, TimestampMixin):
    message = models.TextField(max_length=MESSAGE_MAX_LENGTH)
    topics = ArrayField(
        models.CharField(max_length=32),
        default=list,
        blank=True,
    )
    # Keep the labels the user saw even after a topic is renamed or removed.
    topic_labels = ArrayField(
        models.CharField(max_length=160), default=list, blank=True
    )
    sentiment = models.CharField(
        max_length=16,
        choices=FeedbackSentiment.choices,
    )
    context = models.JSONField(
        default=dict,
        blank=True,
        help_text="Page, survey, page link and browser.",
    )
    can_contact = models.BooleanField(default=False)

    class Meta(TimestampMixin.Meta):
        verbose_name = "Feedback"
        verbose_name_plural = "Feedback"

    def __str__(self):
        return f"Feedback [{self.id}]"
