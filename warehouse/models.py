from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

MAX_QUANTITY = 100_000


class Location(models.Model):
    code = models.CharField(max_length=2, primary_key=True)
    column = models.CharField(max_length=1)
    row = models.PositiveSmallIntegerField()
    is_transfer = models.BooleanField(default=False)

    class Meta:
        ordering = ["row", "column"]
        constraints = [
            models.UniqueConstraint(fields=["column", "row"], name="location_coordinate_unique"),
        ]

    def __str__(self):
        return self.code


class Pallet(models.Model):
    """One stay of a pallet in the warehouse, from load to unload.

    A row with `unloaded_at IS NULL` is current stock. Rows are never deleted by the
    application, so the same table is the movement history and the source of the chart.
    """

    pallet_number = models.CharField(max_length=32)
    barcode = models.CharField(max_length=64)
    item_name = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(MAX_QUANTITY)]
    )
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="pallets")
    loaded_at = models.DateTimeField()
    loaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    unloaded_at = models.DateTimeField(null=True, blank=True)
    unloaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True, blank=True
    )

    class Meta:
        ordering = ["location__row", "location__column"]
        constraints = [
            # The three "in stock only" rules. The database enforces them even if two requests race.
            models.UniqueConstraint(
                fields=["location"], condition=Q(unloaded_at__isnull=True), name="one_pallet_per_location"
            ),
            models.UniqueConstraint(
                fields=["pallet_number"],
                condition=Q(unloaded_at__isnull=True),
                name="pallet_number_unique_in_stock",
            ),
            models.UniqueConstraint(
                fields=["barcode"], condition=Q(unloaded_at__isnull=True), name="barcode_unique_in_stock"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=1) & Q(quantity__lte=MAX_QUANTITY), name="quantity_in_range"
            ),
            models.CheckConstraint(condition=~Q(location="A1"), name="no_stock_at_transfer_point"),
            models.CheckConstraint(
                condition=Q(unloaded_at__isnull=True, unloaded_by__isnull=True)
                | Q(unloaded_at__isnull=False, unloaded_by__isnull=False),
                name="unload_fields_set_together",
            ),
            models.CheckConstraint(
                condition=Q(unloaded_at__isnull=True) | Q(unloaded_at__gte=F("loaded_at")),
                name="unload_after_load",
            ),
        ]
        indexes = [models.Index(fields=["loaded_at"]), models.Index(fields=["unloaded_at"])]


class Shuttle(models.Model):
    class Status(models.TextChoices):
        IDLE = "idle", "Idle"
        CHARGING = "charging", "Charging"
        MAINTENANCE = "maintenance", "Maintenance"
        OFFLINE = "offline", "Offline"

    identifier = models.CharField(max_length=32, unique=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.IDLE)
    battery_percent = models.PositiveSmallIntegerField(validators=[MaxValueValidator(100)])
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(battery_percent__lte=100), name="battery_max_100"),
            models.CheckConstraint(
                condition=Q(status__in=["idle", "charging", "maintenance", "offline"]),
                name="shuttle_status_valid",
            ),
        ]

    #: Statuses in which the shuttle cannot move pallets.
    BLOCKING_STATUSES = (Status.MAINTENANCE, Status.OFFLINE)
