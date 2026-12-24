# Tutorial

We'll build the admin of a small library: books, authors and loans. It takes about
fifteen minutes, and assumes you've made a Django project before.

## Start a project

You need Python 3.10 or later and Django 3.2 or later. Backroom also runs on [older
versions](guides/moving-over.md#older-versions-of-django), but the code here would look a
little different.

Backroom isn't released yet, so it's installed from a clone of its repository. In a new, empty
folder:

```sh
git clone https://github.com/vvangelovski/django-backroom.git ../django-backroom
python -m venv .venv && source .venv/bin/activate
pip install ../django-backroom
django-admin startproject library .
python manage.py startapp books
```

This installs Django too. On Windows, activate with `.venv\Scripts\activate`.

Add `"backroom"` and `"books"` to `library/settings.py`. Keep `django.contrib.admin`: it holds your
registrations and the change log.

```python
INSTALLED_APPS = [
    "backroom",
    "books",
    "django.contrib.admin",
    # ...the rest stays as it was
]
```

In `library/urls.py`, hand the admin site to Backroom:

```python
from django.contrib import admin
from django.urls import path

from backroom import site_urls

urlpatterns = [
    path("admin/", site_urls(admin.site)),
]
```

## Add models

Put this in `books/models.py`:

```python
from django.db import models


class Author(models.Model):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Book(models.Model):
    title = models.CharField(max_length=200)
    author = models.ForeignKey(Author, on_delete=models.PROTECT)
    pages = models.PositiveIntegerField(null=True, blank=True)
    summary = models.TextField(blank=True)
    withdrawn = models.BooleanField(default=False)
    reason = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return self.title


class Loan(models.Model):
    book = models.ForeignKey(Book, on_delete=models.CASCADE)
    borrower = models.CharField(max_length=100)
    due = models.DateField()
    returned = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"{self.book} to {self.borrower}"
```

And this in `books/admin.py`. It's ordinary Django:

```python
from django.contrib import admin

from .models import Author, Book, Loan


@admin.register(Author)
class AuthorAdmin(admin.ModelAdmin):
    search_fields = ["name"]


class LoanInline(admin.TabularInline):
    model = Loan
    extra = 0


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ["title", "author", "pages", "withdrawn"]
    list_filter = ["withdrawn", "author"]
    search_fields = ["title", "author__name"]
    autocomplete_fields = ["author"]
    inlines = [LoanInline]
```

Create the tables and someone to log in as, then start the server:

```sh
python manage.py makemigrations books
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open <http://127.0.0.1:8000/admin/> and log in. Add an author and a few books, each
with a loan or two. The author box searches as you type, and its *Add* link adds an
author without leaving the book.

## Show fields only when they matter

From here on, we add to `books/admin.py` step by step. The server notices each change, so
reloading the page is enough.

A reason only makes sense for a withdrawn book. Add this to `BookAdmin`, below `inlines`:

```python
    conditional_fields = {"reason": {"withdrawn": True}}
```

Reload a book and tick *Withdrawn*. The reason appears.

## Use tabs

Now give the form some structure, and the summary a text editor. This goes into `BookAdmin` too:

```python
    rich_text_fields = ["summary"]
    fieldsets = [
        (None, {"fields": ["title", "author", "pages"]}),
        ("Summary", {"classes": ["tab"], "fields": ["summary"]}),
        ("Withdrawal", {"classes": ["tab"], "fields": ["withdrawn", "reason"]}),
    ]
```

Add `tab = True` to `LoanInline` to put the loans in a tab as well.

## Add a button

Librarians take books back all day, so give loans their own list with a button on each
row. The imports go to the top of `books/admin.py`, and the class to the end:

```python
from django.utils import timezone

from backroom.actions import action


@admin.register(Loan)
class LoanAdmin(admin.ModelAdmin):
    list_display = ["book", "borrower", "due", "returned"]
    row_actions = ["take_back"]

    def has_return_permission(self, request, obj=None):
        is_out = obj is None or obj.returned is None
        return is_out and self.has_change_permission(request, obj)

    @action(description="Take back", permissions=["return"])
    def take_back(self, request, obj):
        obj.returned = timezone.localdate()
        obj.save()
        self.log_change(request, obj, "Took it back.")
        self.message_user(request, f"{obj.book} is back.")
```

`permissions=["return"]` means that `has_return_permission()` decides who gets the button. It's
asked about each loan, so the button is only on those that are still out.

## Make it yours

Add a colour and a home page at the end of `library/settings.py`:

```python
BACKROOM = {
    "ACCENT": "#7a2e3b",
    "HOME": "books.dashboard.home",
}
```

Then write `books/dashboard.py`:

```python
from django.urls import reverse
from django.utils import timezone

from backroom.dashboard import Number, Table

from .models import Loan


def home(request):
    if not request.user.has_perm("books.view_loan"):
        return []
    out = Loan.objects.filter(returned=None)
    late = out.filter(due__lt=timezone.localdate()).select_related("book")
    return [
        Number("Out on loan", out.count(), url=reverse("admin:books_loan_changelist")),
        Number("Late", late.count()),
        Table(
            "Late loans",
            ["Book", "Borrower", "Due"],
            [[loan.book, loan.borrower, loan.due] for loan in late[:10]],
            empty="Nothing is late.",
        ),
    ]
```

Open the home page to see the figures above the list of models.

That's a complete admin. From here, the guides go into each part: [lists](guides/lists.md),
[forms](guides/forms.md), [inlines](guides/inlines.md), [buttons](guides/actions.md),
the [home page](guides/home-page.md) and the [look](guides/look.md).
