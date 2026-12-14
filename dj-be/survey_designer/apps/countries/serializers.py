from rest_framework import serializers

from .models import Country


class CountryListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Country
        fields = ("id", "name", "iso3", "iso2", "regional_bureau")
