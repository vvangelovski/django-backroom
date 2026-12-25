"""
Pictures: what the editor may do with each field, galleries, and small versions.

Cropping and turning happen in the browser, which then sends an ordinary new file. So
nothing here opens a picture, and any storage and any ``ImageField`` will do.
"""

import json
import logging
import re

from django import forms
from django.conf import settings
from django.core.exceptions import (
    FieldDoesNotExist,
    ValidationError,
)
from django.core.validators import (
    get_available_image_extensions,
    validate_image_file_extension,
)
from django.db import models
from django.utils.translation import gettext as _

from .widgets import FileInput

logger = logging.getLogger(__name__)

# Works as it is in CSS: "object-position: 42% 31%".
FOCUS = re.compile(r"(100|\d{1,2}(\.\d)?)% (100|\d{1,2}(\.\d)?)%")

# The parts of a picture field's options, and what they have to be.
OPTIONS = {
    "alt": str,
    "focus": str,
    "ratios": (list, tuple),
    "max_size": int,
    "edit": bool,
}
RATIO = re.compile(r"(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)")


# Kinds that a browser counts as pictures, and that Pillow can't open without help.
OFTEN_REFUSED = ("heic", "heif", "avif", "jxl", "svg")


def options_of(admin):
    return getattr(admin, "picture_fields", None) or {}


def split_ratio(ratio):
    """``("Banner", "3:1")`` or just ``"3:1"``, as a label and a shape."""
    return (
        (str(ratio[0]), ratio[1]) if isinstance(ratio, (list, tuple)) else ("", ratio)
    )


def file_fields(form):
    """The boxes for files that this form draws with our widget."""
    return [
        name
        for name, field in form.fields.items()
        if isinstance(field.widget, FileInput)
    ]


def refused_by(field):
    """Endings that Django's own check for pictures is going to refuse."""
    if validate_image_file_extension not in field.validators:
        return ""
    known = get_available_image_extensions()
    return ",".join(f".{kind}" for kind in OFTEN_REFUSED if kind not in known)


def prepare(form, admin):
    """Tell the widgets of a form what the editor needs. After ``replace_widgets()``."""
    options = options_of(admin)
    for name in file_fields(form):
        widget = form.fields[name].widget
        if not widget.is_image:
            continue
        mine = options.get(name, {})
        widget.refuses = refused_by(form.fields[name])
        widget.can_edit = mine.get("edit", True)
        widget.max_size = mine.get("max_size")
        if ratios := mine.get("ratios"):
            pairs = [split_ratio(ratio) for ratio in ratios]
            widget.ratios = json.dumps([[label, ratio] for label, ratio in pairs])
        for kind in ("alt", "focus"):
            other = mine.get(kind)
            if other in form.fields:
                setattr(widget, f"{kind}_name", form.add_prefix(other))
        if mine.get("alt") in form.fields:
            widget.alt_text = form.initial.get(mine["alt"]) or ""
        if (focus := mine.get("focus")) in form.fields:
            hide_focus(form, focus)
            widget.focus_point = form.initial.get(focus) or ""
        if not form.instance._state.adding and name == picture_field(admin):
            widget.thumbnail = thumbnail_of(admin, form.instance)


def hide_focus(form, name):
    """The point is chosen on the picture, so there's no box for it."""
    form.fields[name].widget = forms.HiddenInput()


def check_focus(form, admin):
    """
    Projects put this in a ``style``, so refuse anything that isn't a point. What was
    stored before may be something else, and stays.
    """
    for mine in options_of(admin).values():
        name = mine.get("focus")
        if name not in form.fields:
            continue
        stored = form.get_initial_for_field(form.fields[name], name)

        def check(value, stored=stored):
            if value and value != stored and not FOCUS.fullmatch(str(value)):
                raise ValidationError(_("This isn’t a point on the picture."))

        form.fields[name].validators = [*form.fields[name].validators, check]


def address_of(value):
    """The address of a stored file, or of what a project made for it."""
    try:
        address = str(getattr(value, "url", value) or "") if value else ""
    except (ValueError, OSError):
        return ""
    # A method for a column gives a whole <img>.
    return "" if "<" in address else address


def thumbnail_of(admin, obj):
    """What ``thumbnail`` names, on the admin or on the object. It may not be there yet."""
    name = getattr(admin, "thumbnail", None)
    # Many projects have a method by this name already, for a column of their list.
    if not isinstance(name, str) or not name:
        return ""
    # A new file that isn't stored yet, because something else needs correcting.
    if not getattr(getattr(obj, picture_field(admin), None), "_committed", True):
        return ""
    try:
        if hasattr(type(admin), name):
            value = getattr(admin, name)
            return address_of(value(obj) if callable(value) else value)
        value = getattr(obj, name, None)
        return address_of(value() if callable(value) else value)
    except Exception:
        # Whatever makes it may stumble over a file that's gone. The picture itself will do.
        logger.warning("No small version of %r", obj, exc_info=True)
        return ""


