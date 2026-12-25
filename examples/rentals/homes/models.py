import uuid
from datetime import time, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class Owner(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    website = models.URLField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Amenity(models.Model):
    name = models.CharField(max_length=50, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "amenities"

    def __str__(self):
        return self.name


class Home(models.Model):
    class Kind(models.TextChoices):
        HOUSE = "house", "House"
        FLAT = "flat", "Flat"
        CABIN = "cabin", "Cabin"

    LAUNDRY = [("none", "None"), ("shared", "Shared"), ("own", "Own machine")]

    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True, help_text="The end of its web address.")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.HOUSE)
    owner = models.ForeignKey(Owner, models.PROTECT, related_name="homes")
    address = models.TextField()
    sleeps = models.PositiveSmallIntegerField(
        default=2, validators=[MinValueValidator(1), MaxValueValidator(30)]
    )
    size = models.FloatField("size in m²", blank=True, null=True)
    laundry = models.CharField(max_length=10, choices=LAUNDRY, default="none")
    description = models.TextField(blank=True)
    amenities = models.ManyToManyField(Amenity, blank=True)
    similar = models.ManyToManyField(
        "self", blank=True, help_text="Offered to guests when this one is taken."
    )
    picture = models.ImageField(upload_to="homes", blank=True)
    contract = models.FileField(upload_to="contracts", blank=True)

    nightly_price = models.DecimalField(
        max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal(1))]
    )
    pets_allowed = models.BooleanField(default=False)
    pet_fee = models.DecimalField(
        "pet fee a stay",
        max_digits=6,
        decimal_places=2,
        blank=True,
        null=True,
        validators=[MinValueValidator(Decimal(0))],
    )
    minimum_nights = models.PositiveSmallIntegerField(
        default=2, validators=[MinValueValidator(1)]
    )
    is_listed = models.BooleanField("listed", default=True)
    listed_from = models.DateField(default=timezone.localdate)
    check_in = models.TimeField(default=time(16))
    check_out = models.TimeField(default=time(10))
    cleaning_time = models.DurationField(
        default=timedelta(hours=2),
        help_text="Such as 1:30:00 for an hour and a half.",
        validators=[
            # "1:30" is a minute and a half to Django.
            MinValueValidator(
                timedelta(minutes=15),
                "That’s less than 15 minutes. Write 1:30:00 for an hour and a half.",
            )
        ],
    )
    contact_email = models.EmailField(blank=True)
    listing_url = models.URLField("listing elsewhere", blank=True)
    calendar_colour = models.CharField(max_length=7, default="#2f6f8f")
    lock_settings = models.JSONField(
        default=dict,
        blank=True,
        help_text='For the electronic door lock, such as {"code": 4711}.',
        error_messages={"invalid": 'This has to look like {"code": 4711}.'},
    )
    channel_id = models.UUIDField(default=uuid.uuid4, editable=False)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def rates_of(self, arrival, departure):
        """The nights by what they cost: ``{(price, name of the season): nights}``."""
        seasons = list(self.seasons.all())
        found = {}
        night = arrival
        while night < departure:
            rates = (
                (s.nightly_price, s.name) for s in seasons if s.first <= night <= s.last
            )
            rate = next(rates, (self.nightly_price, ""))
            found[rate] = found.get(rate, 0) + 1
            night += timedelta(days=1)
        return found


class Season(models.Model):
    home = models.ForeignKey(Home, models.CASCADE, related_name="seasons")
    name = models.CharField(max_length=50)
    first = models.DateField("first night")
    last = models.DateField("last night")
    nightly_price = models.DecimalField(
        max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal(1))]
    )

    class Meta:
        ordering = ["first"]

    def __str__(self):
        return self.name

    def clean(self):
        if self.first and self.last and self.last < self.first:
            raise ValidationError({"last": "This is before the first night."})


