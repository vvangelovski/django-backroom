"""
Old and new values for an object's history.

Django's change log names the fields that changed. We add the values to the same
JSON message, under a key Django's own history page passes over.
"""

import json
import re
from datetime import datetime
from uuid import UUID

from django import forms
from django.core.exceptions import FieldDoesNotExist, ValidationError
from django.db.models import QuerySet
from django.utils import timezone
from django.utils.formats import localize
from django.utils.html import strip_tags
from django.utils.text import Truncator
from django.utils.translation import gettext as _

from . import compat, conf
from .maps import MapInput

KEY = "values"
LOGIN = re.compile(r"(\w://[^/\s:@]*:)[^/\s@]+@")
LONGEST = 100
HIDDEN = "…"


def as_text(form_field, value):
    """What someone would have seen in the form, or the beginning of it."""
    return Truncator(full_text(form_field, value)).chars(LONGEST)


def full_text(form_field, value):
    if value in form_field.empty_values:
        return ""
    if isinstance(form_field, forms.ModelMultipleChoiceField):
        return ", ".join(str(item) for item in value)
    if isinstance(form_field, forms.ModelChoiceField):
        if not hasattr(value, "_meta"):
            key = form_field.to_field_name or "pk"
            value = form_field.queryset.filter(**{key: value}).first() or value
        return str(value)
    if isinstance(form_field, forms.BooleanField):
        return _("Yes") if value else _("No")
    if isinstance(form_field, forms.ChoiceField):
        labels = {}
        for key, label in form_field.choices:
            pairs = label if isinstance(label, (list, tuple)) else [(key, label)]
            labels.update({str(k): str(text) for k, text in pairs})
        if isinstance(value, (list, tuple, set)):
            return ", ".join(labels.get(str(item), str(item)) for item in value)
        return labels.get(str(value), str(value))
    if isinstance(value, bool):
        return _("Yes") if value else _("No")
    if isinstance(value, datetime) and timezone.is_aware(value):
        value = timezone.localtime(value)
    if isinstance(value, (list, tuple, set, QuerySet)) and not is_json(form_field):
        # Tags, for example.
        return ", ".join(sorted(str(item) for item in value))
    if isinstance(form_field.widget, forms.Textarea):
        value = strip_tags(str(value))
    # The password in an address such as imap://user:password@example.com.
    return LOGIN.sub(r"\1…@", str(localize(value)))


def is_json(form_field):
    # Newer than the oldest Django we support.
    return any(cls.__name__ == "JSONField" for cls in type(form_field).__mro__)


def around_change(old, new):
    """Both texts, short enough, from a little before the first difference."""
    if max(len(old), len(new)) > LONGEST:
        same = next(
            (i for i, (a, b) in enumerate(zip(old, new)) if a != b),
            min(len(old), len(new)),
        )
        # At a word, if there's one nearby.
        start = old.rfind(" ", 0, max(same - 20, 0)) + 1 if same > LONGEST // 2 else 0
        if start or same > LONGEST // 2:
            start = max(start, same - 50)
            old, new = f"…{old[start:]}", f"…{new[start:]}"
    return Truncator(old).chars(LONGEST), Truncator(new).chars(LONGEST)


SECRET = re.compile(
    "passw|passphrase|(^|_)(pass|pwd)(_|$)|secret|token|signature|credential|(api|private|access)_?key"
    "|(auth|recovery|backup|verification)_?code|^key$|(^|_)(pin|otp|cvv|cvc)(_|$)",
    re.IGNORECASE,
)


def is_secret_name(name, admin):
    return bool(SECRET.search(name)) or name in (
        getattr(admin, "secret_fields", None) or ()
    )


def is_unrecorded(name, admin):
    """Whether a value may be shown, but not kept in the history."""
    return name in (getattr(admin, "unrecorded_fields", None) or ())


def tells_secret(obj, admin):
    """Whether an object is named by a secret, as an API token often is."""
    names = {
        field.attname
        for field in obj._meta.concrete_fields
        if is_secret_name(field.name, admin)
    }
    text = str(obj)
    return any(
        str(value) in text
        for name, value in vars(obj).items()
        if name in names and value and isinstance(value, (str, UUID))
    )


def is_secret(name, form_field, admin):
    """Whether a value must not appear anywhere but in the database."""
    widget = form_field.widget
    widget = getattr(widget, "widget", widget)
    return (
        is_secret_name(name, admin)
        or isinstance(widget, forms.PasswordInput)
        or hides_value(widget)
    )


def as_told(name, form_field, value, admin):
    """For a message about someone else's change, which only names a secret."""
    if is_secret(name, form_field, admin):
        return HIDDEN if value not in form_field.empty_values else ""
    if isinstance(form_field.widget, MapInput):
        return _("another shape")  # Coordinates tell nobody what changed.
    return as_text(form_field, value)


def hides_value(widget):
    """Whether a project's or package's own widget doesn't show what's stored."""
    if type(widget).__module__.startswith(("django.", "backroom.")):
        return False
    if isinstance(widget, (forms.FileInput, forms.MultiWidget)):
        return False
    try:
        return widget.format_value("1") in (None, "", [], [""])
    except Exception:
        # It expects something else than text, so it does look at the value.
        return False


