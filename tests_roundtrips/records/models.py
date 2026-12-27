"""One of everything that a form can hold, and nothing that means anything."""

import uuid

import django
from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.contrib.contenttypes.models import ContentType
from django.db import connection, models
from django.utils import timezone

HAS_JSON = django.VERSION >= (3, 1)


class Named(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        abstract = True

    def __str__(self):
        return self.name


class Text(Named):
    long = models.TextField(blank=True)
    optional = models.CharField(max_length=50, null=True, blank=True)  # noqa: DJ001
    unique_or_none = models.CharField(max_length=50, null=True, blank=True, unique=True)
    slug = models.SlugField(blank=True, allow_unicode=True)
    email = models.EmailField(blank=True)
    link = models.URLField(blank=True)
    rich = models.TextField(blank=True)
    key = models.UUIDField(null=True, blank=True)
    address = models.GenericIPAddressField(null=True, blank=True)


class Number(Named):
    whole = models.IntegerField(null=True, blank=True)
    small = models.SmallIntegerField(null=True, blank=True)
    big = models.BigIntegerField(null=True, blank=True)
    positive = models.PositiveIntegerField(null=True, blank=True)
    real = models.FloatField(null=True, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    weight = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    yes = models.BooleanField(default=False)
    maybe = models.BooleanField(null=True, blank=True)


class LocalNumber(Number):
    """The same, written as the language does. See its form in admin.py."""

    class Meta:
        proxy = True


class BoxedNumber(Number):
    """The same again, in boxes for numbers. See its form in admin.py."""

    class Meta:
        proxy = True


class Moment(Named):
    day = models.DateField(null=True, blank=True)
    hour = models.TimeField(null=True, blank=True)
    at = models.DateTimeField(null=True, blank=True)
    lasts = models.DurationField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)


class Choice(Named):
    LEVELS = [(1, "Low"), (2, "High")]
    GROUPED = [("Warm", [("r", "Red"), ("y", "Yellow")]), ("Cold", [("b", "Blue")])]
    level = models.IntegerField(choices=LEVELS)
    level_or_none = models.IntegerField(choices=LEVELS, null=True, blank=True)
    colour = models.CharField(max_length=5, choices=GROUPED, blank=True)
    colour_or_none = models.CharField(  # noqa: DJ001
        max_length=5, choices=GROUPED, null=True, blank=True
    )
    radio = models.CharField(max_length=5, choices=GROUPED, default="r")
    radio_or_none = models.CharField(max_length=5, choices=GROUPED, blank=True)


class Place(Named):
    """Something to choose. ``code`` is what one relation goes by."""

    code = models.CharField(max_length=20, unique=True)
    is_open = models.BooleanField(default=True)


class Coded(Named):
    """A key that has to be quoted in an address."""

    key = models.CharField(max_length=40, primary_key=True)


class Relation(Named):
    plain = models.ForeignKey(
        Place, models.SET_NULL, null=True, blank=True, related_name="+"
    )
    by_code = models.ForeignKey(
        Place,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        to_field="code",
    )
    searched = models.ForeignKey(
        Place, models.SET_NULL, null=True, blank=True, related_name="+"
    )
    searched_by_code = models.ForeignKey(
        Place,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        to_field="code",
    )
    raw = models.ForeignKey(
        Place, models.SET_NULL, null=True, blank=True, related_name="+"
    )
    raw_by_code = models.ForeignKey(
        Place,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        to_field="code",
    )
    radio = models.ForeignKey(
        Place, models.SET_NULL, null=True, blank=True, related_name="+"
    )
    raw_coded = models.ForeignKey(
        Coded, models.SET_NULL, null=True, blank=True, related_name="+"
    )
    only_open = models.ForeignKey(
        Place,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        limit_choices_to={"is_open": True},
    )
    one = models.OneToOneField(
        Place, models.SET_NULL, null=True, blank=True, related_name="+"
    )
    many = models.ManyToManyField(Place, blank=True, related_name="+")
    many_two_lists = models.ManyToManyField(Place, blank=True, related_name="+")
    many_searched = models.ManyToManyField(Place, blank=True, related_name="+")
    many_raw = models.ManyToManyField(Place, blank=True, related_name="+")
    many_ticked = models.ManyToManyField(Place, blank=True, related_name="+")
    many_coded = models.ManyToManyField(Coded, blank=True, related_name="+")


class Attachment(Named):
    file = models.FileField(upload_to="files", blank=True)
    picture = models.ImageField(
        upload_to="pictures",
        blank=True,
        width_field="width",
        height_field="height",
    )
    width = models.IntegerField(null=True, blank=True, editable=False)
    height = models.IntegerField(null=True, blank=True, editable=False)


class Conditional(Named):
    """Fields that the page hides while others have certain values."""

    kind = models.CharField(max_length=5, choices=[("a", "A"), ("b", "B")], default="a")
    is_special = models.BooleanField(default=False)
    level = models.IntegerField(choices=Choice.LEVELS, null=True, blank=True)
    only_b = models.CharField(max_length=50, blank=True)
    only_special = models.DateTimeField(null=True, blank=True)
    only_high = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True
    )
    places = models.ManyToManyField(Place, blank=True, related_name="+")
    # Depends on one that depends on another.
    below_b = models.CharField(max_length=50, blank=True)


