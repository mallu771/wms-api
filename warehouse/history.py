"""Seven-day occupancy history, derived from pallet load/unload timestamps."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from .grid import STORAGE_CAPACITY
from .models import Pallet

HISTORY_DAYS = 7


def daily_occupancy(now: datetime | None = None) -> list[dict]:
    """Return one entry per calendar day, oldest first, ending today.

    A past day's value is the number of pallets in stock at the end of that day
    (the following midnight in WAREHOUSE_TIME_ZONE). Today's value is the number
    in stock right now, so the last bar always equals the live map.
    """
    now = now or timezone.now()
    zone = ZoneInfo(settings.WAREHOUSE_TIME_ZONE)
    today = now.astimezone(zone).date()
    days = [today - timedelta(days=offset) for offset in range(HISTORY_DAYS - 1, -1, -1)]

    window_start = datetime.combine(days[0], time.min, tzinfo=zone)
    # Only pallets that were still in stock at some point inside the window matter.
    intervals = list(
        Pallet.objects.filter(Q(unloaded_at__isnull=True) | Q(unloaded_at__gt=window_start))
        .values_list("loaded_at", "unloaded_at")
    )

    result = []
    for day in days:
        is_today = day == today
        cutoff = now if is_today else datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone)
        occupied = sum(
            1
            for loaded_at, unloaded_at in intervals
            if loaded_at <= cutoff and (unloaded_at is None or unloaded_at > cutoff)
        )
        result.append(
            {
                "date": day.isoformat(),
                "occupied": occupied,
                "free": STORAGE_CAPACITY - occupied,
                "is_partial": is_today,
            }
        )
    return result
