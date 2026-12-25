from django.contrib.gis.db import models
from django.core.exceptions import ValidationError


def check_outline(shape):
    """An area that crosses itself is drawn all right, but can't be measured or searched."""
    if not shape.valid:
        raise ValidationError(
            "The outline crosses itself. Move the corners so that it goes around once."
        )


def check_nearby(depot, name, shape):
    """Two numbers the wrong way round are somewhere, too, only not where anyone delivers."""
    if shape.srid != 4326:
        shape = shape.transform(4326, clone=True)
    # Two degrees are some 200 kilometres to the north, and less to the east.
    if not depot.location.buffer(2).contains(shape.envelope):
        raise ValidationError(
            {name: f"This is far from {depot}. Are latitude and longitude swapped?"}
        )


class Depot(models.Model):
    name = models.CharField(max_length=100)
    location = models.PointField()

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class DeliveryArea(models.Model):
    name = models.CharField(max_length=100)
    depot = models.ForeignKey(Depot, on_delete=models.CASCADE, related_name="areas")
    # Metres on the web's own projection, as many existing datasets have it.
    area = models.MultiPolygonField(srid=3857, validators=[check_outline])

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def clean(self):
        if self.area and self.area.valid and self.depot_id:
            check_nearby(self.depot, "area", self.area)


class Route(models.Model):
    name = models.CharField(max_length=100)
    depot = models.ForeignKey(Depot, on_delete=models.CASCADE, related_name="routes")
    path = models.LineStringField(blank=True, null=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def clean(self):
        if self.path and self.depot_id:
            check_nearby(self.depot, "path", self.path)


class Stop(models.Model):
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="stops")
    name = models.CharField(max_length=100)
    location = models.PointField()
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self):
        return self.name

    def clean(self):
        # A new stop is checked together with its route, which may lack a depot.
        if self.location and self.route.depot_id:
            check_nearby(self.route.depot, "location", self.location)
