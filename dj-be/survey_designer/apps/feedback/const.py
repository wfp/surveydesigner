from django.db import models

MESSAGE_MAX_LENGTH = 1000


class FeedbackPage(models.TextChoices):
    GENERAL = "general", "Other pages"
    SAVED_SURVEYS = "saved_surveys", "Saved surveys"
    SURVEY = "survey", "1. Define your survey"
    MODULES = "modules", "2. Design your survey"
    REVIEW = "review", "3. Customize your survey"
    GENERATE = "generate", "4. Generate and publish survey"


class FeedbackSentiment(models.TextChoices):
    POSITIVE = "POSITIVE", "Working well"
    NEGATIVE = "NEGATIVE", "Not working well"
