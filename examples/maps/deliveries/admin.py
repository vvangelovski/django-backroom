"""
Ordinary GeoDjango admin code. All that's written for Backroom is ``ordering_field``, with
which stops are dragged into order.
"""

from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin
from django.db.models import Count
from django.urls import reverse
from django.utils.html import format_html_join

from .models import DeliveryArea, Depot, Route, Stop


@admin.register(Depot)
class DepotAdmin(GISModelAdmin):
    list_display = ["name", "areas", "routes"]
    search_fields = ["name"]
    fields = ["name", "location", "serves"]
    readonly_fields = ["serves"]

    def get_queryset(self, request):
        counts = {
            "area_count": Count("areas", distinct=True),
            "route_count": Count("routes", distinct=True),
        }
        return super().get_queryset(request).annotate(**counts)

    @admin.display(description="Delivery areas", ordering="area_count")
    def areas(self, depot):
        return depot.area_count

    @admin.display(description="Routes", ordering="route_count")
    def routes(self, depot):
        return depot.route_count

    @admin.display(description="Areas and routes")
    def serves(self, depot):
        if depot.pk is None:
            return None
        found = [
            *(("deliveryarea", area) for area in depot.areas.all()),
            *(("route", route) for route in depot.routes.all()),
        ]
        return format_html_join(
            ", ",
            '<a href="{}">{}</a>',
            (
                (reverse(f"admin:deliveries_{name}_change", args=[obj.pk]), obj)
                for name, obj in found
            ),
        )


@admin.register(DeliveryArea)
class DeliveryAreaAdmin(GISModelAdmin):
    list_display = ["name", "depot"]
    list_filter = ["depot"]
    list_select_related = ["depot"]
    search_fields = ["name", "depot__name"]


class StopInline(admin.StackedInline):
    model = Stop
    extra = 0
    ordering_field = "position"


@admin.register(Route)
class RouteAdmin(admin.ModelAdmin):
    list_display = ["name", "depot", "stop_count"]
    list_filter = ["depot"]
    list_select_related = ["depot"]
    search_fields = ["name", "depot__name", "stops__name"]
    inlines = [StopInline]

    def get_queryset(self, request):
        return (
            super().get_queryset(request).annotate(count=Count("stops", distinct=True))
        )

    @admin.display(description="Stops", ordering="count")
    def stop_count(self, route):
        return route.count