class Hidden(Named):
    """What the form never shows has to stay."""

    secret = models.CharField(max_length=50, editable=False, default="")
    data = models.BinaryField(default=b"")
    read_only = models.TextField(blank=True)
    left_out = models.CharField(max_length=50, blank=True)
    extra_places = models.ManyToManyField(Place, blank=True, related_name="+")


class Parent(Named):
    links = GenericRelation("Link")


class Child(Parent):
    note = models.TextField(blank=True)


class Row(Named):
    class Meta:
        abstract = True


def one_day():
    return timezone.localdate()


class Line(Row):
    """Shown as a table, with values that are worked out for a new row."""

    parent = models.ForeignKey(Parent, models.CASCADE, related_name="lines")
    amount = models.DecimalField(max_digits=8, decimal_places=2, default=1)
    note = models.TextField(blank=True)
    day = models.DateField(default=one_day)
    at = models.DateTimeField(default=timezone.now)
    place = models.ForeignKey(Place, models.SET_NULL, null=True, blank=True)
    places = models.ManyToManyField(Place, blank=True, related_name="+")
    done = models.BooleanField(default=False)


class Ordered(Row):
    parent = models.ForeignKey(Parent, models.CASCADE, related_name="ordered")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "pk"]


class Paged(Row):
    parent = models.ForeignKey(Parent, models.CASCADE, related_name="paged")
    note = models.TextField(blank=True)


class RowFile(Row):
    parent = models.ForeignKey(Parent, models.CASCADE, related_name="files")
    file = models.FileField(upload_to="rows", blank=True)


class Later(Row):
    parent = models.ForeignKey(Parent, models.CASCADE, related_name="later")
    note = models.TextField(blank=True)


class Keyed(Row):
    """A key of its own that exists before it's saved."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    parent = models.ForeignKey(Parent, models.CASCADE, related_name="keyed")


class Special(Line):
    """A row whose model extends another one."""

    extra = models.CharField(max_length=50, blank=True)


class Only(models.Model):
    parent = models.OneToOneField(Parent, models.CASCADE, primary_key=True)
    text = models.TextField(blank=True)

    def __str__(self):
        return self.text


class Membership(models.Model):
    """A relation to many through a model of its own."""

    parent = models.ForeignKey(Parent, models.CASCADE)
    place = models.ForeignKey(Place, models.CASCADE)
    since = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"{self.place}"


class Link(Named):
    # This app has no migrations, so PostgreSQL makes its tables before that one.
    content_type = models.ForeignKey(ContentType, models.CASCADE, db_constraint=False)
    object_id = models.PositiveIntegerField()
    target = GenericForeignKey()


class Listed(Named):
    """Edited in the list."""

    text = models.TextField(blank=True)
    amount = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    at = models.DateTimeField(null=True, blank=True)
    level = models.IntegerField(choices=Choice.LEVELS, null=True, blank=True)
    done = models.BooleanField(default=False)
    place = models.ForeignKey(Place, models.SET_NULL, null=True, blank=True)
    places = models.ManyToManyField(Place, blank=True, related_name="+")
    other = models.TextField(blank=True)


class Own(Named):
    """Boxes and fields of a project's own. See admin.py."""

    price = models.IntegerField(default=0)
    flags = models.CharField(max_length=50, blank=True)
    amount = models.CharField(max_length=20, blank=True)
    shout = models.CharField(max_length=50, blank=True)
    german_day = models.DateField(null=True, blank=True)
    moment = models.DateTimeField(null=True, blank=True)
    raw = models.ForeignKey(
        Place, models.SET_NULL, null=True, blank=True, related_name="+"
    )
    places = models.ManyToManyField(Place, blank=True, related_name="+")
    saved = models.PositiveIntegerField(default=0, editable=False)

    def save(self, *args, **kwargs):
        # On purpose: saving counts.
        self.saved += 1
        super().save(*args, **kwargs)


if HAS_JSON:

    class Json(Named):
        anything = models.JSONField(null=True, blank=True)
        always = models.JSONField(default=dict, blank=True)


if connection.vendor == "postgresql":
    from django.contrib.postgres import fields

    class Several(Named):
        words = fields.ArrayField(models.CharField(max_length=50), blank=True)
        words_or_none = fields.ArrayField(models.TextField(), null=True, blank=True)
        numbers = fields.ArrayField(models.IntegerField(), default=list, blank=True)
        prices = fields.ArrayField(
            models.DecimalField(max_digits=8, decimal_places=3),
            default=list,
            blank=True,
        )
        days = fields.ArrayField(models.DateField(), default=list, blank=True)
        chosen = fields.ArrayField(
            models.CharField(max_length=5, choices=[("a", "A"), ("b", "B")]),
            default=list,
            blank=True,
        )
        pairs = fields.ArrayField(
            fields.ArrayField(models.IntegerField()), default=list, blank=True
        )
        store = fields.HStoreField(null=True, blank=True)
        numbers_between = fields.IntegerRangeField(null=True, blank=True)
        prices_between = fields.DecimalRangeField(null=True, blank=True)
        days_between = fields.DateRangeField(null=True, blank=True)
        times_between = fields.DateTimeRangeField(null=True, blank=True)

    class SeveralRow(Named):
        several = models.ForeignKey(Several, models.CASCADE)
        words = fields.ArrayField(models.CharField(max_length=50), default=list)
