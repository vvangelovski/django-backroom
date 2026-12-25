"""Turn model values into something a template can show."""

from __future__ import annotations

import datetime
import inspect
import re
from dataclasses import dataclass
from decimal import Decimal
from html import unescape
from pathlib import PurePath
from typing import Any

from django.core.exceptions import FieldDoesNotExist, ObjectDoesNotExist
from django.db import models
from django.utils.html import format_html, strip_tags
from django.utils.safestring import SafeString, mark_safe

from . import compat

# About as long as the name of a customer.
SHORT = 20


@dataclass
class Value:
    content: Any = ""
    is_boolean: bool = False
    is_date: bool = False
    # An amount, to be lined up with the ones above and below it.
    is_number: bool = False
    # The object that a foreign key leads to, and its page.
    related: Any = None
    url: str | None = None
    # One of conf.LABELS, if it's shown as a label.
    label: str | None = None
    # As the model or the method has it.
    raw: Any = None

    @property
    def is_html(self):
        """Whether the project wrote the HTML for it."""
        return isinstance(self.content, SafeString)

    @property
    def has_tags(self):
        return self.is_html and "<" in self.content

    @property
    def stays_on_line(self):
        """Whether it's too short to be worth breaking. A table can scroll sideways."""
        return (
            isinstance(self.content, str)
            and not self.is_html
            and len(self.content) <= SHORT
        )


def related_field(obj, path):
    try:
        field = compat.get_fields_from_path(type(obj), path)[-1]
    except FieldDoesNotExist:
        return None
    is_plain = isinstance(field, models.Field) and not field.is_relation
    return field if is_plain else None


def getter(obj, name):
    """The function behind a property, which is what has ``boolean = True``."""
    if not isinstance(name, str):
        return None
    found = inspect.getattr_static(type(obj), name, None)
    return found.fget if isinstance(found, property) else None


def load_in_full(content):
    """
    Keep Turbo off links to files and other sites. It would run the scripts of an
    uploaded page as part of the admin.
    """
    if not isinstance(content, SafeString):
        return content
    return mark_safe(  # noqa: S308
        content.replace("<a href=", '<a data-turbo="false" href=')
    )


def is_amount(value, field=None):
    """Whether it's a number to compare, rather than a key or the code of a choice."""
    if field is not None and (field.primary_key or field.flatchoices):
        return False
    # Also the amount in a ``Money`` of django-money.
    value = getattr(value, "amount", value)
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def label_of(name, value, model_admin):
    """``status_labels`` maps a column to a kind for each value, or to a function."""
    kinds = (getattr(model_admin, "status_labels", None) or {}).get(name)
    if kinds is None or value is None or value == "":
        return None
    if callable(kinds):
        return kinds(value)
    # A value without a kind is still a label, or the column would look uneven.
    try:
        return kinds.get(value, "neutral")
    except TypeError:
        return "neutral"


def text_of(html):
    """
    What rich text says, without its tags. Someone can have sent HTML that the editor would
    never write, so it's not shown as such.
    """
    html = str(html)
    if not re.search(r"<[a-zA-Z]", html):
        return html  # From before the field had an editor.
    html = re.sub(r"\s+", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</(p|div|h[1-6]|li|blockquote|pre|tr)>", "\n", html)
    lines = (line.strip() for line in unescape(strip_tags(html)).split("\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def display_value(name, obj, model_admin, *, avoid_link=False):
    """
    Resolve ``name`` the way ``list_display`` and ``readonly_fields`` do: a
    model field, a method on the admin or model, or a callable.
    """
    try:
        found = compat.lookup_field(name, obj, model_admin)
    except ObjectDoesNotExist:
        return Value(model_admin.get_empty_value_display())
    shown = display_found(name, obj, model_admin, avoid_link, *found)
    shown.raw = found[2]
    shown.label = label_of(name, shown.raw, model_admin)
    return shown


def display_found(name, obj, model_admin, avoid_link, field, attr, value):
    empty = model_admin.get_empty_value_display()
    is_date = isinstance(value, (datetime.date, datetime.time))
    if field is None:
        attr = getter(obj, name) or attr
        empty = getattr(attr, "empty_value_display", empty)
        if getattr(attr, "boolean", False):
            return Value(value, is_boolean=True)
        if (
            isinstance(name, str)
            and "__" in name
            and not hasattr(model_admin, name)
            and (field := related_field(obj, name)) is not None
        ):
            # A column such as "supplier__country" looks like the field it names.
            if isinstance(field, models.BooleanField) and not field.flatchoices:
                return Value(value, is_boolean=True)
            content = compat.display_for_field(value, field, empty)
            return Value(
                load_in_full(content),
                is_date=is_date,
                is_number=is_amount(value, field),
            )
        return Value(
            compat.display_for_value(value, empty),
            is_date=is_date,
            is_number=is_amount(value),
        )

    if isinstance(field, models.BooleanField) and not field.flatchoices:
        return Value(value, is_boolean=True)
    if field.many_to_many and hasattr(value, "all"):  # TaggableManager is one as well.
        return Value(", ".join(str(item) for item in value.all()) or empty)
    if isinstance(field.remote_field, models.ManyToOneRel):
        related = getattr(obj, field.name)
        return Value(empty if related is None else str(related), related=related)
    if isinstance(
        field, models.OneToOneRel
    ):  # The other side, named in this one's list.
        return Value(str(value), related=value)
    if value and field.name in (getattr(model_admin, "rich_text_fields", None) or ()):
        value = text_of(value)
    if value and isinstance(field, models.FileField) and not avoid_link:
        return Value(link_to_file(value))
    content = compat.display_for_field(value, field, empty, avoid_link=avoid_link)
    return Value(
        load_in_full(content), is_date=is_date, is_number=is_amount(value, field)
    )


def link_to_file(value):
    """By its name, as the form does. The folder it's in only helps who looks for it."""
    return load_in_full(
        format_html(
            '<a href="{}" title="{}">{}</a>',
            value.url,
            value,
            PurePath(str(value)).name,
        )
    )
