"""A wholesale food shop, in the spirit of Microsoft's Northwind sample."""

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Category(models.Model):
    name = models.CharField(max_length=50, unique=True)
    slug = models.SlugField(help_text="Used in the web address.")
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Tag(models.Model):
    name = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.name


class Supplier(models.Model):
    name = models.CharField(max_length=100)
    country = models.CharField(max_length=50)
    email = models.EmailField(blank=True)
    website = models.URLField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Photo(models.Model):
    """The farm or the workshop, in the order that the shop shows them."""

    supplier = models.ForeignKey(Supplier, models.CASCADE, related_name="photos")
    picture = models.ImageField(upload_to="photos")
    alt_text = models.CharField(
        "alternative text",
        max_length=200,
        blank=True,
        help_text="What it shows, for people who can’t see it.",
    )
    caption = models.CharField(max_length=200, blank=True)
    credit = models.CharField(max_length=100, blank=True)
    # "42% 31%", for object-position in the shop's own stylesheet.
    focus = models.CharField(max_length=20, blank=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self):
        return self.caption or self.alt_text or self.picture.name


class Customer(models.Model):
    company = models.CharField(max_length=100)
    contact = models.CharField(max_length=100, blank=True)
    city = models.CharField(max_length=50, blank=True)
    country = models.CharField(max_length=50, blank=True)

    class Meta:
        ordering = ["company"]

    def __str__(self):
        return self.company


class Shipper(models.Model):
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=30, blank=True)

    def __str__(self):
        return self.name


class Product(models.Model):
    class Status:
        DRAFT = "draft"
        PUBLISHED = "published"
        choices = [(DRAFT, "Draft"), (PUBLISHED, "Published")]

    name = models.CharField(max_length=100, help_text="As shown in the catalogue.")
    category = models.ForeignKey(Category, models.PROTECT)
    supplier = models.ForeignKey(Supplier, models.SET_NULL, null=True, blank=True)
    tags = models.ManyToManyField(Tag, blank=True)
    image = models.ImageField(upload_to="products", blank=True)
    description = models.TextField(blank=True)
    unit_price = models.DecimalField(
        max_digits=8, decimal_places=2, validators=[MinValueValidator(0)]
    )
    units_in_stock = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.DRAFT
    )
    discontinued = models.BooleanField(default=False)
    available_from = models.DateField(null=True, blank=True)
    offer_ends = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Order(models.Model):
    class Status:
        OPEN = "open"
        SHIPPED = "shipped"
        REFUNDED = "refunded"
        CANCELLED = "cancelled"
        choices = [
            (OPEN, "Open"),
            (SHIPPED, "Shipped"),
            (REFUNDED, "Refunded"),
            (CANCELLED, "Cancelled"),
        ]

    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.OPEN
    )
    reason = models.TextField(blank=True, help_text="Why it was refunded or cancelled.")
    customer = models.ForeignKey(Customer, models.PROTECT)
    shipper = models.ForeignKey(Shipper, models.SET_NULL, null=True, blank=True)
    ordered = models.DateField(default=timezone.localdate)
    required = models.DateField(null=True, blank=True)
    shipped = models.DateField(null=True, blank=True)
    products = models.ManyToManyField(Product, through="OrderLine")

    def __str__(self):
        return f"Order {self.pk}"

    def clean(self):
        if self.status == self.Status.SHIPPED and not self.shipped:
            self.shipped = timezone.localdate()
        if self.status == self.Status.OPEN:
            self.shipped = None
        for name in ["required", "shipped"]:
            date = getattr(self, name)
            if date and self.ordered and date < self.ordered:
                raise ValidationError({name: "This is before the order was placed."})


class OrderLine(models.Model):
    order = models.ForeignKey(Order, models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, models.PROTECT)
    unit_price = models.DecimalField(
        max_digits=8, decimal_places=2, validators=[MinValueValidator(0)]
    )
    quantity = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "product"], name="one_line_per_product"
            )
        ]

    def __str__(self):
        return f"{self.quantity} × {self.product}"
