from dal import autocomplete
from django.contrib import admin
from django.urls import include, path
from library.models import Branch
from taggit.models import Tag

from backroom import site_urls


class Branches(autocomplete.Select2QuerySetView):
    """As the documentation of django-autocomplete-light has it."""

    create_field = "name"

    def get_queryset(self):
        found = Branch.objects.filter(name__icontains=self.q).order_by("name")
        # Sent along by the form of a parcel.
        if self.forwarded.get("name") == "Heavy" and self.forwarded.get("from"):
            found = found.exclude(name="Loft")
        return found


class Tags(autocomplete.Select2QuerySetView):
    def get_queryset(self):
        return Tag.objects.filter(name__istartswith=self.q).order_by("name")


urlpatterns = [
    path("admin/", site_urls(admin.site)),
    path("branches/", Branches.as_view(), name="branches"),
    path("tags/", Tags.as_view(), name="tags"),
    path("hijack/", include("hijack.urls")),
    path("django-admin/", admin.site.urls),
]
