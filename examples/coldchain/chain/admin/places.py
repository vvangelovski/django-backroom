"""Sites, buildings, rooms and trucks, and how warm it may be in them."""

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, OuterRef, Prefetch, Subquery
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, render
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join
from treebeard.admin import TreeAdmin
from treebeard.forms import movenodeform_factory

from backroom.filters import MultipleChoiceFilter

from ..charts import temperature_chart
from ..models import Alarm, Place, Range, Sensor, Trip, Truck, degrees, misplaced
from .common import STATES, LiveMedia, goods_in, live_chart


class PlaceForm(movenodeform_factory(Place)):
    def clean(self):
        data = super().clean()
        beside = data.get("treebeard_ref_node")
        above = beside
        if beside and not str(data.get("treebeard_position")).endswith("child"):
            above = Place.objects.get_parent(beside)
        if data.get("kind") and (problem := misplaced(data["kind"], above)):
            self.add_error("treebeard_ref_node", problem)
        return data


class SensorInline(admin.TabularInline):
    model = Sensor
    fields = ["name", "serial", "calibrated", "is_on", "now"]
    readonly_fields = ["now"]
    show_change_link = True
    can_delete = False
    extra = 0

    @admin.display(description="Now")
    def now(self, sensor):
        return degrees(sensor.value)


@admin.register(Place)
class PlaceAdmin(TreeAdmin):
    Media = LiveMedia
    form = PlaceForm
    icon = "warehouse"
    list_display = ["name", "kind", "range", "now", "state", "open_alarms"]
    list_filter = [("kind", MultipleChoiceFilter), "range"]
    list_select_related = ["range"]
    search_fields = ["name", "plate"]
    radio_fields = {"kind": admin.HORIZONTAL}
    autocomplete_fields = ["driver"]
    inlines = [SensorInline]
    row_details = ["chart", SensorInline]
    status_labels = {
        "state": STATES,
        "open_alarms": lambda count: "danger" if count else None,
    }
    conditional_fields = {
        "range": {"kind": Place.COOLED},
        "plate": {"kind": Place.Kind.TRUCK},
        "driver": {"kind": Place.Kind.TRUCK},
        "latitude": {"kind": [Place.Kind.SITE, Place.Kind.TRUCK]},
        "longitude": {"kind": [Place.Kind.SITE, Place.Kind.TRUCK]},
    }
    readonly_fields = ["temperatures", "goods", "alarms", "where"]
    fieldsets = [
        (None, {"fields": ["name", "kind", "range", ("plate", "driver")]}),
        ("Now", {"fields": ["temperatures", "goods", "alarms"]}),
        (
            "Where it is",
            {
                "fields": [
                    "treebeard_position",
                    "treebeard_ref_node",
                    ("latitude", "longitude"),
                ]
            },
        ),
    ]

    def get_queryset(self, request):
        # Alarms further down count too, so that a site shows what's wrong in its rooms.
        below = (
            Alarm.objects.unsolved()
            .order_by()
            .filter(place__path__startswith=OuterRef("path"))
            .annotate(one=Coalesce(1, 1))
            .values("one")
            .annotate(count=Count("pk"))
            .values("count")
        )
        places = super().get_queryset(request).prefetch_related("sensors")
        return places.annotate(open_alarms=Coalesce(Subquery(below), 0))

    def get_fieldsets(self, request, obj=None):
        about, now, where = super().get_fieldsets(request, obj)
        if obj and not self.has_change_permission(request, obj):
            # The form asks where to put it. Those who only look want to know where it is.
            where = ("Where it is", {"fields": ["where"]})
        if obj is None or not obj.is_cooled:
            return [about, where]
        return [about, now, where]

    def get_inlines(self, request, obj):
        return self.inlines if obj and obj.is_cooled else []

    def has_delete_permission(self, request, obj=None):
        allowed = super().has_delete_permission(request, obj)
        if obj is None or not allowed:
            return allowed
        # The readings of a place are proof, also once it's gone.
        inside = Place.objects.get_descendants(obj, include_self=True)
        return not Sensor.objects.filter(place__in=inside).exists()

    @admin.display(description="Now")
    def now(self, place):
        return place.temperature

    state = admin.display(description="State")(lambda self, place: place.state_label)

    @admin.display(description="Open alarms")
    def open_alarms(self, place):
        return place.open_alarms or None

    def chart(self, place):
        if not place.is_cooled:
            return "Open it to see what’s inside."
        return temperature_chart(
            f"Allowed is {place.range.limits}", [place], hours=24, points=48
        )

    @admin.display(description="Last 3 hours")
    def temperatures(self, place):
        return live_chart(place)

    @admin.display(description="Goods in here")
    def goods(self, place):
        return goods_in(place)

    @admin.display(description="Open alarms", empty_value="None")
    def alarms(self, place):
        links = [
            (reverse("admin:chain_alarm_change", args=[alarm.pk]), alarm)
            for alarm in place.alarms.unsolved()
        ]
        return format_html_join(", ", '<a href="{}">{}</a>', links) or None

    @admin.display(description="Place")
    def where(self, place):
        return place.full_name

    def get_lookup_label(self, place):
        # Its own name first, since the end is cut off in a narrow box.
        *above, name = place.full_name.split(" › ")
        return f"{name} ({', '.join(above)})" if above else name

    def get_urls(self):
        view = self.admin_site.admin_view(self.now_view)
        return [
            path("<int:pk>/now/", view, name="chain_place_now"),
            *super().get_urls(),
        ]

    def now_view(self, request, pk):
        """A piece of a page: how warm it is, and the last hours. It's asked for again and again."""
        place = get_object_or_404(self.get_queryset(request), pk=pk)
        if not self.has_view_permission(request, place):
            raise PermissionDenied
        chart = temperature_chart("", [place], note=f"Allowed is {place.range.limits}.")
        context = {
            "place": place,
            "part": chart,
            "state": place.state_label,
            "color": STATES[place.state_label],
            "now": place.temperature,
        }
        return render(request, "chain/now.html", context)


