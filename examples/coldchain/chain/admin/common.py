"""What several of these pages need."""

from threading import Thread

from django.contrib import admin
from django.db import transaction
from django.forms.widgets import Script
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from backroom.filters import AutocompleteFilter

from ..models import Place, State

STATES = {
    State.GOOD.label: "success",
    State.WARM.label: "danger",
    State.COLD.label: "info",
    State.SILENT.label: "warning",
}


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class WithinFilter(AutocompleteFilter):
    """What belongs to a place or to anything inside it."""

    def queryset(self, request, queryset):
        if not self.lookup_val:
            return queryset
        place = Place.objects.filter(pk=self.lookup_val[-1]).first()
        if place is None:
            return queryset
        # The keys first. With millions of readings, a join on the path takes long.
        inside = Place.objects.get_descendants(place, include_self=True)
        keys = list(inside.values_list("pk", flat=True))
        return queryset.filter(**{f"{self.field_path}__in": keys})


def ask(request, title, form, button, intro=""):
    """The answer of a button that needs more than a yes or no. See ``AlarmAdmin.close()``."""
    if not form.is_bound:
        next(iter(form.fields.values())).widget.attrs["autofocus"] = True
    context = {"title": title, "form": form, "button": button, "intro": intro}
    # Turbo only shows what comes back from a form if it's a mistake or a redirect.
    return TemplateResponse(request, "chain/ask.html", context, status=422)


def goods_in(place):
    """What would be lost, and whose it is. Everyone who works here may know."""
    stays = place.stays.filter(left=None).select_related("goods__customer")
    lines = [
        (f"{stay.goods}: {stay.goods.boxes} boxes of {stay.goods.customer}",)
        for stay in stays
    ]
    return format_html_join("", "<div>{}</div>", lines) or "Nothing"


class LiveMedia:
    """The script behind ``live_chart()``. Turbo needn't load the page in full for it."""

    js = [Script("chain/chain.js", defer=True, **{"data-turbo": True})]


def live_chart(place):
    """The piece above, for a form. ``again`` in chain.js keeps it up to date."""
    return format_html(
        '<turbo-frame id="now" src="{}" data-controller="again">Loading…</turbo-frame>',
        reverse("admin:chain_place_now", args=[place.pk]),
    )


def in_background(target, *args):
    """A real site would hand this to a task queue. See ``progress`` in the docs."""
    thread = Thread(target=target, args=args, daemon=True)
    # What it looks for has to be stored first.
    transaction.on_commit(thread.start)