class Guest(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Booking(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        CONFIRMED = "confirmed", "Confirmed"
        CANCELLED = "cancelled", "Cancelled"

    home = models.ForeignKey(Home, models.PROTECT, related_name="bookings")
    guest = models.ForeignKey(Guest, models.PROTECT, related_name="bookings")
    arrival = models.DateField()
    departure = models.DateField()
    people = models.PositiveSmallIntegerField(
        default=2, validators=[MinValueValidator(1)]
    )
    with_pet = models.BooleanField(default=False)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.REQUESTED
    )
    cancelled_because = models.CharField(max_length=200, blank=True)
    booked = models.DateTimeField(default=timezone.now)
    price = models.DecimalField(
        max_digits=9,
        decimal_places=2,
        blank=True,
        null=True,
        help_text="Leave empty to work it out from the nights and the season.",
    )
    paid = models.DecimalField(
        max_digits=9,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal(0))],
    )
    notes = models.TextField(blank=True, help_text="Such as a late arrival, or a cot.")

    class Meta:
        ordering = ["-arrival", "-pk"]

    def __str__(self):
        return f"{self.guest} at {self.home}, {self.arrival:%d %b %Y}"

    def save(self, *args, **kwargs):
        before = Booking.objects.filter(pk=self.pk).first()
        super().save(*args, **kwargs)
        self.plan_cleaning(before and before.departure)

    def clean(self):
        errors = {}
        if self.arrival and self.departure:
            if self.departure <= self.arrival:
                errors["departure"] = "This has to be after the arrival."
            elif self.home_id and self.status != self.Status.CANCELLED:
                nights = (self.departure - self.arrival).days
                if nights < self.home.minimum_nights:
                    errors["departure"] = (
                        f"{self.home} is let for {self.home.minimum_nights} nights or more."
                    )
                other = self.overlapping().first()
                if other:
                    errors["arrival"] = (
                        f"The home is taken then: {other}, until {other.departure:%d %b}."
                    )
        if self.home_id and self.people and self.people > self.home.sleeps:
            errors["people"] = f"{self.home} sleeps {self.home.sleeps}."
        if self.home_id and self.with_pet and not self.home.pets_allowed:
            errors["with_pet"] = f"{self.home} doesn’t take pets."
        if errors:
            raise ValidationError(errors)

    def overlapping(self):
        """Other bookings of the home for some of the same nights."""
        return (
            Booking.objects.filter(
                home=self.home, arrival__lt=self.departure, departure__gt=self.arrival
            )
            .exclude(status=self.Status.CANCELLED)
            .exclude(pk=self.pk)
        )

    def usual_price(self):
        """For the nights and the pet, at the prices of the home as they are now."""
        rates = self.home.rates_of(self.arrival, self.departure)
        price = sum(
            (price * nights for (price, _), nights in rates.items()), Decimal(0)
        )
        return price + (self.home.pet_fee or 0) if self.with_pet else price

    def explain_price(self):
        rates = self.home.rates_of(self.arrival, self.departure)
        parts = [
            f"{nights} × {price}{f' ({season})' if season else ''}"
            for (price, season), nights in rates.items()
        ]
        if self.with_pet and self.home.pet_fee:
            parts.append(f"{self.home.pet_fee} for the pet")
        return " + ".join(parts)

    def plan_cleaning(self, left=None):
        """
        Clean on the day they leave, or later if someone chose that. Here rather than in
        the admin, so it also holds for what else makes or changes a booking. ``left`` is
        the departure as it was before.
        """
        cleaning = Cleaning.objects.filter(booking=self).first()
        if cleaning and cleaning.is_done:
            return
        if self.status == self.Status.CANCELLED:
            if cleaning:
                cleaning.delete()
            return
        if cleaning is None:
            before = self.home.cleanings.exclude(cleaner=None).order_by("day").last()
            cleaning = Cleaning(booking=self, cleaner=before and before.cleaner)
        if not cleaning.day or cleaning.day == left or cleaning.day < self.departure:
            cleaning.day = self.departure
        cleaning.home = self.home
        cleaning.save()


class Cleaning(models.Model):
    home = models.ForeignKey(Home, models.CASCADE, related_name="cleanings")
    booking = models.OneToOneField(
        Booking,
        models.CASCADE,
        blank=True,
        null=True,
        editable=False,
        related_name="cleaning",
    )
    day = models.DateField()
    cleaner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        models.PROTECT,
        blank=True,
        null=True,
        related_name="cleanings",
    )
    is_done = models.BooleanField("done", default=False)
    finished = models.DateTimeField(blank=True, null=True)
    remarks = models.TextField(
        blank=True, help_text="Anything broken or missing, for the office."
    )
    picture = models.ImageField(upload_to="cleanings", blank=True)

    class Meta:
        ordering = ["is_done", "day", "home__name"]

    def __str__(self):
        return f"{self.home}, {self.day:%d %b %Y}"
