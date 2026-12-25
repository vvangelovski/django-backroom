"""
Places in a tree, with maps, photos and texts.

Editors may change everything their permissions say. Rangers may too, but only for the places
they look after and what's below them. They see the rest of the guide.
"""

from django.contrib import admin
from django.contrib.contenttypes.admin import GenericTabularInline
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone
from treebeard.admin import TreeAdmin
from treebeard.forms import movenodeform_factory

from backroom.actions import action
from backroom.filters import AutocompleteFilter, MultipleChoiceFilter

from .models import Hut, Notice, Photo, Place, Trail, check_nearby

admin.site.site_header = "Park guide"
admin.site.site_url = None  # Only places have a page. See views.py.


def is_editor(user):
    return user.has_perm("guide.add_place")


def looked_after(user):
    """The places a ranger looks after, with everything below them."""
    below = Q(pk__in=[])
    for path in user.places.values_list("path", flat=True):
        below |= Q(path__startswith=path)
    return Place.objects.filter(below)


def may_change(user, place):
    return is_editor(user) or looked_after(user).filter(pk=place.pk).exists()


class PlaceForm(movenodeform_factory(Place)):
    """Only regions stand by themselves, and "root" is what the form starts with."""

    may_move = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.may_move:
            self.fields["treebeard_position"].disabled = True
            self.fields["treebeard_ref_node"].disabled = True

    def clean(self):
        data = super().clean()
        beside = data.get("treebeard_ref_node")
        if data.get("kind") != Place.Kind.REGION and not beside:
            self.add_error(
                "treebeard_ref_node",
                "Only a region stands by itself. Choose where this belongs.",
            )
            return data
        above = beside
        if beside and data.get("treebeard_position") == "sorted-sibling":
            above = beside.get_parent()
        others = above.get_children() if above else Place.get_root_nodes()
        name = data.get("name", "")
        if others.exclude(pk=self.instance.pk).filter(name__iexact=name).exists():
            self.add_error("name", f"There’s a {name} here already.")
        if above and data.get("boundary") and data["boundary"].valid:
            try:
                check_nearby(
                    [*above.get_ancestors(), above], "boundary", data["boundary"]
                )
            except ValidationError as error:
                self.add_error(None, error)
        return data


class PhotoInline(GenericTabularInline):
    model = Photo
    fields = ["picture", "caption", "alt_text", "credit", "focus", "position"]
    ordering_field = "position"
    tab = True
    gallery = True
    picture_fields = {
        "picture": {
            "alt": "alt_text",
            "focus": "focus",
            "ratios": ["free", ("Banner", "3:1"), ("Card", "4:3")],
            "max_size": 2400,
        }
    }


class TextlessFilter(admin.SimpleListFilter):
    title = "photos"
    parameter_name = "photos"

    def lookups(self, request, model_admin):
        return [("textless", "Without alternative text")]

    def queryset(self, request, queryset):
        if self.value() == "textless":
            textless = Photo.objects.filter(
                content_type=ContentType.objects.get_for_model(Place), alt_text=""
            )
            return queryset.filter(pk__in=textless.values("object_id"))
        return queryset


class MissingFilter(admin.SimpleListFilter):
    title = "missing"
    parameter_name = "missing"

    def lookups(self, request, model_admin):
        return [("text", "No text"), ("border", "No border on the map")]

    def queryset(self, request, queryset):
        if self.value() == "text":
            return queryset.filter(description="")
        if self.value() == "border":
            return queryset.filter(boundary=None)
        return queryset


@admin.register(Place)
class PlaceAdmin(TreeAdmin):
    form = PlaceForm
    list_display = ["name", "kind", "is_public"]
    list_filter = ["kind", "is_public", MissingFilter, TextlessFilter]
    search_fields = ["name"]
    autocomplete_fields = ["rangers"]
    radio_fields = {"kind": admin.HORIZONTAL}
    rich_text_fields = ["description"]
    inlines = [PhotoInline]
    fieldsets = [
        (None, {"fields": ["name", "kind", "is_public"]}),
        ("Text", {"classes": ["tab"], "fields": ["summary", "description"]}),
        ("Map", {"classes": ["tab"], "fields": ["boundary"]}),
        (
            "Where it belongs",
            {
                "classes": ["tab"],
                "fields": [
                    "treebeard_position",
                    "treebeard_ref_node",
                    "rangers",
                    "rangers_above",
                ],
            },
        ),
    ]

    readonly_fields = ["rangers_above"]

    # The ranger of the sample data can only look. Someone may well give rangers the
    # permission to change places, and that shouldn't be all of them.

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (
            obj is None or may_change(request.user, obj)
        )

    def has_move_permission(self, request, obj=None):
        """For dragging in the list. The form has ``PlaceForm.may_move``."""
        return is_editor(request.user)

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and (
            obj is None or may_change(request.user, obj)
        )

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return fields if is_editor(request.user) else [*fields, "rangers"]

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        form.may_move = is_editor(request.user)
        return form

    @admin.display(description="Also looked after by")
    def rangers_above(self, place):
        """A right goes down the tree, so moving a place changes who has it."""
        if not place.pk:
            return None
        found = [
            f"{ranger} ({above})"
            for above in place.get_ancestors().prefetch_related("rangers")
            for ranger in above.rangers.all()
        ]
        return ", ".join(found) or None

    def get_search_results(self, request, queryset, term):
        # Rangers choose from their own places. InPlaceAdmin refuses the others.
        found, has_doubles = super().get_search_results(request, queryset, term)
        is_choice = request.resolver_match.url_name == "autocomplete"
        if is_choice and not is_editor(request.user):
            found = found.filter(pk__in=looked_after(request.user))
        return found, has_doubles

    def get_lookup_label(self, place):
        return " › ".join(
            [*(above.name for above in place.get_ancestors()), place.name]
        )


