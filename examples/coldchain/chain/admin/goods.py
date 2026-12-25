"""Customers' goods, and where they've been."""

from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from django.utils import timezone

from backroom import progress
from backroom.actions import action
from backroom.filters import AutocompleteFilter

from .. import reports
from ..charts import temperature_chart
from ..models import Goods, Place, Stay
from .common import STATES, ask, in_background


def check_range(place, goods):
    if not place.range.fits(goods.range):
        raise ValidationError(
            f"It may be {place.range.limits} in {place}, "
            f"and these need {goods.range.limits}."
        )


class StayFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        for form in self.forms:
            if self.instance.range_id and form.is_valid() and form.has_changed():
                place = form.cleaned_data.get("place")
                if place and place.is_cooled:
                    check_range(place, self.instance)
        stays = sorted(
            (
                form.cleaned_data
                for form in self.forms
                if form.is_valid()
                and form.cleaned_data.get("arrived")
                and not form.cleaned_data.get("DELETE")
            ),
            key=lambda stay: stay["arrived"],
        )
        for before, after in zip(stays, stays[1:]):
            if before["left"] is None or before["left"] > after["arrived"]:
                raise ValidationError(
                    f"They can’t be in {after['place']} before they left "
                    f"{before['place']}."
                )


class StayInline(admin.TabularInline):
    model = Stay
    formset = StayFormSet
    verbose_name_plural = "where they’ve been"
    autocomplete_fields = ["place"]
    extra = 0
    can_delete = False


class HereFilter(admin.SimpleListFilter):
    title = "where"
    parameter_name = "where"

    def lookups(self, request, model_admin):
        return [("here", "With us"), ("gone", "Delivered"), ("never", "Never arrived")]

    def queryset(self, request, queryset):
        here = Stay.objects.filter(left=None).values("goods")
        if self.value() == "here":
            return queryset.filter(pk__in=here)
        if self.value() == "gone":
            return queryset.exclude(pk__in=here).exclude(stays=None).distinct()
        if self.value() == "never":
            return queryset.filter(stays=None)
        return queryset


class MoveForm(forms.Form):
    place = forms.ModelChoiceField(
        Place.objects.filter(kind__in=Place.COOLED).select_related("range"), label="To"
    )

    def __init__(self, *args, goods, **kwargs):
        super().__init__(*args, **kwargs)
        self.goods = goods
        field = self.fields["place"]
        if goods.here:
            field.queryset = field.queryset.exclude(pk=goods.here.place_id)
        field.label_from_instance = lambda place: f"{place} ({place.range.limits})"

    def clean_place(self):
        place = self.cleaned_data["place"]
        check_range(place, self.goods)
        return place


@admin.register(Goods)
class GoodsAdmin(admin.ModelAdmin):
    icon = "package"
    search_fields = ["product", "batch", "customer__name"]
    autocomplete_fields = ["customer"]
    inlines = [StayInline]
    actions = ["write_reports"]
    row_actions = ["move"]
    object_actions = ["move", "deliver"]
    row_details = ["chart", StayInline]
    status_labels = {"state": STATES}
    fields = ["customer", "product", ("batch", "boxes"), "range"]

    def get_queryset(self, request):
        goods = super().get_queryset(request).visible_to(request.user)
        return goods.select_related("customer", "range").prefetch_related(
            "stays__place__sensors"
        )

    def get_list_display(self, request):
        columns = ["product", "batch", "boxes", "where", "temperature", "state"]
        return columns if request.user.is_customer else ["customer", *columns]

    def get_list_display_links(self, request, list_display):
        return ["product"]

    def get_list_filter(self, request):
        filters = [HereFilter, "range"]
        # Customers: they may not know who else is one.
        return (
            filters
            if request.user.is_customer
            else [("customer", AutocompleteFilter), *filters]
        )

    def has_delete_permission(self, request, obj=None):
        allowed = super().has_delete_permission(request, obj)
        return allowed and (obj is None or not obj.stays.exists())

    @admin.display(description="Where", empty_value="–")
    def where(self, goods):
        if goods.here:
            return goods.here.place.name
        return "Delivered" if goods.stays.all() else None

    @admin.display(description="Now")
    def temperature(self, goods):
        return goods.temperature

    @admin.display(description="State")
    def state(self, goods):
        return goods.state_label

    def chart(self, goods):
        if not goods.here:
            return "They aren’t with us now."
        # Only since they arrived there. What was before is about someone else's goods.
        hours = (timezone.now() - goods.here.arrived).total_seconds() / 3600
        return temperature_chart(
            f"{goods.here.place.name}, in °C",
            [goods.here.place],
            hours=max(1, min(14 * 24, hours)),
            points=48,
            note=f"Since they arrived there. These need {goods.range.limits}.",
        )

    @action(description="Move", permissions=["change"])
    def move(self, request, goods):
        form = MoveForm(request.POST if "place" in request.POST else None, goods=goods)
        if not form.is_valid():
            return ask(request, f"Move {goods}", form, "Move", "They arrive there now.")
        now, place = timezone.now(), form.cleaned_data["place"]
        self.leave(goods, now)
        Stay.objects.create(goods=goods, place=place, arrived=now)
        self.log_change(request, goods, f"Moved to {place}.")
        self.message_user(request, f"{goods} is in {place} now.")

    def leave(self, goods, now):
        for stay in goods.stays.filter(left=None):
            stay.left = now
            stay.save(update_fields=["left"])

    def has_deliver_permission(self, request, obj=None):
        is_here = obj is None or obj.here is not None
        return is_here and self.has_change_permission(request, obj)

    @action(
        description="Delivered",
        permissions=["deliver"],
        confirm="Have these been handed to the customer?",
    )
    def deliver(self, request, goods):
        self.leave(goods, timezone.now())
        self.log_change(request, goods, "Delivered.")
        self.message_user(request, f"{goods} is delivered.")

    def has_write_permission(self, request, obj=None):
        return request.user.has_perm("chain.add_report")

    @admin.action(description="Write reports", permissions=["write"])
    def write_reports(self, request, queryset):
        keys = list(queryset.values_list("pk", flat=True))
        job = progress.start(request, "Writing reports", total=len(keys))
        in_background(reports.draft_many, job.key, keys)
