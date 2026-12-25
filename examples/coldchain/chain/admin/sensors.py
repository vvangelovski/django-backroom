"""Sensors, and the millions of readings that nobody can change."""

from datetime import timedelta

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.urls import path
from django.utils import timezone
from django.utils.functional import cached_property

from backroom import progress
from backroom.filters import AutocompleteFilter, DateRangeFilter, NumberRangeFilter

from .. import exports
from ..models import Reading, Sensor, degrees
from .common import ReadOnlyAdmin, WithinFilter, in_background


class CalibrationFilter(admin.SimpleListFilter):
    title = "calibration"
    parameter_name = "calibration"

    def lookups(self, request, model_admin):
        return [("over", "More than a year ago"), ("soon", "Due within a month")]

    def queryset(self, request, queryset):
        today = timezone.localdate()
        year_ago = today - timedelta(days=365)
        soon = year_ago + timedelta(days=30)
        if self.value() == "over":
            return queryset.filter(calibrated__lt=year_ago)
        if self.value() == "soon":
            return queryset.filter(calibrated__gte=year_ago, calibrated__lte=soon)
        return queryset


@admin.register(Sensor)
class SensorAdmin(admin.ModelAdmin):
    icon = "cpu"
    list_display = ["name", "place", "serial", "now", "seen", "calibrated", "is_on"]
    list_filter = [("place", WithinFilter), CalibrationFilter, "is_on"]
    list_select_related = ["place"]
    search_fields = ["name", "serial", "place__name"]
    autocomplete_fields = ["place"]
    fields = ["place", "name", "serial", "calibrated", "is_on", "now", "seen"]
    readonly_fields = ["now", "seen"]
    actions = ["calibrate"]

    @admin.display(description="Now", ordering="value")
    def now(self, sensor):
        return degrees(sensor.value)

    def get_readonly_fields(self, request, obj=None):
        # Its readings would seem to come from the other place.
        fixed = ["place", "serial"] if obj and obj.seen else []
        return [*fixed, *self.readonly_fields]

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Calibrated today", permissions=["change"])
    def calibrate(self, request, queryset):
        today = timezone.localdate()
        for sensor in queryset:
            sensor.calibrated = today
            sensor.save(update_fields=["calibrated"])
            self.log_change(request, sensor, "Calibrated.")
        self.message_user(request, f"{len(queryset)} calibrated today.")


class ReadingPaginator(Paginator):
    """Counting millions of rows takes longer than reading a page of them."""

    @cached_property
    def count(self):
        if self.object_list.query.where:
            return super().count
        # None is ever deleted, so the newest has the number of all.
        newest = Reading.objects.order_by("-pk").values_list("pk", flat=True).first()
        return newest or 0


def start_export(request, readings):
    job = progress.start(request, "Export of readings", total=readings.count())
    in_background(exports.write, job.key, readings, request.user.pk)


@admin.register(Reading)
class ReadingAdmin(ReadOnlyAdmin):
    icon = "chart-column"
    list_display = ["at", "place", "sensor_name", "temperature", "verdict"]
    list_filter = [
        ("at", DateRangeFilter),
        ("sensor__place", WithinFilter),
        ("sensor", AutocompleteFilter),
        "is_outside",
        ("value", NumberRangeFilter),
    ]
    list_select_related = ["sensor__place"]
    paginator = ReadingPaginator
    show_full_result_count = False
    # There's a new one every few seconds, and nobody waits for it in this list.
    live = False
    actions = ["export"]
    status_labels = {"verdict": lambda text: "danger" if text else None}

    @admin.display(description="Place")
    def place(self, reading):
        return reading.sensor.place.name

    @admin.display(description="Sensor")
    def sensor_name(self, reading):
        return reading.sensor.name

    @admin.display(description="Temperature", ordering="value")
    def temperature(self, reading):
        return degrees(reading.value)

    @admin.display(description="Range")
    def verdict(self, reading):
        return "Outside" if reading.is_outside else ""

    @admin.action(description="Export as CSV", permissions=["view"])
    def export(self, request, queryset):
        start_export(request, queryset)

    def get_urls(self):
        view = self.admin_site.admin_view(self.download)
        return [
            path("exports/<str:token>/", view, name="chain_reading_download"),
            *super().get_urls(),
        ]

    def download(self, request, token):
        if not self.has_view_permission(request):
            raise PermissionDenied
        return exports.send(request, token)
