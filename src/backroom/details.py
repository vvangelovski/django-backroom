"""
What a row of a list shows when it's opened::

    class OrderAdmin(admin.ModelAdmin):
        row_details = ["shipper", "reason", OrderLineInline]

Names work as in ``list_display``. An inline becomes a table to read. A method may also
return a part of a home page, such as a ``Table``, see ``dashboard.py``.

It's fetched when someone opens the row, so a list costs the same with or without.
"""

from dataclasses import dataclass, field
from typing import Any

from django.core.exceptions import FieldDoesNotExist
from django.template.loader import render_to_string
from django.utils.translation import gettext as _

from . import changes, compat, older, packages
from .display import display_value

# Of an inline. The rest is on the object's own page.
MOST_ROWS = 20
# How many open rows a page keeps up to date.
MOST_OPEN = 10


@dataclass
class Lines:
    """Rows of an inline."""

    title: Any
    headers: list
    rows: list = field(default_factory=list)
    more: str = ""


def are_offered(model_admin):
    return bool(
        getattr(model_admin, "row_details", None)
        or hasattr(model_admin, "get_row_details")
    )


def names(model_admin, request, obj):
    if hasattr(model_admin, "get_row_details"):
        return model_admin.get_row_details(request, obj) or []
    return getattr(model_admin, "row_details", None) or []


def draw(view, obj):
    """The HTML for this object, and a digest to compare it with later."""
    model_admin, request = view.model_admin, view.request
    pairs, blocks = [], []
    for name in names(model_admin, request, obj):
        if isinstance(name, type):
            if lines := read_inline(view, name, obj):
                blocks.append({"lines": lines})
            continue
        value = display_value(name, obj, model_admin)
        part = getattr(value.raw, "template", None)
        if part:
            html = render_to_string(part, {"part": value.raw}, request)
            blocks.append({"html": html})
            continue
        link(view, value)
        label = compat.label_for_field(name, view.opts.model, model_admin)
        pairs.append((label, value))
    context = {
        "pairs": pairs,
        "blocks": blocks,
        "url": view.with_list_state(view.url("change", compat.quote(obj.pk))),
    }
    html = render_to_string("backroom/_details.html", context, request)
    return {"html": html, "mark": older.digest("backroom.details", html)[:20]}


def link(view, value):
    if value.related is not None:
        value.url = view.related_url(value.related)
    return value


def find_inline(view, cls, obj):
    """The one on the object's form, with what the project set up for this user."""
    model_admin, request = view.model_admin, view.request
    for inline in model_admin.get_inline_instances(request, obj):
        if isinstance(inline, cls):
            return inline
    return cls(model_admin.model, model_admin.admin_site)


def read_inline(view, cls, obj):
    request = view.request
    inline = find_inline(view, cls, obj)
    if not inline.has_view_or_change_permission(request, obj):
        return None
    # It knows how its rows are related to the object.
    formset = inline.get_formset(request, obj)(
        instance=obj, queryset=inline.get_queryset(request)
    )
    # Which object it belongs to is known.
    owner = getattr(getattr(formset, "fk", None), "name", "")
    columns = [c for c in inline_columns(inline, request, obj) if c != owner]
    found = formset.get_queryset()
    relations = [name for name in columns if is_single_relation(inline.model, name)]
    if relations and hasattr(found, "select_related"):
        # Slicing comes later, so this is still possible.
        found = found.select_related(*relations)
    shown = list(found[: MOST_ROWS + 1])
    more = ""
    if len(shown) > MOST_ROWS:
        shown = shown[:MOST_ROWS]
        total = found.count() if hasattr(found, "db") else len(found)
        more = _("and %s more") % (total - MOST_ROWS)
    lines = Lines(
        title=inline.verbose_name_plural,
        headers=[
            {"label": compat.label_for_field(name, inline.model, inline)}
            for name in columns
        ],
        rows=[
            [link(view, display_value(name, line, inline)) for name in columns]
            for line in shown
        ],
        more=more,
    )
    for index, header in enumerate(lines.headers):
        header["is_number"] = any(row[index].is_number for row in lines.rows)
    return lines


def inline_columns(inline, request, obj):
    """What its form shows, but for boxes that belong to no field, and secrets."""
    readonly = list(inline.get_readonly_fields(request, obj))
    skipped = {packages.ordering_field(inline)}
    columns = []
    for name in compat.flatten_fieldsets(inline.get_fieldsets(request, obj)):
        if name in readonly:
            columns.append(name)
            continue
        try:
            inline.model._meta.get_field(name)
        except FieldDoesNotExist:
            continue
        if name not in skipped and not changes.is_secret_name(name, inline):
            columns.append(name)
    return columns


def is_single_relation(model, name):
    try:
        found = model._meta.get_field(name) if isinstance(name, str) else None
    except FieldDoesNotExist:
        return False
    return bool(found and (found.many_to_one or found.one_to_one) and found.concrete)
