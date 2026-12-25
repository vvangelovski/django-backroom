"""Temperatures as lines: a small one for each place, and charts of several."""

from dataclasses import dataclass, field
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from backroom.dashboard import Chart

from .models import Place, Reading, State, degrees


def averages(places, hours, points, until=None):
    """``{place's key: one value for each point, or None}``, and the time of each point."""
    until = until or timezone.now()
    since = until - timedelta(hours=hours)
    step = timedelta(hours=hours) / points
    keys = [place.pk for place in places]
    found = Reading.objects.filter(
        sensor__place__in=keys, sensor__is_on=True, at__gt=since, at__lte=until
    )
    sums = {key: [[0.0, 0] for _point in range(points)] for key in keys}
    rows = found.order_by().values_list("sensor__place", "at", "value")
    for key, at, value in rows.iterator():
        total = sums[key][min(int((at - since) / step), points - 1)]
        total[0] += float(value)
        total[1] += 1
    lines = {
        key: [round(total / count, 1) if count else None for total, count in line]
        for key, line in sums.items()
    }
    times = [since + step * (number + 1) for number in range(points)]
    return lines, times


def temperature_chart(title, places, hours=3, points=36, until=None, **options):
    lines, times = averages(places, hours, points, until)
    clock = "%H:%M" if hours <= 24 else "%d/%m %H:%M"
    return Chart(
        title,
        labels=[f"{timezone.localtime(time):{clock}}" for time in times],
        series={place.name: lines[place.pk] for place in places},
        **options,
    )


@dataclass
class Tile:
    """A place on the board of the control room."""

    place: Place
    line: list
    now: str = ""
    state: str = ""
    points: list = field(default_factory=list)
    site: str = ""
    top: float = 0
    height: float = 0

    WIDTH = 120
    HEIGHT = 36

    def __post_init__(self):
        sensor = self.place.worst_sensor
        self.state = State(self.place.state)
        self.now = degrees(sensor.value) if sensor else "–"
        lowest, highest = (
            float(self.place.range.lowest),
            float(self.place.range.highest),
        )
        known = [value for value in self.line if value is not None]
        # The band of what's allowed is always in the picture, with some room around it.
        margin = (highest - lowest) / 4
        floor = min([lowest, *known]) - margin
        ceiling = max([highest, *known]) + margin

        def down(value):
            return round((ceiling - value) / (ceiling - floor) * self.HEIGHT, 1)

        self.top, self.height = down(highest), round(down(lowest) - down(highest), 1)
        step = self.WIDTH / (len(self.line) - 1)
        self.points = [
            f"{number * step:.1f},{down(value)}"
            for number, value in enumerate(self.line)
            if value is not None
        ]

    @property
    def url(self):
        return reverse("admin:chain_place_change", args=[self.place.pk])


class Board:
    """A part of the home page of our own: every room and truck, with its last hours."""

    template = "chain/board.html"
    width = "full"
    title = "Rooms and trucks"

    def __init__(self, places, hours=3):
        lines, _times = averages(places, hours, 36)
        self.note = f"The last {hours} hours. The band is what’s allowed."
        sites = Place.site_names()
        tiles = [
            Tile(place, lines[place.pk], site=sites.get(place.root_path, ""))
            for place in places
        ]
        # What needs someone comes first.
        self.tiles = sorted(tiles, key=lambda tile: tile.state == State.GOOD)
