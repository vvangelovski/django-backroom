"""As each package's documentation has it."""

import django
from admin_auto_filters.filters import AutocompleteFilter
from adminsortable2.admin import (
    SortableAdminBase,
    SortableAdminMixin,
    SortableInlineAdminMixin,
)
from dal import autocomplete, forward
from django import forms
from django.contrib import admin
from guardian.admin import GuardedModelAdmin
from import_export import resources
from import_export.admin import ImportExportActionModelAdmin, ImportExportMixin
from modeltranslation.admin import TabbedTranslationAdmin
from mptt.admin import DraggableMPTTAdmin
from ordered_model.admin import (
    OrderedInlineModelAdminMixin,
    OrderedModelAdmin,
    OrderedTabularInline,
)
from rangefilter.filters import (
    DateRangeFilter,
    DateTimeRangeFilter,
    NumericRangeFilter,
)
from reversion.admin import VersionAdmin
from simple_history.admin import SimpleHistoryAdmin
from solo.admin import SingletonModelAdmin
from treebeard.admin import TreeAdmin
from treebeard.forms import movenodeform_factory

from .models import (
    Aisle,
    Area,
    Article,
    Book,
    Branch,
    Comment,
    Desk,
    Everything,
    Folder,
    Genre,
    Invoice,
    InvoiceLine,
    Leaflet,
    Lesson,
    Opening,
    Parcel,
    Record,
    Shelf,
    Step,
    Topic,
    Track,
    Zone,
)


class BookResource(resources.ModelResource):
    class Meta:
        model = Book


class PriceList(resources.ModelResource):
    class Meta:
        model = Book
        name = "Price list"
        fields = ["id", "name", "price"]


@admin.register(Book)
class BookAdmin(ImportExportActionModelAdmin):
    resource_classes = [BookResource, PriceList]
    list_filter = [
        ("published", DateRangeFilter),
        ("price", NumericRangeFilter),
        ("created", DateTimeRangeFilter),
    ]


class TrackInline(SortableInlineAdminMixin, admin.TabularInline):
    model = Track
    extra = 0


@admin.register(Record)
class RecordAdmin(SortableAdminBase, SimpleHistoryAdmin):
    inlines = [TrackInline]
    history_list_display = ["price"]


class CommentInline(admin.TabularInline):
    model = Comment
    extra = 1


@admin.register(Article)
class ArticleAdmin(VersionAdmin):
    inlines = [CommentInline]
    row_actions = ["make_free"]

    def make_free(self, request, obj):
        obj.price = 0
        obj.save()


@admin.register(Folder)
class FolderAdmin(GuardedModelAdmin):
    pass


@admin.register(Everything)
class EverythingAdmin(ImportExportMixin, GuardedModelAdmin, SimpleHistoryAdmin):
    pass


@admin.register(Track)
class TrackAdmin(SortableAdminMixin, admin.ModelAdmin):
    list_display = ["title", "record"]


@admin.register(Shelf)
class ShelfAdmin(DraggableMPTTAdmin):
    search_fields = ["name"]


@admin.register(Topic)
class TopicAdmin(TreeAdmin):
    form = movenodeform_factory(Topic)
    list_display = ["name", "depth"]
    search_fields = ["name"]


@admin.register(Zone)
class ZoneAdmin(TreeAdmin):
    form = movenodeform_factory(Zone)


@admin.register(Area)
class AreaAdmin(TreeAdmin):
    form = movenodeform_factory(Area)


@admin.register(Genre)
class GenreAdmin(TreeAdmin):
    form = movenodeform_factory(Genre)


@admin.register(Aisle)
class AisleAdmin(DraggableMPTTAdmin):
    pass


admin.site.register(Lesson)


class InvoiceLineInline(admin.TabularInline):
    model = InvoiceLine


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ["number", "total", "paid"]
    list_editable = ["paid"]
    list_filter = ["total_currency"]
    inlines = [InvoiceLineInline]


@admin.register(Leaflet)
class LeafletAdmin(TabbedTranslationAdmin):
    list_display = ["title", "copies"]


class DeskInline(OrderedTabularInline):
    model = Desk
    fields = ["label", "move_up_down_links"]
    readonly_fields = ["move_up_down_links"]
    ordering = ["order"]
    extra = 0


@admin.register(Branch)
class BranchAdmin(OrderedInlineModelAdminMixin, admin.ModelAdmin):
    list_display = ["name", "country", "phone"]
    list_filter = ["country", "tags"]
    search_fields = ["name"]
    inlines = [DeskInline]


@admin.register(Step)
class StepAdmin(OrderedModelAdmin):
    list_display = ["title", "move_up_down_links"]


@admin.register(Opening)
class OpeningAdmin(SingletonModelAdmin):
    pass


class SearchBox(autocomplete.ModelSelect2):
    """As many projects have one, for their own choices or attributes."""


class ParcelForm(forms.ModelForm):
    class Meta:
        model = Parcel
        fields = "__all__"  # noqa: DJ007
        widgets = {
            "branch": SearchBox(
                "branches", forward=["name", forward.Const("shop", "from")]
            ),
            "also_to": autocomplete.ModelSelect2Multiple("branches"),
            "tags": autocomplete.TaggitSelect2("tags"),
        }


class BranchFilter(AutocompleteFilter):
    title = "branch"
    field_name = "branch"


@admin.register(Parcel)
class ParcelAdmin(admin.ModelAdmin):
    form = ParcelForm
    # Version 0.7.1 of the package fails on Django 6.1.
    list_filter = [BranchFilter] if django.VERSION < (6, 1) else []
