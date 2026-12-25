"""The home page: the control room, or for customers how their goods are."""

from django.db.models import Count
from django.urls import reverse
from django.utils import timezone

from backroom.dashboard import Number, Table

from .charts import Board, temperature_chart
from .models import Alarm, Duty, Goods, Place, Range, Report, State

# A chart can't have more lines than this.
MOST = 8


def home(request):
    if request.user.is_customer:
        return for_customers(request)
    if not request.user.has_perm("chain.view_alarm"):
        return []
    return control_room(request)


def change_url(obj, name=None):
    name = name or obj._meta.model_name
    return reverse(f"admin:chain_{name}_change", args=[obj.pk])


def control_room(request):
    address = reverse("admin:chain_alarm_changelist")
    alarms = Alarm.objects.unsolved()
    counts = dict(alarms.order_by().values_list("status").annotate(count=Count("pk")))
    places = list(
        Place.objects.filter(kind__in=Place.COOLED)
        .select_related("range")
        .prefetch_related("sensors")
    )
    outside = [place for place in places if place.state != State.GOOD]
    names = ", ".join(place.name for place in outside[:3])
    parts = [
        Number(
            "Alarms nobody has taken",
            counts.get(Alarm.Status.NEW, 0),
            url=f"{address}?status__in={Alarm.Status.NEW}",
        ),
        Number(
            "Alarms being looked at",
            counts.get(Alarm.Status.TAKEN, 0),
            url=f"{address}?status__in={Alarm.Status.TAKEN}",
        ),
        Number(
            "Outside their range now",
            len(outside),
            note=names + ("…" if len(outside) > 3 else ""),
        ),
        open_alarms(alarms, address),
        on_call(),
        Board(places),
    ]
    for limits in Range.objects.all():
        for kind, title in ((Place.Kind.ROOM, "Rooms"), (Place.Kind.TRUCK, "Trucks")):
            chosen = [p for p in places if p.range_id == limits.pk and p.kind == kind]
            if chosen:
                parts.append(
                    temperature_chart(
                        f"{title}: {limits.name.lower()}",
                        chosen[:MOST],
                        note=f"In °C, the last 3 hours. Allowed is {limits.limits}.",
                    )
                )
    return parts


def open_alarms(alarms, address):
    found = alarms.select_related("place", "person").order_by("-status", "started")
    # "taken" comes after "new" in the alphabet, and those nobody has taken come first.
    found = sorted(found, key=lambda alarm: alarm.status != Alarm.Status.NEW)
    sites = Place.site_names()
    return Table(
        "Open alarms",
        ["Where", "What", "Since", "With"],
        [
            [
                (
                    f"{alarm.place}, {sites.get(alarm.place.root_path, '')}",
                    change_url(alarm),
                ),
                alarm.get_kind_display()
                + ("" if alarm.ended is None else ", normal again"),
                clock(alarm.started),
                f"{alarm.person or 'Nobody'}"
                + (" (asked)" if alarm.status == Alarm.Status.NEW else ""),
            ]
            for alarm in found[:10]
        ],
        empty="Nothing. Everything is as cold as it should be.",
        url=f"{address}?status__in={Alarm.Status.NEW},{Alarm.Status.TAKEN}",
    )


def clock(when):
    """A time that doesn't change each minute, or the table would be drawn again."""
    when = timezone.localtime(when)
    is_today = when.date() == timezone.localdate()
    return f"{when:%H:%M}" if is_today else f"{when:%d/%m %H:%M}"


def on_call():
    now = timezone.now()
    duties = Duty.objects.filter(starts__lte=now, ends__gt=now)
    return Table(
        "On call now",
        ["Asked", "Who", "Phone", "Until"],
        [
            [
                duty.get_step_display(),
                duty.person,
                (duty.person.phone, f"tel:{duty.person.phone.replace(' ', '')}"),
                clock(duty.ends),
            ]
            for duty in duties.select_related("person").order_by("step")
        ],
        empty="Nobody. An alarm would reach no one.",
        url=reverse("admin:chain_duty_changelist"),
    )


def for_customers(request):
    goods = (
        Goods.objects.visible_to(request.user)
        .select_related("range")
        .prefetch_related("stays__place__sensors")
    )
    here = [item for item in goods if item.here]
    reports = Report.objects.visible_to(request.user).select_related("goods")
    outside = [item for item in here if item.state != State.GOOD]
    return [
        Number(
            "Batches with us", len(here), url=reverse("admin:chain_goods_changelist")
        ),
        Number("Not at the right temperature now", len(outside)),
        Number(
            "Reports", reports.count(), url=reverse("admin:chain_report_changelist")
        ),
        Table(
            "Your goods",
            ["Goods", "Boxes", "Where", "Now", "Allowed"],
            [
                [
                    (item, change_url(item)),
                    item.boxes,
                    item.here.place.name,
                    item.temperature,
                    item.range.limits,
                ]
                for item in here[:10]
            ],
            empty="Nothing is with us right now.",
        ),
        Table(
            "Newest reports",
            ["Report", "Result"],
            [
                [(report, change_url(report)), report.get_verdict_display()]
                for report in reports[:6]
            ],
            empty="None yet.",
        ),
    ]
