"""Create or update the demo accounts and add sample warehouse data once.

Safe to repeat: accounts are matched by username, the shuttle is only created if
missing, and sample pallets are only added to a warehouse with no pallet records.
Nothing is ever deleted.
"""

import os
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import AuthToken, Role, User
from warehouse.models import Pallet, Shuttle

ACCOUNTS = [
    ("ADMIN", Role.ADMIN),
    ("AUDITOR", Role.AUDITOR),
    ("TECHNICIAN", Role.TECHNICIAN),
]

# (location, item, quantity, loaded N days ago, unloaded N days ago or None)
# End-of-day occupancy for the seven days ending on the seeding day: 6, 8, 9, 8, 11, 10, 12.
SAMPLE_STAYS = [
    ("B1", "Ceramic Mugs", 240, 9, None),
    ("C1", "LED Bulbs", 600, 9, None),
    ("A2", "Cotton Towels", 180, 8, None),
    ("D2", "Steel Bolts M8", 5000, 8, 3),
    ("E3", "Printer Paper A4", 320, 7, 2),
    ("B3", "Water Filters", 96, 5, None),
    ("C4", "Garden Hoses", 60, 5, None),
    ("D5", "Bicycle Tyres", 48, 4, None),
    ("E1", "Paint Rollers", 150, 3, 1),
    ("B5", "Foam Packaging", 75, 8, 3),
    ("C2", "USB Cables", 900, 2, None),
    ("D4", "Desk Lamps", 40, 2, None),
    ("A4", "Safety Gloves", 400, 2, None),
    ("E5", "Cleaning Spray", 144, 2, None),
    ("B2", "Notebook Packs", 210, 0, None),
    ("C3", "Kitchen Scales", 36, 0, None),
]


class Command(BaseCommand):
    help = "Create/update demo accounts and add sample warehouse history (idempotent)."

    @transaction.atomic
    def handle(self, *args, **options):
        credentials = self._read_credentials()
        users = {role: self._upsert_user(name, password, role) for name, password, role in credentials}
        self._ensure_shuttle()
        self._ensure_sample_stock(users[Role.TECHNICIAN])

    def _read_credentials(self):
        credentials, missing = [], []
        for key, role in ACCOUNTS:
            values = []
            for suffix in ("USERNAME", "PASSWORD"):
                variable = f"EVAL_{key}_{suffix}"
                value = os.environ.get(variable, "")
                if not value:
                    missing.append(variable)
                values.append(value)
            credentials.append((*values, role))
        if missing:
            raise CommandError(f"Missing environment variables: {', '.join(missing)}")
        if len({name.lower() for name, _, _ in credentials}) != len(credentials):
            raise CommandError("The three demo usernames must be different.")
        for (key, _), (_, password, _) in zip(ACCOUNTS, credentials):
            if not 12 <= len(password) <= 128 or any(c.isspace() for c in password):
                raise CommandError(f"EVAL_{key}_PASSWORD must be 12-128 characters with no whitespace.")
        return credentials

    def _upsert_user(self, username, password, role):
        user = User.objects.filter(username__iexact=username).first()
        if user is None:
            user = User.objects.create_user(username, password, role=role)
            self.stdout.write(f"Created {role} account '{username}'.")
            return user
        if not user.check_password(password):
            user.set_password(password)
            AuthToken.objects.filter(user=user).delete()
        user.role, user.is_active = role, True
        user.save()
        self.stdout.write(f"Updated {role} account '{user.username}'.")
        return user

    def _ensure_shuttle(self):
        if not Shuttle.objects.exists():
            Shuttle.objects.create(identifier="SHUTTLE-01", status=Shuttle.Status.IDLE, battery_percent=87)
            self.stdout.write("Created shuttle SHUTTLE-01.")

    def _ensure_sample_stock(self, technician):
        if Pallet.objects.exists():
            self.stdout.write("Pallet records already exist; sample stock left untouched.")
            return
        now = timezone.now()
        zone = ZoneInfo(settings.WAREHOUSE_TIME_ZONE)
        today = now.astimezone(zone).date()

        def moment(days_ago: int, hour: int):
            if days_ago == 0:
                return now  # never create timestamps in the future
            return datetime.combine(today - timedelta(days=days_ago), time(hour), tzinfo=zone)

        for index, (location, item, quantity, loaded, unloaded) in enumerate(SAMPLE_STAYS, start=1):
            Pallet.objects.create(
                location_id=location,
                pallet_number=f"DEMO-{index:03d}",
                barcode=f"SYN{index:09d}",
                item_name=item,
                quantity=quantity,
                loaded_at=moment(loaded, 10),
                loaded_by=technician,
                unloaded_at=None if unloaded is None else moment(unloaded, 16),
                unloaded_by=None if unloaded is None else technician,
            )
        self.stdout.write(f"Added {len(SAMPLE_STAYS)} sample pallet records.")
