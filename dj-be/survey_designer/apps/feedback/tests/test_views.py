from unittest import mock

import pytest
from core.send_email import EmailHelper
from django.conf import settings
from django.template.loader import render_to_string
from feedback.const import FeedbackPage, FeedbackSentiment
from feedback.models import Feedback, FeedbackTopic, FeedbackTopicSet, PageTopic

URL = "/api/feedback/"


@pytest.fixture()
def email_queue():
    with mock.patch("feedback.views.django_rq.get_queue") as get_queue:
        yield get_queue.return_value


def _payload(**overrides):
    payload = {
        "message": "The FCS module is missing a recall period.",
        "topics": ["MISSING_CONTENT", "NOT_WORKING"],
        "sentiment": FeedbackSentiment.NEGATIVE,
        "context": {
            "page_key": "modules",
            "page": "Step 2 of 4 · Design your survey",
            "survey_name": "Household Food Security Survey",
            "page_url": "http://localhost:3000/design/modules",
            "unexpected": "dropped",
        },
        "can_contact": True,
    }
    payload.update(overrides)
    return payload


class TestFeedbackApi:
    def test_requires_authentication(self, api_client, email_queue):
        response = api_client.post(URL, _payload(), format="json")

        assert response.status_code in (401, 403)
        assert not Feedback.objects.exists()
        email_queue.enqueue.assert_not_called()

    def test_cannot_list_feedback(self, api_client_authenticated):
        assert api_client_authenticated.get(URL).status_code == 405

    def test_create_feedback(
        self,
        api_client_authenticated,
        user,
        email_queue,
        django_capture_on_commit_callbacks,
    ):
        with django_capture_on_commit_callbacks(execute=True):
            response = api_client_authenticated.post(
                URL, _payload(), format="json", HTTP_USER_AGENT="Firefox/140.0"
            )

        assert response.status_code == 201, response.data
        feedback = Feedback.objects.get()
        assert response.data["context"] == feedback.context
        assert feedback.created_by == user
        assert feedback.topics == ["MISSING_CONTENT", "NOT_WORKING"]
        assert feedback.sentiment == FeedbackSentiment.NEGATIVE
        assert feedback.can_contact is True
        assert feedback.context == {
            "page_key": "modules",
            "page": "Step 2 of 4 · Design your survey",
            "survey_name": "Household Food Security Survey",
            "page_url": "http://localhost:3000/design/modules",
            "user_agent": "Firefox/140.0",
        }

        email_queue.enqueue.assert_called_once()
        mail = email_queue.enqueue.call_args.kwargs["email_helper"]
        assert isinstance(mail, EmailHelper)
        assert mail.to_list == [settings.FEEDBACK_EMAIL]
        assert mail.replyto_list == [user.email]
        assert "Missing question or module, Something isn’t working" in mail.subject

    def test_minimal_feedback_defaults(
        self, api_client_authenticated, email_queue, django_capture_on_commit_callbacks
    ):
        with django_capture_on_commit_callbacks(execute=True):
            response = api_client_authenticated.post(
                URL, {"message": "Works well", "sentiment": "POSITIVE"}, format="json"
            )

        assert response.status_code == 201, response.data
        feedback = Feedback.objects.get()
        assert feedback.topics == []
        assert feedback.sentiment == FeedbackSentiment.POSITIVE
        assert feedback.can_contact is False
        mail = email_queue.enqueue.call_args.kwargs["email_helper"]
        assert mail.replyto_list == []
        assert mail.subject.endswith("New feedback: General")

    def test_requires_sentiment(self, api_client_authenticated):
        response = api_client_authenticated.post(
            URL, {"message": "Hello"}, format="json"
        )

        assert response.status_code == 400
        assert "sentiment" in response.data
        assert not Feedback.objects.exists()

    @pytest.mark.parametrize("can_contact", [True, False])
    def test_queued_notification_reaches_configured_mailbox(
        self,
        api_client_authenticated,
        user,
        settings,
        django_capture_on_commit_callbacks,
        mailoutbox,
        can_contact,
    ):
        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
        settings.FEEDBACK_EMAIL = "feedback@example.test"
        with mock.patch("feedback.views.django_rq.get_queue") as get_queue:
            with django_capture_on_commit_callbacks(execute=True):
                response = api_client_authenticated.post(
                    URL, _payload(can_contact=can_contact), format="json"
                )
            assert response.status_code == 201
            get_queue.assert_called_once_with("send-email")
            job = get_queue.return_value.enqueue.call_args
            job.args[0](**job.kwargs)

        [email] = mailoutbox
        assert email.to == [settings.FEEDBACK_EMAIL]
        assert email.reply_to == ([user.email] if can_contact else [])
        assert "Step 2 of 4" in email.body
        assert "The FCS module is missing a recall period." in email.body
        assert (
            f"/admin/feedback/feedback/{response.data['id']}/change/"
            in email.alternatives[0].content
        )

    def test_worker_reports_delivery_failure(
        self, api_client_authenticated, email_queue, django_capture_on_commit_callbacks
    ):
        with django_capture_on_commit_callbacks(execute=True):
            api_client_authenticated.post(URL, _payload(), format="json")
        job = email_queue.enqueue.call_args
        with mock.patch(
            "core.send_email.EmailMultiAlternatives.send", side_effect=OSError
        ):
            with pytest.raises(OSError):
                job.args[0](**job.kwargs)

    def test_browser_context_comes_from_request(self, api_client_authenticated):
        response = api_client_authenticated.post(
            URL,
            _payload(context={"user_agent": "client-supplied"}),
            format="json",
            HTTP_USER_AGENT="x" * 600,
        )
        assert response.status_code == 201
        assert response.data["context"] == {
            "page_key": "general",
            "user_agent": "x" * 512,
        }

    def test_topics_require_authentication(self, api_client):
        assert api_client.get(f"{URL}topics/").status_code in (401, 403)

    @pytest.mark.parametrize("page", FeedbackPage.values)
    def test_seeded_options(self, api_client_authenticated, page):
        response = api_client_authenticated.get(f"{URL}topics/", {"page_key": page})
        assert response.status_code == 200
        assert [item["code"] for item in response.data] == [
            "NOT_WORKING",
            "MISSING_CONTENT",
            "HARD_TO_UNDERSTAND",
            "EXPORT_PROBLEM",
            "IDEA",
            "OTHER",
        ]

    def test_unknown_page(self, api_client_authenticated):
        assert (
            api_client_authenticated.get(
                f"{URL}topics/", {"page_key": "unknown"}
            ).status_code
            == 400
        )

    def test_topics_follow_page_configuration(self, api_client_authenticated):
        topic = FeedbackTopic.objects.create(code="LAYOUT", label="Module layout")
        page = FeedbackTopicSet.objects.get(pk=FeedbackPage.MODULES)
        page.pagetopic_set.all().delete()
        mapping = PageTopic.objects.create(topic_set=page, topic=topic, position=10)
        options = api_client_authenticated.get(f"{URL}topics/", {"page_key": "modules"})
        assert options.data == [{"code": "LAYOUT", "label": "Module layout"}]
        general = api_client_authenticated.get(f"{URL}topics/")
        assert topic.code not in [item["code"] for item in general.data]
        assert (
            api_client_authenticated.post(
                URL, _payload(topics=["IDEA"]), format="json"
            ).status_code
            == 400
        )
        assert (
            api_client_authenticated.post(
                URL, _payload(topics=[topic.code], context={}), format="json"
            ).status_code
            == 400
        )
        assert (
            api_client_authenticated.post(
                URL, _payload(topics=[topic.code]), format="json"
            ).status_code
            == 201
        )
        topic.label = "New wording"
        topic.save()
        mapping.delete()
        topic.delete()
        assert Feedback.objects.get().topic_labels == ["Module layout"]
        assert (
            api_client_authenticated.get(f"{URL}topics/", {"page_key": "modules"}).data
            == []
        )

    def test_duplicate_topics_are_collapsed(
        self, api_client_authenticated, email_queue
    ):
        response = api_client_authenticated.post(
            URL,
            _payload(topics=["IDEA", "IDEA"]),
            format="json",
        )

        assert response.status_code == 201, response.data
        assert Feedback.objects.get().topics == ["IDEA"]

    @pytest.mark.parametrize(
        "overrides, field",
        [
            ({"message": ""}, "message"),
            ({"message": "   "}, "message"),
            ({"message": "x" * 1001}, "message"),
            ({"topics": ["NOT_A_TOPIC"]}, "topics"),
            ({"context": {"page_key": "bad"}}, "context"),
            ({"sentiment": "MEH"}, "sentiment"),
            ({"sentiment": ""}, "sentiment"),
        ],
    )
    def test_invalid_feedback_is_rejected(
        self, api_client_authenticated, email_queue, overrides, field
    ):
        response = api_client_authenticated.post(
            URL, _payload(**overrides), format="json"
        )

        assert response.status_code == 400
        assert field in response.data
        assert not Feedback.objects.exists()
        email_queue.enqueue.assert_not_called()