def is_gallery(inline):
    return getattr(inline, "gallery", False) is True and bool(picture_field(inline))


def picture_field(inline):
    """The name of the field a gallery shows: the first picture of the model."""
    shown = list(flat(getattr(inline, "fields", None) or []))
    for field in inline.model._meta.fields:
        if isinstance(field, models.ImageField) and (not shown or field.name in shown):
            return field.name
    return ""


def shown_names(inline, item, picture):
    """The fields under a picture in a gallery. The others are in a fold."""
    others = [row for row in item.rows if row.name != picture]
    alt = options_of(inline).get(picture, {}).get("alt")
    # The alternative text is easily forgotten, and without a required one nothing is saved.
    return (
        *(row.name for row in others[:1]),
        *(row.name for row in others[1:] if row.name == alt or row.is_required),
    )


def takes_many(form, picture=""):
    """
    The field that several files at once go to, with a row for each. With two of them it
    wouldn't be clear which one is meant, except in a gallery.
    """
    names = [name for name in file_fields(form) if not form.fields[name].disabled]
    if picture:
        return picture if picture in names else ""
    return names[0] if len(names) == 1 else ""


def files_limit():
    """How many files Django accepts in one form. Old versions don't count them."""
    return getattr(settings, "DATA_UPLOAD_MAX_NUMBER_FILES", None)


def fields_limit():
    return settings.DATA_UPLOAD_MAX_NUMBER_FIELDS


def problems(admin, model):
    """``(message, hint)`` for each mistake in the options of an admin or inline."""
    meta = model._meta
    shown = getattr(admin, "fields", None)

    def has(name, kind=models.Field):
        try:
            return isinstance(meta.get_field(name), kind)
        except (FieldDoesNotExist, TypeError):
            return False

    if getattr(admin, "gallery", False) is True and not picture_field(admin):
        yield (
            "gallery needs a picture, and there's no ImageField to show.",
            "Remove gallery, or add the field to fields.",
        )
    thumbnail = getattr(admin, "thumbnail", None)
    if (
        isinstance(thumbnail, str)
        and thumbnail
        and not hasattr(admin, thumbnail)
        and not hasattr(model, thumbnail)
    ):
        yield (
            f"thumbnail names {thumbnail!r}, which neither the admin nor the model has.",
            "Name a field, a property or a method that gives a small picture.",
        )
    options = getattr(admin, "picture_fields", None) or {}
    if not isinstance(options, dict):
        yield (
            "picture_fields must be a dictionary.",
            'For example {"photo": {"alt": "alt_text"}}.',
        )
        return
    for name, mine in options.items():
        place = f"picture_fields for {name!r}"
        if not has(name, models.ImageField):
            yield f"{place}: there's no ImageField by that name.", None
        if not isinstance(mine, dict):
            yield f"{place} must be a dictionary.", f"It can have {', '.join(OPTIONS)}."
            continue
        for key, value in mine.items():
            if key not in OPTIONS:
                yield f"{place} has {key!r}.", f"It can have {', '.join(OPTIONS)}."
            elif not isinstance(value, OPTIONS[key]):
                yield f"{place}: {key} can't be {value!r}.", None
            elif key in ("alt", "focus"):
                if not has(value, (models.CharField, models.TextField)):
                    yield f"{place}: there's no text field named {value!r}.", None
                elif key == "focus" and (meta.get_field(value).max_length or 20) < 11:
                    yield f"{place}: {value!r} is too short for “42.5% 31.5%”.", None
                elif shown and value not in flat(shown):
                    yield (
                        f"{place}: {value!r} isn't in fields.",
                        "Add it. A point is chosen on the picture, so it has no box.",
                    )
            elif key == "ratios":
                for ratio in value:
                    try:
                        shape = split_ratio(ratio)[1]
                    except IndexError:
                        shape = None
                    if shape != "free" and not is_shape(shape):
                        yield (
                            f"{place}: {ratio!r} isn't a shape.",
                            'Write "16:9", ("Banner", "3:1") or "free".',
                        )


def is_shape(ratio):
    found = RATIO.fullmatch(str(ratio))
    return bool(found and float(found[1]) and float(found[2]))


def flat(names):
    for name in names:
        if isinstance(name, (list, tuple)):
            yield from name
        else:
            yield name
