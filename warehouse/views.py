from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import CanMoveStock, CanViewDashboard

from .grid import STORAGE_CAPACITY
from .history import daily_occupancy
from .models import Location, Pallet, Shuttle
from .serializers import LoadSerializer, PalletSerializer, ShuttleSerializer, UnloadSerializer
from .services import StockError, load_pallet, unload_pallet

RECENT_MOVEMENTS = 10


def stock_queryset():
    return Pallet.objects.filter(unloaded_at__isnull=True).select_related("loaded_by", "unloaded_by", "location")


def summarise(occupied: int) -> dict:
    return {"capacity": STORAGE_CAPACITY, "occupied": occupied, "free": STORAGE_CAPACITY - occupied}


def conflict(error: StockError) -> Response:
    body = {"code": error.code, "detail": error.detail}
    if error.field:
        body["field"] = error.field
    return Response(body, status=status.HTTP_409_CONFLICT)


class WarehouseView(APIView):
    """Full floor state. The UI polls this."""

    def get(self, request):
        pallets = {pallet.location_id: pallet for pallet in stock_queryset()}
        locations = [
            {
                "code": location.code,
                "column": location.column,
                "row": location.row,
                "is_transfer": location.is_transfer,
                "pallet": PalletSerializer(pallets[location.code]).data if location.code in pallets else None,
            }
            for location in Location.objects.all()
        ]
        return Response(
            {"locations": locations, "summary": summarise(len(pallets)), "server_time": timezone.now()}
        )


class LoadView(APIView):
    permission_classes = [CanMoveStock]

    def post(self, request):
        serializer = LoadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            pallet = load_pallet(user=request.user, **serializer.validated_data)
        except StockError as error:
            return conflict(error)
        return Response(PalletSerializer(pallet).data, status=status.HTTP_201_CREATED)


class UnloadView(APIView):
    permission_classes = [CanMoveStock]

    def post(self, request):
        serializer = UnloadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            pallet = unload_pallet(user=request.user, **serializer.validated_data)
        except StockError as error:
            return conflict(error)
        return Response(PalletSerializer(pallet).data)


class ShuttleView(APIView):
    def get(self, request):
        shuttle = Shuttle.objects.order_by("pk").first()
        if shuttle is None:
            return Response({"code": "not_found", "detail": "No shuttle is configured."}, status=404)
        return Response(ShuttleSerializer(shuttle).data)


def recent_movements() -> list[dict]:
    base = Pallet.objects.select_related("loaded_by", "unloaded_by")
    events = [("load", p.loaded_at, p.loaded_by, p) for p in base.order_by("-loaded_at")[:RECENT_MOVEMENTS]]
    events += [
        ("unload", p.unloaded_at, p.unloaded_by, p)
        for p in base.filter(~Q(unloaded_at=None)).order_by("-unloaded_at")[:RECENT_MOVEMENTS]
    ]
    events.sort(key=lambda event: event[1], reverse=True)
    return [
        {
            "id": f"{kind}-{pallet.pk}",
            "type": kind,
            "at": at,
            "by": user.username,
            "pallet_number": pallet.pallet_number,
            "item_name": pallet.item_name,
            "location": pallet.location_id,
        }
        for kind, at, user, pallet in events[:RECENT_MOVEMENTS]
    ]


class DashboardView(APIView):
    permission_classes = [CanViewDashboard]

    def get(self, request):
        pallets = list(stock_queryset())
        return Response(
            {
                "current": {**summarise(len(pallets)), "total_units": sum(p.quantity for p in pallets)},
                "history": daily_occupancy(),
                "time_zone": settings.WAREHOUSE_TIME_ZONE,
                "pallets": PalletSerializer(pallets, many=True).data,
                "recent_movements": recent_movements(),
                "server_time": timezone.now(),
            }
        )
