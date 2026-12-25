"""One form with nearly every kind of field, bookings that can't overlap, and a list for a phone."""

from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from django.utils import timezone

from backroom.actions import action
from backroom.filters import AutocompleteFilter, DateRangeFilter, MultipleChoiceFilter

from .models import Amenity, Booking, Cleaning, Guest, Home, Owner, Season

admin.site.site_header = "Seaview Homes"
admin.site.site_url = None


@admin.register(Owner)
class OwnerAdmin(admin.ModelAdmin):
    icon = "briefcase"
    list_display = ["name", "email", "phone"]
    search_fields = ["name", "email"]


@admin.register(Amenity)
class AmenityAdmin(admin.ModelAdmin):
    icon = "tag"
    search_fields = ["name"]


@admin.register(Guest)
class GuestAdmin(admin.ModelAdmin):
    icon = "user"
    list_display = ["name", "email", "phone"]
    search_fields = ["name", "email", "phone"]


class SeasonFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        seasons = sorted(
            (
                form.instance
                for form in self.forms
                if form.is_valid()
                and form.cleaned_data
                and not form.cleaned_data.get("DELETE")
            ),
            key=lambda season: season.first,
        )
        for one, other in zip(seasons, seasons[1:]):
            if other.first <= one.last:
                raise ValidationError(f"{one} and {other} overlap.")


class SeasonInline(admin.TabularInline):
    model = Season
    formset = SeasonFormSet
    extra = 0
    tab = True


class HomeForm(forms.ModelForm):
    class Meta:
        widgets = {
            # Widgets of Django's that the admin doesn't use by itself.
            "calendar_colour": forms.TextInput(attrs={"type": "color"}),
            "address": forms.Textarea(attrs={"rows": 3}),
        }


@admin.register(Home)
class HomeAdmin(admin.ModelAdmin):
    icon = "house"
    form = HomeForm
    list_display = ["name", "kind", "owner", "sleeps", "nightly_price", "is_listed"]
    list_editable = ["nightly_price"]
    list_filter = [
        ("kind", MultipleChoiceFilter),
        "is_listed",
        ("owner", AutocompleteFilter),
        ("amenities", MultipleChoiceFilter),
    ]
    search_fields = ["name", "address"]
    prepopulated_fields = {"slug": ["name"]}
    radio_fields = {"kind": admin.HORIZONTAL}
    autocomplete_fields = ["owner", "similar"]
    filter_horizontal = ["amenities"]
    rich_text_fields = ["description"]
    conditional_fields = {"pet_fee": {"pets_allowed": True}}
    readonly_fields = ["channel"]
    inlines = [SeasonInline]
    fieldsets = [
        (None, {"fields": [("name", "slug"), "kind", "owner"]}),
        (
            "The home",
            {
                "classes": ["tab"],
                "fields": [
                    "address",
                    ("sleeps", "size", "laundry"),
                    "description",
                    "amenities",
                    "similar",
                    "picture",
                ],
            },
        ),
        (
            "Letting",
            {
                "classes": ["tab"],
                "fields": [
                    ("nightly_price", "minimum_nights"),
                    "pets_allowed",
                    "pet_fee",
                    ("is_listed", "listed_from"),
                    ("check_in", "check_out", "cleaning_time"),
                ],
            },
        ),
        (
            "Office",
            {
                "classes": ["tab"],
                "fields": [
                    "contract",
                    "contact_email",
                    "listing_url",
                    "calendar_colour",
                    "lock_settings",
                    "channel",
                ],
            },
        ),
    ]

    @admin.display(description="Channel ID")
    def channel(self, obj):
        # A new home doesn't have its own yet, only a default that's different each time.
        return obj.channel_id if obj.pk else "Given when it’s saved"


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = [
        "guest",
        "home",
        "arrival",
        "departure",
        "people",
        "status",
        "price",
    ]
    list_filter = [
        ("status", MultipleChoiceFilter),
        ("home", AutocompleteFilter),
        ("arrival", DateRangeFilter),
    ]
    list_select_related = ["guest", "home"]
    search_fields = ["guest__name", "home__name"]
    date_hierarchy = "arrival"
    autocomplete_fields = ["home", "guest"]
    radio_fields = {"status": admin.HORIZONTAL}
    conditional_fields = {"cancelled_because": {"status": "cancelled"}}
    status_labels = {
        "status": {
            "requested": "warning",
            "confirmed": "success",
            "cancelled": "neutral",
        }
    }
    row_details = ["booked", "with_pet", "cancelled_because"]
    row_actions = ["confirm"]
    object_actions = ["confirm", "cancel"]
    fields = [
        "home",
        "guest",
        ("arrival", "departure"),
        ("people", "with_pet"),
        "status",
        "cancelled_because",
        "price",
        "booked",
    ]

    def save_model(self, request, obj, form, change):
        """Work out the price if there's none, or if what it was worked out from changed."""
        if change and {"home", "arrival", "departure", "with_pet"} & {
            *form.changed_data
        }:
            before = Booking.objects.select_related("home").get(pk=obj.pk)
            usual = obj.usual_price()
            if obj.price == before.price and obj.price != usual:
                if before.price == before.usual_price():
                    obj.price = usual
                    self.message_user(request, f"The price is now {usual}.")
                else:
                    self.message_user(
                        request,
                        f"The price is still {obj.price}, which someone agreed on. "
                        f"The usual one would be {usual}.",
                        "warning",
                    )
        if obj.price is None:
            obj.price = obj.usual_price()
        super().save_model(request, obj, form, change)

    def has_confirm_permission(self, request, obj=None):
        is_open = obj is None or obj.status == Booking.Status.REQUESTED
        return is_open and self.has_change_permission(request, obj)

    def has_cancel_permission(self, request, obj=None):
        is_on = obj is None or obj.status != Booking.Status.CANCELLED
        return is_on and self.has_change_permission(request, obj)

    @action(description="Confirm", permissions=["confirm"])
    def confirm(self, request, obj):
        obj.status = Booking.Status.CONFIRMED
        obj.save()
        self.log_change(request, obj, "Confirmed.")
        self.message_user(request, f"{obj} is confirmed.")

    @action(
        description="Cancel",
        permissions=["cancel"],
        confirm="Cancel this booking? To note a reason, choose Cancelled in the form instead.",
        danger=True,
    )
    def cancel(self, request, obj):
        obj.status = Booking.Status.CANCELLED
        obj.save()
        self.log_change(request, obj, "Cancelled.")
        self.message_user(request, f"{obj} is cancelled.")


