from core.admin import CollationSafeSearchAdminMixin
from django.contrib import admin
from django.utils.text import Truncator

from .models import Feedback, FeedbackTopic, FeedbackTopicSet, PageTopic


@admin.register(FeedbackTopic)
class FeedbackTopicAdmin(admin.ModelAdmin):
    list_display = ("label", "code")

    def get_readonly_fields(self, request, obj=None):
        return ("code",) if obj else ()


class PageTopicInline(admin.TabularInline):
    model = PageTopic
    extra = 0
    fields = ("topic", "position")
    verbose_name = "topic"
    verbose_name_plural = "topics (lowest position first)"


@admin.register(FeedbackTopicSet)
class FeedbackTopicSetAdmin(admin.ModelAdmin):
    readonly_fields = ("page",)
    inlines = (PageTopicInline,)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class TopicFilter(admin.SimpleListFilter):
    title = "topic"
    parameter_name = "topic"

    def lookups(self, request, model_admin):
        return FeedbackTopic.objects.values_list("code", "label")

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(topics__contains=[self.value()])
        return queryset


@admin.register(Feedback)
class FeedbackAdmin(CollationSafeSearchAdminMixin, admin.ModelAdmin):
    list_display = (
        "id",
        "date_created",
        "created_by",
        "sentiment",
        "topics_display",
        "message_preview",
        "can_contact",
    )
    list_filter = (
        TopicFilter,
        "sentiment",
        "can_contact",
        "date_created",
    )
    search_fields = ("message", "created_by__email")
    list_select_related = ("created_by",)
    fields = (
        "date_created",
        "created_by",
        "sentiment",
        "topics_display",
        "message",
        "can_contact",
        "context",
    )
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="Topics")
    def topics_display(self, obj):
        return ", ".join(obj.topic_labels)

    @admin.display(description="Message")
    def message_preview(self, obj):
        return Truncator(obj.message).chars(80)