def leave_out_undone(form):
    """
    Forget changes that the model's ``clean()`` or the project's own code took back
    before saving, so the history doesn't claim them.
    """
    fields = {field.name: field for field in form.instance._meta.concrete_fields}
    for name in list(form.changed_data):
        if name not in fields or name not in form.initial:
            continue
        stored = fields[name].value_from_object(form.instance)
        if stored == form.initial[name] and form.cleaned_data.get(name) != stored:
            form.changed_data.remove(name)


def is_stored_openly(obj, name):
    """
    Whether the database has the value as it's typed. A field that only the form has may
    be encrypted on its way there, and some packages have fields that do that.
    """
    try:
        field = obj._meta.get_field(name)
    except FieldDoesNotExist:
        return False
    return not any("encrypt" in cls.__name__.lower() for cls in type(field).__mro__)


def without_secrets(value):
    """JSON without what its keys call a password, a token and so on."""
    data = value
    if isinstance(value, str) and value.lstrip()[:1] in ("{", "["):
        try:
            data = json.loads(value)
        except ValueError:
            return value
    if not isinstance(data, (dict, list)):
        return value
    masked = mask(data)
    if masked == data:
        return value
    return json.dumps(masked, ensure_ascii=False, default=str)


def mask(data):
    if isinstance(data, dict):
        return {
            key: "…" if value and SECRET.search(str(key)) else mask(value)
            for key, value in data.items()
        }
    if isinstance(data, list):
        return [mask(value) for value in data]
    return data


def of_form(form, admin):
    """``[name, label, old, new]`` for each field that changed."""
    found = []
    for name in form.changed_data:
        form_field = form.fields[name]
        if name not in form.cleaned_data or is_secret(name, form_field, admin):
            continue
        if is_unrecorded(name, admin):
            continue
        if isinstance(form_field.widget, MapInput):
            continue  # Coordinates tell nobody what changed.
        if not is_stored_openly(form.instance, name):
            continue
        old, new = (
            full_text(form_field, without_secrets(value))
            for value in (
                form.get_initial_for_field(form_field, name),
                form.cleaned_data[name],
            )
        )
        if old != new:
            label = str(form[name].label or name)
            found.append([name, label, *around_change(old, new)])
    return found


def add_values(message, form, formsets, admin):
    """
    Complete the message ``construct_change_message()`` returned. A project can
    return one of its own instead, which is left as it is.
    """
    if not isinstance(message, list):
        return message
    if not conf.get("HISTORY_VALUES"):
        return message
    changed = [entry["changed"] for entry in message if "changed" in entry]
    mine = [entry for entry in changed if "name" not in entry]
    theirs = [entry for entry in changed if "name" in entry]
    if len(mine) == 1:
        mine[0][KEY] = of_form(form, admin)
    rows = {}
    for formset in formsets:
        for row in formset.initial_forms:
            rows[type(row.instance), row.instance.pk] = (formset, row)
    objects = [obj for formset in formsets for obj, _f in formset.changed_objects]
    if len(objects) == len(theirs):
        for entry, obj in zip(theirs, objects):
            if (type(obj), obj.pk) in rows:
                formset, row = rows[type(obj), obj.pk]
                entry[KEY] = of_form(row, formset.inline)
                entry["model"] = formset.model._meta.label_lower
                entry["pk"] = str(obj.pk)
    return message


class Visible:
    """Which old and new values this user could see on the object's page."""

    def __init__(self, model_admin, request, obj):
        self.request = request
        self.found = [(None, model_admin, self.names(model_admin, obj))]
        for inline in model_admin.get_inline_instances(request, obj):
            label = inline.model._meta.label_lower
            self.found.append((label, inline, self.names(inline, obj)))

    def names(self, admin, obj):
        return {
            name
            for name in flat(admin.get_fieldsets(self.request, obj))
            if not is_secret_name(name, admin) and not is_unrecorded(name, admin)
        }

    def fields(self, model, key):
        """The visible fields of the object itself, or of one of its rows."""
        fields = set()
        for label, admin, names in self.found:
            if label == model and (model is None or self.shows_row(admin, key)):
                fields |= names
        return fields

    def shows_row(self, inline, key):
        """
        A project can keep rows from some users. If it doesn't, rows that have been
        deleted since still show what happened to them.
        """
        if not compat.is_overridden(type(inline), "get_queryset"):
            return True
        rows = inline.get_queryset(self.request)
        try:
            return key is not None and rows.filter(pk=key).exists()
        except (TypeError, ValueError, ValidationError):
            return False


def flat(fieldsets):
    return [
        name for name in compat.flatten_fieldsets(fieldsets) if isinstance(name, str)
    ]


def values(entry, visible):
    """``(label, old, new)`` to show with a log entry."""
    found = []
    if not conf.get("HISTORY_VALUES"):
        return found  # Nor those that were kept before.
    for part in compat.log_message(entry):
        changed = part.get("changed") if isinstance(part, dict) else None
        if not isinstance(changed, dict):
            continue
        names = visible.fields(changed.get("model"), changed.get("pk"))
        prefix = f"{changed['object']}, " if changed.get("object") else ""
        for name, label, old, new in changed.get(KEY) or []:
            if name in names:
                found.append((f"{prefix}{label}", old, new))
    return found
