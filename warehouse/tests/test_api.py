from datetime import datetime, timedelta
from io import StringIO
from unittest import mock
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import AuthToken, Role, User
from warehouse.history import daily_occupancy
from warehouse.models import Pallet, Shuttle

PASSWORD = "Unit-test-pass-4821"


class Base(APITestCase):
    def setUp(self):
        cache.clear()
        self.users = {role: User.objects.create_user(f"t_{role}", PASSWORD, role=role) for role in Role.values}
        Shuttle.objects.create(identifier="S1", battery_percent=50)

    def login(self, role):
        response = self.client.post(
            "/api/auth/login/", {"username": f"t_{role}", "password": PASSWORD}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {response.data['token']}")

    def load(self, **overrides):
        body = {"pallet_number": "P-1", "barcode": "BAR0001", "item_name": "Widget", "quantity": 5, "location": "B2"}
        body.update(overrides)
        return self.client.post("/api/pallets/load/", body, format="json")


class PermissionTests(Base):
    def test_anonymous_requests_are_rejected(self):
        for path in ["/api/warehouse/", "/api/shuttle/", "/api/dashboard/", "/api/users/", "/api/auth/me/"]:
            self.assertEqual(self.client.get(path).status_code, 401, path)

    def test_role_matrix(self):
        expected = {
            # warehouse, shuttle, dashboard, users, load attempt
            Role.ADMIN: (200, 200, 200, 200, 201),
            Role.AUDITOR: (200, 200, 200, 403, 403),
            Role.TECHNICIAN: (200, 200, 403, 403, 201),
        }
        for index, (role, statuses) in enumerate(expected.items()):
            self.login(role)
            actual = [
                self.client.get(path).status_code
                for path in ["/api/warehouse/", "/api/shuttle/", "/api/dashboard/", "/api/users/"]
            ]
            location = ["B2", "B3", "B4"][index]
            actual.append(self.load(pallet_number=f"R-{index}", barcode=f"ROLE{index}", location=location).status_code)
            self.assertEqual(tuple(actual), statuses, role)

    def test_auditor_cannot_unload(self):
        self.login(Role.TECHNICIAN)
        pallet = self.load().data
        self.login(Role.AUDITOR)
        response = self.client.post("/api/pallets/unload/", {"location": "B2", "pallet_id": pallet["id"]}, format="json")
        self.assertEqual(response.status_code, 403)


class StockTests(Base):
    def setUp(self):
        super().setUp()
        self.login(Role.TECHNICIAN)

    def unload(self, location, pallet_id):
        return self.client.post("/api/pallets/unload/", {"location": location, "pallet_id": pallet_id}, format="json")

    def test_conflicts(self):
        self.assertEqual(self.load().status_code, 201)
        cases = [
            ({"pallet_number": "P-2", "barcode": "BAR0002"}, "location_occupied"),
            ({"pallet_number": "p-1", "barcode": "BAR0002", "location": "B3"}, "duplicate_pallet_number"),
            ({"pallet_number": "P-2", "location": "B3"}, "duplicate_barcode"),
        ]
        for overrides, code in cases:
            response = self.load(**overrides)
            self.assertEqual((response.status_code, response.data["code"]), (409, code))
        self.assertEqual(Pallet.objects.count(), 1)

    def test_validation(self):
        invalid = [
            {"location": "A1"}, {"location": "F1"}, {"quantity": 0}, {"quantity": -1}, {"quantity": 1.5},
            {"quantity": True}, {"quantity": 100001}, {"item_name": "   "}, {"barcode": "a b"},
            {"barcode": "123"}, {"pallet_number": "-X"},
        ]
        for overrides in invalid:
            self.assertEqual(self.load(**overrides).status_code, 400, overrides)
        self.assertEqual(Pallet.objects.count(), 0)

    def test_unload_removes_stock_keeps_history_and_allows_reuse(self):
        pallet = self.load().data
        self.assertEqual(self.unload("B2", pallet["id"]).status_code, 200)
        self.assertEqual(self.client.get("/api/warehouse/").data["summary"]["occupied"], 0)
        self.assertEqual(Pallet.objects.get().unloaded_by, self.users[Role.TECHNICIAN])
        self.assertEqual(self.unload("B2", pallet["id"]).data["code"], "location_empty")
        self.assertEqual(self.load().status_code, 201)

    def test_stale_unload_cannot_remove_a_replacement_pallet(self):
        first = self.load().data
        self.unload("B2", first["id"])
        self.load(pallet_number="P-2", barcode="BAR0002")
        response = self.unload("B2", first["id"])
        self.assertEqual((response.status_code, response.data["code"]), (409, "pallet_changed"))
        self.assertEqual(Pallet.objects.filter(unloaded_at=None).count(), 1)

    def test_database_rejects_two_pallets_in_one_location(self):
        self.load()
        pallet = Pallet.objects.get()
        pallet.pk, pallet.pallet_number, pallet.barcode = None, "P-9", "BAR0009"
        with self.assertRaises(IntegrityError), transaction.atomic():
            pallet.save()

    def test_race_lost_at_the_constraint_returns_a_conflict(self):
        """Skips the first pre-check, as if another request committed just after it."""
        from warehouse import services

        self.load()
        real_check = services._check_load_conflicts
        calls = []

        def check_second_time_only(*args):
            calls.append(1)
            if len(calls) > 1:
                real_check(*args)

        with mock.patch.object(services, "_check_load_conflicts", check_second_time_only):
            response = self.load(pallet_number="P-2", barcode="BAR0002")
        self.assertEqual((response.status_code, response.data["code"]), (409, "location_occupied"))

    def test_unavailable_shuttle_blocks_operations(self):
        pallet = self.load().data
        Shuttle.objects.update(status="maintenance")
        self.assertEqual(self.unload("B2", pallet["id"]).data["code"], "shuttle_unavailable")
        self.assertEqual(self.load(location="B3").data["code"], "shuttle_unavailable")


class AccountTests(Base):
    def test_admin_user_lifecycle_and_session_revocation(self):
        self.login(Role.ADMIN)
        created = self.client.post(
            "/api/users/", {"username": "newbie", "password": PASSWORD, "role": "auditor"}, format="json"
        )
        self.assertEqual(created.status_code, 201)
        user_url = f"/api/users/{created.data['id']}/"
        login = {"username": "NEWBIE", "password": PASSWORD}
        token = self.client.post("/api/auth/login/", login, format="json").data["token"]

        self.assertEqual(self.client.patch(user_url, {"is_active": False}, format="json").status_code, 200)
        self.assertEqual(AuthToken.objects.filter(user_id=created.data["id"]).count(), 0)
        self.assertEqual(self.client.post("/api/auth/login/", login, format="json").status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(self.client.get("/api/warehouse/").status_code, 401)

    def test_password_reset_ends_sessions(self):
        self.login(Role.TECHNICIAN)
        old = self.client._credentials["HTTP_AUTHORIZATION"]
        self.login(Role.ADMIN)
        url = f"/api/users/{self.users[Role.TECHNICIAN].pk}/password/"
        self.assertEqual(self.client.post(url, {"password": "Another-pass-9917"}, format="json").status_code, 204)
        self.client.credentials(HTTP_AUTHORIZATION=old)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

    def test_admin_guards_and_password_policy(self):
        self.login(Role.ADMIN)
        admin_url = f"/api/users/{self.users[Role.ADMIN].pk}/"
        self.assertEqual(self.client.patch(admin_url, {"is_active": False}, format="json").status_code, 403)
        for body in [
            {"username": "x_admin", "password": PASSWORD, "role": "admin"},
            {"username": "short", "password": "short", "role": "auditor"},
            {"username": "spaced", "password": "has a space in it 99", "role": "auditor"},
            {"username": "T_AUDITOR", "password": PASSWORD, "role": "auditor"},
        ]:
            self.assertEqual(self.client.post("/api/users/", body, format="json").status_code, 400, body)

    def test_expired_token_and_logout(self):
        self.login(Role.AUDITOR)
        AuthToken.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)
        self.client.credentials()
        self.login(Role.AUDITOR)
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

    def test_login_throttle(self):
        body = {"username": "t_admin", "password": "wrong-password-1"}
        codes = [self.client.post("/api/auth/login/", body, format="json").status_code for _ in range(11)]
        self.assertEqual(codes, [401] * 10 + [429])


@override_settings(WAREHOUSE_TIME_ZONE="Asia/Kolkata")
class HistoryAndSeedTests(APITestCase):
    ENV = {
        f"EVAL_{role}_{suffix}": value
        for role in ["ADMIN", "AUDITOR", "TECHNICIAN"]
        for suffix, value in [("USERNAME", f"demo_{role.lower()}"), ("PASSWORD", f"Seed-{role}-pass-77")]
    }

    def seed(self):
        with mock.patch.dict("os.environ", self.ENV):
            call_command("seed_demo", stdout=StringIO())

    def test_seed_is_repeatable_and_matches_documented_history(self):
        self.seed()
        self.seed()
        self.assertEqual(User.objects.count(), 3)
        self.assertEqual(Pallet.objects.count(), 16)
        self.assertEqual([d["occupied"] for d in daily_occupancy()], [6, 8, 9, 8, 11, 10, 12])
        self.assertEqual(Pallet.objects.filter(unloaded_at=None).count(), 12)

    def test_seed_keeps_non_demo_data(self):
        other = User.objects.create_user("real_person", PASSWORD, role=Role.AUDITOR)
        self.seed()
        Pallet.objects.filter(unloaded_at=None).update(item_name="Edited")
        self.seed()
        self.assertTrue(User.objects.filter(pk=other.pk).exists())
        self.assertEqual(Pallet.objects.filter(item_name="Edited").count(), 12)

    def test_day_boundary_uses_warehouse_time_zone(self):
        user = User.objects.create_user("u", PASSWORD, role=Role.TECHNICIAN)
        zone = ZoneInfo("Asia/Kolkata")
        now = datetime(2026, 11, 30, 12, tzinfo=zone)
        Pallet.objects.create(
            pallet_number="Z", barcode="ZZZZ", item_name="z", quantity=1, location_id="B2",
            loaded_at=datetime(2026, 11, 28, 23, 59, tzinfo=zone), loaded_by=user,
            unloaded_at=datetime(2026, 11, 30, 0, 1, tzinfo=zone), unloaded_by=user,
        )
        by_date = {d["date"]: d["occupied"] for d in daily_occupancy(now)}
        self.assertEqual(len(by_date), 7)
        self.assertEqual(
            (by_date["2026-11-27"], by_date["2026-11-28"], by_date["2026-11-29"], by_date["2026-11-30"]),
            (0, 1, 1, 0),
        )
