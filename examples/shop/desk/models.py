from django.conf import settings
from django.db import models
from shop.models import Order, OrderLine


class DeskOrder(Order):
    """The same orders as in the shop, with another ``ModelAdmin``."""

    class Meta:
        proxy = True
        ordering = ["-ordered", "-pk"]
        verbose_name = "desk order"

    @property
    def lines_to_pack(self):
        return self.lines.select_related("product", "packed")

    @property
    def packed_count(self):
        return self.lines.exclude(packed=None).count()

    @property
    def tracking_number(self):
        return f"HW-{self.pk:06}"


class PackedLine(models.Model):
    """Exists once a line of an order is in the box."""

    line = models.OneToOneField(OrderLine, models.CASCADE, related_name="packed")

    def __str__(self):
        return f"{self.line_id} is packed"


class Note(models.Model):
    order = models.ForeignKey(Order, models.CASCADE, related_name="notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)
    text = models.CharField(max_length=200)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.text
