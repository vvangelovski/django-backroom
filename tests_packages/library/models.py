"""One model for each package, and one that uses three of them."""

from django.db import models
from django_countries.fields import CountryField
from djmoney.models.fields import MoneyField
from mptt.models import MPTTModel, TreeForeignKey
from ordered_model.models import OrderedModel
from phonenumber_field.modelfields import PhoneNumberField
from simple_history.models import HistoricalRecords
from solo.models import SingletonModel
from taggit.managers import TaggableManager
from treebeard.al_tree import AL_Node
from treebeard.mp_tree import MP_Node
from treebeard.ns_tree import NS_Node


class Named(models.Model):
    name = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    published = models.DateField(null=True, blank=True)

    class Meta:
        abstract = True

    def __str__(self):
        return self.name


class Book(Named):  # django-import-export, django-admin-rangefilter
    created = models.DateTimeField(null=True, blank=True, editable=False)


class Record(Named):  # django-simple-history
    history = HistoricalRecords()


class Article(Named):  # django-reversion
    pass


class Comment(models.Model):
    article = models.ForeignKey(Article, models.CASCADE)
    text = models.CharField(max_length=100)

    def __str__(self):
        return self.text


class Folder(Named):  # django-guardian
    pass


class Everything(Named):
    history = HistoricalRecords()


class Track(models.Model):  # django-admin-sortable2
    record = models.ForeignKey(Record, models.CASCADE)
    title = models.CharField(max_length=100)
    place = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["place"]

    def __str__(self):
        return self.title


class Shelf(MPTTModel):  # django-mptt
    name = models.CharField(max_length=100)
    parent = TreeForeignKey("self", models.CASCADE, null=True, blank=True)

    def __str__(self):
        return self.name


class Topic(MP_Node):  # django-treebeard
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Lesson(models.Model):
    topic = models.ForeignKey(Topic, models.PROTECT)
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Zone(NS_Node):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Area(AL_Node):
    name = models.CharField(max_length=100)
    parent = models.ForeignKey(
        "self", models.CASCADE, null=True, db_index=True, related_name="children_set"
    )
    sib_order = models.PositiveIntegerField()

    def __str__(self):
        return self.name


class Genre(MP_Node):  # Sorted by itself, as is the next one.
    name = models.CharField(max_length=100)
    node_order_by = ["name"]

    def __str__(self):
        return self.name


class Aisle(MPTTModel):
    name = models.CharField(max_length=100)
    parent = TreeForeignKey("self", models.CASCADE, null=True, blank=True)

    class MPTTMeta:
        order_insertion_by = ["name"]

    def __str__(self):
        return self.name


class Invoice(models.Model):  # django-money
    number = models.CharField(max_length=20)
    total = MoneyField(max_digits=10, decimal_places=2, default_currency="EUR")
    paid = MoneyField(
        max_digits=10, decimal_places=2, default_currency="EUR", null=True, blank=True
    )

    def __str__(self):
        return self.number


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(Invoice, models.CASCADE)
    price = MoneyField(max_digits=10, decimal_places=2, default_currency="EUR")

    def __str__(self):
        return str(self.price)


class Leaflet(models.Model):  # django-modeltranslation
    title = models.CharField(max_length=50)
    subtitle = models.CharField(max_length=50, null=True, blank=True)  # noqa: DJ001
    text = models.TextField(blank=True)
    copies = models.IntegerField(default=1)

    def __str__(self):
        return self.title


class Branch(models.Model):  # django-countries, django-phonenumber-field, django-taggit
    name = models.CharField(max_length=50)
    country = CountryField(blank=True)
    ships_to = CountryField(multiple=True, blank=True)
    phone = PhoneNumberField(blank=True)
    tags = TaggableManager(blank=True)

    def __str__(self):
        return self.name


class Step(OrderedModel):  # django-ordered-model
    title = models.CharField(max_length=50)

    class Meta(OrderedModel.Meta):
        pass

    def __str__(self):
        return self.title


class Desk(OrderedModel):
    branch = models.ForeignKey(Branch, models.CASCADE)
    label = models.CharField(max_length=50)
    order_with_respect_to = "branch"

    class Meta(OrderedModel.Meta):
        pass

    def __str__(self):
        return self.label


class Opening(SingletonModel):  # django-solo
    hours = models.CharField(max_length=50, default="9 to 5")

    class Meta:
        verbose_name = "opening hours"

    def __str__(self):
        return "Opening hours"


# django-autocomplete-light, django-admin-autocomplete-filter
class Parcel(models.Model):
    name = models.CharField(max_length=50)
    branch = models.ForeignKey(Branch, models.CASCADE)
    also_to = models.ManyToManyField(Branch, blank=True, related_name="+")
    tags = TaggableManager(blank=True)

    def __str__(self):
        return self.name


class Supplier(models.Model):  # The recipe in docs/guides/price-lists.md
    name = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.name


class Product(models.Model):
    supplier = models.ForeignKey(Supplier, models.CASCADE)
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=50)
    price = models.DecimalField(max_digits=8, decimal_places=2)

    class Meta:
        unique_together = [("supplier", "code")]

    def __str__(self):
        return self.name
