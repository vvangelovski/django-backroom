"""
What a cold chain has to remember: where things are, how warm it was there, and who did what
about it. Readings and signed reports can only be added.
"""

import json
from datetime import datetime, timedelta
from datetime import timezone as datetime_timezone

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.deconstruct import deconstructible
from treebeard.exceptions import InvalidPosition
from treebeard.mp_tree import MP_Node, MP_NodeManager


def degrees(value):
    """With a real minus sign, which can't be read as a dash."""
    return "" if value is None else f"{value:.1f} °C".replace("-", "−")


class Customer(models.Model):
    name = models.CharField(max_length=100, unique=True)
    contact = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=30, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class User(AbstractUser):
    phone = models.CharField(max_length=30, blank=True)
    customer = models.ForeignKey(
        Customer,
        models.PROTECT,
        blank=True,
        null=True,
        help_text="For people outside the company. They see only their own goods.",
    )

    def __str__(self):
        return self.get_full_name() or self.username

    @property
    def is_customer(self):
        return self.customer_id is not None

    @property
    def sees_everyone(self):
        """
        Only who may know the customers. Someone who got the role of a customer, but whose
        company was forgotten, would otherwise see all of them.
        """
        return not self.is_customer and self.has_perm("chain.view_customer")


class Range(models.Model):
    """How warm something may be, and for how long it may be outside of that."""

    name = models.CharField(max_length=50, unique=True)
    lowest = models.DecimalField("lowest in °C", max_digits=4, decimal_places=1)
    highest = models.DecimalField("highest in °C", max_digits=4, decimal_places=1)
    patience = models.PositiveSmallIntegerField(
        "minutes until an alarm",
        default=5,
        help_text="Loading a truck lets some warm air in. That alone isn’t an alarm.",
    )

    class Meta:
        ordering = ["name"]
        verbose_name = "temperature range"

    def __str__(self):
        return f"{self.name} ({self.limits})"

    @property
    def limits(self):
        lowest, highest = float(self.lowest), float(self.highest)
        return f"{lowest:g} to {highest:g} °C".replace("-", "−")

    def clean(self):
        if None not in (self.lowest, self.highest) and self.lowest >= self.highest:
            raise ValidationError({"highest": "This has to be above the lowest."})

    def holds(self, value):
        return self.lowest <= value <= self.highest

    def fits(self, other):
        """Whether something that's kept at this can't get outside of the other."""
        return other.lowest <= self.lowest and self.highest <= other.highest

    @property
    def is_used(self):
        return self.pk and (self.place_set.exists() or self.goods_set.exists())


class State(models.TextChoices):
    """How a place is doing right now."""

    GOOD = "good", "In range"
    WARM = "warm", "Too warm"
    COLD = "cold", "Too cold"
    SILENT = "silent", "No signal"

    @classmethod
    def of(cls, value, limits):
        if value > limits.highest:
            return cls.WARM
        return cls.COLD if value < limits.lowest else cls.GOOD


class HasState:
    """For what has a ``state``, with the words for people."""

    @property
    def state_label(self):
        return State(self.state).label if self.state else ""


class PlaceManager(MP_NodeManager):
    def move(self, node, target, pos=None):
        """Also asked when a row is dragged, so a room can't end up in a truck."""
        inside = pos and pos.endswith("child")
        above = target if inside else self.get_parent(target)
        if problem := misplaced(node.kind, above):
            raise InvalidPosition(problem)
        return super().move(node, target, pos)


