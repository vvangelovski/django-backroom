"""One form with nearly every kind of field, bookings that can't overlap, and a list for a phone."""

from functools import partial

from django import forms
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Exists, OuterRef
from django.forms.models import BaseInlineFormSet
from django.utils import timezone
from django.utils.html import format_html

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


class StayInline(admin.TabularInline):
    """What a guest has booked. They're changed on their own pages."""

    model = Booking
    verbose_name_plural = "stays"
    fields = ["home", "arrival", "departure", "status", "price"]
    show_change_link = True
    extra = 0

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Guest)
class GuestAdmin(admin.ModelAdmin):
    icon = "user"
    list_display = ["name", "email", "phone"]
    search_fields = ["name", "email", "phone"]
    inlines = [StayInline]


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
    list_display = [
        "name",
        "photo",
        "kind",
        "owner",
        "sleeps",
        "nightly_price",
        "on_offer",
    ]
    save_as = True
    list_editable = ["nightly_price"]
    list_filter = [
        ("kind", MultipleChoiceFilter),
        "is_listed",
        "pets_allowed",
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

    @admin.display(description="Picture")
    def photo(self, home):
        if not home.picture:
            return None
        # The name is beside it, so it needs no text of its own.
        return format_html(
            '<img src="{}" alt="" width="60" height="40" loading="lazy" '
            'style="object-fit: cover; border-radius: 4px">',
            home.picture.url,
        )

    @admin.display(description="Listed", boolean=True, ordering="is_listed")
    def on_offer(self, obj):
        return obj.is_listed and obj.listed_from <= timezone.localdate()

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
        ("departure", DateRangeFilter),
        "with_pet",
    ]
    list_select_related = ["guest", "home"]
    actions = ["confirm_all"]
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
    row_details = ["booked", "with_pet", "notes", "owed", "cancelled_because"]
    row_actions = ["confirm"]
    object_actions = ["confirm", "cancel"]
    fields = [
        "home",
        "guest",
        ("arrival", "departure"),
        ("people", "with_pet"),
        "status",
        "cancelled_because",
        ("price", "worked_out"),
        ("paid", "owed"),
        "notes",
        "booked",
    ]
    readonly_fields = ["worked_out", "owed"]

    @admin.display(description="Usual price")
    def worked_out(self, obj):
        if obj.pk is None:
            return None
        return f"{obj.explain_price()} = {obj.usual_price()}"

    @admin.display(description="Still to pay")
    def owed(self, obj):
        return None if obj.price is None else obj.price - obj.paid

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

    @admin.action(description="Confirm selected bookings", permissions=["change"])
    def confirm_all(self, request, queryset):
        requests = list(queryset.filter(status=Booking.Status.REQUESTED))
        for booking in requests:
            booking.status = Booking.Status.CONFIRMED
            booking.save()
            self.log_change(request, booking, "Confirmed.")
        self.message_user(request, f"{len(requests)} confirmed.")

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

    list_display = ["home", "day", "ready_by", "address", "cleaner", "is_done"]
    list_filter = ["is_done", ("day", DateRangeFilter)]
    list_select_related = ["home", "cleaner"]
    actions = ["finish_all"]
    autocomplete_fields = ["home"]
    row_actions = ["finish"]
    object_actions = ["finish", "reopen"]
    fields = [
        "home",
        "address",
        "door_code",
        ("day", "ready_by"),
        "cleaner",
        "is_done",
        "remarks",
        "picture",
    ]
    readonly_fields = ["address", "door_code", "ready_by"]

    @admin.display(description="Address")
    def address(self, obj):
        return obj.home.address if obj.pk else None

    @admin.display(description="Door code")
    def door_code(self, obj):
        # Not before the day. A cleaner sees no other settings of the lock.
        if obj.pk is None or obj.day > timezone.localdate():
            return "Shown on the day"
        if obj.is_done and obj.day < timezone.localdate():
            return None
        settings = obj.home.lock_settings
        return settings.get("code") if isinstance(settings, dict) else None

    @admin.display(description="Ready by")
    def ready_by(self, obj):
        if obj.pk is None:
            return None
        return obj.home.check_in if obj.is_urgent else "Any time"

    def get_list_filter(self, request):
        filters = super().get_list_filter(request)
        if not self.plans(request):
            return filters
        return [*filters, ("cleaner", admin.RelatedOnlyFieldListFilter)]

    def get_list_display(self, request):
        columns = super().get_list_display(request)
        if self.plans(request):
            return columns
        return [name for name in columns if name != "cleaner"]

    def plans(self, request):
        return request.user.has_perm("homes.add_cleaning")

    def get_queryset(self, request):
        arrivals = Booking.objects.exclude(status=Booking.Status.CANCELLED).filter(
            home=OuterRef("home"), arrival=OuterRef("day")
        )
        cleanings = super().get_queryset(request).annotate(is_urgent=Exists(arrivals))
        return (
            cleanings if self.plans(request) else cleanings.filter(cleaner=request.user)
        )

    def get_readonly_fields(self, request, obj=None):
        if self.plans(request):
            return self.readonly_fields
        return [*self.readonly_fields, "home", "day", "cleaner", "is_done"]

    def has_finish_permission(self, request, obj=None):
        is_due = obj is None or (not obj.is_done and obj.day <= timezone.localdate())
        return is_due and self.has_change_permission(request, obj)

    def has_reopen_permission(self, request, obj=None):
        if not self.has_change_permission(request, obj):
            return False
        if obj is None or self.plans(request):
            return obj is None or obj.is_done
        # For a slip of the finger. An old one is history.
        return obj.is_done and obj.day == timezone.localdate()

    def get_actions(self, request, action_location=None):
        # Django 6.1 has the second argument, and warns if it's missing here.
        location = {"action_location": action_location} if action_location else {}
        actions = super().get_actions(request, **location)
        # None in a pop-up, where a row is only picked.
        if actions and self.plans(request):
            for cleaner in get_user_model().objects.filter(
                groups__name="Cleaner", is_active=True
            ):
                name = f"give_to_{cleaner.pk}"
                label = f"Give to {cleaner}".replace("%", "%%")
                actions[name] = (partial(give, cleaner), name, label)
        return actions

    @admin.action(description="Mark selected as done", permissions=["change"])
    def finish_all(self, request, queryset):
        due = list(queryset.filter(is_done=False, day__lte=timezone.localdate()))
        for cleaning in due:
            cleaning.is_done, cleaning.finished = True, timezone.now()
            cleaning.save()
            self.log_change(request, cleaning, "Marked as done.")
        self.message_user(request, f"{len(due)} marked as done.")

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


def give(cleaner, model_admin, request, queryset):
    cleanings = list(queryset.filter(is_done=False))
    for cleaning in cleanings:
        cleaning.cleaner = cleaner
        cleaning.save()
        model_admin.log_change(request, cleaning, f"Given to {cleaner}.")
    model_admin.message_user(request, f"{len(cleanings)} given to {cleaner}.")