class WithinFilter(AutocompleteFilter):
    """What belongs to a place or to anything below it."""

    def queryset(self, request, queryset):
        if not self.lookup_val:
            return queryset
        place = Place.objects.filter(pk=self.lookup_val[-1]).first()
        return (
            queryset.filter(place__path__startswith=place.path) if place else queryset
        )


class MineFilter(admin.SimpleListFilter):
    title = "looked after"
    parameter_name = "mine"

    def lookups(self, request, model_admin):
        return [("yes", "By you")]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(place__in=looked_after(request.user))
        return queryset


class InPlaceAdmin(admin.ModelAdmin):
    """For what belongs to a place."""

    autocomplete_fields = ["place"]
    list_select_related = ["place"]

    def get_list_filter(self, request):
        filters = super().get_list_filter(request)
        return filters if is_editor(request.user) else [MineFilter, *filters]

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (
            obj is None or may_change(request.user, obj.place)
        )

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and (
            obj is None or may_change(request.user, obj.place)
        )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "place" and not is_editor(request.user):
            kwargs["queryset"] = looked_after(request.user)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(Trail)
class TrailAdmin(InPlaceAdmin):
    icon = "map"
    list_display = ["name", "place", "grade", "km", "hours", "is_closed"]
    list_filter = [
        ("grade", MultipleChoiceFilter),
        "is_closed",
        ("path", admin.EmptyFieldListFilter),
        ("place", WithinFilter),
    ]
    search_fields = ["name", "place__name"]
    radio_fields = {"grade": admin.HORIZONTAL}
    rich_text_fields = ["description"]
    readonly_fields = ["km"]
    conditional_fields = {
        "closed_because": {"is_closed": True},
        "closed_until": {"is_closed": True},
    }
    status_labels = {
        "grade": {"easy": "success", "medium": "warning", "hard": "danger"},
    }
    row_details = ["closed_because", "closed_until"]
    object_actions = ["reopen"]
    inlines = [PhotoInline]
    fieldsets = [
        (None, {"fields": ["name", "place", ("grade", "hours")]}),
        (
            "Open or closed",
            {
                "classes": ["tab"],
                "fields": ["is_closed", "closed_because", "closed_until"],
            },
        ),
        ("Map", {"classes": ["tab"], "fields": ["path", "km"]}),
        ("Text", {"classes": ["tab"], "fields": ["description"]}),
    ]

    @admin.display(description="Length in km")
    def km(self, obj):
        return obj.length

    def has_reopen_permission(self, request, obj=None):
        is_closed = obj is None or obj.is_closed
        return is_closed and self.has_change_permission(request, obj)

    @action(description="Open again", permissions=["reopen"])
    def reopen(self, request, obj):
        obj.is_closed, obj.closed_because, obj.closed_until = False, "", None
        obj.save()
        self.log_change(request, obj, "Opened again.")
        self.message_user(request, f"{obj} is open again.")
        for notice in current(obj.place.notices.all()):
            self.message_user(
                request,
                f"The notice “{notice}” for {obj.place} is still up.",
                "warning",
            )


@admin.register(Hut)
class HutAdmin(InPlaceAdmin):
    icon = "house"
    list_display = ["name", "place", "kind", "beds"]
    list_filter = [("kind", MultipleChoiceFilter), ("place", WithinFilter)]
    search_fields = ["name", "place__name"]
    inlines = [PhotoInline]


class CurrentFilter(admin.SimpleListFilter):
    title = "when"
    parameter_name = "when"

    def lookups(self, request, model_admin):
        return [("now", "Now"), ("later", "Later"), ("over", "Over")]

    def queryset(self, request, queryset):
        today = timezone.localdate()
        if self.value() == "now":
            return current(queryset)
        if self.value() == "later":
            return queryset.filter(first_day__gt=today)
        if self.value() == "over":
            return queryset.filter(last_day__lt=today)
        return queryset


def current(notices):
    today = timezone.localdate()
    return notices.filter(
        Q(last_day=None) | Q(last_day__gte=today), first_day__lte=today
    )


@admin.register(Notice)
class NoticeAdmin(InPlaceAdmin):
    icon = "triangle-alert"
    list_display = ["title", "place", "level", "first_day", "last_day"]
    list_filter = [CurrentFilter, "level"]
    search_fields = ["title", "place__name"]
    radio_fields = {"level": admin.HORIZONTAL}
    status_labels = {"level": {level: level for level in ("info", "warning", "danger")}}
    fields = ["place", "level", "title", "text", ("first_day", "last_day")]