class Place(HasState, MP_Node):
    """
    Sites with buildings, rooms and trucks. Rooms and trucks have sensors.

    They're one model, so that a sensor, an alarm and a box of vaccines can each be "at a
    place" without asking which kind it is.
    """

    class Kind(models.TextChoices):
        SITE = "site", "Site"
        BUILDING = "building", "Building"
        ROOM = "room", "Cold room"
        TRUCK = "truck", "Truck"

    # What each may be inside of. "" is the top.
    INSIDE = {
        Kind.SITE: [""],
        Kind.BUILDING: [Kind.SITE],
        Kind.ROOM: [Kind.SITE, Kind.BUILDING],
        Kind.TRUCK: [Kind.SITE],
    }
    COOLED = [Kind.ROOM, Kind.TRUCK]

    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.ROOM)
    range = models.ForeignKey(
        Range,
        models.PROTECT,
        blank=True,
        null=True,
        verbose_name="temperature range",
    )
    door_open_since = models.DateTimeField(blank=True, null=True, editable=False)
    # Only for trucks, and for sites on the map.
    plate = models.CharField(max_length=15, blank=True)
    driver = models.ForeignKey(
        User, models.SET_NULL, blank=True, null=True, related_name="drives"
    )
    latitude = models.FloatField(blank=True, null=True)
    longitude = models.FloatField(blank=True, null=True)

    objects = PlaceManager()

    def __str__(self):
        return self.name

    def clean(self):
        if self.kind in self.COOLED and not self.range_id:
            raise ValidationError(
                {"range": "Say how warm it may be, or nobody can be warned."}
            )
        if self.kind not in self.COOLED:
            self.range = None
        if self.kind != self.Kind.TRUCK:
            self.plate, self.driver = "", None

    @property
    def is_cooled(self):
        return self.kind in self.COOLED

    @property
    def worst_sensor(self):
        """Of those that say something, the one that's furthest from what's allowed."""
        heard = [sensor for sensor in self.sensors.all() if sensor.is_heard()]
        middle = (self.range.lowest + self.range.highest) / 2 if self.range_id else 0
        return max(heard, key=lambda sensor: abs(sensor.value - middle), default=None)

    @property
    def temperature(self):
        sensor = self.worst_sensor
        return degrees(sensor.value) if sensor else ""

    @property
    def state(self):
        if not self.is_cooled:
            return ""
        sensor = self.worst_sensor
        if sensor is None:
            return State.SILENT
        return State.of(sensor.value, self.range)

    @property
    def root_path(self):
        return self.path[: self.steplen]

    @staticmethod
    def site_names():
        """``{root_path: name}``, for many places at once."""
        return dict(Place.objects.filter(depth=1).values_list("path", "name"))

    @property
    def full_name(self):
        above = Place.objects.get_ancestors(self) if self.depth > 1 else []
        return " › ".join([*(place.name for place in above), self.name])


def misplaced(kind, above):
    """Why this kind can't be there, or nothing."""
    allowed = Place.INSIDE[Place.Kind(kind)]
    if (above.kind if above else "") in allowed:
        return ""
    what = Place.Kind(kind).label.lower()
    if allowed == [""]:
        return f"A {what} is always at the top."
    where = " or ".join(Place.Kind(name).label.lower() for name in allowed)
    return f"A {what} has to be inside a {where}."


class TruckManager(PlaceManager):
    def get_queryset(self):
        return super().get_queryset().filter(kind=Place.Kind.TRUCK)


class Truck(Place):
    """The same rows, with a list and a form for people who plan trips."""

    objects = TruckManager()

    class Meta:
        proxy = True

    @property
    def trip(self):
        return self.trips.filter(arrived=None).order_by("-departed").first()


class Trip(models.Model):
    truck = models.ForeignKey(Place, models.CASCADE, related_name="trips")
    origin = models.ForeignKey(
        Place, models.PROTECT, related_name="+", verbose_name="from"
    )
    destination = models.ForeignKey(
        Place, models.PROTECT, related_name="+", verbose_name="to"
    )
    departed = models.DateTimeField(default=timezone.now)
    arrived = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["-departed"]

    def __str__(self):
        return f"{self.origin} to {self.destination}"

    def clean(self):
        if self.origin_id and self.origin_id == self.destination_id:
            raise ValidationError({"destination": "That’s where it starts."})
        if self.arrived and self.departed and self.arrived < self.departed:
            raise ValidationError({"arrived": "That’s before it left."})
        if not self.arrived and self.truck_id:
            others = Trip.objects.filter(truck=self.truck_id, arrived=None)
            if other := others.exclude(pk=self.pk).first():
                raise ValidationError(f"It’s still on its way from {other}.")


