import nh3
from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.contrib.contenttypes.models import ContentType
from django.contrib.gis.db import models
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from django.utils.safestring import mark_safe
from treebeard.mp_tree import MP_Node


class Place(MP_Node):
    """A region, a park or an area, in one tree."""

    class Kind(models.TextChoices):
        REGION = "region", "Region"
        PARK = "park", "Park"
        AREA = "area", "Area"

    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.AREA)
    summary = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    boundary = models.MultiPolygonField(blank=True, null=True)
    is_public = models.BooleanField("public", default=False)
    rangers = models.ManyToManyField(
        User,
        blank=True,
        related_name="places",
        help_text="They look after this place and everything below it.",
    )
    photos = GenericRelation("Photo")

    node_order_by = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("park", args=[self.pk])

    @property
    def description_html(self):
        # What the editor stores is never shown as it came in.
        return mark_safe(nh3.clean(self.description))  # noqa: S308


def check_nearby(place, name, shape):
    """A new map starts far out, so a line can end up a long way from its park."""
    for around in reversed([*place.get_ancestors(), place]):
        if around.boundary:
            # Half a degree is some 50 kilometres, and less towards the east and west.
            if not around.boundary.envelope.buffer(0.5).contains(shape):
                raise ValidationError(
                    {name: f"Some of this is far from {around}. Zoom in there first."}
                )
            return


class Trail(models.Model):
    class Grade(models.TextChoices):
        EASY = "easy", "Easy"
        MEDIUM = "medium", "Medium"
        HARD = "hard", "Hard"

    place = models.ForeignKey(Place, models.PROTECT, related_name="trails")
    name = models.CharField(max_length=100)
    grade = models.CharField(max_length=10, choices=Grade.choices, default=Grade.EASY)
    hours = models.DecimalField("walking time in hours", max_digits=4, decimal_places=1)
    path = models.LineStringField(blank=True, null=True)
    description = models.TextField(blank=True)
    is_closed = models.BooleanField("closed", default=False)
    closed_because = models.CharField(max_length=200, blank=True)
    closed_until = models.DateField(blank=True, null=True)
    photos = GenericRelation("Photo")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def clean(self):
        if self.is_closed and not self.closed_because:
            raise ValidationError(
                {"closed_because": "Say why, for the people who planned to go."}
            )
        if (
            self.is_closed
            and self.closed_until
            and self.closed_until < timezone.localdate()
        ):
            raise ValidationError(
                {"closed_until": "This day is over. Is the trail open again?"}
            )
        if self.path and self.place_id:
            check_nearby(self.place, "path", self.path)

    @property
    def length(self):
        """In kilometres, along the line on the map."""
        if not self.path:
            return None
        zone = int((self.path.centroid.x + 180) // 6) + 1
        north = self.path.centroid.y >= 0
        metres = self.path.transform(
            (32600 if north else 32700) + zone, clone=True
        ).length
        return round(metres / 1000, 1)


class Hut(models.Model):
    class Kind(models.TextChoices):
        STAFFED = "staffed", "Staffed"
        SELF_SERVICE = "self", "Self-service"
        SHELTER = "shelter", "Shelter"

    place = models.ForeignKey(Place, models.PROTECT, related_name="huts")
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.SHELTER)
    beds = models.PositiveSmallIntegerField(default=0)
    location = models.PointField()
    photos = GenericRelation("Photo")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def clean(self):
        if self.location and self.place_id:
            check_nearby(self.place, "location", self.location)


class Photo(models.Model):
    """A picture of a place, a trail or a hut."""

    content_type = models.ForeignKey(ContentType, models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    subject = GenericForeignKey()
    picture = models.ImageField(upload_to="photos")
    caption = models.CharField(max_length=200, blank=True)
    alt_text = models.CharField(
        "alternative text",
        max_length=200,
        blank=True,
        help_text="What's in it, for people who can't see it.",
    )
    credit = models.CharField(
        max_length=100, help_text="Only the name. The page puts “Photo:” before it."
    )
    focus = models.CharField(max_length=20, blank=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "pk"]
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return self.caption or self.picture.name


class Notice(models.Model):
    class Level(models.TextChoices):
        INFO = "info", "Good to know"
        WARNING = "warning", "Take care"
        DANGER = "danger", "Stay away"

    place = models.ForeignKey(Place, models.CASCADE, related_name="notices")
    level = models.CharField(max_length=10, choices=Level.choices, default=Level.INFO)
    title = models.CharField(max_length=100)
    text = models.TextField(blank=True)
    first_day = models.DateField(default=timezone.localdate)
    last_day = models.DateField(blank=True, null=True)

    class Meta:
        ordering = ["-first_day", "-pk"]

    def __str__(self):
        return self.title

    def clean(self):
        if self.last_day and self.first_day and self.last_day < self.first_day:
            raise ValidationError({"last_day": "This is before the first day."})