@admin.register(Cleaning)
class CleaningAdmin(admin.ModelAdmin):
    """The office plans these. A cleaner sees their own, and can only report on them."""

    icon = "clipboard-list"

    list_display = ["home", "day", "address", "cleaner", "is_done"]
    list_filter = ["is_done", ("day", DateRangeFilter)]
    list_select_related = ["home", "cleaner"]
    autocomplete_fields = ["home"]
    row_actions = ["finish"]
    object_actions = ["finish", "reopen"]
    fields = ["home", "address", "day", "cleaner", "is_done", "remarks", "picture"]
    readonly_fields = ["address"]

    @admin.display(description="Address")
    def address(self, obj):
        return obj.home.address if obj.pk else None

    def get_list_display(self, request):
        columns = super().get_list_display(request)
        if self.plans(request):
            return columns
        return [name for name in columns if name != "cleaner"]

    def plans(self, request):
        return request.user.has_perm("homes.add_cleaning")

    def get_queryset(self, request):
        cleanings = super().get_queryset(request)
        return (
            cleanings if self.plans(request) else cleanings.filter(cleaner=request.user)
        )

    def get_readonly_fields(self, request, obj=None):
        if self.plans(request):
            return self.readonly_fields
        return ["home", "address", "day", "cleaner", "is_done"]

    def has_finish_permission(self, request, obj=None):
        is_due = obj is None or (not obj.is_done and obj.day <= timezone.localdate())
        return is_due and self.has_change_permission(request, obj)

    def has_reopen_permission(self, request, obj=None):
        is_done = obj is None or obj.is_done
        return is_done and self.has_change_permission(request, obj)

    @action(description="Mark as done", permissions=["finish"])
    def finish(self, request, obj):
        obj.is_done, obj.finished = True, timezone.now()
        obj.save()
        self.log_change(request, obj, "Marked as done.")
        self.message_user(request, f"{obj} is done. Thank you!")

    @action(description="Not done after all", permissions=["reopen"])
    def reopen(self, request, obj):
        obj.is_done, obj.finished = False, None
        obj.save()
        self.log_change(request, obj, "Not done after all.")
        self.message_user(request, f"{obj} is on the list again.")