class Sensor(models.Model):
    place = models.ForeignKey(Place, models.PROTECT, related_name="sensors")
    name = models.CharField(max_length=50, help_text="Where it hangs: “By the door”.")
    serial = models.CharField("serial number", max_length=30, unique=True)
    calibrated = models.DateField(
        "last calibrated", help_text="Its readings count as proof for a year."
    )
    is_on = models.BooleanField("in use", default=True)
    # The newest reading, so that nobody has to look for it among millions.
    value = models.DecimalField(
        "now", max_digits=5, decimal_places=1, blank=True, null=True, editable=False
    )
    seen = models.DateTimeField("last heard of", blank=True, null=True, editable=False)
    outside_since = models.DateTimeField(blank=True, null=True, editable=False)

    class Meta:
        ordering = ["place__path", "name"]

    def __str__(self):
        return f"{self.place}: {self.name}"

    def is_heard(self, now=None):
        is_recent = self.seen and (now or timezone.now()) - self.seen <= SILENCE
        return bool(self.is_on and is_recent and self.value is not None)

    def clean(self):
        # "fl-1034" would be a second FL-1034.
        self.serial = self.serial.strip().upper()
        if self.place_id and not self.place.is_cooled:
            raise ValidationError({"place": "Sensors are in cold rooms and trucks."})
        if self.calibrated and self.calibrated > timezone.localdate():
            raise ValidationError({"calibrated": "This day is still to come."})


# Longer than this without a word, and what a sensor said last means nothing.
SILENCE = timedelta(minutes=15)


class Reading(models.Model):
    """One of millions. Nobody can change it, so the numbers mean something."""

    sensor = models.ForeignKey(Sensor, models.PROTECT, related_name="readings")
    at = models.DateTimeField("time")
    value = models.DecimalField("temperature", max_digits=5, decimal_places=1)
    is_outside = models.BooleanField("outside its range", default=False)

    class Meta:
        ordering = ["-at", "-pk"]
        indexes = [
            models.Index(fields=["at", "id"], name="reading_at"),
            models.Index(fields=["sensor", "at"], name="reading_sensor_at"),
            # Few are outside, and those are the ones people look for.
            models.Index(
                fields=["at", "id"],
                name="reading_outside",
                condition=Q(is_outside=True),
            ),
        ]

    def __str__(self):
        when = timezone.localtime(self.at)
        return f"{self.sensor}, {when:%Y-%m-%d %H:%M}"


class Duty(models.Model):
    """Who's on call, and in which order they're asked."""

    class Step(models.IntegerChoices):
        FIRST = 1, "First"
        SECOND = 2, "Second"
        LAST = 3, "Last"

    person = models.ForeignKey(User, models.CASCADE, related_name="duties")
    step = models.PositiveSmallIntegerField(
        "is asked", choices=Step.choices, default=Step.FIRST
    )
    starts = models.DateTimeField()
    ends = models.DateTimeField()

    class Meta:
        ordering = ["-starts", "step"]
        verbose_name = "on-call duty"
        verbose_name_plural = "on-call duties"

    def __str__(self):
        return f"{self.person}, {self.get_step_display().lower()}"

    def clean(self):
        if not (self.starts and self.ends):
            return
        if self.ends <= self.starts:
            raise ValidationError({"ends": "This has to be after the start."})
        others = Duty.objects.filter(
            step=self.step, starts__lt=self.ends, ends__gt=self.starts
        )
        if other := others.exclude(pk=self.pk).first():
            raise ValidationError(
                f"{other.person} is already asked {self.get_step_display().lower()} "
                "during a part of this."
            )


class AlarmQuerySet(models.QuerySet):
    def unsolved(self):
        return self.exclude(status=Alarm.Status.CLOSED)