class TripInline(admin.TabularInline):
    model = Trip
    fk_name = "truck"
    extra = 0
    can_delete = False

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name in ("origin", "destination"):
            kwargs["queryset"] = Place.objects.filter(kind=Place.Kind.SITE)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(Truck)
class TruckAdmin(admin.ModelAdmin):
    """Trucks are added to a site, under Places. Here they're sent somewhere."""

    Media = LiveMedia
    icon = "truck"
    list_display = ["name", "plate", "driver", "trip", "now", "state"]
    list_select_related = ["driver", "range"]
    search_fields = ["name", "plate"]
    autocomplete_fields = ["driver"]
    fields = ["name", "plate", "driver", "phone", "temperatures"]
    readonly_fields = ["name", "phone", "temperatures"]
    inlines = [TripInline]
    status_labels = {"state": STATES}

    def get_queryset(self, request):
        under_way = Trip.objects.filter(arrived=None).select_related(
            "origin", "destination"
        )
        return (
            super()
            .get_queryset(request)
            .prefetch_related(
                "sensors", Prefetch("trips", queryset=under_way, to_attr="under_way")
            )
        )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="On its way", empty_value="Parked")
    def trip(self, truck):
        return truck.under_way[0] if truck.under_way else None

    @admin.display(description="Now")
    def now(self, truck):
        return truck.temperature

    state = admin.display(description="State")(lambda self, truck: truck.state_label)

    @admin.display(description="Driver’s phone")
    def phone(self, truck):
        if not (truck.driver and truck.driver.phone):
            return None
        number = truck.driver.phone
        return format_html('<a href="tel:{}">{}</a>', number.replace(" ", ""), number)

    @admin.display(description="Last 3 hours")
    def temperatures(self, truck):
        return live_chart(truck)

    def get_list_links(self, request):
        links = super().get_list_links(request)
        return [("Map", reverse("admin:chain_truck_map")), *links]

    def get_urls(self):
        view = self.admin_site.admin_view(self.map_view)
        return [path("map/", view, name="chain_truck_map"), *super().get_urls()]

    def map_view(self, request):
        """
        A table of trucks, and a map of the same rows. The page asks for its table again every
        few seconds, and ``places`` in chain.js moves the markers.
        """
        if not self.has_view_permission(request):
            raise PermissionDenied
        trucks = [
            truck
            for truck in self.get_queryset(request)
            if truck.latitude is not None and truck.longitude is not None
        ]
        for truck in trucks:
            truck.on_its_way, truck.shown = self.trip(truck), self.now(truck)
            truck.color = STATES[truck.state_label]
        sites = Place.objects.filter(kind=Place.Kind.SITE).exclude(latitude=None)
        context = {"title": "Map", "trucks": trucks, "sites": sites}
        is_piece = request.headers.get("Turbo-Frame") == "trucks"
        name = "chain/map_rows.html" if is_piece else "chain/map.html"
        return TemplateResponse(request, name, context)


@admin.register(Range)
class RangeAdmin(admin.ModelAdmin):
    icon = "percent"
    list_display = ["name", "limits", "patience"]
    search_fields = ["name"]

    def get_readonly_fields(self, request, obj=None):
        return ["lowest", "highest"] if obj and obj.is_used else []

    def get_fieldsets(self, request, obj=None):
        options = {"fields": ["name", ("lowest", "highest"), "patience"]}
        if obj and obj.is_used:
            options["description"] = (
                "The limits stay as they are, because readings and alarms were judged by "
                "them. For others, add a range and choose it for the rooms and goods."
            )
        return [(None, options)]
