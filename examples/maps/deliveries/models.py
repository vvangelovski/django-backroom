from django.contrib.gis.db import models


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
    area = models.MultiPolygonField(srid=3857)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Route(models.Model):
    name = models.CharField(max_length=100)
    depot = models.ForeignKey(Depot, on_delete=models.CASCADE, related_name="routes")
    path = models.LineStringField(blank=True, null=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Stop(models.Model):
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name="stops")
    name = models.CharField(max_length=100)
    location = models.PointField()

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.name