class Alarm(models.Model):
    class Kind(models.TextChoices):
        WARM = "warm", "Too warm"
        COLD = "cold", "Too cold"
        DOOR = "door", "Door open"
        SILENT = "silent", "No signal"

    class Status(models.TextChoices):
        NEW = "new", "Not taken"
        TAKEN = "taken", "Being looked at"
        CLOSED = "closed", "Closed"

    class Cause(models.TextChoices):
        DOOR = "door", "Door left open"
        LOADING = "loading", "Loading took long"
        COOLING = "cooling", "Cooling broke down"
        POWER = "power", "No power"
        SENSOR = "sensor", "Faulty sensor"
        OTHER = "other", "Something else"

    place = models.ForeignKey(Place, models.PROTECT, related_name="alarms")
    sensor = models.ForeignKey(Sensor, models.PROTECT, blank=True, null=True)
    kind = models.CharField("what", max_length=10, choices=Kind.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW)
    started = models.DateTimeField(default=timezone.now)
    ended = models.DateTimeField(
        "back to normal",
        blank=True,
        null=True,
        help_text="By itself, or after a repair.",
    )
    # As it was then. The place may have another range by now.
    allowed = models.CharField(max_length=30, blank=True)
    worst = models.DecimalField(max_digits=5, decimal_places=1, blank=True, null=True)
    # Whoever is asked, and after "taken" whoever works on it.
    person = models.ForeignKey(
        User, models.SET_NULL, blank=True, null=True, verbose_name="with"
    )
    step = models.PositiveSmallIntegerField(default=1)
    passes_on = models.DateTimeField("goes to the next person", blank=True, null=True)
    cause = models.CharField(max_length=10, choices=Cause.choices, blank=True)
    measures = models.TextField("what was done", blank=True)
    closed = models.DateTimeField(blank=True, null=True)

    objects = AlarmQuerySet.as_manager()

    class Meta:
        ordering = ["-started", "-pk"]
        permissions = [("manage_alarm", "Can work on everyone’s alarms")]

    def __str__(self):
        return f"{self.place}: {self.get_kind_display().lower()}"


def check_size(file):
    if file.size > 10 * 1024 * 1024:
        raise ValidationError("At most 10 MB, please.")


@deconstructible
class PrivateStorage(FileSystemStorage):
    """Pictures that are only sent after ``AlarmAdmin.photo()`` has looked who asks."""

    def url(self, name):
        return reverse("admin:chain_alarm_photo", args=[name])


class Note(models.Model):
    """What people say about an alarm, and what the system did, in one row of events."""

    alarm = models.ForeignKey(Alarm, models.CASCADE, related_name="notes")
    author = models.ForeignKey(
        User, models.PROTECT, blank=True, null=True, editable=False
    )
    created = models.DateTimeField(default=timezone.now, editable=False)
    text = models.TextField(blank=True)
    photo = models.ImageField(
        blank=True,
        upload_to="alarms/%Y/%m",
        storage=PrivateStorage(),
        validators=[check_size],
    )

    class Meta:
        ordering = ["created", "pk"]

    def __str__(self):
        return f"{self.author or 'System'}, {timezone.localtime(self.created):%H:%M}"

    def clean(self):
        if not self.text and not self.photo:
            raise ValidationError("Write something, or add a photo.")


class GoodsQuerySet(models.QuerySet):
    def visible_to(self, user):
        if user.is_customer:
            return self.filter(customer=user.customer_id)
        return self if user.sees_everyone else self.none()


class Goods(HasState, models.Model):
    """Boxes of one batch that belong to a customer and stay together."""

    customer = models.ForeignKey(Customer, models.PROTECT, related_name="goods")
    product = models.CharField(max_length=100)
    batch = models.CharField(max_length=30)
    boxes = models.PositiveIntegerField()
    range = models.ForeignKey(Range, models.PROTECT, verbose_name="has to be kept at")

    objects = GoodsQuerySet.as_manager()

    class Meta:
        ordering = ["customer__name", "product", "batch"]
        verbose_name_plural = "goods"
        constraints = [
            models.UniqueConstraint(
                fields=["customer", "batch"], name="batch_once_per_customer"
            )
        ]

    def __str__(self):
        return f"{self.product}, batch {self.batch}"

    @property
    def here(self):
        """Where they are now, or nothing once they've been delivered."""
        return next((stay for stay in self.stays.all() if stay.left is None), None)

    @property
    def state(self):
        """By what these goods need, which isn't always what the room is set to."""
        if not self.here:
            return ""
        sensor = self.here.place.worst_sensor
        return State.of(sensor.value, self.range) if sensor else State.SILENT

    @property
    def temperature(self):
        return self.here.place.temperature if self.here else ""


