"""The models that the recipes in the documentation have in mind."""

from django.conf import settings
from django.contrib.contenttypes.fields import GenericRelation
from django.core.files.storage import FileSystemStorage
from django.db import models


class Order(models.Model):
    customer = models.CharField(max_length=100)
    ordered = models.DateField()
    remarks = models.CharField(max_length=100, blank=True)
    notes = GenericRelation("notes.Note")

    def __str__(self):
        return f"Order {self.pk}"


class OrderLine(models.Model):
    order = models.ForeignKey(Order, models.CASCADE, related_name="lines")
    product = models.CharField(max_length=100)
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=8, decimal_places=2)

    def __str__(self):
        return self.product


def private_files():
    return FileSystemStorage(location=settings.PRIVATE_ROOT)


class PreparedFile(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE)
    file = models.FileField(storage=private_files, upload_to="prepared")
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.file.name
