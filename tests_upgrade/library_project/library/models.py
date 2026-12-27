from django.db import models


class Author(models.Model):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Book(models.Model):
    title = models.CharField(max_length=100)
    author = models.ForeignKey(Author, models.PROTECT)
    price = models.DecimalField(max_digits=6, decimal_places=2)
    bought = models.DateField()
    notes = models.TextField(blank=True)

    def __str__(self):
        return self.title


class Loan(models.Model):
    book = models.ForeignKey(Book, models.CASCADE, related_name="loans")
    reader = models.CharField(max_length=100)
    days = models.PositiveIntegerField(default=14)

    def __str__(self):
        return self.reader


class Letter(models.Model):
    """What the project does on the side each time someone saves a book."""

    book = models.ForeignKey(Book, models.CASCADE)
    text = models.CharField(max_length=200)

    def __str__(self):
        return self.text