class Stay(models.Model):
    """Which goods were where, and when. That and the readings are the proof."""

    goods = models.ForeignKey(Goods, models.CASCADE, related_name="stays")
    place = models.ForeignKey(Place, models.PROTECT, related_name="stays")
    arrived = models.DateTimeField(default=timezone.now)
    left = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["arrived"]

    def __str__(self):
        return str(self.place)

    def clean(self):
        if self.place_id and not self.place.is_cooled:
            raise ValidationError({"place": "Goods are in cold rooms and trucks."})
        if self.arrived and self.left and self.left <= self.arrived:
            raise ValidationError({"left": "That’s before they arrived."})


class ReportQuerySet(models.QuerySet):
    def visible_to(self, user):
        if user.is_customer:
            found = self.filter(goods__customer=user.customer_id)
            return found.exclude(signed=None)
        return self if user.sees_everyone else self.none()

    # A signature would mean little if one line of code could go around it.

    def update(self, **values):
        if self.exclude(signed=None).exists():
            raise ValidationError("A signed report can’t be changed.")
        return super().update(**values)

    def delete(self):
        if self.exclude(signed=None).exists():
            raise ValidationError("A signed report can’t be deleted.")
        return super().delete()


class Report(models.Model):
    """
    How warm some goods were, from when to when.

    The numbers are copied into it, so that they stay what they were when it was signed.
    """

    class Verdict(models.TextChoices):
        KEPT = "kept", "Kept as required"
        USABLE = "usable", "Too warm or cold for a while, still fit for use"
        SPOILED = "spoiled", "Not fit for use"
        __empty__ = "Not decided yet"

    goods = models.ForeignKey(Goods, models.PROTECT, related_name="reports")
    since = models.DateTimeField("from")
    until = models.DateTimeField("to")
    created = models.DateTimeField(default=timezone.now, editable=False)
    # What reports.measure() found: figures, places, alarms and a line for the chart.
    contents = models.JSONField(default=dict, editable=False, encoder=DjangoJSONEncoder)
    verdict = models.CharField(
        "result", max_length=10, choices=Verdict.choices, blank=True
    )
    remarks = models.TextField(blank=True)
    signed = models.DateTimeField(blank=True, null=True, editable=False)
    signed_by = models.ForeignKey(
        User, models.PROTECT, blank=True, null=True, editable=False
    )
    seal = models.CharField(max_length=64, blank=True, editable=False)
    # A signed one can't be corrected, but another one can take its place.
    replaces = models.ForeignKey(
        "self",
        models.PROTECT,
        blank=True,
        null=True,
        editable=False,
        related_name="replacements",
    )

    objects = ReportQuerySet.as_manager()

    class Meta:
        ordering = ["-created", "-pk"]
        permissions = [("sign_report", "Can sign reports")]

    def __str__(self):
        return f"Report {self.pk}: {self.goods}"

    def save(self, *args, **kwargs):
        if self.is_signed_in_database():
            raise ValidationError("A signed report can’t be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.is_signed_in_database():
            raise ValidationError("A signed report can’t be deleted.")
        return super().delete(*args, **kwargs)

    def is_signed_in_database(self):
        """This object may have been read before someone else signed it."""
        stored = Report.objects.filter(pk=self.pk).exclude(signed=None)
        return self.pk is not None and stored.exists()

    def sign(self, user):
        self.signed, self.signed_by = timezone.now(), user
        self.seal = self.work_out_seal()
        self.save()

    def work_out_seal(self):
        """
        Changes if anything in the report does, even by hand in the database. Nobody can make
        one without the ``SECRET_KEY``.
        """
        names = ["goods_id", "since", "until", "contents", "verdict", "remarks"]
        names += ["signed", "signed_by_id", "replaces_id"]
        # In one time zone, or the seal would depend on where the values come from.
        values = [
            value.astimezone(datetime_timezone.utc)
            if isinstance(value, datetime)
            else value
            for value in (getattr(self, name) for name in names)
        ]
        text = json.dumps(values, sort_keys=True, cls=DjangoJSONEncoder)
        return salted_hmac("chain.report", text, algorithm="sha256").hexdigest()

    @property
    def is_untouched(self):
        if not self.signed:
            return None
        return constant_time_compare(self.seal, self.work_out_seal())
