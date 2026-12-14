from django import forms
from django.conf import settings
from organization.models import Organization


class CountryImportForm(forms.Form):
    file = forms.FileField(
        label="CSV file",
        help_text=(
            "Columns: name and iso3, optionally iso2, adm0_code and "
            "regional_bureau. WFP boundary exports (adm0_name, adm0_id, rb) "
            "work as they are. Existing ISO3 codes are updated."
        ),
    )
    organizations = forms.ModelMultipleChoiceField(
        queryset=Organization.objects.filter(is_active=True).order_by("name"),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="Link every imported country to these organizations.",
    )

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        max_size = settings.EXTERNAL_CHOICE_FILE_MAX_BYTES
        if uploaded.size > max_size:
            raise forms.ValidationError(
                f"File size exceeds the maximum allowed size of {max_size / (1024 * 1024):g}MB."
            )
        return uploaded