class TestFeedbackAdmin:
    def test_can_configure_page_topics(self, logged_admin_client):
        topic = FeedbackTopic.objects.get(code="IDEA")
        edit = logged_admin_client.get(
            f"/admin/feedback/feedbacktopic/{topic.pk}/change/"
        )
        assert edit.status_code == 200
        assert list(edit.context["adminform"].form.fields) == ["label"]
        page = logged_admin_client.get(
            "/admin/feedback/feedbacktopicset/modules/change/"
        )
        assert page.status_code == 200
        formset = page.context["inline_admin_formsets"][0].formset
        assert formset.initial_form_count() == 6
        form_data = {"_save": "Save"}
        for field in formset.management_form:
            form_data[field.html_name] = field.value()
        for i, form in enumerate(formset.initial_forms):
            for name in ("id", "topic", "position", "topic_set"):
                form_data[form[name].html_name] = form[name].value()
            form_data[form["position"].html_name] = 6 - i
        saved = logged_admin_client.post(page.request["PATH_INFO"], form_data)
        assert saved.status_code == 302
        assert PageTopic.options_for("modules").first().code == "OTHER"
        assert PageTopic.options_for("survey").first().code == "NOT_WORKING"

    def test_changelist_filters_by_topic(self, logged_admin_client, user):
        Feedback.objects.create(
            created_by=user, message="Broken export", topics=["EXPORT_PROBLEM"]
        )
        Feedback.objects.create(created_by=user, message="Love it", topics=["IDEA"])

        response = logged_admin_client.get(
            "/admin/feedback/feedback/", {"topic": "EXPORT_PROBLEM"}
        )

        assert response.status_code == 200
        assert "Broken export" in response.content.decode()
        assert "Love it" not in response.content.decode()

    def test_changelist_search_by_message_and_email(self, logged_admin_client, user):
        Feedback.objects.create(created_by=user, message="<b>Export</b> broken")
        Feedback.objects.create(message="Unrelated")

        by_email = logged_admin_client.get(
            "/admin/feedback/feedback/", {"q": user.email.upper()}
        )
        by_message = logged_admin_client.get(
            "/admin/feedback/feedback/", {"q": "export"}
        )

        assert by_email.status_code == 200
        assert "Export" in by_email.content.decode()
        assert "<b>Export</b>" not in by_email.content.decode()  # escaped
        assert "Unrelated" not in by_email.content.decode()
        assert by_message.status_code == 200
        assert "Unrelated" not in by_message.content.decode()

    def test_change_view_is_read_only(self, logged_admin_client, user):
        feedback = Feedback.objects.create(created_by=user, message="Read me")

        response = logged_admin_client.get(
            f"/admin/feedback/feedback/{feedback.id}/change/"
        )

        assert response.status_code == 200
        assert "Read me" in response.content.decode()
        assert 'name="_save"' not in response.content.decode()

    def test_email_template_renders(self, user):
        feedback = Feedback.objects.create(
            created_by=user,
            message="Line one\nLine two",
            sentiment=FeedbackSentiment.POSITIVE,
            topics=["IDEA"],
            topic_labels=["Idea or suggestion"],
            context={"page": "Step 1 of 4", "user_agent": "Firefox"},
            can_contact=True,
        )
        html = render_to_string(
            "email/new_feedback_notification.html",
            {"feedback": feedback, "host_name": "http://localhost:8080"},
        )

        assert f"New feedback from {user.email}" in html
        assert "(Working well)" in html
        assert "Idea or suggestion" in html
        assert "<strong>Page:</strong> Step 1 of 4" in html
        assert f"/admin/feedback/feedback/{feedback.id}/change/" in html
