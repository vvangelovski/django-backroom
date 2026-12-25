"""How warm goods were, from the readings of every place they've been in."""

from datetime import timedelta

from django.db import connection, transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from backroom import progress

from .models import Alarm, Goods, Reading, Report, Sensor, degrees

# Without a reading for longer than this, nobody can say how warm it was.
GAP = timedelta(minutes=30)
# A line with more points than this can't be read.
POINTS = 60


def moment(when):
    return date_format(timezone.localtime(when), "j M, H:i")


def measure(goods, since, until):
    """
    What goes into a report, in plain JSON.

    Minutes outside are counted for each sensor by itself, and the sensor with the most counts.
    Somebody's boxes stood right there.
    """
    step = (until - since) / POINTS
    points = [[None, None] for _number in range(POINTS)]
    places, lowest, highest = [], None, None
    minutes = 0
    gap = timedelta()
    alarms = []
    stays = goods.stays.filter(arrived__lt=until).filter(
        Q(left=None) | Q(left__gt=since)
    )
    for stay in stays.select_related("place"):
        start, end = max(stay.arrived, since), min(stay.left or until, until)
        most, sensors = 0, []
        found = Reading.objects.filter(
            sensor__place=stay.place, at__gte=start, at__lt=end
        )
        for sensor in Sensor.objects.filter(place=stay.place):
            before, was_outside, outside = start, False, timedelta()
            count = 0
            rows = found.filter(sensor=sensor).order_by("at").values_list("at", "value")
            for at, value in rows.iterator():
                count += 1
                gap = max(gap, at - before)
                if was_outside:
                    outside += min(at - before, GAP)
                before, was_outside = at, not goods.range.holds(value)
                lowest = value if lowest is None else min(lowest, value)
                highest = value if highest is None else max(highest, value)
                point = points[min(int((at - since) / step), POINTS - 1)]
                point[0] = value if point[0] is None else min(point[0], value)
                point[1] = value if point[1] is None else max(point[1], value)
            if not count:
                continue
            gap = max(gap, end - before)
            if was_outside:
                outside += min(end - before, GAP)
            most = max(most, round(outside.total_seconds() / 60))
            sensors.append(f"{sensor.name} ({sensor.serial})")
        if not sensors:
            gap = max(gap, end - start)
        minutes += most
        places.append(
            {
                "place": stay.place.name,
                "from": moment(start),
                "to": moment(end),
                "minutes": most,
                "sensors": ", ".join(sensors),
            }
        )
        during = Alarm.objects.filter(place=stay.place, started__lt=end).filter(
            Q(ended=None) | Q(ended__gt=start)
        )
        alarms += [
            {
                "what": str(alarm),
                "from": moment(alarm.started),
                "to": moment(alarm.ended) if alarm.ended else "",
                "cause": alarm.get_cause_display(),
                "measures": alarm.measures,
            }
            for alarm in during.order_by("started")
        ]
    return {
        "customer": goods.customer.name,
        "goods": str(goods),
        "boxes": goods.boxes,
        "allowed": goods.range.limits,
        "lowest": None if lowest is None else float(lowest),
        "highest": None if highest is None else float(highest),
        "minutes_outside": minutes,
        "longest_gap": round(gap.total_seconds() / 60),
        "places": places,
        "alarms": alarms,
        "chart": {
            "labels": [moment(since + step * number) for number in range(POINTS)],
            "lowest": [None if low is None else float(low) for low, _high in points],
            "highest": [None if high is None else float(high) for _low, high in points],
        },
    }


def draft(goods, since=None, until=None):
    """A report about the whole time they've been here, or a part of it."""
    stays = list(goods.stays.all())
    if not stays:
        return None
    last = stays[-1]
    since = since or stays[0].arrived
    until = until or last.left or timezone.now()
    report = Report(goods=goods, since=since, until=until)
    report.contents = measure(goods, since, until)
    report.save()
    return report


def draft_many(job_key, keys):
    """For ``GoodsAdmin.write_reports()``, in a thread."""
    try:
        with progress.resume(job_key) as job:
            made, without = [], 0
            for goods in job.track(Goods.objects.filter(pk__in=keys)):
                job.say(str(goods))
                with transaction.atomic():
                    report = draft(goods)
                if report:
                    made.append(str(report.pk))
                else:
                    without += 1
            text = f"{len(made)} written. They still have to be signed."
            if without:
                text += f" {without} never arrived anywhere, so there’s nothing to say."
            url = ""
            if made:
                address = reverse("admin:chain_report_changelist")
                url = f"{address}?id__in={','.join(made)}"
            job.finish(text, url=url)
    finally:
        # Django only closes those of requests.
        connection.close()


def summary(contents):
    """One line about the figures, for lists and forms."""
    if contents.get("highest") is None:
        return "No readings"
    text = f"{degrees(contents['lowest'])} to {degrees(contents['highest'])}"
    if contents["minutes_outside"]:
        text += f", outside for {contents['minutes_outside']} minutes"
    return text
