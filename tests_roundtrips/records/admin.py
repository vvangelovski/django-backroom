import django
from django import forms
from django.contrib import admin
from django.contrib.admin.widgets import (
    AdminDateWidget,
    FilteredSelectMultiple,
    ForeignKeyRawIdWidget,
)
from django.contrib.contenttypes.admin import GenericTabularInline
from django.db import connection

from . import models


@admin.register(models.Text)
class TextAdmin(admin.ModelAdmin):
    rich_text_fields = ["rich"]


@admin.register(models.Number, models.Moment, models.Attachment)
class PlainAdmin(admin.ModelAdmin):
    pass


class LocalForm(forms.ModelForm):
    class Meta:
        model = models.LocalNumber
        fields = "__all__"  # noqa: DJ007
        localized_fields = "__all__"


@admin.register(models.LocalNumber)
class LocalNumberAdmin(admin.ModelAdmin):
    form = LocalForm


class BoxedForm(forms.ModelForm):
    """Django gives a localized decimal a box for text, unless a project asks for this."""

    class Meta(LocalForm.Meta):
        model = models.BoxedNumber
        widgets = {
            "real": forms.NumberInput,
            "price": forms.NumberInput,
            "weight": forms.NumberInput,
        }


@admin.register(models.BoxedNumber)
class BoxedNumberAdmin(admin.ModelAdmin):
    form = BoxedForm


@admin.register(models.Choice)
class ChoiceAdmin(admin.ModelAdmin):
    radio_fields = {"radio": admin.HORIZONTAL, "radio_or_none": admin.VERTICAL}


@admin.register(models.Place, models.Coded)
class PlaceAdmin(admin.ModelAdmin):
    search_fields = ["name"]
    ordering = ["pk"]


class RelationForm(forms.ModelForm):
    class Meta:
        model = models.Relation
        fields = "__all__"  # noqa: DJ007
        widgets = {"many_ticked": forms.CheckboxSelectMultiple}


@admin.register(models.Relation)
class RelationAdmin(admin.ModelAdmin):
    form = RelationForm
    autocomplete_fields = ["searched", "many_searched"]
    if django.VERSION >= (3, 2):
        # Django's own page fails with it before.
        autocomplete_fields.append("searched_by_code")
    raw_id_fields = ["raw", "raw_by_code", "raw_coded", "many_raw"]
    radio_fields = {"radio": admin.VERTICAL}
    filter_horizontal = ["many_two_lists"]
    filter_vertical = ["many_coded"]


@admin.register(models.Conditional)
class ConditionalAdmin(admin.ModelAdmin):
    filter_horizontal = ["places"]
    conditional_fields = {
        "only_b": {"kind": "b"},
        "only_special": {"is_special": True},
        "only_high": {"level": 2},
        "places": {"kind": "b"},
        "below_b": {"only_b": "yes"},
    }


@admin.register(models.Hidden)
class HiddenAdmin(admin.ModelAdmin):
    exclude = ["left_out"]
    readonly_fields = ["read_only", "extra_places"]


class LineInline(admin.TabularInline):
    model = models.Line
    extra = 2


class OrderedInline(admin.TabularInline):
    model = models.Ordered
    ordering_field = "position"
    extra = 1


class PagedInline(admin.StackedInline):
    model = models.Paged
    per_page = 2
    extra = 1


class LaterInline(admin.TabularInline):
    model = models.Later
    lazy = True
    extra = 1


class KeyedInline(admin.TabularInline):
    model = models.Keyed
    extra = 2


class SpecialInline(admin.StackedInline):
    model = models.Special
    extra = 1


class OnlyInline(admin.StackedInline):
    model = models.Only


class MembershipInline(admin.TabularInline):
    model = models.Membership
    autocomplete_fields = ["place"]
    extra = 1


class LinkInline(GenericTabularInline):
    model = models.Link
    extra = 1


@admin.register(models.Parent, models.Child)
class ParentAdmin(admin.ModelAdmin):
    save_as = True
    inlines = [
        LineInline,
        OrderedInline,
        PagedInline,
        LaterInline,
        KeyedInline,
        SpecialInline,
        OnlyInline,
        MembershipInline,
        LinkInline,
    ]


@admin.register(models.Listed)
class ListedAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "text",
        "amount",
        "at",
        "level",
        "done",
        "place",
        "places_",
    ]
    list_editable = ["text", "amount", "at", "level", "done", "place"]
    ordering = ["pk"]

    def places_(self, obj):
        return obj.places.count()


class CentsField(forms.DecimalField):
    """Shows cents as euros, and stores them as cents."""

    def prepare_value(self, value):
        return f"{value / 100:.2f}" if isinstance(value, int) else value

    def clean(self, value):
        return int(super().clean(value) * 100)


class FlagsField(forms.MultipleChoiceField):
    """Several boxes to tick for one column of text."""

    widget = forms.CheckboxSelectMultiple

    def prepare_value(self, value):
        return value.split(",") if isinstance(value, str) else value

    def clean(self, value):
        return ",".join(super().clean(value))


class AmountBox(forms.MultiWidget):
    def __init__(self, attrs=None):
        units = forms.Select(choices=[("kg", "kg"), ("l", "l")])
        super().__init__([forms.NumberInput(), units], attrs)

    def decompress(self, value):
        return value.split(" ") if value else ["", "kg"]


class AmountField(forms.MultiValueField):
    widget = AmountBox

    def __init__(self, **kwargs):
        kwargs.pop("max_length", None)
        super().__init__([forms.DecimalField(), forms.CharField()], **kwargs)

    def compress(self, values):
        return f"{values[0]} {values[1]}" if values and values[0] else ""


class ShoutBox(forms.TextInput):
    """Shows it in small letters and stores it in capitals."""

    def format_value(self, value):
        return value.lower() if value else value

    def value_from_datadict(self, data, files, name):
        value = super().value_from_datadict(data, files, name)
        return value.upper() if value else value


class OwnTwoLists(FilteredSelectMultiple):
    pass


class OwnRawId(ForeignKeyRawIdWidget):
    pass


class OwnForm(forms.ModelForm):
    price = CentsField()
    flags = FlagsField(choices=[("a", "A"), ("b", "B"), ("c", "C")], required=False)
    amount = AmountField(required=False)
    german_day = forms.DateField(
        input_formats=["%d.%m.%Y"],
        widget=AdminDateWidget(format="%d.%m.%Y"),
        required=False,
    )
    places = forms.ModelMultipleChoiceField(
        models.Place.objects.order_by("pk"),
        required=False,
        widget=OwnTwoLists("places", False),
    )

    class Meta:
        model = models.Own
        fields = "__all__"  # noqa: DJ007
        widgets = {
            "shout": ShoutBox,
            "raw": OwnRawId(models.Own._meta.get_field("raw").remote_field, admin.site),
        }


@admin.register(models.Own)
class OwnAdmin(admin.ModelAdmin):
    form = OwnForm


if models.HAS_JSON:
    admin.site.register(models.Json)

if connection.vendor == "postgresql":

    class SeveralRowInline(admin.TabularInline):
        model = models.SeveralRow
        extra = 1

    @admin.register(models.Several)
    class SeveralAdmin(admin.ModelAdmin):
        inlines = [SeveralRowInline]
