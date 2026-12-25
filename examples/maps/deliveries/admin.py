"""Ordinary GeoDjango admin code. Nothing here is written for Backroom."""

from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from .models import DeliveryArea, Depot, Route, Stop


@admin.register(Depot)
class DepotAdmin(GISModelAdmin):
    search_fields = ["name"]


@admin.register(DeliveryArea)
class DeliveryAreaAdmin(GISModelAdmin):
    list_display = ["name", "depot"]


class StopInline(admin.StackedInline):
    model = Stop
    extra = 0


@admin.register(Route)
class RouteAdmin(admin.ModelAdmin):
    list_display = ["name", "depot"]
    inlines = [StopInline]
