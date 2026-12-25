"""
The control room's pages.

What nobody may do is as important here as what they may: readings can't be changed, a signed
report stays as it is, and customers find nothing but their own goods.
"""

from datetime import timedelta
from threading import Thread

from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, Count, F, OuterRef, Prefetch, Q, Subquery, When
from django.db.models.functions import Coalesce, Substr
from django.forms.models import BaseInlineFormSet
from django.forms.widgets import Script
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.html import format_html, format_html_join
from django.utils.timesince import timesince
from treebeard.admin import TreeAdmin
from treebeard.forms import movenodeform_factory

from backroom import progress
from backroom.actions import action
from backroom.dashboard import Chart
from backroom.filters import (
    AutocompleteFilter,
    DateRangeFilter,
    MultipleChoiceFilter,
    NumberRangeFilter,
)

from . import alarms, exports, reports
from .charts import temperature_chart
from .models import (
    Alarm,
    Customer,
    Duty,
    Goods,
    Note,
    Place,
    Range,
    Reading,
    Report,
    Sensor,
    State,
    Stay,
    Trip,
    Truck,
    User,
    degrees,
    misplaced,
)

admin.site.site_header = "Frostline"
admin.site.index_title = "Overview"
admin.site.site_url = None  # There are no public pages.

STATES = {
    State.GOOD.label: "success",
    State.WARM.label: "danger",
    State.COLD.label: "info",
    State.SILENT.label: "warning",
}


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class WithinFilter(AutocompleteFilter):
    """What belongs to a place or to anything inside it."""

    def queryset(self, request, queryset):
        if not self.lookup_val:
            return queryset
        place = Place.objects.filter(pk=self.lookup_val[-1]).first()
        if place is None:
            return queryset
        # The keys first. With millions of readings, a join on the path takes long.
        inside = Place.objects.get_descendants(place, include_self=True)
        keys = list(inside.values_list("pk", flat=True))
        return queryset.filter(**{f"{self.field_path}__in": keys})


def ask(request, title, form, button, intro=""):
    """The answer of a button that needs more than a yes or no. See ``AlarmAdmin.close()``."""
    if not form.is_bound:
        next(iter(form.fields.values())).widget.attrs["autofocus"] = True
    context = {"title": title, "form": form, "button": button, "intro": intro}
    # Turbo only shows what comes back from a form if it's a mistake or a redirect.
    return TemplateResponse(request, "chain/ask.html", context, status=422)


def goods_in(place):
    """What would be lost, and whose it is. Everyone who works here may know."""
    stays = place.stays.filter(left=None).select_related("goods__customer")
    lines = [
        (f"{stay.goods}: {stay.goods.boxes} boxes of {stay.goods.customer}",)
        for stay in stays
    ]
    return format_html_join("", "<div>{}</div>", lines) or "Nothing"


# Places


class LiveMedia:
    """The script behind ``live_chart()``. Turbo needn't load the page in full for it."""

    js = [Script("chain/chain.js", defer=True, **{"data-turbo": True})]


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
        sensor = place.is_cooled and place.worst_sensor
        return degrees(sensor.value) if sensor else ""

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
        sensor = place.worst_sensor
        context = {
            "place": place,
            "part": chart,
            "state": place.state_label,
            "color": STATES[place.state_label],
            "now": degrees(sensor.value) if sensor else "",
        }
        return render(request, "chain/now.html", context)


def live_chart(place):
    """The piece above, for a form. ``again`` in chain.js keeps it up to date."""
    return format_html(
        '<turbo-frame id="now" src="{}" data-controller="again">Loading…</turbo-frame>',
        reverse("admin:chain_place_now", args=[place.pk]),
    )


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
        sensor = truck.worst_sensor
        return degrees(sensor.value) if sensor else ""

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


# Sensors and readings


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
    thread = Thread(
        target=exports.write, args=[job.key, readings, request.user.pk], daemon=True
    )
    transaction.on_commit(thread.start)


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


# Alarms


