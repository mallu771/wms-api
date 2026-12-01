from django.urls import path

from . import views

urlpatterns = [
    path("warehouse/", views.WarehouseView.as_view()),
    path("pallets/load/", views.LoadView.as_view()),
    path("pallets/unload/", views.UnloadView.as_view()),
    path("shuttle/", views.ShuttleView.as_view()),
    path("dashboard/", views.DashboardView.as_view()),
]
