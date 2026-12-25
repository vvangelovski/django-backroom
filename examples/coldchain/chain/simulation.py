"""
Stands in for the real thing: rooms that hold their temperature more or less, doors that
someone forgets, cooling that breaks down, and trucks on the road.
"""

import math
import random
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from backroom.live import changed

from .alarms import record, watch
from .models import Place, Reading, Sensor, Trip, Truck

# The roads between the sites, roughly, as latitude and longitude.
ROADS = [
    # Skopje to Thessaloniki
    [(41.98, 21.47), (41.72, 21.78), (41.48, 22.09), (41.14, 22.50), (40.67, 22.90)],
    # Skopje to Belgrade
    [
        (41.98, 21.47),
        (42.14, 21.72),
        (42.55, 21.90),
        (43.00, 21.95),
        (43.32, 21.90),
        (43.86, 21.41),
        (44.80, 20.42),
    ],
]
KM_AN_HOUR = 70


def normal(limits, when, seed):
    """How warm it is without trouble: about the middle, a little warmer in the afternoon."""
    lowest, highest = float(limits.lowest), float(limits.highest)
    swing = (highest - lowest) / 10
    hour = when.hour + when.minute / 60
    quick = math.sin(when.timestamp() / 1500 + seed)
    return (lowest + highest) / 2 + swing * (
        math.sin((hour - 9) / 24 * math.tau) + quick
    )


def past(sensor, since, until, every, spells=()):
    """
    Readings for a time that's over. ``spells`` are times when something went wrong, as
    ``(start, end, degrees)``.
    """
    limits = sensor.place.range
    noise = random.Random(sensor.serial)
    when = since
    while when <= until:
        value = normal(limits, when, sensor.pk) + noise.uniform(-0.2, 0.2)
        for start, end, more in spells:
            if start <= when <= end:
                # Up slowly, and down again.
                part = (when - start) / (end - start)
                value += more * math.sin(part * math.pi)
        value = Decimal(value).quantize(Decimal("0.1"))
        yield Reading(
            sensor=sensor, at=when, value=value, is_outside=not limits.holds(value)
        )
        when += every


def catch_up(every=timedelta(minutes=5), now=None):
    """Fill in the time since the last reading, or every sensor would seem to be broken."""
    now = now or timezone.now()
    for sensor in Sensor.objects.filter(is_on=True).select_related("place__range"):
        if not sensor.seen or now - sensor.seen <= every:
            continue
        readings = list(past(sensor, sensor.seen + every, now, every))
        Reading.objects.bulk_create(readings, batch_size=2000)
        last = readings[-1]
        sensor.value, sensor.seen, sensor.outside_since = last.value, last.at, None
        sensor.save(update_fields=["value", "seen", "outside_since"])


class Simulation:
    def __init__(self, speed=20, seed=None):
        self.speed = speed
        self.chance = random.Random(seed)
        self.values = {}
        self.broken = {}
        self.now = timezone.now()

    def break_down(self, place, minutes=15):
        self.broken[place.pk] = self.now + timedelta(minutes=minutes)

    def step(self, seconds, now=None, store=True):
        """Let some time pass. Returns what's worth telling."""
        self.now = now or timezone.now()
        events = []
        places = Place.objects.filter(kind__in=Place.COOLED).select_related("range")
        for place in places:
            events += self.doors(place, seconds)
            if self.happens(seconds, hours=6) and place.pk not in self.broken:
                self.break_down(place)
                events.append(f"The cooling of {place} has broken down.")
            if self.now > self.broken.get(place.pk, self.now):
                del self.broken[place.pk]
                events.append(f"{place} is cooling again.")
        record(self.warm(seconds), self.now, store)
        watch(self.now)
        self.drive(seconds)
        return events

    def happens(self, seconds, hours):
        """Something that comes about once in so many hours, for each place."""
        return self.chance.random() < seconds / (hours * 3600)

    def doors(self, place, seconds):
        if place.door_open_since is None:
            if not self.happens(seconds, hours=1.5):
                return []
            place.door_open_since = self.now
            text = f"Someone opened the door of {place}."
        else:
            # Most are closed again within two minutes, and some are forgotten.
            if not self.happens(seconds, hours=0.05):
                return []
            place.door_open_since = None
            text = f"The door of {place} is closed."
        place.save(update_fields=["door_open_since"])
        return [text]

    def warm(self, seconds):
        found = {}
        for sensor in Sensor.objects.filter(is_on=True).select_related("place__range"):
            place = sensor.place
            goal = normal(place.range, self.now, sensor.pk)
            if place.pk in self.broken:
                goal += 12
            elif place.door_open_since:
                goal += 5
            value = self.values.get(sensor.pk, sensor.value)
            value = goal if value is None else float(value)
            # Half of the way there in three minutes.
            value += (goal - value) * (1 - 0.5 ** (seconds / 180))
            self.values[sensor.pk] = value
            shown = value + self.chance.uniform(-0.1, 0.1)
            found[sensor] = Decimal(shown).quantize(Decimal("0.1"))
        return found

    def drive(self, seconds):
        far = KM_AN_HOUR * self.speed * seconds / 3600
        under_way = Trip.objects.filter(arrived=None).select_related(
            "truck", "origin", "destination"
        )
        busy = set()
        for trip in under_way:
            busy.add(trip.truck_id)
            goal = trip.destination
            if None in (goal.latitude, goal.longitude, trip.truck.latitude):
                continue
            if advance(trip.truck, goal, far):
                trip.arrived = self.now
                trip.save(update_fields=["arrived"])
            trip.truck.save(update_fields=["latitude", "longitude"])
        for truck in Truck.objects.exclude(pk__in=busy):
            # A break, and back again.
            last = truck.trips.first()
            rest = timedelta(minutes=30 / max(self.speed, 1))
            if last and self.now - last.arrived > rest:
                Trip.objects.create(
                    truck_id=truck.pk,
                    origin=last.destination,
                    destination=last.origin,
                    departed=self.now,
                )
        changed(Truck)


def distance(one, other):
    """In kilometres, close enough for a few hundred of them."""
    north = (one[0] - other[0]) * 111
    east = (one[1] - other[1]) * 111 * math.cos(math.radians(one[0]))
    return math.hypot(north, east)


def advance(truck, goal, far):
    """Move a truck along the road to its goal. True once it's there."""
    here, there = (truck.latitude, truck.longitude), (goal.latitude, goal.longitude)
    for corner in [*corners(here, there), there]:
        left = distance(here, corner)
        if left > far:
            part = far / left
            here = tuple(a + (b - a) * part for a, b in zip(here, corner))
            truck.latitude, truck.longitude = (round(number, 5) for number in here)
            return False
        far -= left
        here = corner
    truck.latitude, truck.longitude = there
    return True


def corners(here, there):
    """What's still ahead on the way. Straight on if there's no road we know."""
    for road in ROADS:
        for line in (road, road[::-1]):
            if distance(line[-1], there) < 30 and nearest(line, here)[0] < 60:
                return line[nearest(line, here)[1] + 1 :]
    # From one end to the other by way of Skopje.
    middle = ROADS[0][0]
    if distance(here, middle) > 30:
        first = min(ROADS, key=lambda road: nearest(road, here)[0])
        return first[::-1][nearest(first[::-1], here)[1] + 1 :]
    return []


def nearest(line, here):
    """How far the road is from here, and the number of the corner that was passed last."""
    found = []
    for number, (start, end) in enumerate(zip(line, line[1:])):
        length = distance(start, end)
        detour = distance(start, here) + distance(here, end) - length
        found.append((detour, number))
    return min(found)
