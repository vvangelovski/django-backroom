from django.contrib.gis.geos import LineString, MultiPolygon, Point, Polygon
from django.core.management.base import BaseCommand
from django.db import transaction

from deliveries.models import DeliveryArea, Depot, Route, Stop


class Command(BaseCommand):
    help = "Fill the maps example with a depot, two areas and a route."

    @transaction.atomic
    def handle(self, **options):
        for model in (Stop, Route, DeliveryArea, Depot):
            model.objects.all().delete()
        depot = Depot.objects.create(
            name="Quayside", location=Point(9.9675, 53.5415, srid=4326)
        )
        centre = Polygon.from_bbox((9.96, 53.545, 10.02, 53.57))
        south = Polygon.from_bbox((9.96, 53.45, 10.03, 53.48))
        for name, *parts in [("City and south", centre, south), ("City", centre)]:
            area = MultiPolygon(*parts, srid=4326)
            area.transform(3857)
            DeliveryArea.objects.create(name=name, depot=depot, area=area)
        stops = [
            ("Bistro Lumen", 9.9845, 53.5503),
            ("Kantine Ost", 10.0105, 53.5561),
        ]
        route = Route.objects.create(
            name="Morning round",
            depot=depot,
            path=LineString(
                depot.location.coords, *[stop[1:] for stop in stops], srid=4326
            ),
        )
        for position, (name, *place) in enumerate(stops):
            Stop.objects.create(
                route=route,
                name=name,
                location=Point(*place, srid=4326),
                position=position,
            )
        self.stdout.write("Added 1 depot, 2 delivery areas and 1 route.")
