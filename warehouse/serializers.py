import re

from rest_framework import serializers

from .grid import TRANSFER_CODE
from .models import MAX_QUANTITY, Location, Pallet, Shuttle

PALLET_NUMBER_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9-]{0,31}$")
BARCODE_PATTERN = re.compile(r"^[A-Za-z0-9-]{4,64}$")


class PalletSerializer(serializers.ModelSerializer):
    location = serializers.CharField(source="location_id")
    loaded_by = serializers.CharField(source="loaded_by.username")
    unloaded_by = serializers.CharField(source="unloaded_by.username", default=None)

    class Meta:
        model = Pallet
        fields = [
            "id", "pallet_number", "barcode", "item_name", "quantity", "location",
            "loaded_at", "loaded_by", "unloaded_at", "unloaded_by",
        ]


class StrictIntegerField(serializers.IntegerField):
    """Rejects booleans and decimals instead of coercing them."""

    def to_internal_value(self, data):
        if isinstance(data, (bool, float)):
            self.fail("invalid")
        return super().to_internal_value(data)


class StorageLocationField(serializers.CharField):
    def to_internal_value(self, data):
        code = super().to_internal_value(data).upper()
        if code == TRANSFER_CODE:
            raise serializers.ValidationError("A1 is the transfer point and cannot store pallets.")
        location = Location.objects.filter(code=code).first()
        if location is None:
            raise serializers.ValidationError("Unknown location. Use A2 to E5.")
        return location


class LoadSerializer(serializers.Serializer):
    pallet_number = serializers.CharField(max_length=32)
    barcode = serializers.CharField(max_length=64)
    item_name = serializers.CharField(max_length=120)
    quantity = StrictIntegerField(min_value=1, max_value=MAX_QUANTITY)
    location = StorageLocationField()

    def validate_pallet_number(self, value):
        value = value.upper()
        if not PALLET_NUMBER_PATTERN.match(value):
            raise serializers.ValidationError("Use letters, numbers and hyphens, starting with a letter or number.")
        return value

    def validate_barcode(self, value):
        if not BARCODE_PATTERN.match(value):
            raise serializers.ValidationError("Use 4-64 letters, numbers or hyphens.")
        return value


class UnloadSerializer(serializers.Serializer):
    location = StorageLocationField()
    pallet_id = StrictIntegerField(min_value=1)


class ShuttleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shuttle
        fields = ["identifier", "status", "battery_percent", "updated_at"]