class NoteInline(admin.TabularInline):
    model = Note
    verbose_name = "note"
    fields = ["text", "photo", "author", "created"]
    readonly_fields = ["created", "author"]
    extra = 1
    # What was said stays.
    can_delete = False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("author")

    def has_change_permission(self, request, obj=None):
        return False


class MineFilter(admin.SimpleListFilter):
    title = "with"
    parameter_name = "with"

    def lookups(self, request, model_admin):
        return [("me", "You"), ("nobody", "Nobody")]

    def queryset(self, request, queryset):
        if self.value() == "me":
            return queryset.filter(person=request.user)
        if self.value() == "nobody":
            return queryset.filter(person=None)
        return queryset


class PersonField(forms.ModelChoiceField):
    def label_from_instance(self, person):
        about = [group.name for group in person.groups.all()]
        now = timezone.now()
        if any(duty.starts <= now < duty.ends for duty in person.duties.all()):
            about.append("on call now")
        return f"{person} ({', '.join(about)})" if about else str(person)


class HandOverForm(forms.Form):
    person = PersonField(User.objects.none(), label="To")
    text = forms.CharField(
        label="What they should know", widget=forms.Textarea(attrs={"rows": 3})
    )

    def __init__(self, *args, others, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["person"].queryset = others.prefetch_related("groups", "duties")


class CloseForm(forms.ModelForm):
    class Meta:
        model = Alarm
        fields = ["cause", "measures"]
        widgets = {"measures": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cause"].required = self.fields["measures"].required = True
        if self.instance.sensor_id:
            self.fields[
                "cause"
            ].help_text = "A faulty sensor is taken out of use. Its readings stay."

    def clean_cause(self):
        cause, alarm = self.cleaned_data["cause"], self.instance
        is_faulty = cause == Alarm.Cause.SENSOR
        if is_faulty and not alarm.sensor_id:
            raise ValidationError("This alarm isn’t from a sensor.")
        if alarm.ended is None and not is_faulty:
            what = alarm.get_kind_display().lower()
            raise ValidationError(
                f"It’s still going on ({what}). Close it once it’s back to normal."
            )
        return cause


@admin.register(Alarm)
class AlarmAdmin(admin.ModelAdmin):
    """
    An alarm is changed with buttons, and what happened is told in its notes.

    Technicians work on their own alarms and may take one that nobody has. Operators have the
    permission ``manage_alarm`` and may do that with everyone's. Anyone of them can add a note.
    """

    Media = LiveMedia
    icon = "bell"
    list_display = [
        "place",
        "site",
        "kind",
        "status",
        "person",
        "started",
        "lasted",
        "furthest",
    ]
    list_filter = [
        ("status", MultipleChoiceFilter),
        MineFilter,
        ("kind", MultipleChoiceFilter),
        ("place", WithinFilter),
        ("started", DateRangeFilter),
    ]
    list_select_related = ["place__range", "person", "sensor"]
    search_fields = ["place__name", "measures", "notes__text"]
    row_actions = ["take"]
    object_actions = ["take", "hand_over", "close", "reopen"]
    row_details = ["cause", "measures", NoteInline]
    inlines = [NoteInline]
    status_labels = {
        "kind": {
            Alarm.Kind.WARM: "danger",
            Alarm.Kind.COLD: "info",
            Alarm.Kind.DOOR: "warning",
            Alarm.Kind.SILENT: "neutral",
        },
        "status": {
            Alarm.Status.NEW: "danger",
            Alarm.Status.TAKEN: "warning",
            Alarm.Status.CLOSED: "success",
        },
    }
    readonly_fields = [
        "place",
        "sensor",
        "kind",
        "status",
        "person",
        "passes_on",
        "started",
        "ended",
        "worst_value",
        "cause",
        "measures",
        "closed",
        "temperatures",
        "where",
        "goods",
    ]

    def get_queryset(self, request):
        root = Substr(OuterRef("place__path"), 1, Place.steplen)
        site = Place.objects.filter(depth=1, path=root).values("name")[:1]
        return super().get_queryset(request).annotate(site=Subquery(site))

    def get_ordering(self, request):
        return [F("closed").desc(nulls_first=True), "-started"]

    def get_fieldsets(self, request, obj=None):
        facts = ["place", "where", "sensor", "kind", "worst_value", "started", "ended"]
        work = ["status", "person"]
        if obj and obj.status == Alarm.Status.NEW:
            work.append("passes_on")
        if obj and obj.status == Alarm.Status.CLOSED:
            work += ["cause", "measures", "closed"]
        return [
            (None, {"fields": work}),
            ("What happened", {"fields": facts}),
            ("The room", {"fields": ["temperatures", "goods"]}),
        ]

    @admin.display(description="Site")
    def site(self, alarm):
        return alarm.site

    @admin.display(description="Which is in")
    def where(self, alarm):
        return alarm.place.full_name.rpartition(" › ")[0]

    @admin.display(description="Goods in there now")
    def goods(self, alarm):
        return goods_in(alarm.place)

    @admin.display(description="Worst", ordering="worst")
    def furthest(self, alarm):
        return degrees(alarm.worst)

    @admin.display(description="Worst value")
    def worst_value(self, alarm):
        if alarm.worst is None:
            return None
        return f"{degrees(alarm.worst)}, allowed was {alarm.allowed}"

    @admin.display(description="Lasted")
    def lasted(self, alarm):
        if alarm.ended is None:
            return "Still going on"
        return timesince(alarm.started, alarm.ended)

    @admin.display(description="Temperatures")
    def temperatures(self, alarm):
        if alarm.status != Alarm.Status.CLOSED or alarm.ended is None:
            return live_chart(alarm.place)
        # What happened then says more than how warm it is today.
        around = timedelta(hours=1)
        lasted = alarm.ended - alarm.started + 2 * around
        chart = temperature_chart(
            "",
            [alarm.place],
            hours=lasted.total_seconds() / 3600,
            until=alarm.ended + around,
            points=min(36, max(12, int(lasted / timedelta(minutes=6)))),
            note="From an hour before to an hour after, in °C.",
        )
        return render_to_string("backroom/dashboard/chart.html", {"part": chart})

    # Who may do what

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        """
        All that can be changed in the form are notes. Whoever has handed an alarm over may
        still have something to say about it.
        """
        allowed = super().has_change_permission(request, obj)
        return allowed and (obj is None or obj.status != Alarm.Status.CLOSED)

    def has_work_permission(self, request, obj=None):
        if not self.has_change_permission(request, obj):
            return False
        if obj is None:
            return True
        is_theirs = obj.person_id == request.user.pk
        return is_theirs or self.may_manage(request) or obj.status == Alarm.Status.NEW

    def may_manage(self, request):
        return request.user.has_perm("chain.manage_alarm")

    def save_formset(self, request, form, formset, change):
        for row in formset.extra_forms:
            row.instance.author = request.user
        super().save_formset(request, form, formset, change)

    # Buttons

    def has_take_permission(self, request, obj=None):
        is_new = obj is None or obj.status == Alarm.Status.NEW
        return is_new and self.has_work_permission(request, obj)

    @action(description="Take", permissions=["take"])
    def take(self, request, alarm):
        # Two people may press this in the same moment. Only one of them changes a row here.
        new = Alarm.objects.filter(pk=alarm.pk, status=Alarm.Status.NEW)
        if not new.update(status=Alarm.Status.TAKEN):
            alarm.refresh_from_db()
            text = f"{alarm.person or 'Someone'} was faster and has “{alarm}” now."
            self.message_user(request, text, "WARNING")
            return
        alarm.status, alarm.person = Alarm.Status.TAKEN, request.user
        alarm.passes_on = None
        alarm.save()
        self.say(request, alarm, "Taken.")
        self.message_user(request, f"“{alarm}” is yours. Nobody else is asked now.")

    @action(description="Hand over", permissions=["work"])
    def hand_over(self, request, alarm):
        others = alarms.helpers().exclude(pk=alarm.person_id)
        form = HandOverForm(
            request.POST if "text" in request.POST else None, others=others
        )
        if not form.is_valid():
            return ask(
                request,
                f"Hand over: {alarm}",
                form,
                "Hand over",
                f"They have {alarms.ANSWER_WITHIN} minutes to take it. "
                "After that, the next person on call is asked.",
            )
        person, text = form.cleaned_data["person"], form.cleaned_data["text"]
        alarm.status = Alarm.Status.NEW
        alarms.ask(alarm, person, alarm.step, timezone.now(), "Handed over.")
        self.say(request, alarm, text)
        self.message_user(request, f"{person} has been asked to take “{alarm}”.")

    def has_close_permission(self, request, obj=None):
        is_taken = obj is None or obj.status == Alarm.Status.TAKEN
        return is_taken and self.has_work_permission(request, obj)

    @action(description="Close", permissions=["close"])
    def close(self, request, alarm):
        form = CloseForm(
            request.POST if "measures" in request.POST else None, instance=alarm
        )
        if not form.is_valid():
            intro = "Quality reads this, and so may the customer."
            return ask(request, f"Close: {alarm}", form, "Close the alarm", intro)
        alarm = form.save(commit=False)
        alarm.status, alarm.closed = Alarm.Status.CLOSED, timezone.now()
        alarm.save()
        self.say(
            request, alarm, f"Closed. {alarm.get_cause_display()}: {alarm.measures}"
        )
        if alarm.cause == Alarm.Cause.SENSOR:
            Sensor.objects.filter(pk=alarm.sensor_id).update(is_on=False)
            text = f"“{alarm.sensor}” is out of use now. Turn it on again once it’s replaced."
            self.message_user(request, text, "WARNING")
        self.message_user(request, f"“{alarm}” is closed.")

    def has_reopen_permission(self, request, obj=None):
        is_closed = obj is None or obj.status == Alarm.Status.CLOSED
        return is_closed and self.may_manage(request)

    @action(
        description="Reopen",
        permissions=["reopen"],
        confirm="Open this alarm again? It’s yours then.",
    )
    def reopen(self, request, alarm):
        alarm.status, alarm.person = Alarm.Status.TAKEN, request.user
        alarm.closed = None
        alarm.save()
        self.say(request, alarm, "Opened again.")

    def say(self, request, alarm, text):
        """In the notes, where people look, and in the history, which nobody can add to."""
        Note.objects.create(alarm=alarm, author=request.user, text=text)
        self.log_change(request, alarm, text)

    # Photos

    def get_urls(self):
        view = self.admin_site.admin_view(self.photo)
        return [
            path("photos/<path:name>", view, name="chain_alarm_photo"),
            *super().get_urls(),
        ]

    def photo(self, request, name):
        note = Note.objects.filter(photo=name).select_related("alarm").first()
        if note is None or not self.has_view_permission(request, note.alarm):
            raise Http404
        return FileResponse(note.photo.open())


@admin.register(Duty)
class DutyAdmin(admin.ModelAdmin):
    icon = "phone"
    list_display = ["person", "step", "phone", "starts", "ends"]
    list_filter = [("person", AutocompleteFilter), "step"]
    list_select_related = ["person"]
    autocomplete_fields = ["person"]
    radio_fields = {"step": admin.HORIZONTAL}
    fields = ["person", "step", ("starts", "ends")]
    date_hierarchy = "starts"

    def get_ordering(self, request):
        # Tonight's first, then the days to come. What's over is at the end.
        is_over = Case(When(ends__lte=timezone.now(), then=1), default=0)
        return [is_over, "starts", "step"]

    @admin.display(description="Phone")
    def phone(self, duty):
        return duty.person.phone

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "person":
            kwargs["queryset"] = alarms.helpers()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


# Goods and reports


def check_range(place, goods):
    if not place.range.fits(goods.range):
        raise ValidationError(
            f"It may be {place.range.limits} in {place}, "
            f"and these need {goods.range.limits}."
        )


class StayFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        for form in self.forms:
            if self.instance.range_id and form.is_valid() and form.has_changed():
                place = form.cleaned_data.get("place")
                if place and place.is_cooled:
                    check_range(place, self.instance)
        stays = sorted(
            (
                form.cleaned_data
                for form in self.forms
                if form.is_valid()
                and form.cleaned_data.get("arrived")
                and not form.cleaned_data.get("DELETE")
            ),
            key=lambda stay: stay["arrived"],
        )
        for before, after in zip(stays, stays[1:]):
            if before["left"] is None or before["left"] > after["arrived"]:
                raise ValidationError(
                    f"They can’t be in {after['place']} before they left "
                    f"{before['place']}."
                )


class StayInline(admin.TabularInline):
    model = Stay
    formset = StayFormSet
    verbose_name_plural = "where they’ve been"
    autocomplete_fields = ["place"]
    extra = 0
    can_delete = False


class HereFilter(admin.SimpleListFilter):
    title = "where"
    parameter_name = "where"

    def lookups(self, request, model_admin):
        return [("here", "With us"), ("gone", "Delivered"), ("never", "Never arrived")]

    def queryset(self, request, queryset):
        here = Stay.objects.filter(left=None).values("goods")
        if self.value() == "here":
            return queryset.filter(pk__in=here)
        if self.value() == "gone":
            return queryset.exclude(pk__in=here).exclude(stays=None).distinct()
        if self.value() == "never":
            return queryset.filter(stays=None)
        return queryset


class MoveForm(forms.Form):
    place = forms.ModelChoiceField(
        Place.objects.filter(kind__in=Place.COOLED).select_related("range"), label="To"
    )

    def __init__(self, *args, goods, **kwargs):
        super().__init__(*args, **kwargs)
        self.goods = goods
        field = self.fields["place"]
        if goods.here:
            field.queryset = field.queryset.exclude(pk=goods.here.place_id)
        field.label_from_instance = lambda place: f"{place} ({place.range.limits})"

    def clean_place(self):
        place = self.cleaned_data["place"]
        check_range(place, self.goods)
        return place


@admin.register(Goods)
class GoodsAdmin(admin.ModelAdmin):
    icon = "package"
    search_fields = ["product", "batch", "customer__name"]
    autocomplete_fields = ["customer"]
    inlines = [StayInline]
    actions = ["write_reports"]
    row_actions = ["move"]
    object_actions = ["move", "deliver"]
    row_details = ["chart", StayInline]
    status_labels = {"state": STATES}
    fields = ["customer", "product", ("batch", "boxes"), "range"]

    def get_queryset(self, request):
        goods = super().get_queryset(request).visible_to(request.user)
        return goods.select_related("customer", "range").prefetch_related(
            "stays__place__sensors"
        )

    def get_list_display(self, request):
        columns = ["product", "batch", "boxes", "where", "temperature", "state"]
        return columns if request.user.is_customer else ["customer", *columns]

    def get_list_display_links(self, request, list_display):
        return ["product"]

    def get_list_filter(self, request):
        filters = [HereFilter, "range"]
        # Customers: they may not know who else is one.
        return (
            filters
            if request.user.is_customer
            else [("customer", AutocompleteFilter), *filters]
        )

    def has_delete_permission(self, request, obj=None):
        allowed = super().has_delete_permission(request, obj)
        return allowed and (obj is None or not obj.stays.exists())

    @admin.display(description="Where", empty_value="–")
    def where(self, goods):
        if goods.here:
            return goods.here.place.name
        return "Delivered" if goods.stays.all() else None

    @admin.display(description="Now")
    def temperature(self, goods):
        return goods.temperature

    @admin.display(description="State")
    def state(self, goods):
        return goods.state_label

    def chart(self, goods):
        if not goods.here:
            return "They aren’t with us now."
        # Only since they arrived there. What was before is about someone else's goods.
        hours = (timezone.now() - goods.here.arrived).total_seconds() / 3600
        return temperature_chart(
            f"{goods.here.place.name}, in °C",
            [goods.here.place],
            hours=max(1, min(14 * 24, hours)),
            points=48,
            note=f"Since they arrived there. These need {goods.range.limits}.",
        )

    @action(description="Move", permissions=["change"])
    def move(self, request, goods):
        form = MoveForm(request.POST if "place" in request.POST else None, goods=goods)
        if not form.is_valid():
            return ask(request, f"Move {goods}", form, "Move", "They arrive there now.")
        now, place = timezone.now(), form.cleaned_data["place"]
        self.leave(goods, now)
        Stay.objects.create(goods=goods, place=place, arrived=now)
        self.log_change(request, goods, f"Moved to {place}.")
        self.message_user(request, f"{goods} is in {place} now.")

    def leave(self, goods, now):
        for stay in goods.stays.filter(left=None):
            stay.left = now
            stay.save(update_fields=["left"])

    def has_deliver_permission(self, request, obj=None):
        is_here = obj is None or obj.here is not None
        return is_here and self.has_change_permission(request, obj)

    @action(
        description="Delivered",
        permissions=["deliver"],
        confirm="Have these been handed to the customer?",
    )
    def deliver(self, request, goods):
        self.leave(goods, timezone.now())
        self.log_change(request, goods, "Delivered.")
        self.message_user(request, f"{goods} is delivered.")

    def has_write_permission(self, request, obj=None):
        return request.user.has_perm("chain.add_report")

    @admin.action(description="Write reports", permissions=["write"])
    def write_reports(self, request, queryset):
        keys = list(queryset.values_list("pk", flat=True))
        job = progress.start(request, "Writing reports", total=len(keys))
        thread = Thread(target=reports.draft_many, args=[job.key, keys], daemon=True)
        transaction.on_commit(thread.start)


class ReportForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Neither is in the form of those who only read it.
        if self.instance._state.adding:
            for name in ("since", "until"):
                self.fields[name].required = False
            self.fields["until"].help_text = "Leave both empty for the whole time."
        if "remarks" in self.fields:
            self.fields[
                "remarks"
            ].help_text = "The customer reads this. Say why, if something was outside."

    def clean(self):
        data = super().clean()
        goods = data.get("goods")
        whole = goods and reports.whole_time(goods)
        if goods and not whole:
            self.add_error("goods", "They never arrived, so nothing was measured.")
        if self.errors:
            return data
        since = data["since"] = data.get("since") or whole[0]
        until = data["until"] = data.get("until") or whole[1]
        if since < whole[0]:
            self.add_error("since", f"They arrived on {reports.moment(whole[0])}.")
        if goods.here is None and until > whole[1]:
            self.add_error("until", f"They left on {reports.moment(whole[1])}.")
        if since and until and until <= since:
            self.add_error("until", "This has to be after the start.")
        if until and until > timezone.now():
            self.add_error("until", "Nobody knows yet how warm it will be.")
        if self.errors:
            return data
        if not self.instance.contents or {"since", "until", "goods"} & set(
            self.changed_data
        ):
            self.instance.contents = reports.measure(goods, since, until)
        problem = reports.objection(
            self.instance.contents, data.get("verdict"), data.get("remarks")
        )
        if problem:
            self.add_error(*problem)
        return data


class SignedFilter(admin.SimpleListFilter):
    title = "signature"
    parameter_name = "signature"

    def lookups(self, request, model_admin):
        return [("yes", "Signed"), ("no", "Still to be signed")]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.exclude(signed=None)
        if self.value() == "no":
            return queryset.filter(signed=None)
        return queryset


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    form = ReportForm
    icon = "file-text"
    list_display = ["goods", "period", "found", "verdict", "signature"]
    list_select_related = ["goods__range", "signed_by"]
    search_fields = ["goods__product", "goods__batch"]
    autocomplete_fields = ["goods"]
    radio_fields = {"verdict": admin.VERTICAL}
    object_actions = ["sign", "export", "correct"]
    status_labels = {
        "verdict": {
            Report.Verdict.KEPT: "success",
            Report.Verdict.USABLE: "warning",
            Report.Verdict.SPOILED: "danger",
        }.get,
        "signature": lambda text: None if text else "neutral",
    }

    def get_queryset(self, request):
        newer = Report.objects.filter(replaces=OuterRef("pk")).exclude(signed=None)
        found = super().get_queryset(request).visible_to(request.user)
        return found.annotate(replaced_by=Subquery(newer.values("pk")[:1]))

    def get_list_filter(self, request):
        filters = [("verdict", MultipleChoiceFilter), ("signed", DateRangeFilter)]
        return filters if request.user.is_customer else [SignedFilter, *filters]

    def get_fieldsets(self, request, obj=None):
        about = ["goods", ("since", "until")]
        if obj is None:
            return [(None, {"fields": about})]
        result = ["verdict", "remarks"]
        if obj.replaces_id or obj.replaced_by:
            about.append("replacement")
        if obj.signed:
            result += ["signature", "untouched"]
        return [
            (None, {"fields": about}),
            ("What was measured", {"fields": ["measured"]}),
            ("Result", {"fields": result}),
        ]

    readonly_fields = ["measured", "signature", "untouched", "replacement"]

    def has_change_permission(self, request, obj=None):
        allowed = super().has_change_permission(request, obj)
        return allowed and not (obj and obj.signed)

    def has_delete_permission(self, request, obj=None):
        allowed = super().has_delete_permission(request, obj)
        return allowed and not (obj and obj.signed)

    def response_add(self, request, obj, post_url_continue=None):
        if {"_addanother", "_continue", "_popup"} & set(request.POST):
            return super().response_add(request, obj, post_url_continue)
        # To read it. Its result is still missing.
        self.message_user(request, "Written. Read it, and choose a result.", "SUCCESS")
        return redirect("admin:chain_report_change", obj.pk)

    @admin.display(description="Period", ordering="since")
    def period(self, report):
        since, until = map(timezone.localtime, (report.since, report.until))
        return f"{since:%d/%m/%Y} to {until:%d/%m/%Y}"

    @admin.display(description="Measured")
    def found(self, report):
        return reports.summary(report.contents)

    @admin.display(description="Signed", ordering="signed", empty_value="Not yet")
    def signature(self, report):
        if not report.signed:
            return None
        when = timezone.localtime(report.signed)
        return f"{report.signed_by}, {when:%d/%m/%Y %H:%M}"

    @admin.display(description="Other reports")
    def replacement(self, report):
        found = []
        if report.replaced_by:
            found.append((report.replaced_by, "This is out of date. It’s replaced by"))
        if report.replaces_id:
            found.append((report.replaces_id, "This one replaces"))
        lines = [
            (text, reverse("admin:chain_report_change", args=[pk]), pk)
            for pk, text in found
        ]
        return format_html_join("", '<div>{} <a href="{}">report {}</a>.</div>', lines)

    @admin.display(description="Seal")
    def untouched(self, report):
        if report.is_untouched:
            return "Nothing has changed since it was signed."
        return "Something was changed after it was signed. Don’t rely on it."

    @admin.display(description="Temperatures")
    def measured(self, report):
        return render_measured(report)

    def has_sign_permission(self, request, obj=None):
        may_sign = request.user.has_perm("chain.sign_report")
        return may_sign and (obj is None or obj.signed is None)

    @action(
        description="Sign",
        permissions=["sign"],
        confirm="Sign this report? Nobody can change it afterwards, and the customer can read it.",
    )
    def sign(self, request, report):
        if not report.verdict:
            self.message_user(request, "Choose a result and save it first.", "ERROR")
            return
        # Someone may have moved the goods, or closed an alarm, since it was written.
        found = reports.measure(report.goods, report.since, report.until)
        if found != report.contents:
            report.contents, report.verdict = found, ""
            report.save()
            text = "Not signed: the figures or alarms are different now. They’re up to date"
            text += " here, so read them again and choose the result again."
            self.message_user(request, text, "ERROR")
            return
        report.sign(request.user)
        self.log_change(request, report, "Signed.")
        self.message_user(request, "Signed. The customer can read it now.")

    def has_correct_permission(self, request, obj=None):
        is_signed = obj is None or (obj.signed and not obj.replaced_by)
        return is_signed and request.user.has_perm("chain.sign_report")

    @action(description="Correct", permissions=["correct"])
    def correct(self, request, report):
        """The signed one stays. A new one takes its place as soon as it's signed, too."""
        new = report.replacements.filter(signed=None).first()
        if new is None:
            new = reports.draft(report.goods, report.since, report.until)
            new.replaces, new.remarks = report, report.remarks
            new.save()
            self.log_change(request, report, f"To be replaced by report {new.pk}.")
        text = f"Report {report.pk} stays as it is until you sign this one."
        self.message_user(request, text)
        return redirect("admin:chain_report_change", new.pk)

    def has_export_permission(self, request, obj=None):
        return request.user.has_perm("chain.view_reading")

    @action(description="Export the readings", permissions=["export"])
    def export(self, request, report):
        start_export(request, reports.readings(report))

    def get_object_links(self, request, obj):
        links = super().get_object_links(request, obj)
        return [
            *links,
            ("To print", reverse("admin:chain_report_print", args=[obj.pk])),
        ]

    def get_urls(self):
        view = self.admin_site.admin_view(self.print_view)
        return [
            path("<int:pk>/print/", view, name="chain_report_print"),
            *super().get_urls(),
        ]

    def print_view(self, request, pk):
        report = get_object_or_404(self.get_queryset(request), pk=pk)
        if not self.has_view_permission(request, report):
            raise PermissionDenied
        context = {
            "title": str(report),
            "report": report,
            "measured": render_measured(report),
            "signature": self.signature(report),
            "seal": self.untouched(report) if report.signed else "",
        }
        return TemplateResponse(request, "chain/report.html", context)


def render_measured(report):
    found = report.contents
    if not found:
        return ""
    lines = found["chart"]
    chart = Chart(
        "",
        labels=lines["labels"],
        series={
            "Highest": lines["highest"],
            "Lowest": lines["lowest"],
            "Allowed at most": [found["limits"][1]] * len(lines["labels"]),
            "Allowed at least": [found["limits"][0]] * len(lines["labels"]),
        },
        note=f"In °C. Allowed is {found['allowed']}.",
    )
    context = {"found": found, "part": chart, "summary": reports.summary(found)}
    return render_to_string("chain/measured.html", context)


# People


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    icon = "building-2"
    list_display = ["name", "contact", "phone", "batches"]
    search_fields = ["name", "contact"]

    def get_queryset(self, request):
        here = Q(goods__stays__left=None, goods__stays__isnull=False)
        count = Count("goods", filter=here, distinct=True)
        return super().get_queryset(request).annotate(batches=count)

    @admin.display(description="Batches with us", ordering="batches")
    def batches(self, customer):
        return customer.batches


@admin.register(User)
class PersonAdmin(UserAdmin):
    list_display = ["username", "first_name", "last_name", "phone", "role", "is_active"]
    list_filter = [("customer", AutocompleteFilter), "groups", "is_active"]
    search_fields = ["username", "first_name", "last_name"]
    autocomplete_fields = ["customer"]
    fieldsets = [
        *UserAdmin.fieldsets[:2],
        ("At work", {"fields": ["phone", "customer"]}),
        *UserAdmin.fieldsets[2:],
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("groups")

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        person = form.instance
        has_role = "groups" in form.changed_data and person.groups.exists()
        if has_role and not person.is_staff:
            person.is_staff = True
            person.save(update_fields=["is_staff"])
            text = f"{person} can log in here now, because they have a role."
            self.message_user(request, text)

    @admin.display(description="Role")
    def role(self, person):
        if person.is_superuser:
            return "Administrator"
        return ", ".join(group.name for group in person.groups.all())

    def get_fieldsets(self, request, obj=None):
        if request.user.is_superuser or obj is None:
            return super().get_fieldsets(request, obj)
        # Colleagues only need to know who someone is and how to reach them.
        return [(None, {"fields": ["username", "first_name", "last_name", "phone"]})]
