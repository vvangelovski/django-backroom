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


def whereabouts(goods, since, until):
    """``(place, start, end)`` for each place in that time."""
    stays = goods.stays.filter(arrived__lt=until).filter(
        Q(left=None) | Q(left__gt=since)
    )
    return [
        (stay.place, max(stay.arrived, since), min(stay.left or until, until))
        for stay in stays.select_related("place")
    ]


def readings(report):
    """All that a report is based on."""
    found = Q(pk=None)
    for place, start, end in whereabouts(report.goods, report.since, report.until):
        found |= Q(sensor__place=place, at__gte=start, at__lt=end)
    return Reading.objects.filter(found)


def objection(contents, verdict, remarks):
    """``(field, why)`` if this verdict doesn't go with the figures, or nothing."""
    minutes, is_measured = contents["minutes_outside"], contents["highest"] is not None
    if verdict == Report.Verdict.KEPT:
        if minutes:
            return "verdict", f"They were outside their range for {minutes} minutes."
        if not is_measured:
            return "verdict", "There are no readings to say so."
    if verdict == Report.Verdict.USABLE and is_measured and not minutes:
        return "verdict", "They were never outside their range."
    if verdict and verdict != Report.Verdict.KEPT and not remarks:
        return "remarks", "Say why. The customer will ask."
    return None


def whole_time(goods):
    """From when to when they were here, or nothing. In minutes, like the form."""
    stays = list(goods.stays.all())
    if not stays:
        return None
    whole = stays[0].arrived, stays[-1].left or timezone.now()
    return tuple(when.replace(second=0, microsecond=0) for when in whole)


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
    gap, last = timedelta(), since
    alarms = []
    for place, start, end in whereabouts(goods, since, until):
        # Between two places nobody measured anything either.
        gap, last = max(gap, start - last), end
        most, sensors = 0, []
        found = Reading.objects.filter(sensor__place=place, at__gte=start, at__lt=end)
        for sensor in Sensor.objects.filter(place=place):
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
                "place": place.name,
                "from": moment(start),
                "to": moment(end),
                "minutes": most,
                "sensors": ", ".join(sensors),
            }
        )
        during = Alarm.objects.filter(place=place, started__lt=end).filter(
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
    gap = max(gap, until - last)
    return {
        "customer": goods.customer.name,
        "goods": str(goods),
        "boxes": goods.boxes,
        "allowed": goods.range.limits,
        "limits": [float(goods.range.lowest), float(goods.range.highest)],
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
    whole = whole_time(goods)
    if whole is None:
        return None
    since, until = since or whole[0], until or whole[1]
    report = Report(goods=goods, since=since, until=until)
    report.contents = measure(goods, since, until)
    report.save()
    return report


def is_covered(goods):
    """Whether there's a draft already, or a signed one about all of the time."""
    found = goods.reports.filter(signed=None)
    whole = whole_time(goods)
    if whole and not goods.here:
        found |= goods.reports.filter(since__lte=whole[0], until__gte=whole[1])
    return found.exists()


def draft_many(job_key, keys):
    """For ``GoodsAdmin.write_reports()``, in a thread."""
    try:
        with progress.resume(job_key) as job:
            made, without, done = [], 0, 0
            for goods in job.track(Goods.objects.filter(pk__in=keys)):
                job.say(str(goods))
                if is_covered(goods):
                    done += 1
                    continue
                with transaction.atomic():
                    report = draft(goods)
                if report:
                    made.append(str(report.pk))
                else:
                    without += 1
            text = f"{len(made)} written. They still have to be signed."
            if without:
                text += f" {without} never arrived anywhere, so there’s nothing to say."
            if done:
                text += f" {done} left out, because there’s already a report."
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
