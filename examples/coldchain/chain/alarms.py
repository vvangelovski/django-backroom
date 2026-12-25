"""
From readings to alarms, and from one person to the next.

A gateway for real sensors would call ``record()``, and a timer ``watch()`` once a minute.
Here ``manage.py simulate`` does both.
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from backroom.live import changed

from .models import (
    Alarm,
    Duty,
    Note,
    Place,
    Reading,
    Sensor,
    State,
    User,
    degrees,
)

logger = logging.getLogger("chain")

# Minutes.
DOOR_PATIENCE = 5
# How long someone has to take an alarm before the next person is asked.
ANSWER_WITHIN = 10


def record(values, at=None, store=True):
    """
    Take in what sensors say, as ``{sensor: value}``.

    With ``store=False`` it's shown and watched, but not kept. Every few seconds would be more
    than anyone needs later.
    """
    at = at or timezone.now()
    readings = []
    for sensor, value in values.items():
        is_outside = not sensor.place.range.holds(value)
        sensor.value, sensor.seen = value, at
        if not is_outside:
            sensor.outside_since = None
        elif sensor.outside_since is None:
            sensor.outside_since = at
        readings.append(
            Reading(sensor=sensor, at=at, value=value, is_outside=is_outside)
        )
    if store:
        Reading.objects.bulk_create(readings)
    Sensor.objects.bulk_update(values, ["value", "seen", "outside_since"])
    # Neither of the two sends word to open pages by itself.
    changed(Sensor)
    changed(Place)


@transaction.atomic
def watch(now=None):
    """Start and end alarms, and pass on those that nobody has taken."""
    now = now or timezone.now()
    places = Place.objects.filter(kind__in=Place.COOLED).select_related("range")
    for place in places.prefetch_related("sensors"):
        sensors = [sensor for sensor in place.sensors.all() if sensor.is_on]
        for sensor in sensors:
            is_silent = not sensor.is_heard(now)
            settle(place, sensor, Alarm.Kind.SILENT, is_silent, now, since=sensor.seen)
        # One for the whole room, or everyone would be asked once for each sensor.
        heard = [s for s in sensors if s.is_heard(now)]
        kinds = [(Alarm.Kind.WARM, State.WARM), (Alarm.Kind.COLD, State.COLD)]
        # Without a word from any of them, nobody knows whether it's back to normal.
        for kind, state in kinds if heard else []:
            outside = [s for s in heard if State.of(s.value, place.range) == state]
            find = max if kind == Alarm.Kind.WARM else min
            worst = find(outside, key=lambda s: s.value, default=None)
            began = [s.outside_since for s in outside if s.outside_since]
            patience = timedelta(minutes=place.range.patience)
            since = min(began, default=now)
            is_late = now - since >= patience
            settle(place, worst, kind, bool(outside), now, is_late, since)
        since = place.door_open_since
        waited = since and now - since >= timedelta(minutes=DOOR_PATIENCE)
        settle(place, None, Alarm.Kind.DOOR, bool(since), now, waited, since)
    for alarm in Alarm.objects.filter(status=Alarm.Status.NEW, passes_on__lte=now):
        pass_on(alarm, now)


def settle(place, sensor, kind, is_so, now, has_lasted=True, since=None):
    """Make the alarm of this kind fit what's going on, which began at ``since``."""
    found = Alarm.objects.unsolved().filter(place=place, kind=kind)
    if kind == Alarm.Kind.SILENT:
        found = found.filter(sensor=sensor)
    alarm = found.first()
    if alarm is None:
        if is_so and has_lasted:
            start(place, sensor, kind, now, since)
        return
    if not is_so and alarm.ended is None:
        alarm.ended = now
        alarm.save(update_fields=["ended"])
        say(alarm, "Back to normal.", now)
    elif is_so and alarm.ended is not None and has_lasted:
        # Nobody has closed it yet, so it's the same story.
        alarm.ended = None
        alarm.save(update_fields=["ended"])
        say(alarm, f"{alarm.get_kind_display()} again.", now)
    if is_so and kind in (Alarm.Kind.WARM, Alarm.Kind.COLD):
        worse = max if kind == Alarm.Kind.WARM else min
        worst = worse(sensor.value, alarm.worst)
        if worst != alarm.worst:
            alarm.worst = worst
            alarm.save(update_fields=["worst"])


def start(place, sensor, kind, now, since=None):
    has_worst = kind in (Alarm.Kind.WARM, Alarm.Kind.COLD)
    alarm = Alarm(
        place=place,
        sensor=sensor,
        kind=kind,
        started=since or now,
        allowed=place.range.limits if has_worst else "",
        worst=sensor.value if has_worst else None,
    )
    text = alarm.get_kind_display()
    if has_worst:
        text += f": {degrees(sensor.value)}, allowed is {place.range.limits}"
    ask(alarm, on_call(1, now), 1, now, f"{text}.")


def on_call(step, now):
    duties = Duty.objects.filter(step=step, starts__lte=now, ends__gt=now)
    duty = duties.select_related("person").first()
    return duty.person if duty else None


def pass_on(alarm, now):
    for step in range(alarm.step + 1, Duty.Step.LAST + 1):
        if person := on_call(step, now):
            late = f"No answer from {alarm.person} for {ANSWER_WITHIN} minutes."
            ask(alarm, person, step, now, late if alarm.person else "")
            return
    alarm.passes_on = None
    alarm.save(update_fields=["passes_on"])
    say(alarm, "There’s nobody else to ask.", now)


def ask(alarm, person, step, now, text):
    alarm.person, alarm.step = person, step
    alarm.passes_on = now + timedelta(minutes=ANSWER_WITHIN)
    alarm.save()
    whom = f"Asked {person}." if person else "Nobody is on call."
    say(alarm, f"{text} {whom}".strip(), now)
    if person:
        # The place for a text message or a call.
        logger.info("To %s, %s: %s", person, person.phone, alarm)


def say(alarm, text, now=None):
    Note.objects.create(alarm=alarm, text=text, created=now or timezone.now())


def helpers():
    """Those who can be given an alarm."""
    people = User.objects.filter(is_active=True, customer=None)
    return people.filter(groups__permissions__codename="change_alarm").distinct()
