"""Stock operations. All workflow rules live here, not in the views."""

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Pallet, Shuttle


class StockError(Exception):
    """A request that is well formed but conflicts with the warehouse state."""

    def __init__(self, code: str, detail: str, field: str | None = None):
        super().__init__(detail)
        self.code, self.detail, self.field = code, detail, field


def _lock_shuttle() -> None:
    """Serialise stock operations on the one shuttle and check that it can move.

    On PostgreSQL the row lock makes operations run one at a time. On SQLite the
    IMMEDIATE transaction already does that and select_for_update is a no-op.
    """
    shuttle = Shuttle.objects.select_for_update().order_by("pk").first()
    if shuttle is None:
        raise StockError("shuttle_unavailable", "No shuttle is configured.")
    if shuttle.status in Shuttle.BLOCKING_STATUSES:
        raise StockError(
            "shuttle_unavailable",
            f"Shuttle {shuttle.identifier} is {shuttle.get_status_display().lower()} and cannot move pallets.",
        )


def _check_load_conflicts(location, pallet_number: str, barcode: str) -> None:
    in_stock = Pallet.objects.filter(unloaded_at__isnull=True)
    if in_stock.filter(location=location).exists():
        raise StockError(
            "location_occupied", f"{location.code} is already occupied. Choose a free location.", "location"
        )
    existing = in_stock.filter(pallet_number=pallet_number).first()
    if existing:
        raise StockError(
            "duplicate_pallet_number",
            f"Pallet {pallet_number} is already in stock at {existing.location_id}.",
            "pallet_number",
        )
    existing = in_stock.filter(barcode=barcode).first()
    if existing:
        raise StockError(
            "duplicate_barcode",
            f"Barcode {barcode} is already in stock at {existing.location_id}.",
            "barcode",
        )


def load_pallet(*, user, location, pallet_number, barcode, item_name, quantity) -> Pallet:
    try:
        with transaction.atomic():
            _lock_shuttle()
            _check_load_conflicts(location, pallet_number, barcode)
            return Pallet.objects.create(
                location=location,
                pallet_number=pallet_number,
                barcode=barcode,
                item_name=item_name,
                quantity=quantity,
                loaded_at=timezone.now(),
                loaded_by=user,
            )
    except IntegrityError:
        # A concurrent request won the race and a unique constraint rejected this one.
        _check_load_conflicts(location, pallet_number, barcode)
        raise StockError("conflict", "The warehouse changed while saving. Check the map and try again.")


@transaction.atomic
def unload_pallet(*, user, location, pallet_id: int) -> Pallet:
    """Unload the specific pallet the user was looking at.

    Requiring `pallet_id` means a stale screen can never remove a different pallet
    that has since been loaded into the same location.
    """
    _lock_shuttle()
    pallet = (
        Pallet.objects.select_for_update().filter(location=location, unloaded_at__isnull=True).first()
    )
    if pallet is None:
        raise StockError("location_empty", f"{location.code} is already empty. Nothing was unloaded.")
    if pallet.pk != pallet_id:
        raise StockError(
            "pallet_changed",
            f"{location.code} now holds a different pallet. Review it before unloading.",
        )
    pallet.unloaded_at = timezone.now()
    pallet.unloaded_by = user
    pallet.save(update_fields=["unloaded_at", "unloaded_by"])
    return pallet
